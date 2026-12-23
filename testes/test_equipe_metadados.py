"""F8 · Agente de metadados (RF-24, RF-26, RNF-07): modos MT01 a MT08 de MODOS_DE_FALHA.md."""

import json

import pytest
from documentos import pdf
from test_equipe_investigador import CODIGO, PDF, RIO_BRANCO, SAPL, rede  # noqa: F401
from test_treino_leis import CONFIG, norma

from agents_iss import llm
from agents_iss.agente.extrator import ErroAgente
from agents_iss.equipe import metadados

EVIDENCIA = "Institui o Código Tributário do Município de Rio Branco."


def leitura(**campos) -> str:
    base = {"municipio": "Rio Branco", "uf": "AC", "numero": "20", "ano": 2017, "assunto": "codigo_tributario",
            "vigencia": "em_vigor", "substituida_por": None, "evidencia": EVIDENCIA, "motivo": "teste"}  # fmt: skip
    return json.dumps({**base, **campos}, ensure_ascii=False)


@pytest.fixture
def proposta(rede, com_banco, llama):  # noqa: F811
    """Uma fonte proposta para Rio Branco, já fotografada, e a câmara no SAPL."""
    camara = rede.site(SAPL)

    class Proposta:
        projeto, sapl = com_banco, camara

        def criar(self, linhas=CODIGO, corpo=None):
            arquivo = com_banco.pasta / "lei.pdf"
            arquivo.write_bytes(corpo or pdf(linhas))
            with com_banco.sql() as con:
                con.execute("INSERT INTO execucao (id, iniciado_em, modelo, quantizacao, tecnicas, versao_spec) "
                            "SELECT 1, 'x', 'x', 'x', 'investigador', 'x' WHERE NOT EXISTS (SELECT 1 FROM execucao)")  # fmt: skip
                con.execute(
                    "INSERT INTO proposta (execucao_id, codigo_ibge, tipo, url, sha256, tipo_mime, caminho_local) "
                    "VALUES (1, ?, 'codigo_tributario', 'https://x.leg.br/lei.pdf', 'x', ?, ?)",
                    (RIO_BRANCO, PDF, str(arquivo)),
                )

        def conferir(self, *respostas):
            llama.respostas += respostas
            return metadados.rodar(
                com_banco.banco, llm.carregar(com_banco.pasta / "config"), "qwen3-14b", CONFIG, 1,
                resolve=lambda h: h in rede.sites, origem_de=rede.origem, oficial=rede.oficial,
            )  # fmt: skip

        def decisoes(self) -> list[tuple]:
            with com_banco.sql() as con:
                return con.execute("SELECT situacao, conferencia FROM proposta ORDER BY id").fetchall()

        def pedidos(self) -> list[str]:
            return [c["messages"][-1]["content"] for c in llama.de("/v1/chat/completions")]

    return Proposta()


def test_mt_lei_certa_e_aceita(proposta):
    proposta.criar()
    proposta.conferir(leitura())
    ((situacao, conferencia),) = proposta.decisoes()
    assert situacao == "aceita" and "20/2017" in conferencia


@pytest.mark.parametrize(
    ("campos", "motivo"),
    [
        ({"municipio": "Macapá", "uf": "AP"}, "outro município"),  # MT01
        ({"assunto": "altera_outra_lei"}, "assunto"),  # MT02
        ({"vigencia": "revogada_ou_substituida", "substituida_por": "Lei 99/2020"}, "Lei 99/2020"),  # MT03
        ({"evidencia": "Institui o Código Tributário do Município de Xapuri e dá outras providências"}, "evidência"),  # MT04
        ({"ano": 1968}, "LC 116"),  # MT05
    ],
)
def test_mt01_a_mt05_recusadas_com_o_motivo(proposta, campos, motivo):
    linhas = [x.replace("2017", "1968") for x in CODIGO] if campos.get("ano") else CODIGO
    proposta.criar(linhas)
    proposta.conferir(leitura(**campos))
    ((situacao, conferencia),) = proposta.decisoes()
    assert situacao == "recusada" and motivo in conferencia


