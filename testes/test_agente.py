"""F3 · Agente extrator (RF-08, RF-09, RNF-04): modos A01 a A37 de MODOS_DE_FALHA.md.

O modelo é o llama-swap falso do conftest; cada teste dita o que ele responde.
"""

import json
import re

import pytest
import yaml
from conftest import resposta

from agents_iss import llm

RIO_BRANCO, MACAPA = 1200401, 1600303
LEI = "Art. 10. A alíquota do imposto é de 5% para os serviços do subitem 1.05, licenciamento de programas."
OUTRO = "Art. 11. Os demais serviços pagam a alíquota de 2% sobre o preço do serviço."
EVIDENCIA = "A alíquota do imposto é de 5% para os serviços do subitem 1.05"
CONTEXTO = (
    400,
    '{"error": {"code": 400, "message": "the request exceeds the available context size, try increasing it", '
    '"type": "exceed_context_size_error"}}',
)


@pytest.fixture
def par(semente, llama):
    """Rio Branco com dois trechos indexados; Macapá com um trecho, fora dos candidatos de Rio Branco."""
    lei, outro = semente.documento(semente.fonte(RIO_BRANCO), ("art. 10", LEI), ("art. 11", OUTRO))
    (alheio,) = semente.documento(semente.fonte(MACAPA), ("art. 3", "A alíquota do subitem 1.05 é de 4% em Macapá."))
    r = semente.projeto.rodar("indexar")
    assert r.returncode == 0, r.stderr
    semente.lei, semente.outro, semente.alheio = lei, outro, alheio
    return semente


def extrair(p, *extra, municipio=RIO_BRANCO, subitens=("1.05",), modelo="qwen3-14b"):
    args = ["extrair", "--modelo", modelo, "--municipio", str(municipio)]
    for s in subitens:
        args += ["--subitem", s]
    return p.rodar(*args, *extra)


def achados(p) -> list[dict]:
    with p.sql() as con:
        con.row_factory = lambda c, r: {d[0]: v for d, v in zip(c.description, r)}
        return con.execute("SELECT * FROM achado ORDER BY id").fetchall()


def rodar_um(par, llama, item) -> dict:
    llama.respostas.append(item)
    r = extrair(par.projeto)
    assert r.returncode == 0, r.stderr
    (achado,) = achados(par.projeto)
    return achado


def esquema_do_spec() -> dict:
    from conftest import RAIZ

    texto = (RAIZ / "SPEC.md").read_text(encoding="utf-8")
    bloco = texto.split("**Saída do agente extrator.**", 1)[1]
    return json.loads(re.search(r"```json\n(.*?)```", bloco, re.S).group(1))


def test_a01_pedido_com_gramatica_e_parametros_fixos(par, llama):
    rodar_um(par, llama, resposta())
    (pedido,) = llama.de("/v1/chat/completions")
    assert pedido["model"] == "agents-iss-qwen3-14b"
    assert pedido["response_format"]["type"] == "json_schema"
    assert pedido["response_format"]["json_schema"]["schema"] == esquema_do_spec()
    assert pedido["temperature"] == 0
    assert pedido["seed"] == 42
    assert pedido["chat_template_kwargs"] == {"enable_thinking": False}
    conversa = "\n".join(m["content"] for m in pedido["messages"])
    assert f"[{par.lei}]" in conversa and LEI in conversa
    assert "Rio Branco" in conversa and "1.05" in conversa


@pytest.mark.parametrize(
    "bruta",
    [
        "não é JSON",
        '{"encontrou": true, "aliquota_percentual": 5',  # cortada no max_tokens
        json.dumps({k: v for k, v in json.loads(resposta()).items() if k != "confianca"}),
        resposta(extra=1),
        resposta(encontrou="sim"),
        resposta(confianca="certa"),
        resposta(encontrou=True, aliquota_percentual=150),
        resposta(encontrou=True, aliquota_percentual="5"),
        resposta(trecho_id=7),
        "[]",
    ],
)
def test_a02_resposta_fora_do_esquema(par, llama, bruta):
    achado = rodar_um(par, llama, bruta)
    assert achado["situacao"] == "fora do esquema"
    assert achado["aliquota"] is None
    assert achado["resposta"] == bruta


def encontrou(par, evidencia=EVIDENCIA, aliquota=5, trecho=None) -> str:
    return resposta(
        encontrou=True,
        aliquota_percentual=aliquota,
        base_legal="Lei 1.508/2003, art. 10",
        evidencia=evidencia,
        trecho_id=str(par.lei if trecho is None else trecho),
        confianca="alta",
    )


def test_a03_evidencia_fora_do_trecho(par, llama):
    achado = rodar_um(par, llama, encontrou(par, evidencia="O imposto incide à alíquota de 5% sobre todos os serviços"))
    assert achado["situacao"] == "sem evidência"
    assert achado["aliquota"] == 5
    assert achado["motivo"]


def test_a03_evidencia_que_confere(par, llama):
    achado = rodar_um(par, llama, encontrou(par))
    assert achado["situacao"] == "com evidência"
    assert achado["trecho_id"] == par.lei
    assert (achado["aliquota"], achado["confianca"], achado["base_legal"]) == (5, "alta", "Lei 1.508/2003, art. 10")


def test_a04_espacos_normalizados_e_evidencia_gravada_como_no_trecho(par, llama):
    copiada = "A  alíquota do imposto\né de 5%   para os serviços do subitem 1.05"
    achado = rodar_um(par, llama, encontrou(par, evidencia=copiada))
    assert achado["situacao"] == "com evidência"
    assert achado["evidencia"] == EVIDENCIA
    assert EVIDENCIA in LEI


@pytest.mark.parametrize(
    "evidencia",
    [
        EVIDENCIA.replace("1.05", "1.06"),
        EVIDENCIA.replace("1.05", "1.5"),
        EVIDENCIA.replace("imposto", "imposta").replace("1.05", "1.06"),
        EVIDENCIA.upper().replace("1.05", "1.06"),
    ],
)
def test_a04_diferenca_de_numero_recusa(par, llama, evidencia):
    assert rodar_um(par, llama, encontrou(par, evidencia=evidencia))["situacao"] == "sem evidência"


@pytest.mark.parametrize("trecho", ["alheio", 999999, "Not Found"])
def test_a05_trecho_fora_dos_candidatos(par, llama, trecho):
    citado = par.alheio if trecho == "alheio" else trecho
    item = encontrou(par, evidencia="A alíquota do subitem 1.05 é de 4% em Macapá", aliquota=4, trecho=citado)
    achado = rodar_um(par, llama, item)
    assert achado["situacao"] == "sem evidência"
    assert achado["trecho_id"] is None


