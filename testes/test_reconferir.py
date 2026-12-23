"""F5 · Reconferência (A29 a A37): modos E01 a E07 e A37 de MODOS_DE_FALHA.md.

As execuções "antigas" são feitas com o código atual e depois rebaixadas no banco: as técnicas perdem a conferência
tolerante e os achados que ela aceita voltam a `sem evidência`, como a conferência literal os gravou na matriz.
"""

import time

from conftest import resposta
from test_agente import EVIDENCIA, RIO_BRANCO, achados, encontrou, extrair, par  # noqa: F401

SUBITENS = ("1.01", "1.02", "1.05")


def rebaixar(p, execucao: int) -> None:
    """Deixa a execução como a conferência literal a deixou."""
    with p.sql() as con:
        con.execute(
            "UPDATE execucao SET tecnicas = substr(tecnicas, 1, instr(tecnicas, '; conferência tolerante') - 1) "
            "WHERE id = ?",
            (execucao,),
        )
        con.execute(
            "UPDATE achado SET situacao = 'sem evidência', motivo = 'evidência não está no trecho' "
            "WHERE execucao_id = ? AND motivo IS NOT NULL AND situacao = 'com evidência'",
            (execucao,),
        )


def antiga(p, llama, nivel="2", modelo="qwen3-14b") -> None:
    """Três pares: um aceito só pela conferência tolerante, um literal e um fora do esquema."""
    llama.respostas += [
        encontrou(p, evidencia=f"Trecho [{p.lei}]: {EVIDENCIA.upper()}"),
        encontrou(p),
        "não é JSON",
    ]
    r = extrair(p.projeto, "--nivel", nivel, subitens=SUBITENS, modelo=modelo)
    assert r.returncode == 0, r.stderr
    with p.projeto.sql() as con:
        (execucao,) = con.execute("SELECT MAX(id) FROM execucao").fetchone()
    rebaixar(p.projeto, execucao)


def execucoes(p) -> list[tuple]:
    with p.sql() as con:
        return con.execute("SELECT id, tecnicas, origem_id FROM execucao ORDER BY id").fetchall()


def foto(p, execucao: int) -> list[tuple]:
    with p.sql() as con:
        return con.execute("SELECT * FROM achado WHERE execucao_id = ? ORDER BY id", (execucao,)).fetchall()


def test_e01_cria_execucao_nova_sem_chamar_o_modelo(par, llama):
    antiga(par, llama)
    antes, pedidos = foto(par.projeto, 1), len(llama.de("/v1/chat/completions"))
    r = par.projeto.rodar("reconferir")
    assert r.returncode == 0, r.stderr
    assert len(llama.de("/v1/chat/completions")) == pedidos
    assert foto(par.projeto, 1) == antes
    (_, velha, _), (novo, tecnicas, origem) = execucoes(par.projeto)
    assert (novo, origem) == (2, 1)
    assert tecnicas == velha + "; conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem de um dígito lidos na lista, sem o número do parágrafo como alíquota e sem a regra geral onde o trecho dá alíquota própria"
    novos = [a for a in achados(par.projeto) if a["execucao_id"] == 2]
    assert [a["situacao"] for a in novos] == ["com evidência", "com evidência", "fora do esquema"]
    assert novos[0]["evidencia"] == EVIDENCIA and novos[0]["trecho_id"] == par.lei
    assert [a["resposta"] for a in novos] == [a[-2] for a in antes]
    assert [a["candidatos"] for a in novos] == [a[-1] for a in antes]
    assert "execução 1" in r.stdout and "execução 2" in r.stdout and "1 par mudou" in r.stdout


def test_e02_niveis_3_e_4_recusados(par, llama):
    llama.respostas += [encontrou(par)] * 9
    assert extrair(par.projeto, "--nivel", "3", subitens=SUBITENS).returncode == 0
    rebaixar(par.projeto, 1)
    r = par.projeto.rodar("reconferir", "--execucao", "1")
    assert r.returncode == 1
    assert "nível 3" in r.stderr and "agents-iss matriz" in r.stderr
    assert len(execucoes(par.projeto)) == 1


def test_e03_nao_duplica(par, llama):
    antiga(par, llama)
    assert par.projeto.rodar("reconferir").returncode == 0
    r = par.projeto.rodar("reconferir", "--execucao", "1")
    assert r.returncode == 0, r.stderr
    assert "já reconferida" in r.stdout and "execução 2" in r.stdout
    r = par.projeto.rodar("reconferir", "--execucao", "2")
    assert r.returncode == 0, r.stderr
    assert "já usa a conferência atual" in r.stdout
    assert len(execucoes(par.projeto)) == 2


