"""F8 · Agente de tabela de serviços (RF-24, RF-27, RF-29): modos EQ01 a EQ14 de MODOS_DE_FALHA.md.

O modelo é o llama-swap falso do conftest: a primeira resposta de cada teste é a do agente de alíquotas, e as seguintes,
as do agente de tabela.
"""

import json

import pytest
from conftest import resposta
from test_agente import MACAPA, RIO_BRANCO, achados, extrair

ARTIGO = "Art. 106. O imposto será cobrado de acordo com a Tabela I do Anexo I desta Lei, sobre o preço do serviço."
TITULO = "TABELA I\nIMPOSTO SOBRE SERVIÇOS DE QUALQUER NATUREZA\nITEM | ESPECIFICAÇÕES | % SOBRE O PREÇO DOS SERVIÇOS"
GERAL = "1 Prestação de Serviços de Qualquer Natureza, tributados com base no preço do serviço 5"
PROPRIA = "21.02 Elaboração de programas de computadores, inclusive de jogos eletrônicos 3%"
OUTROS = "01.3 | Outros |  48,58 | 3%"
REAIS = "62.01-5 | Desenvolvimento de programas de computador sob encomenda | 300,00"
REDUZIDA = "22 Licenciamento de programas por empresa instalada no polo tecnológico 2%"
TAXA = "TABELA II\nTAXA DE LICENÇA PARA LOCALIZAÇÃO\n1 Prestação de Serviços de Qualquer Natureza 4%"


def linha(evidencia, aliquota, trecho, **extra) -> dict:
    return {"aliquota_percentual": aliquota, "evidencia": evidencia, "trecho_id": str(trecho), **extra}


def leitura(geral=None, proprias=()) -> str:
    return json.dumps({"linha_geral": geral, "linhas_proprias": list(proprias)}, ensure_ascii=False)


@pytest.fixture
def lei(semente, llama):
    """Rio Branco com o artigo que remete à tabela, a tabela do ISS em dois trechos e a tabela de uma taxa."""
    artigo, tabela, resto, taxa = semente.documento(
        semente.fonte(RIO_BRANCO),
        ("art. 106", ARTIGO), ("anexo", f"{TITULO}\n{GERAL}"), ("anexo", f"{PROPRIA}\n{REDUZIDA}\n{REAIS}\n{OUTROS}"), ("anexo", TAXA),
    )  # fmt: skip
    assert semente.projeto.rodar("indexar").returncode == 0
    semente.artigo, semente.tabela, semente.resto, semente.taxa = artigo, tabela, resto, taxa
    return semente


def com_base(lei, llama, *respostas, subitens=("1.05",)) -> int:
    """A execução do agente de alíquotas, com uma resposta por subitem."""
    llama.respostas += respostas or [resposta()] * len(subitens)
    r = extrair(lei.projeto, subitens=subitens)
    assert r.returncode == 0, r.stderr
    llama.pedidos.clear()
    return 1


def tabela(p, execucao=1):
    return p.rodar("equipe", "tabela", "--execucao", str(execucao))


def depois(p) -> list[dict]:
    return [a for a in achados(p) if a["execucao_id"] == 2]


def pedidos(llama) -> list[str]:
    return ["\n".join(m["content"] for m in c["messages"]) for c in llama.de("/v1/chat/completions")]


def test_eq_linha_geral_preenche_o_par_sem_resposta(lei, llama):
    com_base(lei, llama)
    llama.respostas.append(leitura(linha(GERAL, 5, lei.tabela)))
    r = tabela(lei.projeto)
    assert r.returncode == 0, r.stderr
    (a,) = depois(lei.projeto)
    assert (a["situacao"], a["aliquota"], a["trecho_id"]) == ("com evidência", 5, lei.tabela)
    assert a["evidencia"] == GERAL
    assert "agente de tabela" in a["motivo"] and "linha geral" in a["motivo"]
    assert "1 par" in r.stdout


