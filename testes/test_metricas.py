"""F5 · Métricas (RF-17, T-21): modos M01 a M09 de MODOS_DE_FALHA.md.

Cenário: Rio Branco tem lei coletada e os 20 subitens no gabarito, todos com 3%. Cada execução tem achado nos
600 pares; fora de Rio Branco, todos `não encontrou`. Cada teste dita os achados que importam.
"""

import json

import pytest

RIO_BRANCO, MACAPA = 1200401, 1600303
LEI = "Art. 5. A alíquota dos serviços do item 1 é de 3% (três por cento)."


class Cenario:
    def __init__(self, semente):
        self.semente = semente
        self.projeto = semente.projeto
        self.trecho = semente.trecho(semente.fonte(RIO_BRANCO), LEI)
        with self.projeto.sql() as con:
            con.execute(
                "INSERT INTO gabarito (codigo_ibge, subitem_lc116, aliquota, origem) "
                "SELECT ?, subitem_lc116, 3.0, 'cadastro' FROM servico",
                (RIO_BRANCO,),
            )

    def execucao(self, nivel=2, modelo="Qwen3-14B-Q4_K_M.gguf", achados=(), completa=True, candidatos=None):
        """achados: (subitem, situacao, aliquota, evidencia) em Rio Branco; o resto `não encontrou`."""
        with self.projeto.sql() as con:
            e = con.execute(
                "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, versao_spec) "
                "VALUES ('2026-12-02T00:00:00', ?, 'Q4_K_M', ?, '0.12.0')",
                (modelo, f"nível {nivel}: teste"),
            ).lastrowid
            dados = {s: (sit, a, ev) for s, sit, a, ev in achados}
            pares = con.execute("SELECT codigo_ibge, subitem_lc116 FROM municipio, servico").fetchall()
            if not completa:
                pares = pares[:-1]
            for codigo, subitem in pares:
                sit, aliquota, evidencia = (
                    dados.get(subitem, ("não encontrou", None, None))
                    if codigo == RIO_BRANCO
                    else ("não encontrou", None, None)
                )
                con.execute(
                    "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, evidencia, trecho_id, execucao_id, "
                    "situacao, candidatos) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        codigo, subitem, aliquota, evidencia, self.trecho if evidencia else None, e, sit,
                        str(self.trecho) if candidatos is None and codigo == RIO_BRANCO else candidatos,
                    ),
                )  # fmt: skip
        return e

    def avaliar(self, *args, ok=True):
        r = self.projeto.rodar("avaliar", "--json", *args)
        if ok:
            assert r.returncode == 0, r.stderr
            return {x["execucao"]: x for x in json.loads(r.stdout)}
        return r


CERTA = ("1.01", "com evidência", 3.0, "A alíquota dos serviços do item 1 é de 3%")
SEM_EVIDENCIA = ("1.02", "sem evidência", 3.0, "A alíquota dos serviços é de 3% para todos")


def valor(resultado, metrica):
    return resultado["metricas"][metrica]["valor"]


@pytest.fixture
def cenario(semente):
    return Cenario(semente)


def test_m01_sem_gabarito(semente):
    semente.trecho(semente.fonte(RIO_BRANCO), LEI)
    r = semente.projeto.rodar("avaliar")
    assert r.returncode == 1 and "agents-iss gabarito" in r.stderr


def test_m02_so_completas_e_a_mais_nova_de_cada_configuracao(cenario):
    antiga = cenario.execucao(achados=[CERTA])
    nova = cenario.execucao(achados=[])
    outra = cenario.execucao(modelo="Qwen3-4B-Q4_K_M.gguf", achados=[CERTA])
    incompleta = cenario.execucao(modelo="outro.gguf", completa=False)
    resultado = cenario.avaliar()
    assert sorted(resultado) == sorted([nova, outra])
    assert sorted(cenario.avaliar("--execucao", str(antiga))) == [antiga]
    r = cenario.avaliar("--execucao", str(incompleta), ok=False)
    assert r.returncode == 1 and "faltam 1" in r.stderr


