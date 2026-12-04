"""RF-18: o comando de status regrava só a situação dos municípios e os indicadores."""

import difflib
import re

import pytest

OSASCO, BARUERI = 3534401, 3505708


def status(projeto, *args):
    return projeto.rodar("status", *args)


def ok(projeto):
    r = status(projeto)
    assert r.returncode == 0, r.stderr
    return r


def situacao(projeto, codigo):
    linha = re.search(rf"^\| {codigo} \|.*$", projeto.spec.read_text(encoding="utf-8"), re.M).group(0)
    return linha.split("|")[5].strip()


def indicador(projeto, nome):
    linha = re.search(rf"^\| {re.escape(nome)} \|.*$", projeto.spec.read_text(encoding="utf-8"), re.M).group(0)
    return linha.split("|")[2].strip()


def coletar(semente, codigo):
    fonte = semente.fonte(codigo)
    return semente.trecho(fonte)


def test_s01_sem_banco_nao_toca_em_nada(projeto):
    antes = projeto.spec.read_bytes()
    r = status(projeto)
    assert r.returncode == 1 and "banco criar" in r.stderr
    assert projeto.spec.read_bytes() == antes
    assert not projeto.banco.exists()


def test_s02_idempotente(semente):
    projeto = semente.projeto
    coletar(semente, OSASCO)
    ok(projeto)
    antes, quando = projeto.spec.read_bytes(), projeto.spec.stat().st_mtime_ns
    r = ok(projeto)
    assert "sem mudança" in r.stdout
    assert projeto.spec.read_bytes() == antes
    assert projeto.spec.stat().st_mtime_ns == quando


