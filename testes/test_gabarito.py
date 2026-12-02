"""F4 · Gabarito prata (D-27, T-20): modos G01 a G08 de MODOS_DE_FALHA.md.

Cenário: Rio Branco tem lei coletada; Macapá não. Cada subitem tem um código nacional (o 1.03 tem dois), todos
com 5% no cadastro. Cada teste muda só o que precisa.
"""

import re

import pytest

RIO_BRANCO, MACAPA = 1200401, 1600303
SUBITENS = 20


class Cenario:
    def __init__(self, semente):
        self.semente = semente
        self.projeto = semente.projeto
        self.trecho = semente.trecho(semente.fonte(RIO_BRANCO))
        with self.projeto.sql() as con:
            con.execute(
                "INSERT INTO codigo_nacional SELECT subitem_lc116 || '.01', subitem_lc116, descricao FROM servico"
            )
            con.execute("INSERT INTO codigo_nacional VALUES ('1.03.02', '1.03', 'segundo código do 1.03')")
            con.execute(
                "INSERT INTO nfse_aliquota (codigo_ibge, codigo_nacional, aliquota, extraido_em, origem) "
                "SELECT codigo_ibge, codigo, 5.0, '2026-09-03', 'extrato' FROM municipio, codigo_nacional"
            )
        self.conferencias("")

    def conferencias(self, itens: str):
        self.projeto.gravar("gabarito.yaml", "conferencias:" + (itens or " []") + "\n")

    def nfse(self, codigo_nacional, aliquota, codigo=RIO_BRANCO):
        with self.projeto.sql() as con:
            con.execute(
                "UPDATE nfse_aliquota SET aliquota = ? WHERE codigo_ibge = ? AND codigo_nacional = ?",
                (aliquota, codigo, codigo_nacional),
            )

    def diverge(self, subitem, codigo=RIO_BRANCO):
        with self.projeto.sql() as con:
            con.execute(
                "INSERT INTO conciliacao (codigo_ibge, subitem_lc116, aliquota_lei, aliquota_nfse, situacao, "
                "prioridade) VALUES (?, ?, 2.0, 5.0, 'DIVERGE', 1)",
                (codigo, subitem),
            )

    def decidir(self, subitem, decisao, aliquota=None, quando="2026-12-02T10:00:00"):
        with self.projeto.sql() as con:
            con.execute(
                "INSERT INTO validacao (codigo_ibge, subitem_lc116, decisao, aliquota_final, validado_em) "
                "VALUES (?, ?, ?, ?, ?)",
                (RIO_BRANCO, subitem, decisao, aliquota, quando),
            )

    def gerar(self):
        r = self.projeto.rodar("gabarito")
        assert r.returncode == 0, r.stderr
        return r

    def par(self, subitem, codigo=RIO_BRANCO):
        with self.projeto.sql() as con:
            return con.execute(
                "SELECT aliquota, origem, motivo FROM gabarito WHERE codigo_ibge = ? AND subitem_lc116 = ?",
                (codigo, subitem),
            ).fetchone()

    def contar(self, sql="SELECT COUNT(*) FROM gabarito"):
        with self.projeto.sql() as con:
            return con.execute(sql).fetchone()[0]


def conferencia(subitem, aliquota="4", codigo=RIO_BRANCO, motivo="a lei dá 4% (art. 9)", extra=""):
    return (
        f"\n  - codigo_ibge: {codigo}\n    subitem: \"{subitem}\"\n    aliquota: {aliquota}\n"
        f"    motivo: \"{motivo}\"{extra}"
    )


@pytest.fixture
def cenario(semente):
    return Cenario(semente)


@pytest.mark.parametrize(
    ("itens", "campo"),
    [
        (conferencia("1.05", motivo=""), "motivo"),
        ("\n  - codigo_ibge: 1200401\n    subitem: \"1.05\"\n    aliquota: 4", "motivo"),
        (conferencia("1.05", extra="\n    fonte: x"), "fonte"),
        (conferencia("1.05", aliquota="150"), "aliquota"),
        (conferencia("1.05", aliquota="0"), "aliquota"),
        (conferencia("1.05", codigo=9999999), "9999999"),
        (conferencia("9.99"), "9.99"),
        (conferencia("1.05") + conferencia("1.05"), "repetido"),
        (conferencia("1.05", codigo=MACAPA), "sem lei coletada"),
    ],
)
def test_g01_g03_conferencia_invalida(cenario, itens, campo):
    cenario.gerar()
    antes = cenario.contar()
    cenario.conferencias(itens)
    r = cenario.projeto.rodar("gabarito")
    assert r.returncode == 1
    assert "gabarito.yaml" in r.stderr and campo in r.stderr
    assert cenario.contar() == antes


