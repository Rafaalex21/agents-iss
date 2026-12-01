"""F4 · Conciliador (RF-12, RN-01, RN-02): modos C01 a C11 de MODOS_DE_FALHA.md.

Cenário: os 600 pares do Registro, cada subitem com um código nacional (o 1.03 com dois), o cadastro com 5%
em tudo e uma execução completa em que a lei também diz 5%. Cada teste muda só o que precisa.
"""

import re

import pytest

RIO_BRANCO, MACAPA = 1200401, 1600303
PARES = 600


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
        self.execucao = self.nova_execucao()

    def nova_execucao(self, aliquota=5.0, pares=None) -> int:
        execucao = self.semente.execucao()
        with self.projeto.sql() as con:
            todos = con.execute("SELECT codigo_ibge, subitem_lc116 FROM municipio, servico").fetchall()
            con.executemany(
                "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, evidencia, trecho_id, execucao_id, "
                "situacao) VALUES (?, ?, ?, 'A alíquota é de 2% para o subitem.', ?, ?, 'com evidência')",
                [(c, s, aliquota, self.trecho, execucao) for c, s in (pares or todos)],
            )
        return execucao

    def lei(self, subitem, aliquota, situacao="com evidência", codigo=RIO_BRANCO, execucao=None):
        with self.projeto.sql() as con:
            con.execute(
                "UPDATE achado SET aliquota = ?, situacao = ? "
                "WHERE codigo_ibge = ? AND subitem_lc116 = ? AND execucao_id = ?",
                (aliquota, situacao, codigo, subitem, execucao or self.execucao),
            )

    def nfse(self, codigo_nacional, aliquota, codigo=RIO_BRANCO):
        with self.projeto.sql() as con:
            con.execute(
                "UPDATE nfse_aliquota SET aliquota = ? WHERE codigo_ibge = ? AND codigo_nacional = ?",
                (aliquota, codigo, codigo_nacional),
            )

    def conciliar(self, *args):
        r = self.projeto.rodar("conciliar", *args)
        assert r.returncode == 0, r.stderr
        return r

    def par(self, subitem, codigo=RIO_BRANCO) -> dict:
        with self.projeto.sql() as con:
            con.row_factory = lambda c, r: {d[0]: v for d, v in zip(c.description, r)}
            return con.execute(
                "SELECT * FROM conciliacao WHERE codigo_ibge = ? AND subitem_lc116 = ?", (codigo, subitem)
            ).fetchone()

    def contar(self, sql="SELECT COUNT(*) FROM conciliacao", *args):
        with self.projeto.sql() as con:
            return con.execute(sql, args).fetchone()[0]


@pytest.fixture
def cenario(semente):
    return Cenario(semente)


def test_c01_todo_par_recebe_situacao(cenario):
    with cenario.projeto.sql() as con:
        con.execute("DELETE FROM nfse_aliquota WHERE codigo_ibge = ?", (MACAPA,))
    cenario.lei("1.05", None, "não encontrou", codigo=MACAPA)
    r = cenario.conciliar()
    assert cenario.contar() == PARES
    assert cenario.contar("SELECT COUNT(*) FROM conciliacao WHERE situacao IS NULL") == 0
    assert "600 pares" in r.stdout
    assert cenario.par("1.01", MACAPA)["situacao"] == "AUSENTE_NA_BASE"


@pytest.mark.parametrize(
    ("lei", "nfse", "situacao"),
    [
        (5.0, 5.01, "CONFERE"),
        (5.0, 4.99, "CONFERE"),
        (2.07, 2.08, "CONFERE"),  # 2.08 - 2.07 dá 0.010000000000000231 em ponto flutuante
        (5.0, 5.02, "DIVERGE"),
        (3.0, 3.011, "DIVERGE"),
        (2.0, 5.0, "DIVERGE"),
    ],
)
def test_c02_tolerancia_de_um_centesimo(cenario, lei, nfse, situacao):
    cenario.lei("1.05", lei)
    cenario.nfse("1.05.01", nfse)
    cenario.conciliar()
    par = cenario.par("1.05")
    assert par["situacao"] == situacao
    assert (par["aliquota_lei"], par["aliquota_nfse"]) == (lei, nfse)
    if situacao == "DIVERGE":
        assert par["prioridade"] == 1


@pytest.mark.parametrize(
    ("lei", "nfse", "situacao"),
    [
        (1.0, 1.0, "FORA_DA_FAIXA"),
        (1.99, 1.99, "FORA_DA_FAIXA"),
        (5.01, 5.01, "FORA_DA_FAIXA"),
        (10.0, None, "FORA_DA_FAIXA"),
        (6.0, 5.0, "DIVERGE"),
        (2.0, 2.0, "CONFERE"),
        (5.0, 5.0, "CONFERE"),
    ],
)
def test_c03_fora_da_faixa_vai_para_a_fila(cenario, lei, nfse, situacao):
    cenario.lei("1.05", lei)
    cenario.nfse("1.05.01", nfse)
    cenario.conciliar()
    par = cenario.par("1.05")
    assert par["situacao"] == situacao
    if situacao == "FORA_DA_FAIXA":
        assert par["prioridade"] == 2


def test_c04_um_codigo_que_diverge_basta(cenario):
    cenario.nfse("1.03.02", 2.0)
    cenario.conciliar()
    par = cenario.par("1.03")
    assert (par["situacao"], par["aliquota_lei"], par["aliquota_nfse"]) == ("DIVERGE", 5.0, 2.0)