@pytest.mark.parametrize(
    "campos",
    [
        {"encontrou": True, "aliquota_percentual": None},
        {"encontrou": True, "evidencia": None},
        {"encontrou": False},
    ],
)
def test_a06_resposta_contraditoria(par, llama, campos):
    base = json.loads(encontrou(par))
    achado = rodar_um(par, llama, json.dumps({**base, **campos}, ensure_ascii=False))
    assert achado["situacao"] == "sem evidência"


def test_a06_nao_encontrou(par, llama):
    achado = rodar_um(par, llama, resposta(observacao="nenhum trecho trata do subitem"))
    assert achado["situacao"] == "não encontrou"
    assert achado["aliquota"] is None


def test_a07_evidencia_curta_demais(par, llama):
    assert rodar_um(par, llama, encontrou(par, evidencia="é de 5%"))["situacao"] == "sem evidência"


@pytest.mark.parametrize(
    ("texto", "evidencia", "aliquota", "situacao"),
    [
        (LEI, EVIDENCIA, 0.05, "sem evidência"),
        (LEI, "os serviços do subitem 1.05, licenciamento de programas", 5, "sem evidência"),
        ("Art. 10. Para o subitem 1.05 a alíquota é de cinco por cento.", "a alíquota é de cinco por cento", 5,
         "com evidência"),
        ("Art. 10. Para o subitem 1.05 a alíquota é de dois e meio por cento.",
         "a alíquota é de dois e meio por cento", 2.5, "com evidência"),
        ("Art. 10. Para o subitem 1.05 a alíquota é de 2,50% ao mês.", "a alíquota é de 2,50% ao mês", 2.5,
         "com evidência"),
    ],
)  # fmt: skip
def test_a08_evidencia_precisa_conter_a_aliquota(par, llama, texto, evidencia, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=aliquota))
    assert achado["situacao"] == situacao


def test_a09_par_sem_trechos_nao_chama_o_modelo(par, llama):
    with par.projeto.sql() as con:
        con.execute("DELETE FROM trecho WHERE id = ?", (par.alheio,))
    r = extrair(par.projeto, municipio=MACAPA)
    assert r.returncode == 0, r.stderr
    (achado,) = achados(par.projeto)
    assert achado["situacao"] == "sem trechos"
    assert llama.de("/v1/chat/completions") == []


@pytest.mark.parametrize("falha", ["erro", "lento"])
def test_a10_servidor_do_modelo_com_problema(par, llama, falha):
    llama.respostas += [resposta(), (500, '{"error": "falha simulada"}') if falha == "erro" else "lento"]
    r = extrair(par.projeto, subitens=("1.01", "1.05"))
    assert r.returncode == 1
    assert "agents-iss-qwen3-14b" in r.stderr
    assert ("500" if falha == "erro" else "tempo") in r.stderr
    assert [a["subitem_lc116"] for a in achados(par.projeto)] == ["1.01"]
    with par.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM execucao").fetchone() == (1,)


def test_a11_continuar_a_mesma_execucao(par, llama):
    subitens = ("1.01", "1.02", "1.05")
    llama.falhar_depois["/v1/chat/completions"] = 1
    assert extrair(par.projeto, subitens=subitens).returncode == 1
    del llama.falhar_depois["/v1/chat/completions"]
    antes = len(llama.de("/v1/chat/completions"))
    r = extrair(par.projeto, "--continuar", "1", subitens=subitens)
    assert r.returncode == 0, r.stderr
    assert len(llama.de("/v1/chat/completions")) - antes == 2
    feitos = achados(par.projeto)
    assert sorted(a["subitem_lc116"] for a in feitos) == list(subitens)
    assert {a["execucao_id"] for a in feitos} == {1}


def test_a11_continuar_execucao_de_outro_modelo(par, llama):
    assert extrair(par.projeto).returncode == 0
    r = extrair(par.projeto, "--continuar", "1", modelo="qwen3-4b")
    assert r.returncode == 1
    assert "qwen3-4b" in r.stderr or "Qwen3-14B" in r.stderr


def test_a12_contexto_excedido_tenta_com_menos_candidatos(par, llama):
    llama.respostas += [CONTEXTO, encontrou(par)]
    r = extrair(par.projeto)
    assert r.returncode == 0, r.stderr
    (achado,) = achados(par.projeto)
    assert achado["situacao"] == "com evidência"
    primeiro, segundo = llama.de("/v1/chat/completions")
    contar = lambda p: len(re.findall(r"^\[\d+\]", p["messages"][-1]["content"], re.M))  # noqa: E731
    assert (contar(primeiro), contar(segundo)) == (2, 1)
    assert achado["candidatos"] == str(par.lei)


def test_a12_contexto_excedido_ate_o_fim(par, llama):
    llama.respostas += [CONTEXTO, CONTEXTO]
    r = extrair(par.projeto)
    assert r.returncode == 0, r.stderr
    (achado,) = achados(par.projeto)
    assert achado["situacao"] == "fora do esquema"
    assert "context" in achado["resposta"]


def test_a13_execucao_registrada(par, llama):
    assert extrair(par.projeto).returncode == 0
    with par.projeto.sql() as con:
        (linha,) = con.execute(
            "SELECT modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec FROM execucao"
        ).fetchall()
    versao = re.search(r"(?m)^versao: (\S+)", par.projeto.spec.read_text(encoding="utf-8")).group(1)
    modelo, quantizacao, tecnicas, adaptador, versao_spec = linha
    assert (modelo, quantizacao, adaptador, versao_spec) == ("Qwen3-14B-Q4_K_M.gguf", "Q4_K_M", None, versao)
    assert "gramática" in tecnicas and "evidência" in tecnicas
    assert "partes do artigo" in tecnicas and "regra geral" in tecnicas


def test_a14_modelo_desconhecido(par, llama):
    r = extrair(par.projeto, modelo="gpt-qualquer")
    assert r.returncode == 1
    assert "modelos.yaml" in r.stderr and "gpt-qualquer" in r.stderr
    with par.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM execucao").fetchone() == (0,)


def test_a14_arquivo_de_modelos_errado(par, llama):
    config = par.projeto.ler_yaml("modelos.yaml")
    config["busca"]["candidatos"] = 0
    par.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    r = extrair(par.projeto)
    assert r.returncode == 1
    assert "modelos.yaml" in r.stderr and "candidatos" in r.stderr