def test_g02_codigos_com_aliquotas_diferentes_ou_vazias(cenario):
    cenario.nfse("1.03.02", 2.0)
    cenario.nfse("1.05.01", None)
    r = cenario.gerar()
    assert cenario.par("1.03") is None and cenario.par("1.05") is None
    assert cenario.par("1.01") == (5.0, "cadastro", None)
    assert cenario.contar() == SUBITENS - 2
    assert "2 com alíquotas diferentes ou ausentes entre os códigos" in r.stdout

    cenario.conferencias(conferencia("1.03", aliquota="2"))
    cenario.gerar()
    assert cenario.par("1.03") == (2.0, "conferência", "a lei dá 4% (art. 9)")


def test_g03_municipio_sem_lei_coletada(cenario):
    r = cenario.gerar()
    assert cenario.contar(f"SELECT COUNT(*) FROM gabarito WHERE codigo_ibge = {MACAPA}") == 0
    assert cenario.contar(f"SELECT COUNT(*) FROM gabarito WHERE codigo_ibge <> {RIO_BRANCO}") == 0
    assert re.search(r"Fora: \d+ sem lei coletada", r.stdout)


def test_g04_ordem_tela_conferencia_cadastro(cenario):
    cenario.conferencias(conferencia("1.05", aliquota="4") + conferencia("1.06", aliquota="3"))
    cenario.decidir("1.05", "corrigir", 3.5, "2026-12-02T10:00:00")
    cenario.decidir("1.05", "adiar", None, "2026-12-02T11:00:00")  # adiar depois não desfaz a correção
    cenario.decidir("1.06", "rejeitar")
    cenario.decidir("1.07", "confirmar", 2.0)
    r = cenario.gerar()
    assert cenario.par("1.05")[:2] == (3.5, "tela")
    assert cenario.par("1.06")[:2] == (3.0, "conferência")
    assert cenario.par("1.07")[:2] == (2.0, "tela")
    assert cenario.par("1.08")[:2] == (5.0, "cadastro")
    assert re.search(r"cadastro \d+, conferência 1, tela 2", r.stdout)


def test_g05_diverge_sem_conferencia(cenario):
    cenario.diverge("1.05")
    cenario.diverge("1.06")
    cenario.conferencias(conferencia("1.06", aliquota="5", motivo="o cadastro está certo"))
    r = cenario.gerar()
    assert cenario.par("1.05") is None
    assert cenario.par("1.06")[:2] == (5.0, "conferência")
    assert "DIVERGE sem conferência: 1" in r.stdout
    assert "Rio Branco 1.05" in r.stdout


def test_g06_conferencia_exclui_o_par(cenario):
    cenario.diverge("4.03")
    cenario.conferencias(conferencia("4.03", aliquota="null", motivo="a alíquota muda dentro do subitem"))
    r = cenario.gerar()
    assert cenario.par("4.03") is None
    assert "1 excluído na conferência" in r.stdout
    assert "DIVERGE sem conferência: 0" in r.stdout


def test_g07_rodar_de_novo_refaz(cenario):
    cenario.conferencias(conferencia("1.05"))
    cenario.gerar()
    cenario.gerar()
    assert cenario.contar() == SUBITENS
    cenario.conferencias("")
    cenario.nfse("1.05.01", 2.0)
    cenario.gerar()
    assert cenario.contar() == SUBITENS
    assert cenario.par("1.05")[:2] == (2.0, "cadastro")


def test_g08_extrato_nao_carregado(cenario):
    with cenario.projeto.sql() as con:
        con.execute("DELETE FROM nfse_aliquota")
    r = cenario.projeto.rodar("gabarito")
    assert r.returncode == 1 and "nfse carregar" in r.stderr


def test_g08_sem_banco(projeto):
    r = projeto.rodar("gabarito")
    assert r.returncode == 1 and "banco criar" in r.stderr


def test_g08_gabarito_do_projeto_e_valido():
    """As conferências versionadas no repositório passam na validação do arquivo."""
    from pathlib import Path

    from agents_iss.avaliacao import gabarito

    raiz = Path(__file__).resolve().parents[1]
    conferencias = gabarito.ler(raiz / "config" / "gabarito.yaml")
    assert conferencias and all(c.motivo for c in conferencias)
