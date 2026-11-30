"""S13: o painel, aberto no navegador, mostra o que o comando de status gravou."""

import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import expect, sync_playwright

from conftest import RAIZ

OSASCO = 3534401


class Silencioso(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def test_painel_mostra_a_mudanca(semente):
    projeto = semente.projeto
    artefatos = RAIZ / "test-results" / "painel"
    artefatos.mkdir(parents=True, exist_ok=True)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Silencioso, directory=str(projeto.pasta)))
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{servidor.server_address[1]}"
    try:
        with sync_playwright() as p:
            navegador = p.chromium.launch(channel="msedge")
            contexto = navegador.new_context(viewport={"width": 1280, "height": 900})
            # fontes e bibliotecas externas ficam fora do teste
            contexto.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            contexto.tracing.start(screenshots=True, snapshots=True)
            pagina = contexto.new_page()
            erros = []
            pagina.on("pageerror", lambda e: erros.append(str(e)))
            try:
                coletados = pagina.locator("#indicadores .ind").filter(
                    has_text="Municípios com legislação coletada"
                )
                pagina.goto(f"{base}/painel.html")
                expect(coletados).to_contain_text("0 de 30")
                expect(pagina.get_by_role("img", name="Osasco: Coletado, ainda não")).to_be_visible()
                pagina.screenshot(path=artefatos / "antes.png", full_page=True)

                semente.trecho(semente.fonte(OSASCO))
                r = projeto.rodar("status")
                assert r.returncode == 0, r.stderr

                pagina.reload()
                expect(coletados).to_contain_text("1 de 30")
                expect(pagina.get_by_role("img", name="Osasco: Coletado, alcançado")).to_be_visible()
                expect(pagina.get_by_role("img", name="Osasco: Extraído, ainda não")).to_be_visible()
                pagina.screenshot(path=artefatos / "depois.png", full_page=True)
                assert erros == []
            finally:
                contexto.tracing.stop(path=artefatos / "trace.zip")
                navegador.close()
    finally:
        servidor.shutdown()
        servidor.server_close()