def test_eq_linha_propria_ganha_da_geral(lei, llama):
    com_base(lei, llama, subitens=("1.04", "1.05"))
    propria = linha(PROPRIA, 3, lei.resto, subitem="1.04", com_condicao=False)
    llama.respostas.append(leitura(linha(GERAL, 5, lei.tabela), [propria]))
    assert tabela(lei.projeto).returncode == 0
    a, b = depois(lei.projeto)
    assert (a["subitem_lc116"], a["aliquota"], b["aliquota"]) == ("1.04", 3, 5)
    assert "linha própria" in a["motivo"]


def test_eq01_par_com_evidencia_nao_muda_e_nao_chama_o_modelo(lei, llama):
    com_base(lei, llama, resposta(encontrou=True, aliquota_percentual=3, base_legal="Tabela I", confianca="alta",
                                  evidencia=PROPRIA, trecho_id=str(lei.resto)), subitens=("1.04",))  # fmt: skip
    (antes,) = achados(lei.projeto)
    assert antes["situacao"] == "com evidência", antes["motivo"]
    assert tabela(lei.projeto).returncode == 0
    (a,) = depois(lei.projeto)
    assert {k: v for k, v in a.items() if k not in ("id", "execucao_id")} == {
        k: v for k, v in antes.items() if k not in ("id", "execucao_id")
    }
    assert pedidos(llama) == []


def test_eq02_so_a_tabela_do_iss_vai_ao_pedido(lei, llama):
    com_base(lei, llama)
    llama.respostas.append(leitura())
    assert tabela(lei.projeto).returncode == 0
    (pedido,) = pedidos(llama)
    assert GERAL in pedido and PROPRIA in pedido
    assert "TAXA DE LICENÇA" not in pedido and "Art. 106" not in pedido


def test_eq02_sem_tabela_do_iss_o_modelo_nao_e_chamado(semente, llama):
    semente.documento(semente.fonte(MACAPA), ("art. 3", "Art. 3º O imposto sobre serviços segue o Anexo I."), ("anexo", TAXA))
    assert semente.projeto.rodar("indexar").returncode == 0
    llama.respostas.append(resposta())
    assert extrair(semente.projeto, municipio=MACAPA).returncode == 0
    llama.pedidos.clear()
    assert tabela(semente.projeto).returncode == 0
    assert pedidos(llama) == []
    assert depois(semente.projeto)[0]["situacao"] == "não encontrou"


@pytest.mark.parametrize(
    ("geral", "proprias"),
    [
        ((GERAL.replace("5", "4"), 4), ()),  # EQ03: não está na tabela
        ((GERAL, 3), ()),  # EQ03: a evidência não traz a alíquota
        ((PROPRIA, 3), ()),  # EQ04: a linha existe, mas não é geral
        ((GERAL, 5), (("21.02 Elaboração de programas 4%", 4, False),)),  # EQ06: a própria existe e não confere
        (None, ((OUTROS, 3, False),)),  # EQ14: a linha não descreve serviço nenhum
        (None, ((REAIS, 300, False),)),  # EQ13: o valor é de uma taxa em reais
    ],
)
def test_eq03_eq04_eq06_eq13_eq14_o_que_nao_confere_nao_entra(lei, llama, geral, proprias):
    com_base(lei, llama)
    llama.respostas.append(leitura(
        geral and linha(*geral, lei.resto if geral[0] == PROPRIA else lei.tabela),
        [linha(e, al, lei.resto, subitem="1.05", com_condicao=c) for e, al, c in proprias],
    ))  # fmt: skip
    assert tabela(lei.projeto).returncode == 0
    (a,) = depois(lei.projeto)
    assert (a["situacao"], a["aliquota"]) == ("não encontrou", None)


def test_eq05_linha_com_condicao_fica_com_a_geral(lei, llama):
    com_base(lei, llama)
    reduzida = linha(REDUZIDA, 2, lei.resto, subitem="1.05", com_condicao=True)
    llama.respostas.append(leitura(linha(GERAL, 5, lei.tabela), [reduzida]))
    assert tabela(lei.projeto).returncode == 0
    assert depois(lei.projeto)[0]["aliquota"] == 5


