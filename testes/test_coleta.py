"""Coletor (T-11, RF-03 e RF-04). Cada teste cobre um item de MODOS_DE_FALHA.md.

Um servidor local faz o papel dos sites das prefeituras e anota quando e como foi chamado.
"""

import hashlib
import ssl
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from conftest import certificado

OSASCO = 3534401
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
PDF_NOVO = b"%PDF-1.4\n% revisado\n%%EOF\n"
HTML = b"<!DOCTYPE html><html><body><p>Art. 1 A aliquota e de 2%.</p></body></html>"
DOC = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(1024)
PNG = bytes.fromhex("89504e470d0a1a0a") + bytes(64)


@dataclass
class Rota:
    corpo: bytes = PDF
    status: int = 200
    cabecalhos: dict = field(default_factory=dict)
    anunciado: int | None = None  # Content-Length mentiroso
    sem_tamanho: bool = False
    atraso: float = 0


class Site:
    def __init__(self, projeto):
        self.projeto = projeto
        self.rotas: dict[str, Rota] = {}
        self.pedidos: list[tuple[float, str, str]] = []
        self.url = ""

    @property
    def caminhos(self) -> list[str]:
        return [p[1] for p in self.pedidos]

    def configurar(self, intervalo=0.05, limite=5, espera=10):
        self.projeto.gravar(
            "coleta.yaml",
            f"intervalo_segundos: {intervalo}\ntempo_limite_segundos: {espera}\ntamanho_maximo_mb: {limite}\n",
        )

    def fontes(self, *caminhos: str, base: str | None = None, extra: str = ""):
        """Registro com um município e uma fonte por caminho; cria o banco."""
        itens = "".join(f"      - tipo: lei\n        url: {base or self.url}{c}\n" for c in caminhos)
        self.projeto.gravar(
            "municipios.yaml",
            f"municipios:\n  - codigo_ibge: {OSASCO}\n    nome: Osasco\n    uf: SP\n    grupo: Polo\n"
            f"    fontes:\n{itens}{extra}",
        )
        r = self.projeto.rodar("banco", "criar")
        assert r.returncode == 0, r.stderr

    def coletar(self, *args: str):
        return self.projeto.rodar("coletar", *args)

    def documentos(self) -> list[dict]:
        with self.projeto.sql() as con:
            linhas = con.execute(
                "SELECT f.url, d.url, d.coletado_em, d.sha256, d.tipo_mime, d.caminho_local "
                "FROM documento d JOIN fonte f ON f.id = d.fonte_id ORDER BY d.id"
            ).fetchall()
        campos = ("fonte", "url", "coletado_em", "sha256", "tipo_mime", "caminho_local")
        return [dict(zip(campos, linha)) for linha in linhas]

    def pendencias(self) -> dict[str, str | None]:
        with self.projeto.sql() as con:
            return {u.removeprefix(self.url): p for u, p in con.execute("SELECT url, pendencia FROM fonte")}

    def fotografias(self) -> list[Path]:
        pasta = self.projeto.pasta / "dados" / "fotografias"
        return sorted(p for p in pasta.rglob("*") if p.is_file()) if pasta.exists() else []


def servidor_de(site: Site, contexto: ssl.SSLContext | None = None) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            site.pedidos.append((time.monotonic(), self.path, self.headers.get("User-Agent")))
            rota = site.rotas.get(self.path)
            if rota is None:
                self.send_error(404)
                return
            time.sleep(rota.atraso)
            self.send_response(rota.status)
            for nome, valor in rota.cabecalhos.items():
                self.send_header(nome, valor)
            if not rota.sem_tamanho:
                self.send_header("Content-Length", str(rota.anunciado or len(rota.corpo)))
            self.end_headers()
            self.wfile.write(rota.corpo)

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if contexto:
        servidor.socket = contexto.wrap_socket(servidor.socket, server_side=True)
    servidor.handle_error = lambda *args: None
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


@pytest.fixture
def site(projeto, monkeypatch):
    for variavel in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "SSL_CERT_FILE"):
        monkeypatch.delenv(variavel, raising=False)
    falso = Site(projeto)
    servidor = servidor_de(falso)
    falso.url = f"http://127.0.0.1:{servidor.server_address[1]}"
    falso.configurar()
    yield falso
    servidor.shutdown()
    servidor.server_close()


def nada_gravado(site):
    assert site.documentos() == []
    assert site.fotografias() == []


# ---------- o caminho que dá certo ----------


