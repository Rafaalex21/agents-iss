"""F8 · Orquestrador (RF-24, RF-29, RNF-07): modos OR01 a OR16 de MODOS_DE_FALHA.md.

Os sites e o modelo são falsos, como nos testes do Investigador e do agente de metadados. O modelo falso reconhece pelo
pedido qual agente está falando, então cada teste diz só o que cada agente responde.
"""

import json

import pytest
from conftest import resposta
from documentos import pdf
from test_equipe_excecoes import leitura as leitura_da_excecao
from test_equipe_investigador import CODIGO, PDF, RIO_BRANCO, SAPL, SITE, acao, rede  # noqa: F401
from test_equipe_metadados import leitura
from test_equipe_tabela import GERAL, TITULO, linha
from test_equipe_tabela import leitura as leitura_da_tabela
from test_treino_leis import CONFIG, norma

from agents_iss import llm
from agents_iss.agente.extrator import ErroAgente
from agents_iss.equipe import excecoes, investigador, metadados, orquestrador, tabela
from agents_iss.normalizador import ocr

ALIQUOTA = CODIGO[-1].removeprefix("Art. 90. ")
SEM_ALIQUOTA = [*CODIGO[:3], "Art. 2º Esta Lei entra em vigor na data de sua publicação."]
VELHO = [x.replace("2017", "1972").replace("Nº 20,", "Nº 4144,") for x in CODIGO]
SEGREDO = "PALAVRA-QUE-SO-A-LEI-TEM"
CHEIO = {("com evidência", 5.0)}


class Modelo:
    """Uma fila de respostas por agente; o de alíquotas responde se a frase da alíquota está nos candidatos."""

    def __init__(self):
        self.filas = {"investigador": [], "metadados": [], "tabela": [], "orquestrador": [], "excecoes": []}
        self.pedidos: dict[str, list[dict]] = {a: [] for a in (*self.filas, "aliquotas")}

    def responder(self, corpo) -> str | tuple:
        papeis = {investigador.SISTEMA: "investigador", metadados.SISTEMA: "metadados", tabela.SISTEMA: "tabela",
                  orquestrador.SISTEMA: "orquestrador", excecoes.SISTEMA: "excecoes"}  # fmt: skip
        papel = papeis.get(corpo["messages"][0]["content"], "aliquotas")
        self.pedidos[papel].append(corpo)
        if papel == "aliquotas":
            if ALIQUOTA not in corpo["messages"][-1]["content"]:
                return resposta()
            return resposta(encontrou=True, aliquota_percentual=5, base_legal="Art. 90", confianca="alta", evidencia=ALIQUOTA)
        if papel == "excecoes" and not self.filas[papel]:
            return leitura_da_excecao(vale="sem_restricao")
        return self.filas[papel].pop(0) if self.filas[papel] else acao("desistir")

    def textos(self, papel) -> list[str]:
        return [c["messages"][-1]["content"] for c in self.pedidos[papel]]


class SempreA(list):
    """A fila do llama-swap falso que nunca acaba: todo pedido vai à mesma função."""

    def __init__(self, funcao):
        super().__init__([funcao])

    def pop(self, *_):
        return self[0]