@pytest.mark.parametrize(("nivel", "acertos"), [(0, 2), (1, 2), (2, 1), (3, 1), (4, 1)])
def test_m03_resposta_entregue_depende_do_nivel(cenario, nivel, acertos):
    e = cenario.execucao(nivel=nivel, achados=[CERTA, SEM_EVIDENCIA])
    resultado = cenario.avaliar()[e]
    assert resultado["nivel"] == nivel
    assert valor(resultado, "acuracia") == pytest.approx(acertos / 20)
    assert valor(resultado, "cobertura") == pytest.approx(acertos / 20)


@pytest.mark.parametrize(("aliquota", "acerto"), [(3.01, True), (2.99, True), (3.02, False)])
def test_m04_tolerancia(cenario, aliquota, acerto):
    with cenario.projeto.sql() as con:
        con.execute("UPDATE gabarito SET aliquota = 2.07 WHERE subitem_lc116 = '1.01'")
    e = cenario.execucao(achados=[("1.01", "com evidência", round(aliquota - 0.93, 2), CERTA[3])])
    assert valor(cenario.avaliar()[e], "acuracia") == pytest.approx(0.05 if acerto else 0)


def test_m05_intervalo_reproduzivel_e_contem_o_valor(cenario):
    e = cenario.execucao(achados=[CERTA, ("1.03", "com evidência", 3.0, CERTA[3]), ("1.04", "com evidência", 5.0, CERTA[3])])
    primeira = cenario.projeto.rodar("avaliar").stdout
    assert cenario.projeto.rodar("avaliar").stdout == primeira
    metricas = cenario.avaliar()[e]["metricas"]
    for nome in ("acuracia", "cobertura", "evidencia_valida"):
        baixo, alto = metricas[nome]["ic"]
        assert baixo <= metricas[nome]["valor"] <= alto, nome
    vazio = cenario.avaliar("--execucao", str(cenario.execucao(nivel=2, achados=[])))
    assert next(iter(vazio.values()))["metricas"]["acuracia"]["ic"] == [0.0, 0.0]


def test_m06_evidencia_valida_no_nivel_1(cenario):
    e = cenario.execucao(nivel=1, achados=[CERTA, SEM_EVIDENCIA])
    assert valor(cenario.avaliar()[e], "evidencia_valida") == pytest.approx(0.5)


def test_m07_par_fora_do_gabarito_nao_conta(cenario):
    e = cenario.execucao(achados=[CERTA])
    with cenario.projeto.sql() as con:
        con.execute(
            "UPDATE achado SET situacao = 'com evidência', aliquota = 3.0 WHERE execucao_id = ? AND codigo_ibge = ?",
            (e, MACAPA),
        )
        con.execute("DELETE FROM gabarito WHERE subitem_lc116 IN ('1.02', '1.03', '1.04', '1.05')")
    resultado = cenario.avaliar()[e]
    assert resultado["pares"] == 16
    assert valor(resultado, "acuracia") == pytest.approx(1 / 16)


def test_m08_comparacao_pareada(cenario):
    a = cenario.execucao(modelo="Qwen3-4B-Q4_K_M.gguf", achados=[CERTA])
    b = cenario.execucao(achados=[CERTA, ("1.03", "com evidência", 3.0, CERTA[3])])
    r = cenario.projeto.rodar("avaliar", "--comparar", str(a), str(b))
    assert r.returncode == 0, r.stderr
    assert "acurácia: +5,0 pontos" in r.stdout
    r = cenario.projeto.rodar("avaliar", "--comparar", str(a), str(a))
    assert "acurácia: +0,0 pontos [+0,0; +0,0]" in r.stdout


def test_m09_abstencao_nao_medida_e_recuperacao(cenario):
    certa = cenario.execucao(achados=[CERTA])
    sem_trecho = cenario.execucao(modelo="Qwen3-4B-Q4_K_M.gguf", achados=[], candidatos="")
    resultado = cenario.avaliar()
    assert resultado[certa]["metricas"]["abstencao_correta"]["valor"] is None
    assert "gabarito prata" in resultado[certa]["metricas"]["abstencao_correta"]["motivo"]
    # o trecho que dá a alíquota do gabarito no 1.01: estava entre os candidatos de uma e não da outra
    assert valor(resultado[certa], "recuperacao") == 1.0
    assert valor(resultado[sem_trecho], "recuperacao") == 0.0
    texto = cenario.projeto.rodar("avaliar").stdout
    assert "não medida" in texto
