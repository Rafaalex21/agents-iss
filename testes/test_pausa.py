"""F5 · Pausa e retomada (RNF-03, T-22): modos P01 a P07 de MODOS_DE_FALHA.md.

O modelo é o llama-swap falso do conftest. A pausa é pedida de dentro de uma resposta do modelo, como quem roda
`agents-iss pausar` noutro terminal enquanto um par está em curso.
"""

import time

import yaml
from conftest import resposta
from test_agente import RIO_BRANCO, achados, extrair, par  # noqa: F401

SUBITENS = ("1.01", "1.02", "1.05")


def pedido_de_pausa(p):
    return p.banco.parent / "PAUSAR"


def pausa_no_meio(p):
    """Resposta do modelo que, antes de sair, pede a pausa: o par em curso precisa terminar e ser gravado."""

    def responder(corpo):
        r = p.rodar("pausar")
        assert r.returncode == 0, r.stderr
        return resposta()

    return responder


def matriz(p, *celulas, subitens=SUBITENS):
    args = ["matriz", "--municipio", str(RIO_BRANCO), "--espera", "0"]
    for s in subitens:
        args += ["--subitem", s]
    for c in celulas:
        args += ["--celula", c]
    return p.rodar(*args)


def execucoes(p) -> list[tuple]:
    with p.sql() as con:
        return con.execute(
            "SELECT e.id, e.modelo, substr(e.tecnicas, 1, 7), COUNT(a.id), COUNT(DISTINCT a.subitem_lc116) "
            "FROM execucao e LEFT JOIN achado a ON a.execucao_id = e.id GROUP BY e.id ORDER BY e.id"
        ).fetchall()