def test_fotografia_com_url_data_e_hash(site):
    site.rotas = {"/lei.pdf": Rota(PDF), "/lei.html": Rota(HTML), "/lei.doc": Rota(DOC)}
    site.fontes("/lei.pdf", "/lei.html", "/lei.doc")
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    docs = site.documentos()
    assert [d["tipo_mime"] for d in docs] == ["application/pdf", "text/html", "application/msword"]
    for doc, corpo in zip(docs, (PDF, HTML, DOC)):
        assert doc["url"] == doc["fonte"]
        assert datetime.fromisoformat(doc["coletado_em"]).utcoffset() is not None
        assert doc["sha256"] == hashlib.sha256(corpo).hexdigest()
        assert doc["caminho_local"].startswith(f"dados/fotografias/{OSASCO}/")
        assert (site.projeto.pasta / doc["caminho_local"]).read_bytes() == corpo
    assert "3 novas" in r.stdout
    assert f"(application/pdf, {len(PDF)} bytes)" in r.stdout


# ---------- robots.txt e intervalo (RF-04) ----------


def test_k01_robots_proibe(site):
    site.rotas = {"/robots.txt": Rota(b"User-agent: *\nDisallow: /lei\n"), "/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    r = site.coletar()
    assert r.returncode == 1
    assert site.caminhos == ["/robots.txt"]
    assert "robots" in site.pendencias()["/lei.pdf"]
    nada_gravado(site)


def test_k01_regra_so_para_o_coletor(site):
    regras = b"User-agent: agents-iss\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    site.rotas = {"/robots.txt": Rota(regras), "/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert "/lei.pdf" not in site.caminhos


@pytest.mark.parametrize("robots", [Rota(b"", status=500), Rota(b"", status=503), Rota(PDF, atraso=3)])
def test_k02_robots_indisponivel_bloqueia(site, robots):
    site.configurar(espera=1)
    site.rotas = {"/robots.txt": robots, "/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert "/lei.pdf" not in site.caminhos
    assert "robots" in site.pendencias()["/lei.pdf"]
    nada_gravado(site)


@pytest.mark.parametrize("robots", [None, Rota(b"", status=403), Rota(HTML)])
def test_k03_sem_robots_libera(site, robots):
    site.rotas = {"/lei.pdf": Rota()} | ({"/robots.txt": robots} if robots else {})
    site.fontes("/lei.pdf")
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert len(site.documentos()) == 1


def test_k04_intervalo_entre_todos_os_pedidos_ao_dominio(site):
    site.configurar(intervalo=0.5)
    site.rotas = {
        "/a.pdf": Rota(status=302, cabecalhos={"Location": "/b.pdf"}, corpo=b""),
        "/b.pdf": Rota(),
        "/c.pdf": Rota(PDF_NOVO),
    }
    site.fontes("/a.pdf", "/c.pdf")
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert site.caminhos == ["/robots.txt", "/a.pdf", "/b.pdf", "/c.pdf"]
    horas = [p[0] for p in site.pedidos]
    assert min(b - a for a, b in zip(horas, horas[1:])) >= 0.45


def test_k05_crawl_delay_maior_vale(site):
    site.rotas = {"/robots.txt": Rota(b"User-agent: *\nCrawl-delay: 1\n"), "/a.pdf": Rota(), "/b.pdf": Rota()}
    site.fontes("/a.pdf", "/b.pdf")
    assert site.coletar().returncode == 0
    horas = [p[0] for p in site.pedidos]
    assert horas[2] - horas[1] >= 0.95


def test_k06_redirecionamento_para_caminho_proibido(site):
    site.rotas = {
        "/robots.txt": Rota(b"User-agent: *\nDisallow: /fechado/\n"),
        "/lei.pdf": Rota(status=301, cabecalhos={"Location": "/fechado/lei.pdf"}, corpo=b""),
        "/fechado/lei.pdf": Rota(),
    }
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert "/fechado/lei.pdf" not in site.caminhos
    assert "robots" in site.pendencias()["/lei.pdf"]


def test_k07_redirecionamento_em_laco(site):
    site.rotas = {"/lei.pdf": Rota(status=302, cabecalhos={"Location": "/lei.pdf"}, corpo=b"")}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert site.caminhos.count("/lei.pdf") <= 6
    assert "redirecionamento" in site.pendencias()["/lei.pdf"]


def test_k21_identificacao_em_todo_pedido(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    assert len(site.pedidos) == 2
    assert all(agente.startswith("agents-iss/") for _, _, agente in site.pedidos)


def test_k27_servidor_que_derruba_a_conexao_reaproveitada(site):
    class Impaciente(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        atendidos = 0

        def do_GET(self):
            if self.atendidos:  # segunda vez na mesma conexão: fecha sem responder
                self.close_connection = True
                return
            self.atendidos = 1
            corpo = PDF if self.path.endswith(".pdf") else b""
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Impaciente)
    servidor.handle_error = lambda *args: None
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{servidor.server_address[1]}"
        site.fontes("/lei.pdf", base=url)
        r = site.coletar()
        assert r.returncode == 0, r.stderr
        assert len(site.documentos()) == 1
    finally:
        servidor.shutdown()
        servidor.server_close()


# ---------- cache e fotografias imutáveis (RF-03) ----------


def test_k08_recoletar_sem_mudanca_nao_cria_documento(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    antes = site.documentos()
    r = site.coletar("--atualizar")
    assert r.returncode == 0, r.stderr
    assert "sem mudança" in r.stdout
    assert site.documentos() == antes and len(site.fotografias()) == 1


def test_k09_ja_coletada_nao_e_pedida(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    pedidos = len(site.pedidos)
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert len(site.pedidos) == pedidos
    assert "1 já coletada" in r.stdout


def test_k10_conteudo_novo_mantem_a_fotografia_antiga(site):
    site.rotas = {"/lei.pdf": Rota(PDF)}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    site.rotas["/lei.pdf"] = Rota(PDF_NOVO)
    assert site.coletar("--atualizar").returncode == 0
    primeiro, segundo = site.documentos()
    assert (site.projeto.pasta / primeiro["caminho_local"]).read_bytes() == PDF
    assert (site.projeto.pasta / segundo["caminho_local"]).read_bytes() == PDF_NOVO


def test_k11_fotografia_apagada_e_recuperada(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    caminho = site.projeto.pasta / site.documentos()[0]["caminho_local"]
    caminho.unlink()
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert caminho.read_bytes() == PDF and len(site.documentos()) == 1


def test_k11_fotografia_adulterada_nao_e_sobrescrita(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    caminho = site.projeto.pasta / site.documentos()[0]["caminho_local"]
    caminho.write_bytes(b"%PDF-1.4 mexido")
    r = site.coletar("--atualizar")
    assert r.returncode == 1
    assert "alterada" in site.pendencias()["/lei.pdf"]
    assert caminho.read_bytes() == b"%PDF-1.4 mexido"


# ---------- o que não pode ser gravado ----------


@pytest.mark.parametrize("status", [403, 404, 500])
def test_k12_erro_http_nao_para_as_outras(site, status):
    site.rotas = {"/ruim.pdf": Rota(status=status), "/boa.pdf": Rota()}
    site.fontes("/ruim.pdf", "/boa.pdf")
    r = site.coletar()
    assert r.returncode == 1
    assert [d["fonte"].removeprefix(site.url) for d in site.documentos()] == ["/boa.pdf"]
    assert str(status) in site.pendencias()["/ruim.pdf"]
    assert str(status) in r.stderr and "Traceback" not in r.stderr
    assert len(site.fotografias()) == 1


def test_k13_download_cortado(site):
    site.rotas = {"/lei.pdf": Rota(anunciado=len(PDF) + 500)}
    site.fontes("/lei.pdf")
    r = site.coletar()
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert "incompleto" in site.pendencias()["/lei.pdf"]
    nada_gravado(site)


@pytest.mark.parametrize(
    "caminho, cabecalhos",
    [("/lei.pdf", {}), ("/lei.DOC", {}), ("/baixar?id=1", {"Content-Type": "application/pdf"})],
)
def test_k14_pagina_no_lugar_do_arquivo(site, caminho, cabecalhos):
    site.rotas = {caminho: Rota(HTML, cabecalhos=cabecalhos)}
    site.fontes(caminho)
    assert site.coletar().returncode == 1
    assert "página" in site.pendencias()[caminho]
    nada_gravado(site)


def test_k14_pagina_do_word_salva_como_doc(site):
    pagina = b'<html xmlns:w="urn:schemas-microsoft-com:office:word"><body>Art. 1</body></html>'
    site.rotas = {"/lei.doc": Rota(pagina)}
    site.fontes("/lei.doc")
    assert site.coletar().returncode == 0
    assert site.documentos()[0]["tipo_mime"] == "text/html"


def test_k15_tipo_declarado_errado(site):
    site.rotas = {"/lei.pdf": Rota(PDF, cabecalhos={"Content-Type": "text/html; charset=utf-8"})}
    site.fontes("/lei.pdf")
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert site.documentos()[0]["tipo_mime"] == "application/pdf"


@pytest.mark.parametrize("corpo", [b"", PNG, b"texto solto sem marcacao"])
def test_k16_vazio_ou_nao_suportado(site, corpo):
    site.rotas = {"/lei": Rota(corpo)}
    site.fontes("/lei")
    assert site.coletar().returncode == 1
    assert site.pendencias()["/lei"]
    nada_gravado(site)


@pytest.mark.parametrize("sem_tamanho", [False, True])
def test_k17_maior_que_o_limite(site, sem_tamanho):
    site.configurar(limite=1)
    site.rotas = {"/lei.pdf": Rota(PDF + bytes(2_000_000), sem_tamanho=sem_tamanho)}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert "limite" in site.pendencias()["/lei.pdf"]
    nada_gravado(site)


def test_k18_certificado_invalido(site, tmp_path):
    pasta = tmp_path / "certificados"
    pasta.mkdir()
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    contexto.load_cert_chain(*certificado(pasta, "127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"))
    seguro = Site(site.projeto)
    servidor = servidor_de(seguro, contexto)
    try:
        seguro.rotas = {"/lei.pdf": Rota()}
        url = f"https://127.0.0.1:{servidor.server_address[1]}"
        site.fontes("/lei.pdf", base=url)
        r = site.coletar()
        assert r.returncode == 1 and "Traceback" not in r.stderr
        assert "certificado" in site.pendencias()[f"{url}/lei.pdf"]
        assert seguro.pedidos == []
        nada_gravado(site)
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_k26_servidor_parado_estoura_o_tempo(site):
    site.configurar(espera=1)
    site.rotas = {"/lei.pdf": Rota(atraso=3)}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    assert "tempo" in site.pendencias()["/lei.pdf"]
    nada_gravado(site)


# ---------- Registro, configuração e banco ----------


def test_k19_fonte_inativa_nao_e_pedida(site):
    site.rotas = {"/lei.pdf": Rota(), "/morta.pdf": Rota()}
    inativa = f"      - tipo: lei\n        url: {site.url}/morta.pdf\n        ativa: false\n        motivo: saiu do ar\n"
    site.fontes("/lei.pdf", extra=inativa)
    r = site.coletar()
    assert r.returncode == 0, r.stderr
    assert "/morta.pdf" not in site.caminhos
    assert site.pendencias()["/morta.pdf"] == "saiu do ar"
    assert "1 inativa" in r.stdout


def test_k20_pendencia_some_quando_da_certo(site):
    site.rotas = {"/lei.pdf": Rota(status=500)}
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 1
    site.rotas["/lei.pdf"] = Rota()
    assert site.coletar().returncode == 0
    assert site.pendencias()["/lei.pdf"] is None


def test_k20_banco_criar_preserva_a_pendencia_e_limpa_o_motivo_antigo(site):
    site.rotas = {"/lei.pdf": Rota(status=500)}
    site.fontes("/lei.pdf")
    site.coletar()
    site.fontes("/lei.pdf")
    assert "500" in site.pendencias()["/lei.pdf"]
    site.fontes(extra=f"      - tipo: lei\n        url: {site.url}/lei.pdf\n        ativa: false\n        motivo: caiu\n")
    assert site.pendencias()["/lei.pdf"] == "caiu"
    site.fontes("/lei.pdf")
    assert site.pendencias()["/lei.pdf"] is None


@pytest.mark.parametrize(
    "texto, campo",
    [
        (None, None),
        ("intervalo_segundos: 0\n", "intervalo_segundos"),
        ("intervalo_segundos: -1\n", "intervalo_segundos"),
        ("intervalo_segundos: depressa\n", "intervalo_segundos"),
        ("intervalo_segundos: 5\nintervalo: 1\n", "intervalo"),
    ],
)
def test_k22_configuracao_invalida(site, texto, campo):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    if texto is None:
        (site.projeto.pasta / "config" / "coleta.yaml").unlink()
    else:
        site.projeto.gravar("coleta.yaml", texto)
    r = site.coletar()
    assert r.returncode == 1 and "coleta.yaml" in r.stderr and "Traceback" not in r.stderr
    if campo:
        assert campo in r.stderr
    assert site.pedidos == []


def test_k22_configuracao_do_repositorio_e_educada(projeto):
    config = projeto.ler_yaml("coleta.yaml")
    assert config["intervalo_segundos"] >= 3


def test_k23_sem_banco(projeto):
    r = projeto.rodar("coletar")
    assert r.returncode == 1 and "banco criar" in r.stderr
    assert not projeto.banco.exists()


def test_k24_filtro_por_municipio(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    r = site.coletar("--municipio", "9999999")
    assert r.returncode == 1 and "9999999" in r.stderr
    assert site.pedidos == []
    assert site.coletar("--municipio", str(OSASCO)).returncode == 0
    assert len(site.documentos()) == 1


def test_k25_banco_da_fase_anterior_pede_atualizacao(site):
    site.rotas = {"/lei.pdf": Rota()}
    site.fontes("/lei.pdf")
    with site.projeto.sql() as con:
        con.execute("ALTER TABLE fonte DROP COLUMN pendencia")
        con.execute("ALTER TABLE documento DROP COLUMN pendencia")
        con.execute("INSERT INTO codigo_nacional VALUES ('01.01.01', '1.01', 'x')")
    r = site.coletar()
    assert r.returncode == 1 and "banco criar" in r.stderr
    site.fontes("/lei.pdf")
    assert site.coletar().returncode == 0
    with site.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM codigo_nacional").fetchone()[0] == 1