@pytest.fixture
def equipe(rede, com_banco, llama):  # noqa: F811
    camara, site, m = rede.site(SAPL), rede.site(SITE), Modelo()
    site.rotas["/"] = (200, b"<html><body>Prefeitura</body></html>", "text/html")
    llama.respostas = SempreA(m.responder)

    class Equipe:
        projeto, modelo = com_banco, m
        normas: list[dict] = []

        def lei(self, numero, linhas=CODIGO) -> str:
            """Põe a lei na câmara; a busca por "tribut" lista todas."""
            self.normas = [*self.normas, norma(numero, "Institui o Código Tributário do Município")]
            camara.busca("tribut", *self.normas)
            camara.rotas[f"/media/sapl/public/normajuridica/{numero}.pdf"] = (200, pdf(linhas), PDF)
            return f"{camara.origem}/media/sapl/public/normajuridica/{numero}.pdf"

        def acha(self, *urls):
            """Uma busca que propõe cada endereço, na ordem, até um ser aceito como proposta."""
            abre = [a for u in urls for a in (acao("abrir", endereco=u), acao("propor_fonte", endereco=u, tipo="codigo_tributario"))]
            m.filas["investigador"] += [acao("buscar", termo="tribut"), *abre]

        def rodar(self, decisao="fixa", **campos):
            pasta = com_banco.pasta
            return orquestrador.rodar(
                com_banco.banco, com_banco.spec, llm.carregar(pasta / "config"), "qwen3-14b", CONFIG,
                pasta / "fotografias", pasta / "relatorios", ocr.carregar(pasta / "config"), [RIO_BRANCO], decisao,
                resolve=lambda h: h in rede.sites, origem_de=rede.origem, oficial=rede.oficial, **campos,
            )  # fmt: skip

        def consultar(self, sql, *valores) -> list[tuple]:
            with com_banco.sql() as con:
                return con.execute(sql, valores).fetchall()

        def finais(self, r) -> dict[str, tuple]:
            linhas = self.consultar("SELECT subitem_lc116, situacao, aliquota FROM achado WHERE execucao_id = ?", r.execucao_id)
            return {s: (situacao, aliquota) for s, situacao, aliquota in linhas}

        def fontes(self) -> list[str]:
            return [u for (u,) in self.consultar("SELECT url FROM fonte WHERE ativa = 1 ORDER BY id")]

        def decisoes(self, r) -> list[str]:
            sql = "SELECT saida FROM passo WHERE execucao_id = ? AND agente = 'orquestrador' ORDER BY id"
            return [json.loads(s)["agente"] for (s,) in self.consultar(sql, r.execucao_id)]

    return Equipe()


def decide(agente, pista=None) -> str:
    return json.dumps({"motivo": "teste", "agente": agente, "pista": pista}, ensure_ascii=False)


@pytest.fixture
def com_lei(semente, equipe):
    """Rio Branco já com uma lei no banco: um artigo sem alíquota e a tabela do ISS."""
    _, equipe.trecho = semente.documento(
        semente.fonte(RIO_BRANCO), ("art. 1", "Art. 1º O imposto segue a tabela."), ("anexo", f"{TITULO}\n{GERAL}")
    )
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 0, r.stderr
    equipe.modelo.filas["tabela"] = [leitura_da_tabela(linha(GERAL, 5, equipe.trecho))]
    return equipe


def test_or_do_nome_da_cidade_ate_a_aliquota(equipe):
    url = equipe.lei(900)
    equipe.acha(url)
    equipe.modelo.filas["metadados"] = [leitura()]
    r = equipe.rodar()
    finais = equipe.finais(r)
    assert len(finais) == 20 and set(finais.values()) == CHEIO
    assert equipe.fontes() == [url]
    assert equipe.decisoes(r) == ["investigador", "metadados", "aliquotas", "excecoes", "encerrar"]


def test_or01_par_com_evidencia_nao_muda(com_lei, semente):
    base = semente.execucao()
    semente.achados(RIO_BRANCO, base, com_lei.trecho, subitens=["1.05"])
    finais = com_lei.finais(com_lei.rodar(partir_de=base))
    assert finais.pop("1.05") == ("com evidência", 2.0)
    assert len(finais) == 19 and set(finais.values()) == CHEIO
    assert "- 1.05:" not in com_lei.modelo.textos("tabela")[0]


def test_or02_a_recusada_nao_vira_fonte(equipe):
    equipe.acha(equipe.lei(900))
    equipe.modelo.filas["metadados"] = [leitura(municipio="Macapá", uf="AP")]
    r = equipe.rodar()
    assert equipe.fontes() == []
    assert set(equipe.finais(r).values()) == {("sem trechos", None)}
    assert equipe.modelo.pedidos["aliquotas"] == []