def test_mt01_nome_escrito_de_outro_jeito_e_o_mesmo(proposta):
    proposta.criar()
    proposta.conferir(leitura(municipio="MUNICÍPIO DE RIO BRANCO"))
    assert proposta.decisoes()[0][0] == "aceita"


def test_mt03_substituida_sem_dizer_por_qual_nao_recusa(proposta):
    proposta.criar()
    proposta.conferir(leitura(vigencia="revogada_ou_substituida", substituida_por=None))
    assert proposta.decisoes()[0][0] == "aceita"


def test_mt05_lei_antiga_com_alteracao_nova_passa(proposta):
    antiga = [x.replace("2017", "1989") for x in CODIGO]
    proposta.criar([*antiga, "Art. 91. (Redação dada pela Lei Complementar nº 257, de 26 de dezembro de 2024)"])
    proposta.conferir(leitura(ano=1989))
    assert proposta.decisoes()[0][0] == "aceita"


def test_mt03_as_ementas_da_camara_vao_ao_pedido(proposta):
    proposta.sapl.busca("código tributário", norma(9, "Altera o Código Tributário, instituído pela Lei nº 3.882/1989"))
    proposta.criar()
    proposta.conferir(leitura())
    (pedido,) = proposta.pedidos()
    assert "instituído pela Lei nº 3.882/1989" in pedido
    assert "LEI COMPLEMENTAR Nº 20" in pedido and "Rio Branco/AC" in pedido


def test_mt06_sem_texto_e_recusada_sem_chamar_o_modelo(proposta):
    proposta.criar(corpo=pdf(None))
    proposta.conferir()
    ((situacao, conferencia),) = proposta.decisoes()
    assert situacao == "recusada" and "texto" in conferencia
    assert proposta.pedidos() == []


def test_mt07_fora_do_esquema_continua_proposta(proposta):
    proposta.criar()
    proposta.conferir("não é JSON")
    assert proposta.decisoes()[0][0] == "proposta"


def test_mt07_servidor_cai_e_as_conferidas_ficam(proposta):
    proposta.criar()
    proposta.criar()
    with pytest.raises(ErroAgente):
        proposta.conferir(leitura(), (500, "caiu"))
    assert [d[0] for d in proposta.decisoes()] == ["aceita", "proposta"]


def test_mt08_rastro_e_retomada(proposta):
    proposta.criar()
    proposta.conferir(leitura())
    proposta.conferir()  # nada a fazer: nenhum pedido novo
    assert len(proposta.pedidos()) == 1
    with proposta.projeto.sql() as con:
        ((agente, entrada, saida),) = con.execute("SELECT agente, entrada, saida FROM passo").fetchall()
    assert agente == "metadados" and "Rio Branco" in entrada and json.loads(saida)["ano"] == 2017


@pytest.mark.parametrize(
    ("campos", "situacao"),
    [
        ({"assunto": "tabela_de_aliquotas", "numero": None, "ano": None}, "recusada"),
        ({"assunto": "tabela_de_aliquotas", "numero": None, "ano": 2024}, "aceita"),
        ({"assunto": "codigo_tributario", "numero": None, "ano": None}, "aceita"),  # Mostardas/RS: o código inteiro, sem a capa
    ],
)
def test_mt09_tabela_solta_sem_numero_nem_ano(proposta, campos, situacao):
    proposta.criar()
    proposta.conferir(leitura(vigencia="sem_indicio", **campos))
    assert proposta.decisoes()[0][0] == situacao


def test_mt10_a_camara_fora_do_ar_e_tentada_de_novo(proposta, monkeypatch):
    tentativas = []

    def buscar(self, termo):
        tentativas.append(termo)
        return "A busca não funcionou: erro 502." if len(tentativas) < 3 else "- Lei nº 9 | \"instituído pela Lei nº 3.882/1989\""

    monkeypatch.setattr(metadados.Ferramentas, "buscar", buscar)
    monkeypatch.setattr(metadados, "ESPERA_DA_CAMARA", 0)
    proposta.criar()
    proposta.conferir(leitura())
    assert len(tentativas) == 3 and "3.882/1989" in proposta.pedidos()[0]