def test_e04_falha_no_meio_nao_deixa_execucao_pela_metade(par, llama):
    antiga(par, llama)
    with par.projeto.sql() as con:  # o terceiro par aponta para um candidato que não existe mais
        con.execute(
            "UPDATE achado SET candidatos = '999999', resposta = ?, situacao = 'sem evidência' WHERE id = 3",
            (encontrou(par),),
        )
    r = par.projeto.rodar("reconferir")
    assert r.returncode == 1
    assert "999999" in r.stderr
    assert len(execucoes(par.projeto)) == 1
    assert len(achados(par.projeto)) == 3


def test_e05_respostas_nao_lidas_copiadas_como_estao(par, llama):
    antiga(par, llama)
    with par.projeto.sql() as con:
        con.execute("UPDATE achado SET motivo = 'pedido maior que o contexto', resposta = 'erro 400' WHERE id = 3")
    assert par.projeto.rodar("reconferir").returncode == 0
    velho, novo = (a for a in achados(par.projeto) if a["subitem_lc116"] == "1.05")
    assert (novo["situacao"], novo["motivo"], novo["resposta"]) == (
        velho["situacao"], velho["motivo"], velho["resposta"],
    )  # fmt: skip


def test_e06_sem_execucao_reconfere_niveis_0_a_2(par, llama):
    antiga(par, llama, nivel="1")
    llama.respostas += [encontrou(par)] * 9
    assert extrair(par.projeto, "--nivel", "3", subitens=SUBITENS).returncode == 0
    rebaixar(par.projeto, 2)
    antiga(par, llama, nivel="0")
    r = par.projeto.rodar("reconferir")
    assert r.returncode == 0, r.stderr
    assert [(e[0], e[2]) for e in execucoes(par.projeto)] == [(1, None), (2, None), (3, None), (4, 1), (5, 3)]
    assert "execução 2" in r.stdout and "nível 3" in r.stdout
    assert all(e[1].startswith(("nível 1", "nível 0")) for e in execucoes(par.projeto)[3:])


def test_e07_uma_por_vez(par, llama):
    antiga(par, llama)
    llama.respostas += ["lento"]
    args = ["extrair", "--modelo", "qwen3-14b", "--municipio", str(RIO_BRANCO), "--subitem", "1.01"]
    processo = par.projeto.iniciar(*args)
    try:
        limite = time.monotonic() + 30
        while len(llama.de("/v1/chat/completions")) < 4:
            assert time.monotonic() < limite, "o par não chegou ao modelo"
            time.sleep(0.05)
        r = par.projeto.rodar("reconferir")
        assert r.returncode == 1 and "já há uma extração rodando" in r.stderr
    finally:
        processo.kill()
        processo.wait(timeout=30)
    assert [e[0] for e in execucoes(par.projeto)] == [1, 2]


def test_a33_matriz_roda_a_antiga_e_pula_a_reconferida(par, llama):
    antiga(par, llama)
    args = ["matriz", "--municipio", str(RIO_BRANCO), "--espera", "0", "--celula", "qwen3-14b:2"]
    for s in SUBITENS:
        args += ["--subitem", s]
    assert par.projeto.rodar("reconferir").returncode == 0
    pedidos = len(llama.de("/v1/chat/completions"))
    r = par.projeto.rodar(*args)
    assert r.returncode == 0, r.stderr
    assert "execução 2 já completa" in r.stdout
    assert len(llama.de("/v1/chat/completions")) == pedidos
    rebaixar(par.projeto, 2)  # com a conferência antiga, a célula não conta como feita
    llama.respostas += [resposta()] * 3
    r = par.projeto.rodar(*args)
    assert r.returncode == 0, r.stderr
    assert len(llama.de("/v1/chat/completions")) == pedidos + 3
    assert len(execucoes(par.projeto)) == 3


def test_a37_reconferida_com_conferencia_anterior(par, llama):
    antiga(par, llama)
    with par.projeto.sql() as con:
        (velha,) = con.execute("SELECT tecnicas FROM execucao WHERE id = 1").fetchone()
        con.execute(
            "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, versao_spec, origem_id) "
            "SELECT iniciado_em, modelo, quantizacao, tecnicas || '; conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto', versao_spec, 1 FROM execucao WHERE id = 1"
        )
    r = par.projeto.rodar("reconferir")
    assert r.returncode == 0, r.stderr
    assert [(e[0], e[2]) for e in execucoes(par.projeto)] == [(1, None), (2, 1), (3, 1)]
    assert execucoes(par.projeto)[2][1] == velha + "; conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem de um dígito lidos na lista, sem o número do parágrafo como alíquota e sem a regra geral onde o trecho dá alíquota própria"
    r = par.projeto.rodar("reconferir", "--execucao", "2")
    assert r.returncode == 0, r.stderr
    assert execucoes(par.projeto)[3][1] == velha + "; conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem de um dígito lidos na lista, sem o número do parágrafo como alíquota e sem a regra geral onde o trecho dá alíquota própria"