def test_a15_execucoes_nao_se_misturam(par, llama):
    llama.respostas += [encontrou(par), resposta()]
    assert extrair(par.projeto).returncode == 0
    r = extrair(par.projeto, modelo="qwen3-4b")
    assert r.returncode == 0, r.stderr
    assert "Execução 2" in r.stdout and "não encontrou 1" in r.stdout and "com evidência" not in r.stdout
    assert [(a["execucao_id"], a["situacao"]) for a in achados(par.projeto)] == [
        (1, "com evidência"),
        (2, "não encontrou"),
    ]


@pytest.mark.parametrize("forma", ["[{}]", " [{}] ", "trecho {}", "Trecho [{}]", "[{}] art. 10"])
def test_a16_trecho_citado_como_no_pedido(par, llama, forma):
    achado = rodar_um(par, llama, encontrou(par, trecho=forma.format(par.lei)))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)


@pytest.mark.parametrize("forma", ["[{}] e [{}]", "{}0", "art. 10 [{}]", "[{}] art. 11"])
def test_a16_outro_texto_nao_e_numero_de_trecho(par, llama, forma):
    """O texto não vale como número, mas a evidência está num candidato enviado (A32)."""
    achado = rodar_um(par, llama, encontrou(par, trecho=forma.format(par.lei, par.outro)))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)


def test_a17_regra_geral_vale_como_evidencia(par, llama):
    achado = rodar_um(
        par, llama, encontrou(par, evidencia="Os demais serviços pagam a alíquota de 2%", aliquota=2, trecho=par.outro)
    )
    assert (achado["situacao"], achado["aliquota"], achado["trecho_id"]) == ("com evidência", 2, par.outro)
    (pedido,) = llama.de("/v1/chat/completions")
    sistema = pedido["messages"][0]["content"]
    assert "demais serviços" in sistema and "item a que ele pertence" in sistema


def test_a18_evidencia_em_outro_candidato_enviado(par, llama):
    item = encontrou(par, evidencia="Os demais serviços pagam a alíquota de 2%", aliquota=2, trecho=par.lei)
    achado = rodar_um(par, llama, item)
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.outro)


def test_a18_evidencia_em_trecho_nao_enviado_continua_recusada(par, llama):
    item = encontrou(par, evidencia="A alíquota do subitem 1.05 é de 4% em Macapá", aliquota=4, trecho=par.lei)
    assert rodar_um(par, llama, item)["situacao"] == "sem evidência"


@pytest.mark.parametrize(("campo", "limite"), [("base_legal", 300), ("evidencia", 1500), ("observacao", 300)])
def test_a19_texto_livre_com_limite(par, llama, campo, limite):
    assert esquema_do_spec()["properties"][campo]["maxLength"] == limite
    achado = rodar_um(par, llama, resposta(**{campo: "Porém, " * (limite // 7 + 1)}))
    assert achado["situacao"] == "fora do esquema"
    assert campo in achado["motivo"]


TABELA = "1.01 - Análise e desenvolvimento de sistemas; 5 260"
LISTA = "a) nos itens 4 e 5 e nos subitens 1.09, 2.01, 6.04 da lista do caput do art. 1º;"


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        ("Item 4.03 | Hospitais e clínicas | 15 | UFM por ano", 15, "sem evidência"),
        ("Subitem 1.05: R$ 5,00 por mês por estabelecimento", 5, "sem evidência"),
        ("Subitem 1.05: 260 UFIR por ano, ou 5% sobre o preço", 5, "com evidência"),
        (TABELA, 5, "com evidência"),
    ],
)
def test_a20_valor_fixo_nao_e_aliquota(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        (LISTA, 2, "sem evidência"),
        (LISTA, 5, "sem evidência"),
        ("Os serviços do art. 3 pagam conforme a tabela anexa.", 3, "sem evidência"),
        ("Os serviços da Lei nº 4 pagam conforme a tabela anexa.", 4, "sem evidência"),
        ("I - 2,0% para os subitens 1.05, 2.01 e 6.04;", 2, "com evidência"),
        ("A alíquota de 2.5% vale para o subitem 1.05.", 2.5, "com evidência"),
        ("Os subitens 1.05 e 1.06 pagam 3 (três) na tabela.", 3, "com evidência"),
    ],
)
def test_a21_numero_de_subitem_ou_artigo_nao_e_aliquota(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


@pytest.mark.parametrize(
    ("texto", "situacao"),
    [
        ("A alíquota mínima do Imposto sobre Serviços é de 2% (dois por cento).", "sem evidência"),
        ("A alíquota do imposto não poderá ser inferior a 2% (dois por cento).", "sem evidência"),
        ("O imposto não resultará em alíquota efetiva inferior a 2% (dois por cento).", "sem evidência"),
        ("Fica instituída a alíquota de ISS mínima de dois por cento sobre a receita.", "sem evidência"),
        ("A alíquota do imposto, no mínimo, é de 2% (dois por cento).", "sem evidência"),
        ("A alíquota do subitem 1.05 é de 2% (dois por cento).", "com evidência"),
    ],
)
def test_a22_piso_nao_e_aliquota(par, llama, texto, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=2))["situacao"] == situacao


def test_a23_pedido_diz_o_item_e_prompt_trata_condicao_e_piso(par, llama):
    llama.respostas.append(resposta())
    assert extrair(par.projeto, subitens=("17.01",)).returncode == 0
    (pedido,) = llama.de("/v1/chat/completions")
    sistema, usuario = (m["content"] for m in pedido["messages"])
    assert "Subitem 17.01, do item 17:" in usuario
    assert "mínima" in sistema and "condição" in sistema


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        ("V - serviços relacionados nos subitens 4.01, 4.03, 10.05 e 17.19 da Lista: 2% (dois por cento).", 2,
         "sem evidência"),
        ("V - serviços relacionados nos subitens 1.05, 4.03, 10.05 e 17.19 da Lista: 2% (dois por cento).", 2,
         "com evidência"),
        ("I – dois por cento para os serviços previstos nos itens 01, 04, 12 e 16 e nos subitens 03.03 e 08.01;", 2,
         "com evidência"),
        ("I – dois por cento para os serviços previstos nos itens 04, 12 e 16 e nos subitens 03.03 e 08.01;", 2,
         "sem evidência"),
        ("V – 5% (cinco por cento) para os demais serviços, exceto os subitens 7.02, 7.05 e 16.01.", 5,
         "com evidência"),
        ("A alíquota dos serviços previstos no item 1 e seus subitens será de 2,5% (dois e meio por cento).", 2.5,
         "com evidência"),
    ],
)  # fmt: skip
def test_a24_subitem_fora_da_lista_da_evidencia(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


LISTA_BH = "II - 2,5% (dois e meio por cento) para os serviços inseridos no item {} e nos subitens 7.01, 7.03, 7.20 e 10.01 da Lista"
LISTA_FORTALEZA = "I – 2% (dois por cento) sobre os serviços constantes dos subitens {} da lista de serviços do Anexo I;"


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        (LISTA_BH.format("1"), 2.5, "com evidência"),
        (LISTA_BH.format("01"), 2.5, "com evidência"),
        (LISTA_BH.format("4"), 2.5, "sem evidência"),
        (LISTA_BH.format("1.03"), 2.5, "sem evidência"),
        (LISTA_BH.format("10"), 2.5, "sem evidência"),
        ("O item 4 da tabela traz a alíquota de 2% (dois por cento) do licenciamento de programas.", 2, "com evidência"),
    ],
)
def test_a48_item_no_singular_conta_como_citado(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        (LISTA_FORTALEZA.format("8.1, 1.5, 11.3, 4.22 e 4.23"), 2, "com evidência"),
        (LISTA_FORTALEZA.format("8.1, 11.2, 11.3, 16.1 e 16.2"), 2, "sem evidência"),
        (LISTA_FORTALEZA.format("8.1, 1.50 e 16.2"), 2, "sem evidência"),
        ("A alíquota do licenciamento de programas é de 2.5% (dois e meio por cento), e a multa é de 1.2 ou 3.4 UFM.", 2.5,
         "com evidência"),
    ],
)  # fmt: skip
def test_a49_subitem_com_um_digito_depois_do_ponto(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


CARTAO = "§ 5° No caso dos serviços prestados pelas administradoras de cartão, os terminais deverão ser registrados no local do tomador"


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        (CARTAO, 5, "sem evidência"),
        (CARTAO.replace("§ 5°", "§5º"), 5, "sem evidência"),
        (CARTAO.replace("§ 5°", "§§ 4º e 5º"), 4, "sem evidência"),
        (CARTAO.replace("§ 5°", "Parágrafo 5º"), 5, "sem evidência"),
        ("§ 5° A alíquota do licenciamento de programas de computação é de 5% (cinco por cento)", 5, "com evidência"),
        ("§ 2° A alíquota do licenciamento de programas de computação é de cinco por cento", 5, "com evidência"),
        ("1.05 | Licenciamento de programas de computação, na forma do § 3º | 5", 5, "com evidência"),
    ],
)
def test_a50_numero_do_paragrafo_nao_e_aliquota(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))["situacao"] == situacao