@pytest.mark.parametrize("decisao", ["fixa", "modelo"])
def test_or03_a_lei_que_substituiu_vira_pista(equipe, decisao):
    velha, nova = equipe.lei(573, VELHO), equipe.lei(900)
    equipe.acha(velha)
    equipe.acha(velha, nova)
    substituida = {"vigencia": "revogada_ou_substituida", "substituida_por": "LC 20/2017"}
    equipe.modelo.filas["metadados"] = [leitura(numero="4144", ano=1972, **substituida), leitura()]
    equipe.modelo.filas["orquestrador"] = [decide("investigador", "procure a LC 20/2017"), decide("aliquotas")]
    r = equipe.rodar(decisao)
    pedidos = equipe.modelo.textos("investigador")
    assert "LC 20/2017" not in pedidos[0] and "não servem" not in pedidos[0]
    assert "O que já se sabe: " in pedidos[3] and "LC 20/2017" in pedidos[3]
    assert f"{velha}: já foi recusado: a lei 4144/1972" in pedidos[3]
    assert "procure outro" in pedidos[6]  # propôs a velha outra vez
    assert equipe.fontes() == [nova]
    assert set(equipe.finais(r).values()) == CHEIO


def test_or04_or05_so_oferece_o_que_cabe(com_lei):
    com_lei.modelo.filas["tabela"] = ["fora do esquema"]
    com_lei.modelo.filas["orquestrador"] = [decide("aliquotas"), decide("tabela"), decide("encerrar")]
    r = com_lei.rodar("modelo")
    ofertas = [c["response_format"]["json_schema"]["schema"]["properties"]["agente"]["enum"]
               for c in com_lei.modelo.pedidos["orquestrador"]]  # fmt: skip
    assert ofertas == [["aliquotas", "tabela", "investigador"], ["tabela", "investigador"], ["investigador", "encerrar"]]
    assert com_lei.decisoes(r) == ["aliquotas", "tabela", "encerrar"]


def test_or05_com_uma_escolha_so_o_modelo_nao_e_chamado(equipe):
    equipe.acha(equipe.lei(900))
    equipe.modelo.filas["metadados"] = [leitura()]
    equipe.modelo.filas["orquestrador"] = [decide("aliquotas")]
    equipe.rodar("modelo")
    # a 1ª busca, a conferência e o fim não têm alternativa; a leitura tem a de voltar à internet
    assert len(equipe.modelo.pedidos["orquestrador"]) == 1


def test_or06_a_ordem_fixa_nao_repete_busca_sem_novidade(equipe):
    r = equipe.rodar()
    assert equipe.decisoes(r) == ["investigador", "encerrar"]
    assert "nenhuma lei aceita" in r.linhas[0]


def test_or06_limite_de_buscas_vira_pendencia(equipe):
    equipe.modelo.filas["orquestrador"] = [decide("investigador", f"tentativa {i}") for i in range(9)]
    r = equipe.rodar("modelo")
    assert equipe.decisoes(r) == [*["investigador"] * 3, "encerrar"]
    assert "limite de 3 buscas" in r.linhas[0]


def test_or06_limite_de_rodadas_vira_pendencia(equipe):
    equipe.acha(equipe.lei(900))
    r = equipe.rodar(rodadas=1)
    assert "limite de 1 rodada" in r.linhas[0]
    assert len(equipe.finais(r)) == 20


def test_or07_o_texto_da_lei_nao_chega_ao_orquestrador(equipe):
    equipe.acha(equipe.lei(900, [*SEM_ALIQUOTA, f"Art. 3º {SEGREDO}."]))
    equipe.modelo.filas["metadados"] = [leitura()]
    equipe.modelo.filas["orquestrador"] = [decide("aliquotas"), decide("investigador", "outra lei"), decide("encerrar")]
    equipe.rodar("modelo")
    assert SEGREDO in equipe.modelo.textos("metadados")[0]
    do_chefe = equipe.modelo.textos("orquestrador")
    assert len(do_chefe) == 3 and not any(SEGREDO in p or "Art. " in p for p in do_chefe)
    segunda_busca = equipe.modelo.textos("investigador")[3]
    assert "outra lei" in segunda_busca and SEGREDO not in segunda_busca