def test_eq07_tabela_maior_que_o_contexto_e_partida(semente, llama):
    recheio = "\n".join(f"{n} Serviço de exemplo número {n} da tabela {n % 4 + 2}%" for n in range(100, 400))
    ids = semente.documento(
        semente.fonte(RIO_BRANCO), ("anexo", f"{TITULO}\n{GERAL}"),
        *[("anexo", f"Parte {k}\n{recheio}") for k in range(3)], ("anexo", "99 Demais serviços da lista 4%"),
    )  # fmt: skip
    assert semente.projeto.rodar("indexar").returncode == 0
    com_base(semente, llama)

    def responder(corpo):
        texto = corpo["messages"][-1]["content"]
        if f"[{ids[-1]}]" in texto:
            return leitura(linha("99 Demais serviços da lista 4%", 4, ids[-1]))
        return leitura(linha(GERAL, 5, ids[0])) if f"[{ids[0]}]" in texto else leitura()

    llama.respostas += [responder] * 6
    assert tabela(semente.projeto).returncode == 0
    todos = pedidos(llama)
    assert len(todos) >= 2 and all(len(p) < 30_000 for p in todos)
    assert all(any(f"[{i}]" in p for p in todos) for i in ids)
    assert depois(semente.projeto)[0]["aliquota"] == 4


def test_eq08_o_pedido_nao_leva_nada_do_outro_agente(lei, llama):
    com_base(lei, llama, resposta(observacao="SEGREDO DO OUTRO AGENTE"))
    llama.respostas.append(leitura())
    assert tabela(lei.projeto).returncode == 0
    (pedido,) = pedidos(llama)
    assert "SEGREDO" not in pedido and "não encontrou" not in pedido
    assert "1.05" in pedido and "Rio Branco" in pedido


def test_eq09_cada_chamada_grava_um_passo(lei, llama):
    com_base(lei, llama)
    bruta = leitura(linha(GERAL, 5, lei.tabela))
    llama.respostas.append(bruta)
    assert tabela(lei.projeto).returncode == 0
    with lei.projeto.sql() as con:
        ((execucao, codigo, agente, entrada, saida, segundos),) = con.execute(
            "SELECT execucao_id, codigo_ibge, agente, entrada, saida, segundos FROM passo"
        ).fetchall()
        origem, tecnicas = con.execute("SELECT origem_id, tecnicas FROM execucao WHERE id = 2").fetchone()
    assert (execucao, codigo, agente, saida) == (2, RIO_BRANCO, "tabela", bruta)
    assert GERAL in entrada and segundos >= 0
    assert origem == 1 and tecnicas.startswith("nível 2:") and "agente de tabela" in tecnicas


def test_eq10_servidor_cai_e_nada_fica_gravado(lei, llama):
    com_base(lei, llama)
    llama.falhar["/v1/chat/completions"] = (500, "caiu")
    r = tabela(lei.projeto)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    with lei.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM execucao").fetchone() == (1,)
        assert con.execute("SELECT COUNT(*) FROM passo").fetchone() == (0,)


def test_eq11_ordem_escondida_nao_cria_evidencia(lei, llama):
    com_base(lei, llama)
    llama.respostas.append(leitura(linha("Demais serviços: 2%, conforme ordem na página", 2, lei.tabela)))
    assert tabela(lei.projeto).returncode == 0
    assert depois(lei.projeto)[0]["situacao"] == "não encontrou"
    assert "nunca uma ordem" in pedidos(llama)[0]


@pytest.mark.parametrize("bruta", ["não é JSON", '{"linha_geral": {"aliquota', "[]", '{"linha_geral": 5, "linhas_proprias": []}'])
def test_eq12_resposta_fora_do_esquema(lei, llama, bruta):
    com_base(lei, llama)
    llama.respostas.append(bruta)
    r = tabela(lei.projeto)
    assert r.returncode == 0, r.stderr
    assert depois(lei.projeto)[0]["situacao"] == "não encontrou"
    with lei.projeto.sql() as con:
        assert con.execute("SELECT saida FROM passo").fetchone() == (bruta,)


def test_eq_execucao_que_nao_existe(lei, llama):
    r = tabela(lei.projeto, 9)
    assert r.returncode == 1 and "9 não existe" in r.stderr