GERAL = "V – 5% (cinco por cento) para os demais serviços"


def artigo(clausula: str) -> str:
    return f"Art. 256. O imposto será calculado com as alíquotas:\nI – {clausula};\n{GERAL}."


@pytest.mark.parametrize(
    ("clausula", "situacao"),
    [
        ("dois por cento para os serviços previstos nos itens 01, 04, 12 e 16 e nos subitens 03.03 e 08.01", "sem evidência"),
        ("2% (dois por cento) para os serviços constantes dos subitens 1.05 e 7.01 da lista", "sem evidência"),
        ("2% (dois por cento) para os serviços do subitem 1.05 da lista", "sem evidência"),
        ("2% (dois por cento) para os serviços previstos nos itens 04, 12 e 16", "com evidência"),
        ("5% (cinco por cento) para os serviços previstos nos itens 01 e 04", "com evidência"),
        ("2% (dois por cento) para os serviços previstos nos itens 04 e 12, exceto os do subitem 1.05", "com evidência"),
        ("2% (dois por cento) para os serviços previstos no item 1, exceto os subitens 1.05 e 1.09", "com evidência"),
        ("2% (dois por cento) para os serviços do subitem 1.05, exclusivamente na modalidade a distância", "com evidência"),
        ("2% (dois por cento) para os serviços dos subitens 1.05 e 7.02, quando prestados à Administração", "com evidência"),
        ("2% (dois por cento) para os serviços do subitem 1.05 relacionados a jogos eletrônicos", "com evidência"),
        ("2% (dois por cento) para as atividades de tele-atendimento relacionadas nos subitens 1.05 e 17.02", "com evidência"),
    ],
)  # fmt: skip
def test_a51_regra_geral_perde_para_a_aliquota_propria(par, llama, clausula, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (artigo(clausula), par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=GERAL))
    assert (achado["situacao"], achado["trecho_id"]) == (situacao, par.lei)
    if situacao == "sem evidência":
        assert clausula in achado["motivo"]


@pytest.mark.parametrize(
    ("paragrafo", "situacao"),
    [
        ("A alíquota prevista no inciso I só será aplicada aos contribuintes que não possuam débitos, mediante requerimento", "com evidência"),
        ("A alíquota do inciso I depende de requerimento e será concedida desde que o contribuinte comprove a regularidade", "com evidência"),
        ("A alíquota de 2,5% referente ao subitem 7.10 somente será aplicada a partir de 1º de janeiro de 2004", "sem evidência"),
        ("O contribuinte entregará a declaração mediante requerimento", "sem evidência"),
    ],
)  # fmt: skip
def test_a51_aliquota_propria_com_condicao_do_contribuinte_nao_vence(par, llama, paragrafo, situacao):
    texto = artigo("2% (dois por cento) para os serviços relacionados nos subitens 1.05 e 4.03 da lista") + f"\n§ 1º {paragrafo}."
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    assert rodar_um(par, llama, encontrou(par, evidencia=GERAL))["situacao"] == situacao


