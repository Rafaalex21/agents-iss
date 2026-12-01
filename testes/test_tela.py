"""F4 · Tela de validação (RF-13, RF-14, RF-15): modos U01 a U11 de MODOS_DE_FALHA.md.

A tela roda como o usuário a roda (`agents-iss tela`) e é aberta no Microsoft Edge. Cada teste guarda o
trace e uma captura em test-results/tela/<teste>.
"""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager

import pytest
from playwright.sync_api import expect, sync_playwright
from test_conciliador import MACAPA, RIO_BRANCO, Cenario

from conftest import RAIZ

NA_FILA = 64  # 4 pares que divergem de algum jeito + 10% dos 596 que conferem


@contextmanager
def tela(projeto):
    processo = subprocess.Popen(
        [sys.executable, "-m", "agents_iss.cli", "tela", "--porta", "0"],
        cwd=projeto.pasta,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    try:
        linha = processo.stdout.readline()
        endereco = re.search(r"http://127\.0\.0\.1:\d+", linha)
        assert endereco, linha + processo.stderr.read()
        yield endereco.group(0)
    finally:
        processo.terminate()
        processo.wait(timeout=10)


@contextmanager
def navegador(request, base):
    artefatos = RAIZ / "test-results" / "tela" / request.node.name
    artefatos.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        edge = p.chromium.launch(channel="msedge")
        contexto = edge.new_context(viewport={"width": 1366, "height": 900})
        # nada sai da máquina: qualquer pedido para fora da tela é bloqueado
        contexto.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
        contexto.tracing.start(screenshots=True, snapshots=True)
        pagina = contexto.new_page()
        erros = []
        pagina.on("pageerror", lambda e: erros.append(str(e)))
        try:
            pagina.goto(base)
            yield pagina
            assert erros == []
        finally:
            pagina.screenshot(path=artefatos / "final.png", full_page=True)
            contexto.tracing.stop(path=artefatos / "trace.zip")
            edge.close()


@pytest.fixture
def fila(semente):
    """Quatro pares na fila além da amostra de CONFERE: um de cada situação."""
    c = Cenario(semente)
    c.lei("1.05", 3.0)  # DIVERGE
    c.lei("1.06", 1.0)
    c.nfse("1.06.01", 1.0)  # FORA_DA_FAIXA
    c.lei("1.05", 5.0, codigo=MACAPA)
    c.nfse("1.05.01", None, codigo=MACAPA)  # AUSENTE_NA_BASE
    c.lei("1.07", None, "não encontrou")  # SEM_EVIDENCIA
    c.conciliar()
    return c


def fila_de(pagina):
    return pagina.get_by_role("complementary", name="Fila de pares").get_by_role("listitem")


def titulo(pagina):
    return pagina.get_by_role("heading", level=1)


def validacoes(c):
    with c.projeto.sql() as con:
        return con.execute(
            "SELECT codigo_ibge, subitem_lc116, decisao, aliquota_final, base_legal_final, nota, validado_em "
            "FROM validacao ORDER BY id"
        ).fetchall()


def test_u01_sem_conciliacao(request, com_banco):
    with tela(com_banco) as base, navegador(request, base) as pagina:
        expect(pagina.get_by_text("agents-iss conciliar")).to_be_visible()


def test_u02_fila_na_ordem_da_prioridade_e_setas(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        itens = fila_de(pagina)
        expect(itens).to_have_count(NA_FILA)
        for posicao, (texto, situacao) in enumerate(
            [("Rio Branco/AC", "Diverge"), ("Rio Branco/AC", "Fora da faixa"), ("Macapá/AP", "Ausente na base"),
             ("Rio Branco/AC", "Sem evidência")]
        ):  # fmt: skip
            expect(itens.nth(posicao)).to_contain_text(texto)
            expect(itens.nth(posicao)).to_contain_text(situacao)
        expect(itens.nth(4)).to_contain_text("Confere")
        expect(titulo(pagina)).to_contain_text("1.05")
        pagina.keyboard.press("ArrowDown")
        expect(titulo(pagina)).to_contain_text("1.06")
        pagina.keyboard.press("ArrowRight")
        expect(titulo(pagina)).to_contain_text("Macapá/AP")
        pagina.keyboard.press("ArrowUp")
        expect(titulo(pagina)).to_contain_text("1.06")


def test_u03_filtros_combinam(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        pagina.get_by_role("button", name="Diverge", exact=True).click()
        expect(fila_de(pagina)).to_have_count(1)
        pagina.get_by_label("Município").select_option(label="Macapá/AP")
        expect(fila_de(pagina)).to_have_count(0)
        expect(pagina.get_by_text("Nenhum par na fila com esses filtros")).to_be_visible()
        pagina.get_by_role("button", name="Ausente na base", exact=True).click()
        expect(fila_de(pagina)).to_have_count(1)
        pagina.get_by_label("Serviço").select_option(label="1.01")
        expect(fila_de(pagina)).to_have_count(0)
        pagina.get_by_label("Serviço").select_option(label="1.05")
        expect(fila_de(pagina)).to_have_count(1)
        expect(titulo(pagina)).to_contain_text("Macapá/AP")


def test_u04_evidencia_no_entorno_e_texto_escapado(request, fila):
    texto = "Art. 7º <img src=x onerror=alert(1)> Antes. A alíquota é de 2% para o subitem. Depois <b>fim</b>."
    with fila.projeto.sql() as con:
        con.execute("UPDATE trecho SET texto = ? WHERE id = ?", (texto, fila.trecho))
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        lei = pagina.get_by_role("region", name="Lei municipal")
        expect(lei.locator("mark")).to_have_text("A alíquota é de 2% para o subitem.")
        expect(lei.locator("blockquote")).to_contain_text("<img src=x onerror=alert(1)> Antes.")
        expect(lei.locator("blockquote")).to_contain_text("Depois <b>fim</b>.")
        assert pagina.locator("main img, main b").count() == 0
        expect(lei).to_contain_text("3,00%")
        expect(pagina.get_by_role("region", name="Cadastro nacional")).to_contain_text("5,00%")


def test_u05_links_da_fonte_e_da_fotografia(request, fila):
    foto = fila.projeto.pasta / "dados" / "fotografias" / str(RIO_BRANCO) / "lei.html"
    foto.parent.mkdir(parents=True)
    foto.write_text("<p>lei fotografada</p>", encoding="utf-8")
    with fila.projeto.sql() as con:
        documento = con.execute("SELECT documento_id FROM trecho WHERE id = ?", (fila.trecho,)).fetchone()[0]
        con.execute(
            "UPDATE documento SET caminho_local = ?, url = 'https://exemplo.test/lei-oficial' WHERE id = ?",
            (f"dados/fotografias/{RIO_BRANCO}/lei.html", documento),
        )
        intruso = con.execute(
            "INSERT INTO documento (fonte_id, url, coletado_em, sha256, caminho_local) "
            "SELECT fonte_id, url, coletado_em, sha256, '../SPEC.md' FROM documento WHERE id = ?",
            (documento,),
        ).lastrowid
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        expect(pagina.get_by_role("link", name="Fonte oficial")).to_have_attribute(
            "href", "https://exemplo.test/lei-oficial"
        )
        foto_link = pagina.get_by_role("link", name=re.compile("^Fotografia de"))
        resposta = pagina.request.get(base + foto_link.get_attribute("href"))
        assert resposta.status == 200 and "lei fotografada" in resposta.text()
        assert pagina.request.get(f"{base}/fotografia/{intruso}").status == 404
        assert pagina.request.get(f"{base}/fotografia/99999").status == 404
        assert pagina.request.get(f"{base}/fotografia/..%2F..%2FSPEC.md").status == 404


def test_u06_cada_decisao_e_uma_linha_nova(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        pagina.keyboard.press("c")
        expect(pagina.get_by_role("status")).to_contain_text("Confirmado")
        expect(titulo(pagina)).to_contain_text("1.06")
        pagina.keyboard.press("ArrowUp")
        pagina.keyboard.press("x")
        expect(pagina.get_by_role("status")).to_contain_text("Rejeitado")
        pagina.keyboard.press("ArrowUp")
        historico = pagina.get_by_role("region", name="Histórico do par").get_by_role("listitem")
        expect(historico).to_have_count(2)
        expect(historico.first).to_contain_text("Rejeitado")
    linhas = validacoes(fila)
    assert [(c, s, d, a) for c, s, d, a, *_ in linhas] == [
        (RIO_BRANCO, "1.05", "confirmar", 3.0),
        (RIO_BRANCO, "1.05", "rejeitar", None),
    ]
    assert all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d.*", v[-1]) for v in linhas)


def test_u07_correcao_validada(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        pagina.keyboard.press("r")
        valor, base_legal = pagina.get_by_label("Alíquota correta (%)"), pagina.get_by_label("Base legal")
        gravar = pagina.get_by_role("button", name="Gravar correção")
        for errado in ("", "abc", "150", "-1"):
            valor.fill(errado)
            base_legal.fill("Lei 1, art. 2")
            gravar.click()
            expect(pagina.get_by_role("alert")).to_be_visible()
        valor.fill("4,5")
        base_legal.fill("")
        gravar.click()
        expect(pagina.get_by_role("alert")).to_contain_text("base legal")
        assert validacoes(fila) == []
        base_legal.fill("Lei Complementar 9, art. 12")
        gravar.click()
        expect(pagina.get_by_role("status")).to_contain_text("Corrigido")

        for _ in range(2):  # da 1.06 até o par sem evidência
            pagina.keyboard.press("ArrowDown")
        expect(titulo(pagina)).to_contain_text("1.07")
        pagina.get_by_role("button", name="Confirmar a lei").click()
        expect(pagina.get_by_role("alert")).to_contain_text("não tem alíquota da lei")
    assert [(d, a, b) for _, _, d, a, b, *_ in validacoes(fila)] == [
        ("corrigir", 4.5, "Lei Complementar 9, art. 12")
    ]


def test_u08_atalho_nao_dispara_no_campo_de_nota(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        nota = pagina.get_by_label("Nota (opcional)")
        nota.click()
        pagina.keyboard.type("conferi a tabela, rejeito o anexo")
        assert validacoes(fila) == []
        pagina.get_by_role("button", name="Confirmar a lei").click()
        expect(pagina.get_by_role("status")).to_contain_text("Confirmado")
    assert validacoes(fila)[0][5] == "conferi a tabela, rejeito o anexo"


def pedir(base, caminho, corpo=None, **cabecalhos):
    dados = None if corpo is None else json.dumps(corpo).encode()
    pedido = urllib.request.Request(base + caminho, data=dados, headers=cabecalhos)
    try:
        with urllib.request.urlopen(pedido, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_u09_decisao_fora_da_fila(fila):
    with fila.projeto.sql() as con:
        fora = con.execute(
            "SELECT codigo_ibge, subitem_lc116 FROM conciliacao WHERE prioridade IS NULL LIMIT 1"
        ).fetchone()
    json_ = {"Content-Type": "application/json"}
    with tela(fila.projeto) as base:
        assert pedir(base, "/api/decisao", {"codigo": fora[0], "subitem": fora[1], "decisao": "rejeitar"}, **json_) == 409
        assert pedir(base, "/api/decisao", {"codigo": 1, "subitem": "1.05", "decisao": "rejeitar"}, **json_) == 404
        assert pedir(base, "/api/decisao", {"codigo": RIO_BRANCO, "subitem": "1.05", "decisao": "apagar"}, **json_) == 400
    assert validacoes(fila) == []


def test_u10_so_a_propria_maquina_e_a_propria_pagina(fila):
    par = {"codigo": RIO_BRANCO, "subitem": "1.05", "decisao": "rejeitar"}
    with tela(fila.projeto) as base:
        assert pedir(base, "/api/fila") == 200
        assert pedir(base, "/api/fila", Host="ataque.test") == 403
        assert pedir(base, "/api/decisao", par, **{"Content-Type": "text/plain"}) == 415
        assert pedir(base, "/api/decisao", par, **{"Content-Type": "application/json", "Origin": "http://ataque.test"}) == 403
    assert validacoes(fila) == []


def test_u11_adiar_nao_conta_e_par_decidido_fica_na_fila(request, fila):
    with tela(fila.projeto) as base, navegador(request, base) as pagina:
        progresso = pagina.get_by_text(re.compile(r"\d+ de \d+ decididos"))
        expect(progresso).to_have_text(f"0 de {NA_FILA} decididos")
        pagina.keyboard.press("a")
        expect(pagina.get_by_role("status")).to_contain_text("Adiado")
        expect(progresso).to_have_text(f"0 de {NA_FILA} decididos")
        pagina.keyboard.press("ArrowUp")
        pagina.keyboard.press("c")
        expect(progresso).to_have_text(f"1 de {NA_FILA} decididos")
        expect(fila_de(pagina)).to_have_count(NA_FILA)
        expect(fila_de(pagina).first).to_contain_text("Confirmado")
