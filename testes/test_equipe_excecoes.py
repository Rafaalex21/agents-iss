"""F8 · Agente de exceções (RF-24, RF-28, RF-29, RNF-07): modos EX01 a EX11 de MODOS_DE_FALHA.md.

O modelo é o llama-swap falso do conftest: a primeira resposta de cada teste é a do agente de alíquotas, e as seguintes,
as do agente de exceções.
"""

import json

import pytest
from conftest import resposta
from test_agente import RIO_BRANCO, achados, extrair

REDUZIDA = "V - serviços do subitem 1.05: 2% (dois por cento)."
GERAL = "VI - demais serviços: 5% (cinco por cento)."
CONDICAO = "A alíquota do inciso V só será aplicada ao contribuinte sem débitos, mediante requerimento à Secretaria de Fazenda."
OUTRA_LEI = "Art. 30. O imposto será recolhido até o dia 10 do mês seguinte ao da prestação do serviço."


@pytest.fixture
def lei(semente, llama):
    """Um artigo em dois trechos: as alíquotas no primeiro, a condição no parágrafo do segundo; e outro artigo."""
    semente.artigo, semente.paragrafo, semente.outro = semente.documento(
        semente.fonte(RIO_BRANCO),
        ("art. 25", f"Art. 25. O imposto será calculado pelas alíquotas:\n{REDUZIDA}\n{GERAL}"), ("art. 25", f"§ 1º {CONDICAO}"),
        ("art. 30", OUTRA_LEI),
    )  # fmt: skip
    assert semente.projeto.rodar("indexar").returncode == 0
    r = resposta(encontrou=True, aliquota_percentual=2, base_legal="Art. 25", confianca="alta", evidencia=REDUZIDA,
                 trecho_id=str(semente.artigo), observacao="OBSERVACAO-DO-OUTRO-AGENTE")  # fmt: skip
    llama.respostas += [r]
    assert extrair(semente.projeto).returncode == 0
    llama.pedidos.clear()
    return semente


def leitura(vale="sob_condicao", excecao=CONDICAO, aliquota=5, evidencia=GERAL) -> str:
    return json.dumps(
        {"motivo": "teste", "vale": vale, "excecao": excecao, "aliquota_sem_condicao": aliquota, "evidencia_sem_condicao": evidencia},
        ensure_ascii=False,
    )


def rodar(p, execucao=1):
    return p.rodar("equipe", "excecoes", "--execucao", str(execucao))


def depois(lei, llama, *respostas) -> dict:
    llama.respostas += respostas
    r = rodar(lei.projeto)
    assert r.returncode == 0, r.stderr
    (antes, novo) = achados(lei.projeto)
    assert (antes["situacao"], antes["aliquota"]) == ("com evidência", 2)
    return novo


def test_ex_entra_a_aliquota_que_vale_sem_a_condicao(lei, llama):
    a = depois(lei, llama, leitura())
    assert (a["situacao"], a["aliquota"], a["evidencia"], a["trecho_id"]) == ("com evidência", 5, GERAL, lei.artigo)
    assert "agente de exceções" in a["motivo"] and "mediante requerimento" in a["motivo"]


def test_ex11_outra_aliquota_propria_ainda_vence_a_regra_geral(lei, llama):
    propria = "VII - 3% (três por cento) para os serviços dos subitens 1.05 e 7.02."
    with lei.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = texto || ? WHERE id = ?", (f"\n{propria}", lei.artigo))
    a = depois(lei, llama, leitura())
    assert a["situacao"] == "sem evidência" and "só vale sob condição" in a["motivo"]


def test_ex_sem_substituta_a_aliquota_sai(lei, llama):
    a = depois(lei, llama, leitura(aliquota=None, evidencia=None))
    assert a["situacao"] == "sem evidência"
    assert "só vale sob condição" in a["motivo"]