def test_a51_o_refinamento_recebe_a_clausula_propria(par, llama):
    propria = "dois por cento para os serviços previstos nos itens 01, 04, 12 e 16"
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (artigo(propria), par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    errada = encontrou(par, evidencia=GERAL)
    llama.respostas.extend([resposta(), errada, resposta(), encontrou(par, evidencia=propria, aliquota=2)])
    assert extrair(par.projeto, "--nivel", "4").returncode == 0
    assert propria in pedidos_de_chat(llama)[-1]["messages"][-1]["content"]
    (achado,) = achados(par.projeto)
    assert (achado["situacao"], achado["aliquota"]) == ("com evidência", 2)


def pedidos_de_chat(llama):
    return llama.de("/v1/chat/completions")


@pytest.mark.parametrize(
    "bruta",
    [
        "Aqui está:\n```json\n{corpo}\n```",
        "Resposta: {corpo} Espero ter ajudado.",
        "{corpo}",
    ],
)
def test_a25_nivel_0_texto_livre(par, llama, bruta):
    corpo = encontrou(par)
    llama.respostas.append(bruta.replace("{corpo}", corpo))
    assert extrair(par.projeto, "--nivel", "0").returncode == 0
    (pedido,) = pedidos_de_chat(llama)
    assert "response_format" not in pedido
    assert "aliquota_percentual" in pedido["messages"][0]["content"]
    assert achados(par.projeto)[0]["situacao"] == "com evidência"


def test_a25_nivel_0_sem_json(par, llama):
    llama.respostas.append("Não encontrei a alíquota nos trechos.")
    assert extrair(par.projeto, "--nivel", "0").returncode == 0
    assert achados(par.projeto)[0]["situacao"] == "fora do esquema"


def test_a26_nivel_gravado_e_continuar(par, llama):
    llama.respostas.append(resposta())
    assert extrair(par.projeto, "--nivel", "1").returncode == 0
    with par.projeto.sql() as con:
        (tecnicas,) = con.execute("SELECT tecnicas FROM execucao").fetchone()
    assert tecnicas.startswith("nível 1:")
    r = extrair(par.projeto, "--nivel", "2", "--continuar", "1")
    assert r.returncode == 1 and "nível 1" in r.stderr
    r = extrair(par.projeto, "--nivel", "5")
    assert r.returncode == 2


def test_a27_nivel_3_amostras_e_votacao(par, llama):
    outra = "Os demais serviços pagam a alíquota de 2%"
    llama.respostas.extend(
        [
            encontrou(par),
            encontrou(par, evidencia=outra, aliquota=2, trecho=par.outro),
            encontrou(par, evidencia="Texto que não está na lei, de 2%", aliquota=2),
        ]
    )
    assert extrair(par.projeto, "--nivel", "3").returncode == 0
    pedidos = pedidos_de_chat(llama)
    assert len(pedidos) == 3
    assert [p["seed"] for p in pedidos] == [42, 43, 44]
    assert all(p["temperature"] == 0.7 for p in pedidos)
    (achado,) = achados(par.projeto)
    # uma com evidência de 5%, uma com evidência de 2%, uma de 2% sem evidência: empate entre as válidas
    assert achado["situacao"] == "sem evidência"
    assert "empate" in achado["motivo"]


def test_a27_nivel_3_maioria(par, llama):
    llama.respostas.extend([encontrou(par), resposta(), encontrou(par)])
    assert extrair(par.projeto, "--nivel", "3").returncode == 0
    (achado,) = achados(par.projeto)
    assert (achado["situacao"], achado["aliquota"]) == ("com evidência", 5)
    assert "5: 2" in achado["motivo"]


def test_a28_nivel_4_refina_so_a_resposta_recusada(par, llama):
    recusada = encontrou(par, evidencia="A alíquota é de 5% para todos os serviços")
    llama.respostas.extend([recusada, resposta(), resposta(), encontrou(par)])
    assert extrair(par.projeto, "--nivel", "4").returncode == 0
    pedidos = pedidos_de_chat(llama)
    assert len(pedidos) == 4
    refino = pedidos[-1]["messages"]
    assert refino[-2]["role"] == "assistant" and refino[-2]["content"] == recusada
    assert "evidência não está no trecho" in refino[-1]["content"]
    (achado,) = achados(par.projeto)
    assert (achado["situacao"], achado["aliquota"]) == ("com evidência", 5)


def test_a28_nivel_4_sem_refino_quando_ninguem_achou(par, llama):
    llama.respostas.extend([resposta(), resposta(), resposta()])
    assert extrair(par.projeto, "--nivel", "4").returncode == 0
    assert len(pedidos_de_chat(llama)) == 3
    assert achados(par.projeto)[0]["situacao"] == "não encontrou"


@pytest.mark.parametrize(
    "forma",
    [
        "[{lei}] art. 10\n{ev}",
        "[{lei}] art. 10: {ev}",
        "Trecho [{lei}]: {ev}",
        "art. 10 - {ev}",
        "Lei 1.508/2003, art. 10: '{ev}'",
        'Art. 10, Lei 1.508/2003: "{ev}"',
    ],
)
def test_a29_cabecalho_ou_base_legal_na_frente(par, llama, forma):
    evidencia = forma.format(lei=par.lei, ev=EVIDENCIA)
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)
    assert achado["evidencia"] == EVIDENCIA


@pytest.mark.parametrize(
    "evidencia",
    [
        EVIDENCIA.upper(),
        EVIDENCIA.replace("alíquota", "aliquota").replace("é", "e"),
        EVIDENCIA.replace("5%", "5%,").replace("A alíquota", "a alíquota"),
        EVIDENCIA.replace("serviços", "servi-\nços"),
    ],
)
def test_a30_acento_maiuscula_pontuacao_e_hifen(par, llama, evidencia):
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)
    assert achado["evidencia"] == EVIDENCIA
    assert achado["motivo"]


def test_a30_hifen_de_quebra_de_linha_na_lei(semente, llama):
    lei = "Art. 4. A alíquota do imposto é de 3% para os servi-\nços de licenciamento do subitem 1.05."
    (trecho,) = semente.documento(semente.fonte(RIO_BRANCO), ("art. 4", lei))
    assert semente.projeto.rodar("indexar").returncode == 0
    evidencia = "A alíquota do imposto é de 3% para os serviços de licenciamento do subitem 1.05"
    llama.respostas.append(
        resposta(encontrou=True, aliquota_percentual=3, evidencia=evidencia, trecho_id=str(trecho), confianca="alta")
    )
    assert extrair(semente.projeto).returncode == 0
    (achado,) = achados(semente.projeto)
    assert achado["situacao"] == "com evidência"
    assert achado["evidencia"] in lei and "servi-\nços" in achado["evidencia"]


@pytest.mark.parametrize(
    "evidencia",
    [
        EVIDENCIA.replace("imposto", "imposta"),
        EVIDENCIA.replace("serviços do", "serviços previstos do"),
        EVIDENCIA.replace(" para", ""),
    ],
)
def test_a31_copia_com_erros_pequenos(par, llama, evidencia):
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)
    assert achado["evidencia"] in LEI and "5%" in achado["evidencia"]
    assert "%" in achado["motivo"]