def test_c05_codigo_sem_aliquota_nao_conta(cenario):
    cenario.nfse("1.03.02", None)
    cenario.nfse("1.05.01", None)
    with cenario.projeto.sql() as con:
        con.execute("DELETE FROM nfse_aliquota WHERE codigo_ibge = ? AND codigo_nacional = '1.06.01'", (RIO_BRANCO,))
    cenario.conciliar()
    assert cenario.par("1.03")["situacao"] == "CONFERE"
    for subitem in ("1.05", "1.06"):
        par = cenario.par(subitem)
        assert (par["situacao"], par["aliquota_nfse"], par["prioridade"]) == ("AUSENTE_NA_BASE", None, 3)


@pytest.mark.parametrize("situacao", ["sem evidência", "não encontrou", "sem trechos", "fora do esquema"])
def test_c06_achado_sem_evidencia_valida(cenario, situacao):
    cenario.lei("1.05", 3.0, situacao)
    cenario.conciliar()
    par = cenario.par("1.05")
    assert (par["situacao"], par["aliquota_lei"], par["aliquota_nfse"], par["prioridade"]) == (
        "SEM_EVIDENCIA", None, 5.0, 4,
    )  # fmt: skip
    with cenario.projeto.sql() as con:
        achado = con.execute("SELECT execucao_id, subitem_lc116 FROM achado WHERE id = ?", (par["achado_id"],))
        assert achado.fetchone() == (cenario.execucao, "1.05")


def test_c07_execucao_escolhida(cenario):
    segunda = cenario.nova_execucao(aliquota=4.0)
    cenario.nova_execucao(pares=[(RIO_BRANCO, "1.01")])  # a mais nova, incompleta
    r = cenario.conciliar()
    assert f"execução {segunda}" in r.stdout
    assert cenario.par("1.05")["situacao"] == "DIVERGE"
    with cenario.projeto.sql() as con:
        execucoes = con.execute(
            "SELECT DISTINCT a.execucao_id FROM conciliacao c JOIN achado a ON a.id = c.achado_id"
        ).fetchall()
    assert execucoes == [(segunda,)]

    cenario.conciliar("--execucao", str(cenario.execucao))
    assert cenario.par("1.05")["situacao"] == "CONFERE"

    r = cenario.projeto.rodar("conciliar", "--execucao", "3")
    assert r.returncode == 1
    assert "599" in r.stderr and "--continuar 3" in r.stderr
    r = cenario.projeto.rodar("conciliar", "--execucao", "99")
    assert r.returncode == 1 and "99" in r.stderr


def test_c07_sem_execucao_completa(semente):
    cenario = Cenario.__new__(Cenario)
    cenario.semente, cenario.projeto = semente, semente.projeto
    with semente.projeto.sql() as con:
        con.execute("INSERT INTO codigo_nacional VALUES ('1.01.01', '1.01', 'x')")
        con.execute(
            "INSERT INTO nfse_aliquota (codigo_ibge, codigo_nacional, aliquota, extraido_em, origem) "
            "VALUES (?, '1.01.01', 5.0, '2026-09-03', 'extrato')",
            (RIO_BRANCO,),
        )
    r = semente.projeto.rodar("conciliar")
    assert r.returncode == 1
    assert "agents-iss extrair" in r.stderr


def test_c08_amostra_fixa_de_dez_por_cento(cenario):
    cenario.lei("1.05", 4.0)
    cenario.conciliar()
    amostra = "SELECT group_concat(codigo_ibge || subitem_lc116) FROM conciliacao WHERE prioridade = 5"
    primeira = cenario.contar(amostra)
    assert cenario.contar("SELECT COUNT(*) FROM conciliacao WHERE prioridade = 5") == 60  # 10% de 599, para cima
    assert cenario.contar("SELECT COUNT(*) FROM conciliacao WHERE situacao = 'CONFERE' AND prioridade IS NULL") == 539
    assert cenario.contar("SELECT COUNT(*) FROM conciliacao WHERE situacao <> 'CONFERE' AND prioridade IS NULL") == 0
    cenario.conciliar()
    assert cenario.contar(amostra) == primeira


def test_c09_rodar_de_novo_substitui_e_preserva_decisoes(cenario):
    cenario.conciliar()
    with cenario.projeto.sql() as con:
        con.execute(
            "INSERT INTO validacao (codigo_ibge, subitem_lc116, decisao, validado_em) "
            "VALUES (?, '1.05', 'confirmar', '2026-12-01T10:00:00')",
            (RIO_BRANCO,),
        )
    cenario.lei("1.05", 3.0)
    cenario.conciliar()
    assert cenario.contar() == PARES
    assert cenario.par("1.05")["situacao"] == "DIVERGE"
    assert cenario.contar("SELECT COUNT(*) FROM validacao") == 1


def test_c10_extrato_nao_carregado(cenario):
    with cenario.projeto.sql() as con:
        con.execute("DELETE FROM nfse_aliquota")
    r = cenario.projeto.rodar("conciliar")
    assert r.returncode == 1
    assert "nfse carregar" in r.stderr
    assert cenario.contar() == 0


def test_c10_sem_banco(projeto):
    r = projeto.rodar("conciliar")
    assert r.returncode == 1 and "banco criar" in r.stderr


def test_c11_status_reconhece_os_conciliados(cenario):
    cenario.lei("1.05", 3.0)  # um par na fila, para Rio Branco não passar direto a Validado
    cenario.conciliar()
    r = cenario.projeto.rodar("status")
    assert r.returncode == 0, r.stderr
    linha = re.search(rf"^\| {RIO_BRANCO} \|.*$", cenario.projeto.spec.read_text(encoding="utf-8"), re.M).group(0)
    assert linha.split("|")[5].strip() == "Conciliado"