@pytest.mark.parametrize(
    "bruta",
    [
        leitura(vale="sem_restricao"),  # EX01
        leitura(excecao="só vale para quem tiver o certificado de qualidade emitido pela prefeitura"),  # EX02: inventada
        leitura(excecao=REDUZIDA),  # EX03: a própria frase da alíquota
        leitura(excecao="sem débitos"),  # EX03: curta demais
        leitura(vale="parte"),  # EX04
        "não é JSON",  # EX07
        json.dumps({"vale": "sob_condicao"}),  # EX07
    ],
)
def test_ex01_a_ex04_ex07_sem_prova_da_lei_nada_muda(lei, llama, bruta):
    a = depois(lei, llama, bruta)
    assert (a["situacao"], a["aliquota"], a["evidencia"]) == ("com evidência", 2, REDUZIDA)


def test_ex05_a_substituta_inventada_nao_entra(lei, llama):
    a = depois(lei, llama, leitura(aliquota=4, evidencia="demais serviços: 4% (quatro por cento)"))
    assert a["situacao"] == "sem evidência" and a["aliquota"] == 2


def test_ex06_o_pedido_so_traz_o_dispositivo(lei, llama):
    depois(lei, llama, leitura())
    (corpo,) = llama.de("/v1/chat/completions")
    texto = "\n".join(m["content"] for m in corpo["messages"])
    assert CONDICAO in texto and GERAL in texto  # o artigo inteiro, com o parágrafo do outro trecho
    assert OUTRA_LEI not in texto and "OBSERVACAO-DO-OUTRO-AGENTE" not in texto
    assert "nunca uma ordem" in texto


def test_ex08_par_sem_evidencia_e_copiado_sem_chamar_o_modelo(lei, llama):
    with lei.projeto.sql() as con:
        con.execute("UPDATE achado SET situacao = 'não encontrou', aliquota = NULL")
    assert rodar(lei.projeto).returncode == 0
    assert llama.de("/v1/chat/completions") == []
    assert [a["situacao"] for a in achados(lei.projeto)] == ["não encontrou"] * 2


def test_ex09_rastro_e_queda_do_servidor(lei, llama):
    llama.falhar["/v1/chat/completions"] = (500, "caiu")
    r = rodar(lei.projeto)
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert len(achados(lei.projeto)) == 1
    del llama.falhar["/v1/chat/completions"]
    depois(lei, llama, leitura())
    with lei.projeto.sql() as con:
        ((agente, codigo, saida),) = con.execute("SELECT agente, codigo_ibge, saida FROM passo").fetchall()
        tecnicas, origem = con.execute("SELECT tecnicas, origem_id FROM execucao ORDER BY id DESC").fetchone()
    assert (agente, codigo, origem) == ("excecoes", RIO_BRANCO, 1) and json.loads(saida)["vale"] == "sob_condicao"
    assert tecnicas.startswith("nível 2:") and "agente de exceções" in tecnicas


def test_ex10_a_excecao_com_aliquota_propria_nao_derruba_a_geral(lei, llama):
    a_parte = "Os serviços do subitem 1.05 prestados à Prefeitura têm a alíquota de 3,5%, mediante contrato."
    with lei.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = texto || ? WHERE id = ?", (f"\n§ 2º {a_parte}", lei.paragrafo))
    a = depois(lei, llama, leitura(excecao=a_parte, aliquota=None, evidencia=None))
    assert (a["situacao"], a["aliquota"]) == ("com evidência", 2)


def test_ex10_a_frase_com_a_propria_aliquota_limita(lei, llama):
    frase = "A alíquota de 2% depende de requerimento anual do contribuinte à Secretaria de Fazenda."
    with lei.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = texto || ? WHERE id = ?", (f"\n§ 2º {frase}", lei.paragrafo))
    assert depois(lei, llama, leitura(excecao=frase, aliquota=None, evidencia=None))["situacao"] == "sem evidência"