@pytest.mark.parametrize(
    ("evidencia", "aliquota"),
    [
        ("O imposto tem alíquota de cinco por cento no subitem 1.05", 5),  # paráfrase
        ("art. 10, Lei 1.508/2003", 5),  # referência à lei
        ("Lei 1.508/2003, art. 10, LC 116/2003", 5),
        ("A alíquota do impostu é de 5% pra", 5),  # curta: abaixo de 40 caracteres não há tolerância
        ("A alíquota do imposto é de 5% sobre o preço do serviço", 5),  # colagem de dois trechos
        ("A alíquota do imposto é de 2% para os serviços do subitem 1.05", 2),  # número trocado
    ],
)
def test_a31_parafrase_referencia_e_colagem_continuam_recusadas(par, llama, evidencia, aliquota):
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=aliquota))
    assert achado["situacao"] == "sem evidência"


def test_a31_aliquota_procurada_no_trecho_da_lei(semente, llama):
    """A cópia tolerada é trocada pelo pedaço da lei, e é nele que a alíquota precisa estar."""
    lei = "Art. 7. Ficam sujeitos ao imposto os serviços de licenciamento de programas do subitem 1.05, na forma desta lei."
    (trecho,) = semente.documento(semente.fonte(RIO_BRANCO), ("art. 7", lei))
    assert semente.projeto.rodar("indexar").returncode == 0
    evidencia = "Ficam sujeitos ao imposto de 5% os serviços de licenciamento de programas do subitem 1.05"
    llama.respostas.append(
        resposta(encontrou=True, aliquota_percentual=5, evidencia=evidencia, trecho_id=str(trecho), confianca="alta")
    )
    assert extrair(semente.projeto).returncode == 0
    (achado,) = achados(semente.projeto)
    assert achado["situacao"] == "sem evidência"


@pytest.mark.parametrize("citado", ["Not Found", "No", "", "https://exemplo.test/lei", "999999"])
def test_a32_numero_do_trecho_errado(par, llama, citado):
    achado = rodar_um(par, llama, encontrou(par, trecho=citado))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.lei)
    llama.respostas.append(encontrou(par, evidencia="Os demais serviços pagam a alíquota de 2%", aliquota=2, trecho=citado))
    assert extrair(par.projeto).returncode == 0
    assert achados(par.projeto)[-1]["trecho_id"] == par.outro


def test_a33_tecnicas_dizem_a_conferencia(par, llama):
    rodar_um(par, llama, resposta())
    with par.projeto.sql() as con:
        (tecnicas,) = con.execute("SELECT tecnicas FROM execucao").fetchone()
    assert tecnicas.startswith("nível 2:")
    assert tecnicas.endswith("; regra geral, alíquota com condição, condição do contribuinte e redução com condição marcadas no pedido; conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem de um dígito lidos na lista, sem o número do parágrafo como alíquota e sem a regra geral onde o trecho dá alíquota própria")


def test_a34_regra_geral_marcada_no_pedido(par, llama):
    rodar_um(par, llama, resposta())
    (pedido,) = pedidos_de_chat(llama)
    sistema, usuario = pedido["messages"][0]["content"], pedido["messages"][1]["content"]
    assert f"[{par.outro}] art. 11 (regra geral)" in usuario
    assert f"[{par.lei}] art. 10\n" in usuario
    assert "(regra geral)" in sistema and "não responda que não encontrou" in sistema


@pytest.mark.parametrize(
    "texto",
    [
        "15.09 - Arrendamento mercantil e demais serviços relacionados ao arrendamento mercantil.",
        "Art. 11. Os demais serviços seguem o regulamento.",
        "Art. 11. A alíquota é de 2% para os serviços de hospedagem.",
    ],
)
def test_a35_so_e_regra_geral_com_demais_e_percentual(par, llama, texto):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.outro))
    assert par.projeto.rodar("indexar").returncode == 0
    rodar_um(par, llama, resposta())
    (pedido,) = pedidos_de_chat(llama)
    assert "(regra geral)" not in pedido["messages"][1]["content"]


def test_a35_regra_geral_num_inciso(semente, llama):
    lei = (
        "Art. 74. O imposto é calculado à alíquota de: I – 2% para o subitem 7.02; "
        "II - cinco por cento (5%) da base de cálculo para os demais serviços. (Redação da Lei 50/2003)"
    )
    (trecho,) = semente.documento(semente.fonte(RIO_BRANCO), ("art. 74", lei))
    assert semente.projeto.rodar("indexar").returncode == 0
    evidencia = "II - cinco por cento (5%) da base de cálculo para os demais serviços"
    llama.respostas.append(
        resposta(encontrou=True, aliquota_percentual=5, evidencia=evidencia, trecho_id=str(trecho), confianca="media")
    )
    assert extrair(semente.projeto).returncode == 0
    (pedido,) = pedidos_de_chat(llama)
    assert f"[{trecho}] art. 74 (regra geral)" in pedido["messages"][1]["content"]
    assert achados(semente.projeto)[0]["situacao"] == "com evidência"


SUBITEM_SEM_ALIQUOTA = "para os serviços do subitem 1.05, licenciamento de programas"


def test_a36_subitem_na_evidencia_e_aliquota_na_regra_geral(par, llama):
    achado = rodar_um(par, llama, encontrou(par, evidencia=SUBITEM_SEM_ALIQUOTA, aliquota=2))
    assert (achado["situacao"], achado["trecho_id"], achado["aliquota"]) == ("com evidência", par.outro, 2)
    assert achado["evidencia"] in OUTRO and "2%" in achado["evidencia"] and "demais serviços" in achado["evidencia"]
    assert "regra geral" in achado["motivo"] and str(par.lei) in achado["motivo"]


@pytest.mark.parametrize(
    ("evidencia", "aliquota"),
    [
        (SUBITEM_SEM_ALIQUOTA, 3),  # a regra geral traz outra alíquota
        (EVIDENCIA, 2),  # a evidência traz outro percentual
        ("para os serviços de consultoria em programas de computador", 2),  # não é cópia
        ("A alíquota do imposto é de 5% para os serviços do subitem 1.05, 1.06 e 1.07", 2),
    ],
)
def test_a36_continua_recusado(par, llama, evidencia, aliquota):
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=aliquota))
    assert achado["situacao"] == "sem evidência"


TABELA_REGRA = (
    "CÓDIGO | ESPECIFICAÇÕES | ALÍQUOTA\n |  | {unidade}\n"
    "28.0 Nota 3. | Demais serviços de qualquer natureza, constante na lista de serviços. | 2 Nota 1."
)