def test_p01_pausa_entre_pares(par, llama):
    llama.respostas += [resposta(), pausa_no_meio(par.projeto)]
    r = extrair(par.projeto, subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    assert [a["subitem_lc116"] for a in achados(par.projeto)] == ["1.01", "1.02"]
    assert "pausada" in r.stdout and "--continuar 1" in r.stdout
    assert len(llama.de("/v1/chat/completions")) == 2
    r = extrair(par.projeto, "--continuar", "1", subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    assert sorted(a["subitem_lc116"] for a in achados(par.projeto)) == list(SUBITENS)


def test_p01_matriz_pausa_e_retoma(par, llama):
    llama.respostas += [resposta(), pausa_no_meio(par.projeto)]
    r = matriz(par.projeto, "qwen3-4b:0", "qwen3-4b:1")
    assert r.returncode == 0, r.stderr
    assert "pausada" in r.stdout and "agents-iss matriz" in r.stdout
    assert execucoes(par.projeto) == [(1, "Qwen3-4B-Q4_K_M.gguf", "nível 0", 2, 2)]
    r = matriz(par.projeto, "qwen3-4b:0", "qwen3-4b:1")
    assert r.returncode == 0, r.stderr
    assert execucoes(par.projeto) == [
        (1, "Qwen3-4B-Q4_K_M.gguf", "nível 0", 3, 3),
        (2, "Qwen3-4B-Q4_K_M.gguf", "nível 1", 3, 3),
    ]
    assert len(llama.de("/v1/chat/completions")) == 6


def test_p02_pausa_descarrega_os_modelos(par, llama):
    llama.respostas += [pausa_no_meio(par.projeto)]
    assert extrair(par.projeto, subitens=SUBITENS).returncode == 0
    assert len(llama.de("/unload")) == 1


def test_p02_descarga_que_falha_e_so_aviso(par, llama):
    llama.falhar["/unload"] = (500, '{"error": "falha simulada"}')
    llama.respostas += [pausa_no_meio(par.projeto)]
    r = extrair(par.projeto, subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    assert "descarregar" in r.stderr
    assert len(achados(par.projeto)) == 1


def test_p02_sem_pausa_nao_descarrega(par, llama):
    assert extrair(par.projeto, subitens=SUBITENS).returncode == 0
    assert llama.de("/unload") == []


def test_p03_matriz_pula_o_que_esta_feito_e_continua_o_incompleto(par, llama):
    assert extrair(par.projeto, "--nivel", "2", subitens=SUBITENS).returncode == 0
    llama.falhar_depois["/v1/chat/completions"] = 1
    assert extrair(par.projeto, "--nivel", "1", subitens=SUBITENS, modelo="qwen3-4b").returncode == 1
    del llama.falhar_depois["/v1/chat/completions"]
    antes = len(llama.de("/v1/chat/completions"))
    r = matriz(par.projeto, "qwen3-14b:2", "qwen3-4b:1", "qwen3-4b:0")
    assert r.returncode == 0, r.stderr
    assert len(llama.de("/v1/chat/completions")) - antes == 2 + 3
    assert execucoes(par.projeto) == [
        (1, "Qwen3-14B-Q4_K_M.gguf", "nível 2", 3, 3),
        (2, "Qwen3-4B-Q4_K_M.gguf", "nível 1", 3, 3),
        (3, "Qwen3-4B-Q4_K_M.gguf", "nível 0", 3, 3),
    ]
    assert "execução 1 já completa" in r.stdout
    assert "continua a execução 2" in r.stdout
    # tudo feito: rodar de novo não pede nada ao modelo
    antes = len(llama.de("/v1/chat/completions"))
    assert matriz(par.projeto, "qwen3-14b:2", "qwen3-4b:1", "qwen3-4b:0").returncode == 0
    assert len(llama.de("/v1/chat/completions")) == antes


def test_p03_matriz_nao_mistura_configuracoes(par, llama):
    """Execução com outras técnicas (outra configuração) não é continuada nem conta como feita."""
    assert extrair(par.projeto, "--nivel", "2", subitens=SUBITENS).returncode == 0
    config = par.projeto.ler_yaml("modelos.yaml")
    config["busca"]["candidatos"] = 4
    par.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    assert matriz(par.projeto, "qwen3-14b:2").returncode == 0
    assert [e[0] for e in execucoes(par.projeto)] == [1, 2]


def com_adaptador(projeto):
    config = projeto.ler_yaml("modelos.yaml")
    config["modelos"]["qwen3-14b-lora"] = {**config["modelos"]["qwen3-14b"], "adaptador": "lora.gguf", "adaptador_sha256": "ab" * 32}
    projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))


def test_z04_execucao_com_adaptador_fica_a_parte(par, llama):
    com_adaptador(par.projeto)
    assert extrair(par.projeto, "--nivel", "2", subitens=SUBITENS, modelo="qwen3-14b-lora").returncode == 0
    with par.projeto.sql() as con:
        assert con.execute("SELECT adaptador_sha256 FROM execucao").fetchall() == [("ab" * 32,)]
    r = matriz(par.projeto, "qwen3-14b:2", "qwen3-14b-lora:2")
    assert r.returncode == 0, r.stderr
    assert [e[0] for e in execucoes(par.projeto)] == [1, 2]
    with par.projeto.sql() as con:
        assert con.execute("SELECT adaptador_sha256 FROM execucao WHERE id = 2").fetchone() == (None,)
    assert "execução 1 já completa" in r.stdout
    r = extrair(par.projeto, "--nivel", "2", "--continuar", "1", subitens=SUBITENS)
    assert r.returncode == 1 and "adaptador" in r.stderr


def test_z04_adaptador_sem_sha256(par, llama):
    config = par.projeto.ler_yaml("modelos.yaml")
    config["modelos"]["qwen3-14b"]["adaptador"] = "lora.gguf"
    par.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    r = extrair(par.projeto, subitens=SUBITENS)
    assert r.returncode == 1 and "adaptador_sha256" in r.stderr


def test_p03_matriz_usa_as_celulas_do_config(par, llama):
    config = par.projeto.ler_yaml("modelos.yaml")
    config["matriz"] = ["qwen3-4b:1"]
    par.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    assert matriz(par.projeto).returncode == 0
    assert execucoes(par.projeto) == [(1, "Qwen3-4B-Q4_K_M.gguf", "nível 1", 3, 3)]


def test_p04_pedido_antigo_nao_para_a_rodada(par, llama):
    assert par.projeto.rodar("pausar").returncode == 0
    assert pedido_de_pausa(par.projeto).exists()
    r = extrair(par.projeto, subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    assert len(achados(par.projeto)) == 3
    assert not pedido_de_pausa(par.projeto).exists()
    assert par.projeto.rodar("pausar").returncode == 0
    assert matriz(par.projeto, "qwen3-4b:1").returncode == 0
    assert execucoes(par.projeto)[-1][3] == 3


def test_p05_processo_morto_no_meio_do_par(par, llama):
    llama.respostas += [resposta(), "lento"]
    args = ["extrair", "--modelo", "qwen3-14b", "--municipio", str(RIO_BRANCO)]
    for s in SUBITENS:
        args += ["--subitem", s]
    processo = par.projeto.iniciar(*args)
    try:
        limite = time.monotonic() + 30
        while len(llama.de("/v1/chat/completions")) < 2:
            assert time.monotonic() < limite, "o segundo par não chegou ao modelo"
            assert processo.poll() is None, "o processo saiu antes da hora"
            time.sleep(0.05)
    finally:
        processo.kill()
        processo.wait(timeout=30)
    assert [a["subitem_lc116"] for a in achados(par.projeto)] == ["1.01"]
    r = extrair(par.projeto, "--continuar", "1", subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    feitos = achados(par.projeto)
    assert sorted(a["subitem_lc116"] for a in feitos) == list(SUBITENS)
    assert {a["execucao_id"] for a in feitos} == {1}


def test_p06_matriz_com_celula_invalida(par, llama):
    for celula in ("qwen3-99b:2", "qwen3-4b:7", "qwen3-4b"):
        r = matriz(par.projeto, "qwen3-4b:1", celula)
        assert r.returncode in (1, 2), celula
        assert celula in r.stderr
    assert execucoes(par.projeto) == []
    assert llama.de("/v1/chat/completions") == []


def test_p06_matriz_sem_celulas(par, llama):
    config = par.projeto.ler_yaml("modelos.yaml")
    config.pop("matriz", None)
    par.projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True))
    r = matriz(par.projeto)
    assert r.returncode == 1
    assert "matriz" in r.stderr and "--celula" in r.stderr
    assert execucoes(par.projeto) == []


def test_p07_uma_extracao_por_vez(par, llama):
    llama.respostas += ["lento"]
    args = ["extrair", "--modelo", "qwen3-14b", "--municipio", str(RIO_BRANCO)]
    for s in SUBITENS:
        args += ["--subitem", s]
    processo = par.projeto.iniciar(*args)
    try:
        limite = time.monotonic() + 30
        while not llama.de("/v1/chat/completions"):
            assert time.monotonic() < limite, "o primeiro par não chegou ao modelo"
            time.sleep(0.05)
        r = extrair(par.projeto, subitens=SUBITENS)
        assert r.returncode == 1
        assert "já há uma extração rodando" in r.stderr and "extrair" in r.stderr
        r = matriz(par.projeto, "qwen3-4b:1")
        assert r.returncode == 1 and "já há uma extração rodando" in r.stderr
        assert [e[0] for e in execucoes(par.projeto)] == [1]
    finally:
        processo.kill()
        processo.wait(timeout=30)
    # o processo morreu: a trava foi junto
    r = extrair(par.projeto, "--continuar", "1", subitens=SUBITENS)
    assert r.returncode == 0, r.stderr
    assert sorted(a["subitem_lc116"] for a in achados(par.projeto)) == list(SUBITENS)
