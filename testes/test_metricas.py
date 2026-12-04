"""F5 · Métricas (RF-17, T-21): modos M01 a M13 de MODOS_DE_FALHA.md.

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
        """achados: (subitem, situacao, aliquota, evidencia[, candidatos]) em Rio Branco; o resto `não encontrou`."""
        with self.projeto.sql() as con:
            e = con.execute(
                "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, versao_spec) "
                "VALUES ('2026-12-02T00:00:00', ?, 'Q4_K_M', ?, '0.12.0')",
                (modelo, f"nível {nivel}: teste"),
            ).lastrowid
            dados = {s: (sit, a, ev) for s, sit, a, ev, *_ in achados}
            proprios = {x[0]: x[4] for x in achados if len(x) > 4}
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
                        proprios.get(subitem) if codigo == RIO_BRANCO and subitem in proprios
                        else str(self.trecho) if candidatos is None and codigo == RIO_BRANCO else candidatos,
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


PORTO_VELHO = 1100205


def funil(cenario, *args):
    r = cenario.projeto.rodar("avaliar", "--funil", "--json", *args)
    assert r.returncode == 0, r.stderr
    return {x["execucao"]: x for x in json.loads(r.stdout)}


def test_m10_m11_m12_funil_por_etapa_e_municipio(cenario):
    alheio = cenario.semente.trecho(
        cenario.semente.fonte(PORTO_VELHO), "Art. 2. O imposto retido das pessoas físicas é de 5% (cinco por cento)."
    )  # a alíquota certa aparece, mas não para o subitem: conta como lei sem a alíquota
    com_regra_geral(cenario)
    with cenario.projeto.sql() as con:
        con.executemany(
            "INSERT INTO gabarito (codigo_ibge, subitem_lc116, aliquota, origem) VALUES (?, '1.01', 5.0, 'cadastro')",
            [(MACAPA,), (PORTO_VELHO,)],
        )
    e = cenario.execucao(
        achados=[
            CERTA,
            SEM_EVIDENCIA,
            ("1.03", "com evidência", 5.0, "A alíquota dos serviços do item 1 é de 3%"),
            ("1.04", "sem evidência", 5.0, "texto qualquer"),
            ("1.05", "fora do esquema", None, None),
            ("1.06", "não encontrou", None, None, str(alheio)),  # M11: nenhuma execução achou e nada chegou
        ]
    )
    r = funil(cenario)[e]
    assert r["pares"] == 22
    assert r["etapas"] == {
        "lei não coletada": 1,
        "lei coletada sem a alíquota certa": 1,
        "alíquota na lei, mas fora dos candidatos": 1,
        "modelo sem alíquota": 15,
        "alíquota errada": 2,
        "alíquota certa recusada na conferência": 1,
        "alíquota certa entregue": 1,
    }
    assert r["recall"] == pytest.approx(1 / 22, abs=1e-6)
    municipios = {m["codigo_ibge"]: m for m in r["municipios"]}
    assert (municipios[RIO_BRANCO]["pares"], municipios[RIO_BRANCO]["certos"]) == (20, 1)
    assert municipios[MACAPA]["etapas"]["lei não coletada"] == 1
    assert municipios[PORTO_VELHO]["etapas"]["lei coletada sem a alíquota certa"] == 1
    assert r["municipios_com_recall_de_50"] == 0
    texto = cenario.projeto.rodar("avaliar", "--funil", "--execucao", str(e))
    assert texto.returncode == 0, texto.stderr
    assert "recall" in texto.stdout and "Rio Branco" in texto.stdout and "lei não coletada" in texto.stdout


def test_m11_piso_numa_clausula_nao_esconde_a_aliquota(semente):
    cenario = Cenario.__new__(Cenario)
    cenario.semente, cenario.projeto = semente, semente.projeto
    cenario.trecho = semente.trecho(
        semente.fonte(RIO_BRANCO),
        "Art. 5. A alíquota mínima do imposto é de 2%. Os demais serviços pagam 3% (três por cento).",
    )
    with cenario.projeto.sql() as con:
        con.execute(
            "INSERT INTO gabarito (codigo_ibge, subitem_lc116, aliquota, origem) "
            "SELECT ?, subitem_lc116, 3.0, 'cadastro' FROM servico",
            (RIO_BRANCO,),
        )
    e = cenario.execucao()
    assert funil(cenario)[e]["etapas"]["modelo sem alíquota"] == 20


def test_m12_municipio_chega_a_50(cenario):
    certas = [(f"{s}", "com evidência", 3.0, "A alíquota dos serviços do item 1 é de 3%") for s in _subitens(cenario)[:10]]
    com_regra_geral(cenario)
    e = cenario.execucao(achados=certas)
    r = funil(cenario)[e]
    assert r["municipios_com_recall_de_50"] == 1
    assert r["recall"] == pytest.approx(0.5)


def test_m13_niveis_0_e_1_sem_etapa_de_conferencia(cenario):
    e = cenario.execucao(nivel=1, achados=[SEM_EVIDENCIA])
    com_regra_geral(cenario)
    etapas = funil(cenario)[e]["etapas"]
    assert etapas["alíquota certa entregue"] == 1
    assert etapas["alíquota certa recusada na conferência"] == 0


def _subitens(cenario):
    with cenario.projeto.sql() as con:
        return [s for (s,) in con.execute("SELECT subitem_lc116 FROM servico")]


def com_regra_geral(cenario):
    """O texto do cenário cita só o item 1; com a regra geral, a alíquota de 3% vale para os 20 subitens."""
    with cenario.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = texto || ' Os demais serviços pagam 3% (três por cento).' WHERE id = ?",
                    (cenario.trecho,))


def test_m11_aliquota_sem_subitem_item_nem_regra_geral(cenario):
    """Sem a regra geral, o 3% do item 1 não sustenta o subitem 7.02."""
    e = cenario.execucao()
    etapas = {m["codigo_ibge"]: m for m in funil(cenario)[e]["municipios"]}[RIO_BRANCO]["etapas"]
    assert etapas["lei coletada sem a alíquota certa"] == 11  # os subitens que não são do item 1
    assert etapas["modelo sem alíquota"] == 9


@pytest.mark.parametrize(
    ("unidade", "etapa"),
    [("% S / O PREÇO DO SERVIÇO", "modelo sem alíquota"), ("VALOR EM UFIR", "lei coletada sem a alíquota certa")],
)
def test_m11_regra_geral_em_linha_de_tabela(semente, unidade, etapa):
    """A38: a alíquota sem `%` numa coluna cujo cabeçalho diz `%` conta como regra geral no funil."""
    cenario = Cenario.__new__(Cenario)
    cenario.semente, cenario.projeto = semente, semente.projeto
    cenario.trecho = semente.trecho(
        semente.fonte(RIO_BRANCO),
        f"CÓDIGO | ESPECIFICAÇÕES | ALÍQUOTA\n |  | {unidade}\n28.0 | Demais serviços de qualquer natureza. | 5",
    )
    with cenario.projeto.sql() as con:
        con.execute(
            "INSERT INTO gabarito (codigo_ibge, subitem_lc116, aliquota, origem) "
            "SELECT ?, subitem_lc116, 5.0, 'cadastro' FROM servico",
            (RIO_BRANCO,),
        )
    e = cenario.execucao()
    assert funil(cenario)[e]["etapas"][etapa] == 20