def _regra_em_tabela(par, unidade):
    with par.projeto.sql() as con:
        con.execute(
            "UPDATE trecho SET rotulo = 'tabela 1, linha 24', texto = ? WHERE id = ?",
            (TABELA_REGRA.format(unidade=unidade), par.outro),
        )
    assert par.projeto.rodar("indexar").returncode == 0


def test_a38_regra_geral_em_linha_de_tabela(par, llama):
    _regra_em_tabela(par, "% S / O PREÇO DO SERVIÇO")
    achado = rodar_um(par, llama, encontrou(par, evidencia=SUBITEM_SEM_ALIQUOTA, aliquota=2))
    (pedido,) = pedidos_de_chat(llama)
    assert f"[{par.outro}] tabela 1, linha 24 (regra geral)" in pedido["messages"][1]["content"]
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.outro)
    assert achado["evidencia"] == "Demais serviços de qualquer natureza, constante na lista de serviços. | 2"


def test_a38_numero_em_coluna_sem_percentual_nao_e_regra_geral(par, llama):
    _regra_em_tabela(par, "VALOR EM UFIR")
    achado = rodar_um(par, llama, encontrou(par, evidencia=SUBITEM_SEM_ALIQUOTA, aliquota=2))
    (pedido,) = pedidos_de_chat(llama)
    assert "(regra geral)" not in pedido["messages"][1]["content"]
    assert achado["situacao"] == "sem evidência"


@pytest.mark.parametrize(
    ("evidencia", "situacao"),
    [(EVIDENCIA, "com evidência"), ("A alíquota do subitem 1.05 é de 5% conforme o decreto municipal", "sem evidência")],
)
def test_a39_numero_do_trecho_nulo(par, llama, evidencia, situacao):
    base = json.loads(encontrou(par, evidencia=evidencia))
    achado = rodar_um(par, llama, json.dumps({**base, "trecho_id": None}, ensure_ascii=False))
    assert achado["situacao"] == situacao
    assert achado["trecho_id"] == (par.lei if situacao == "com evidência" else None)


CAPUT = "Art. 57. A alíquota do imposto a ser aplicada sobre a base de cálculo dos serviços constantes na lista é de:"
INCISO = "III - 5% (cinco por cento), para as demais atividades."
LEI_57 = CAPUT + "\nI - 2% (dois por cento), para o transporte coletivo;\nII - 3% (três por cento), para as obras;\n" + INCISO


@pytest.mark.parametrize(
    ("evidencia", "aliquota", "situacao"),
    [
        (f"{CAPUT} [...] {INCISO}", 5, "com evidência"),
        (f"{CAPUT} […] {INCISO}", 5, "com evidência"),
        (f"{CAPUT} (...) {INCISO}", 5, "com evidência"),
        (f"{CAPUT} [...] {INCISO}", 3, "sem evidência"),  # 3% só está no texto omitido
        (f"{INCISO} [...] {CAPUT}", 5, "sem evidência"),  # fora de ordem
        (f"{CAPUT} [...] 5%", 5, "sem evidência"),  # pedaço curto
        (f"{CAPUT} [...] III - 5% (cinco por cento), para os serviços de informática.", 5, "sem evidência"),
        (f"{CAPUT} [...] Os demais serviços pagam a alíquota de 2%", 2, "sem evidência"),  # de outro trecho
    ],
)
@pytest.mark.parametrize("nulo", [True, False])
def test_a40_citacao_com_pedaco_omitido(par, llama, evidencia, aliquota, situacao, nulo):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (LEI_57, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    base = json.loads(encontrou(par, evidencia=evidencia, aliquota=aliquota))
    if nulo:
        base["trecho_id"] = None
    achado = rodar_um(par, llama, json.dumps(base, ensure_ascii=False))
    assert achado["situacao"] == situacao
    if situacao == "com evidência":
        assert (achado["trecho_id"], achado["evidencia"]) == (par.lei, INCISO)
        assert "omite" in achado["motivo"]


def test_a40_piso_no_pedaco_sem_aliquota(par, llama):
    caput = "Art. 57. A alíquota mínima do imposto sobre serviços, em qualquer hipótese, é de:"
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (LEI_57.replace(CAPUT, caput), par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=f"{caput} [...] {INCISO}"))
    assert achado["situacao"] == "sem evidência"


@pytest.mark.parametrize("excecao", ["exceto os dos", "com exceção dos", "com a exceção dos"])  # A41, A44
def test_a41_subitens_da_excecao_nao_sao_lista(par, llama, excecao):
    evidencia = f"para os serviços do subitem 1.05, {excecao} subitens 1.06 e 1.07"
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (f"Art. 10. O imposto incide {evidencia}.", par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=2))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.outro)


@pytest.mark.parametrize(
    ("texto", "marca"),
    [
        ("21.0 | Informática, no âmbito do programa RENOVA CENTRO | 2\n21.01 | Programação | 2", True),
        ("21.0 | Informática | 2\n21.01 | Programação | 2", False),
        ("Art. 11. A isenção vale no âmbito do programa RENOVA CENTRO.", False),
        ("28.0 | Demais serviços: 5% | Nota: 2% no âmbito do programa RENOVA CENTRO", False),
    ],
)
def test_a42_aliquota_com_condicao_marcada_no_pedido(par, llama, texto, marca):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.outro))
    assert par.projeto.rodar("indexar").returncode == 0
    rodar_um(par, llama, resposta())
    (pedido,) = pedidos_de_chat(llama)
    usuario = pedido["messages"][1]["content"]
    assert (f"[{par.outro}] art. 11 (alíquota com condição" in usuario) == marca
    assert ("(regra geral)" in usuario) == ("Demais" in texto)