@pytest.mark.parametrize("ruim", ["não é JSON", decide("excecoes"), json.dumps({"agente": "tabela", "pista": 3})])
def test_or08_decisao_fora_da_lista_cai_na_ordem_fixa(com_lei, ruim):
    com_lei.modelo.filas["orquestrador"] = [ruim, decide("tabela")]
    r = com_lei.rodar("modelo")
    assert com_lei.decisoes(r) == ["aliquotas", "tabela", "excecoes", "encerrar"]
    ((saida,), *_) = com_lei.consultar("SELECT saida FROM passo WHERE agente = 'orquestrador' ORDER BY id")
    assert json.loads(saida)["resposta"] == ruim


def test_or09_servidor_cai_e_a_busca_feita_serve_a_outra_rodada(equipe, llama):
    equipe.acha(equipe.lei(900))
    responder = equipe.modelo.responder
    llama.respostas = SempreA(lambda c: (500, "caiu") if c["messages"][0]["content"] == metadados.SISTEMA else responder(c))
    with pytest.raises(ErroAgente):
        equipe.rodar()
    assert equipe.consultar("SELECT COUNT(*) FROM achado") == [(0,)]
    ((busca,),) = equipe.consultar("SELECT execucao_id FROM proposta")
    feitos = len(equipe.modelo.pedidos["investigador"])
    llama.respostas = SempreA(responder)
    equipe.modelo.filas["metadados"] = [leitura()]
    r = equipe.rodar(aproveitar=[busca])
    assert len(equipe.modelo.pedidos["investigador"]) == feitos
    assert set(equipe.finais(r).values()) == CHEIO


def test_or10_cada_decisao_e_resultado_vira_passo(equipe):
    equipe.acha(equipe.lei(900))
    equipe.modelo.filas["metadados"] = [leitura()]
    r = equipe.rodar()
    passos = equipe.consultar("SELECT agente, entrada, saida FROM passo WHERE execucao_id = ? ORDER BY id", r.execucao_id)
    assert [a for a, _, _ in passos] == ["orquestrador", "resultado"] * 3 + ["orquestrador", *["excecoes"] * 20, "resultado", "orquestrador"]
    assert passos[3][1] == "metadados" and "20/2017" in passos[3][2]


def test_or11_a_mesma_lei_de_volta_nao_e_lida_outra_vez(equipe):
    url, copia = equipe.lei(900, SEM_ALIQUOTA), equipe.lei(901, SEM_ALIQUOTA)  # o mesmo arquivo em dois endereços
    equipe.acha(url)
    equipe.acha(copia)
    equipe.modelo.filas["metadados"] = [leitura(), leitura()]
    equipe.modelo.filas["orquestrador"] = [decide("aliquotas"), decide("investigador"), decide("encerrar")]
    r = equipe.rodar("modelo")
    assert equipe.fontes() == [url]
    assert equipe.decisoes(r).count("aliquotas") == 1
    assert f"{url}: é uma lei já lida" in equipe.modelo.textos("investigador")[3]


def test_or12_lei_aceita_sem_texto_vira_pendencia(equipe, monkeypatch):
    equipe.acha(equipe.lei(900))
    equipe.modelo.filas["metadados"] = [leitura()]
    monkeypatch.setattr(orquestrador, "normalizar", lambda *_: None)
    r = equipe.rodar()
    assert "aliquotas" not in equipe.decisoes(r)
    assert "não rendeu texto" in r.linhas[0]


def test_or13_a_busca_seguinte_sabe_o_que_a_anterior_fez(equipe):
    equipe.modelo.filas["investigador"] = [acao("buscar", termo="tribut"), *[acao("desistir", motivo="a câmara não tem a lei")] * 2]
    equipe.modelo.filas["orquestrador"] = [decide("investigador", "imposto"), decide("encerrar")]
    equipe.rodar("modelo")
    do_chefe = equipe.modelo.textos("orquestrador")[0]
    assert 'não achou lei; buscou "tribut"; viu 0 páginas' in do_chefe and "a câmara não tem a lei" in do_chefe
    primeira, segunda = equipe.modelo.textos("investigador")[0], equipe.modelo.textos("investigador")[3]
    assert "Já feito" not in primeira
    assert "Já feito nas buscas anteriores" in segunda and "- buscar tribut" in segunda