@pytest.mark.parametrize("fim", [b"\n", b"\r\n"], ids=["lf", "crlf"])
def test_s03_s04_so_muda_as_celulas_e_preserva_fim_de_linha(semente, fim):
    projeto = semente.projeto
    projeto.spec.write_bytes(projeto.spec.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", fim))
    antes = projeto.spec.read_bytes()
    coletar(semente, OSASCO)
    ok(projeto)
    depois = projeto.spec.read_bytes()
    a, d = antes.decode().split("\n"), depois.decode().split("\n")
    assert len(a) == len(d)
    mudou = [(x, y) for x, y in zip(a, d) if x != y]
    assert len(mudou) == 2, "\n".join(difflib.unified_diff(a, d))
    for x, y in mudou:
        assert sum(p != q for p, q in zip(x.split("|"), y.split("|"))) == 1
    assert depois.count(b"\r\n") == antes.count(b"\r\n")
    assert situacao(projeto, OSASCO) == "Coletado"
    assert indicador(projeto, "Municípios com legislação coletada") == "1"


def test_s05_esteira_cumulativa(semente):
    projeto = semente.projeto
    semente.conciliacoes(BARUERI)
    ok(projeto)
    assert situacao(projeto, BARUERI) == "A mapear"

    fonte = semente.fonte(OSASCO)
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Fontes mapeadas"

    trecho = semente.trecho(fonte)
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Coletado"

    execucao = semente.execucao()
    subitens = semente.subitens()
    semente.achados(OSASCO, execucao, trecho, subitens[:-1])
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Coletado"

    semente.achados(OSASCO, execucao, trecho, subitens[-1:])
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Extraído"

    semente.conciliacoes(OSASCO, na_fila=subitens[:2])
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Conciliado"

    semente.decisao(OSASCO, subitens[0], "confirmar")
    semente.decisao(OSASCO, subitens[1], "rejeitar")
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Validado"
    with projeto.sql() as con:
        assert con.execute("SELECT situacao FROM municipio WHERE codigo_ibge = ?", (OSASCO,)).fetchone()[0] == "Validado"


def test_s06_coleta_parcial_e_fonte_inativa(semente):
    projeto = semente.projeto
    coletar(semente, OSASCO)
    semente.fonte(OSASCO, "https://exemplo.test/outra")
    semente.fonte(BARUERI, ativa=0)
    ok(projeto)
    assert situacao(projeto, OSASCO) == "Fontes mapeadas"
    assert situacao(projeto, BARUERI) == "A mapear"
    assert indicador(projeto, "Municípios com legislação coletada") == "0"


def test_s07_evidencia_que_nao_esta_no_trecho_nao_conta(semente):
    projeto = semente.projeto
    trecho = coletar(semente, OSASCO)
    execucao = semente.execucao()
    a, b = semente.subitens()[:2]
    semente.achados(OSASCO, execucao, trecho, [a])
    semente.achados(OSASCO, execucao, trecho, [b], evidencia="alíquota de 5% inventada")
    semente.achados(OSASCO, semente.execucao(tecnicas="nivel-1"), trecho, [a])
    ok(projeto)
    assert indicador(projeto, "Pares com achado e evidência válida") == "1"


def test_s08_vale_a_ultima_decisao(semente):
    projeto = semente.projeto
    a, b, c = semente.subitens()[:3]
    semente.decisao(OSASCO, a, "adiar")
    semente.decisao(OSASCO, a, "corrigir")
    semente.decisao(OSASCO, b, "confirmar")
    semente.decisao(OSASCO, b, "adiar")
    semente.decisao(OSASCO, c, "rejeitar")
    ok(projeto)
    assert indicador(projeto, "Pares validados na tela") == "1"


def test_s09_s12_c18_matriz_conta_so_execucao_completa_e_pares_com_milhar(semente):
    projeto = semente.projeto
    with projeto.sql() as con:
        con.execute(
            "INSERT INTO codigo_nacional SELECT subitem_lc116 || '.' || n, subitem_lc116, descricao "
            "FROM servico, (SELECT '01' AS n UNION SELECT '02')"
        )
        codigos = [r[0] for r in con.execute("SELECT codigo_ibge FROM municipio")]
        con.execute(
            "INSERT INTO nfse_aliquota (codigo_ibge, codigo_nacional, aliquota, extraido_em, origem) "
            "SELECT codigo_ibge, codigo, NULL, '2026-01-01', 'extrato' FROM municipio, codigo_nacional "
            # C18: a Osasco falta um dos dois códigos do 1.01, então o par não conta
            "WHERE NOT (codigo_ibge = ? AND codigo = '1.01.02')",
            (OSASCO,),
        )
    trecho = coletar(semente, OSASCO)
    base, incompleta, ajustada = (
        semente.execucao(),
        semente.execucao(tecnicas="nivel-1"),
        semente.execucao(tecnicas="nivel-2", adaptador="abc"),
    )
    for codigo in codigos:
        semente.achados(codigo, base, trecho)
        semente.achados(codigo, ajustada, trecho)
    semente.achados(OSASCO, incompleta, trecho)
    ok(projeto)
    assert indicador(projeto, "Pares com alíquota nacional carregada ou ausência registrada") == "599"
    assert indicador(projeto, "Execuções da matriz de experimentos") == "1"
    assert indicador(projeto, "Execuções do eixo de treino") == "1"

    with projeto.sql() as con:
        con.execute(
            "CREATE TABLE exemplo_treino (id INTEGER PRIMARY KEY, codigo_ibge, subitem_lc116, origem, prompt, "
            "resposta, filtros, execucao_id)"
        )
        con.executemany("INSERT INTO exemplo_treino (origem) VALUES (?)", [("prata",)] * 1000 + [("negativo",)])
    ok(projeto)
    assert indicador(projeto, "Exemplos de treino prata aprovados nos filtros") == "1.000"


def test_s10_sem_bloco_marcado_nao_grava(semente):
    projeto = semente.projeto
    coletar(semente, OSASCO)
    texto = projeto.spec.read_text(encoding="utf-8").replace("<!-- painel:indicadores -->", "")
    projeto.spec.write_text(texto, encoding="utf-8", newline="\n")
    antes = projeto.spec.read_bytes()
    r = status(projeto)
    assert r.returncode == 1 and "painel:indicadores" in r.stderr
    assert projeto.spec.read_bytes() == antes


def test_s11_municipio_fora_do_banco_e_preservado(semente):
    projeto = semente.projeto
    extra = "| 9999999 | Fictícia | SP | Capital | Coletado | |\n"
    texto = projeto.spec.read_text(encoding="utf-8").replace("| 1200401 |", extra + "| 1200401 |", 1)
    projeto.spec.write_text(texto, encoding="utf-8", newline="\n")
    r = ok(projeto)
    assert "9999999" in r.stderr
    assert situacao(projeto, 9999999) == "Coletado"


def test_s14_celula_reconferida_conta_uma_vez(semente):
    projeto = semente.projeto
    trecho = coletar(semente, OSASCO)
    with projeto.sql() as con:
        codigos = [r[0] for r in con.execute("SELECT codigo_ibge FROM municipio")]
    for tecnicas in ("nível 2: grade", "nível 2: grade; conferência tolerante", "nível 3: grade"):
        execucao = semente.execucao(tecnicas=tecnicas)
        for codigo in codigos:
            semente.achados(codigo, execucao, trecho)
    ok(projeto)
    assert indicador(projeto, "Execuções da matriz de experimentos") == "2"