@pytest.mark.parametrize(
    ("texto", "marca"),
    [
        (
            "Art. 35 A alíquota do imposto aplicável aos serviços previstos no item 1 e seus subitens será de 2,5% "
            "(dois e meio por cento), observadas as seguintes condições: I - será concedida somente aos contribuintes "
            "que comprovarem a obtenção de Certificados de Sistemas de Garantia de Qualidade",
            True,
        ),
        (
            "Art. 2º O incentivo fiscal será concedido às atividades do art. 1º, observadas as seguintes condições: "
            "I – a alíquota do ISSQN aplicável aos serviços previstos no subitem 1.05 fica reduzida para 3% (três por cento)",
            True,
        ),
        (
            "Art. 38. O Poder Executivo poderá, a requerimento do sujeito passivo, parcelar o crédito tributário, "
            "observadas as seguintes condições: I - parcela mínima de 2% do débito",
            False,
        ),
        ("§ 4º As multas são reduzidas, desde que o contribuinte liquide o crédito de uma só vez, em 50%", False),
        ("Art. 29A Mediante requerimento do contribuinte, a alíquota de 2% poderá ser revista", False),
        (
            "Art. 25 Demais serviços: 5%. § 1º A alíquota de 2% será de 2%, observadas as seguintes condições: "
            "I - será concedida somente aos contribuintes que comprovarem certificado",
            False,
        ),
    ],
)
def test_a45_condicao_do_contribuinte_marcada_no_pedido(par, llama, texto, marca):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.outro))
    assert par.projeto.rodar("indexar").returncode == 0
    rodar_um(par, llama, resposta())
    (pedido,) = pedidos_de_chat(llama)
    usuario = pedido["messages"][1]["content"]
    assert (f"[{par.outro}] art. 11 (alíquota com condição do contribuinte" in usuario) == marca
    assert ("(regra geral)" in usuario) == ("Demais" in texto)


def test_a45_tecnicas_dizem_que_o_pedido_marca_a_condicao(par, llama):
    assert extrair(par.projeto).returncode == 0
    with par.projeto.sql() as con:
        (tecnicas,) = con.execute("SELECT tecnicas FROM execucao").fetchone()
    assert "condição do contribuinte" in tecnicas


@pytest.mark.parametrize(
    ("texto", "aliquota", "situacao"),
    [
        ("A redução da alíquota do ISS para 2% (dois por cento) do item 1 terá vigência por 05 (cinco) anos", 5, "sem evidência"),
        ("A alíquota do ISS do item 1 vale por 3 meses a contar da publicação desta lei", 3, "sem evidência"),
        ("A alíquota do ISS do item 1 é de 2% (dois por cento) e terá vigência por 05 (cinco) anos", 2, "com evidência"),
        ("1.05 | Licenciamento de programas de computação, por ato de 30 dias | 5", 5, "com evidência"),
    ],
)
def test_a46_prazo_nao_e_aliquota(par, llama, texto, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=texto, aliquota=aliquota))
    assert achado["situacao"] == situacao


NOTA = (
    "Nota 10. | | | A redução da alíquota do ISS para 2% (dois por cento) prevista no Código 26-C terá vigência por "
    "05 (cinco) anos e deverá ser prestado em unidade imobiliária localizada no Anexo I da Lei nº 9.767/2023"
)
BENEFICIO = (
    "Art. 3º - O benefício fiscal consistirá na redução da alíquota do ISSQN de 4%\n(quatro por cento) para 2,4% "
    "sobre os serviços prestados pela empresa X LTDA., durante o período de vigência desta Lei"
)
SEM_CONDICAO = "Art. 2º A redução da alíquota do ISS do subitem 1.05 para 2% entra em vigor na data da publicação desta Lei"


@pytest.mark.parametrize(
    ("texto", "evidencia", "aliquota", "situacao", "marca"),
    [
        (NOTA, NOTA, 2, "sem evidência", True),
        (NOTA, "A redução da alíquota do ISS para 2% (dois por cento) prevista no Código 26-C", 2, "sem evidência", True),
        (BENEFICIO, BENEFICIO, 2.4, "sem evidência", True),
        (f"Art. 9º A alíquota do subitem 1.05 é de 3%. {NOTA}", "A alíquota do subitem 1.05 é de 3%", 3, "com evidência", True),
        (SEM_CONDICAO, SEM_CONDICAO, 2, "com evidência", False),
        ("Art. 1º Fica reduzida de 5% para 3% a alíquota do ISS do subitem 1.05", "Fica reduzida de 5% para 3% a alíquota do ISS do subitem 1.05", 3, "com evidência", False),
        (f"Art. 9º Demais serviços: 5%. {NOTA}", "Art. 9º Demais serviços: 5%", 5, "com evidência", False),
    ],
)  # fmt: skip
def test_a47_reducao_condicionada(par, llama, texto, evidencia, aliquota, situacao, marca):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=aliquota))
    assert (achado["situacao"], achado["trecho_id"]) == (situacao, par.lei)
    if situacao == "sem evidência":
        assert "redução" in achado["motivo"]
    usuario = pedidos_de_chat(llama)[0]["messages"][1]["content"]
    assert ("(alíquota de redução com condição" in usuario) == marca


PROGRAMA = "21.0 | Informática, no âmbito do programa RENOVA CENTRO | 2\n21.01 | Programação de computadores | 2"


@pytest.mark.parametrize(
    ("texto", "evidencia", "aliquota", "situacao"),
    [
        (PROGRAMA, "21.01 | Programação de computadores | 2", 2, "sem evidência"),
        (PROGRAMA.replace(", no âmbito do programa RENOVA CENTRO", ""), "21.01 | Programação de computadores | 2", 2, "com evidência"),
        ("28.0 | Demais serviços: 4% | Nota: 2% no âmbito do programa RENOVA CENTRO", "28.0 | Demais serviços: 4%", 4, "com evidência"),
    ],
)
def test_a43_aliquota_de_programa_e_recusada(par, llama, texto, evidencia, aliquota, situacao):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia=evidencia, aliquota=aliquota))
    assert (achado["situacao"], achado["trecho_id"]) == (situacao, par.lei)
    if situacao == "sem evidência":
        assert "programa de incentivo" in achado["motivo"]


def test_a43_duas_partes_com_a_regra_geral_continua_valendo(par, llama):
    with par.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (PROGRAMA, par.lei))
    assert par.projeto.rodar("indexar").returncode == 0
    achado = rodar_um(par, llama, encontrou(par, evidencia="21.01 | Programação de computadores", aliquota=2))
    assert (achado["situacao"], achado["trecho_id"]) == ("com evidência", par.outro)


def test_i19_o_502_passageiro_e_tentado_de_novo(par, llama, monkeypatch):
    monkeypatch.setattr(llm, "ESPERA_DO_502", 0)
    cliente = llm.Cliente(llm.carregar(par.projeto.pasta / "config"))
    llama.respostas += [(502, ""), (502, ""), "respondeu"]
    assert cliente.conversar("m", [{"role": "user", "content": "x"}], None) == "respondeu"
    llama.respostas += [(502, "")] * 3
    with pytest.raises(llm.ErroServidor, match="502"):
        cliente.conversar("m", [{"role": "user", "content": "x"}], None)
    assert llama.respostas == []