def test_or14_a_lei_aberta_e_nao_proposta_pode_ser_proposta_na_busca_seguinte(equipe):
    url, inventado = equipe.lei(900), "https://sapl.riobranco.ac.leg.br/inventado"
    desiste = [acao("desistir")] * 2
    equipe.modelo.filas["investigador"] = [
        acao("buscar", termo="tribut"), acao("abrir", endereco=inventado), acao("abrir", endereco=url), *desiste,
        acao("abrir", endereco=url), acao("propor_fonte", endereco=url, tipo="codigo_tributario"),
    ]  # fmt: skip
    equipe.modelo.filas["metadados"] = [leitura()]
    equipe.modelo.filas["orquestrador"] = [decide("investigador", "imposto"), decide("aliquotas")]
    r = equipe.rodar("modelo")
    segunda = equipe.modelo.textos("investigador")[5]
    assert f"- abrir {url} (tem artigos de lei, e não foi proposto)" in segunda and inventado not in segunda
    assert equipe.fontes() == [url] and set(equipe.finais(r).values()) == CHEIO


def test_or15_a_aliquota_condicionada_nao_passa_direto(equipe):
    condicao = "A alíquota deste artigo depende de requerimento anual do contribuinte."
    equipe.acha(equipe.lei(900, [*CODIGO, condicao]))
    equipe.modelo.filas["metadados"] = [leitura()]
    equipe.modelo.filas["excecoes"] = [leitura_da_excecao(excecao=condicao, aliquota=None, evidencia=None)]
    r = equipe.rodar()
    finais = equipe.finais(r)
    assert finais.pop("1.01")[0] == "sem evidência" and set(finais.values()) == CHEIO
    assert equipe.decisoes(r)[-2:] == ["excecoes", "encerrar"]


def test_or15_a_que_ja_existia_nao_e_mexida(com_lei, semente):
    base = semente.execucao()
    semente.achados(RIO_BRANCO, base, com_lei.trecho, subitens=["1.05"])
    com_lei.rodar(partir_de=base)
    assert len(com_lei.modelo.pedidos["excecoes"]) == 19


@pytest.mark.parametrize(
    ("tecnicas", "relidos"),
    [
        ("nível 2: gramática do esquema", 19),
        ("equipe de agentes, ordem fixa, nível 2: até 3 buscas", 19),
        ("nivel-0", 19),
        ("nível 4: gramática do esquema", 0),
        ("equipe de agentes, ordem fixa, nível 4: até 3 buscas", 0),
    ],
)
def test_or16_os_sem_resposta_de_nivel_menor_sao_relidos_no_nivel_4(equipe, semente, tecnicas, relidos):
    trecho = semente.trecho(semente.fonte(RIO_BRANCO), "\n".join(CODIGO))
    assert semente.projeto.rodar("indexar").returncode == 0
    base = semente.execucao(tecnicas=tecnicas)
    semente.achados(RIO_BRANCO, base, trecho)
    with semente.projeto.sql() as con:
        con.execute(
            "UPDATE achado SET situacao = 'não encontrou', aliquota = NULL, evidencia = NULL, trecho_id = NULL "
            "WHERE execucao_id = ? AND subitem_lc116 <> '1.05'", (base,),
        )  # fmt: skip
    r = equipe.rodar(partir_de=base)
    pedidos = equipe.modelo.pedidos["aliquotas"]
    assert len(pedidos) == 3 * relidos
    assert len({p["seed"] for p in pedidos}) == (3 if relidos else 0)
    finais = equipe.finais(r)
    assert finais.pop("1.05") == ("com evidência", 2.0)
    assert set(finais.values()) == (CHEIO if relidos else {("não encontrou", None)})
    ((tecnicas_da_equipe,),) = equipe.consultar("SELECT tecnicas FROM execucao WHERE id = ?", r.execucao_id)
    assert "nível 4:" in tecnicas_da_equipe


def test_or_comando_recusa_municipio_desconhecido(com_banco, llama):
    r = com_banco.rodar("equipe", "orquestrar", "--municipio", "999", "--modelo", "qwen3-14b")
    assert r.returncode == 1 and "999" in r.stderr and "Traceback" not in r.stderr
