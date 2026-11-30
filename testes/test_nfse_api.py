"""Adaptador da API de Parâmetros Municipais (RF-11). Cada teste cobre um item de MODOS_DE_FALHA.md.

O servidor local exige certificado do cliente, como a API real. Os certificados são gerados na hora
pelo openssl e descartados com a pasta do teste.
"""

import hashlib
import json
import shutil
import ssl
import subprocess
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

OSASCO = 3534401
SENHA = "segredo-de-teste"
VARIAVEIS = ("AGENTS_ISS_NFSE_CERTIFICADO", "AGENTS_ISS_NFSE_CHAVE", "AGENTS_ISS_NFSE_SENHA", "SSL_CERT_FILE")
MUNICIPIO = "municipios:\n  - codigo_ibge: 3534401\n    nome: Osasco\n    uf: SP\n    grupo: Polo de serviços\n"
CODIGOS = ["01.01.01", "01.02.01", "01.03.01", "01.03.02", "01.04.01", "01.05.01", "01.06.01"]


@pytest.fixture(autouse=True)
def ambiente_limpo(monkeypatch):
    for variavel in VARIAVEIS:
        monkeypatch.delenv(variavel, raising=False)


def certificado(pasta, nome: str, *extra: str, senha: str | None = None):
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl não encontrado")
    cert, chave = pasta / f"{nome}.crt", pasta / f"{nome}.key"
    protecao = ["-passout", f"pass:{senha}"] if senha else ["-nodes"]
    subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-days", "1", "-subj", f"/CN={nome}",
         "-keyout", str(chave), "-out", str(cert), *protecao, *extra],
        check=True,
        capture_output=True,
    )  # fmt: skip
    return cert, chave


@pytest.fixture
def api(projeto, tmp_path, monkeypatch):
    """API falsa em HTTPS com certificado de cliente obrigatório; banco com um município e sete códigos."""
    projeto.gravar("municipios.yaml", MUNICIPIO)
    assert projeto.rodar("banco", "criar").returncode == 0
    with projeto.sql() as con:
        con.executemany("INSERT INTO codigo_nacional VALUES (?, '1.01', 'x')", [(c,) for c in CODIGOS])

    certs = tmp_path / "certificados"
    certs.mkdir()
    do_servidor = certificado(certs, "127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1")
    do_cliente = certificado(certs, "cliente", senha=SENHA)

    class Falso:
        def __init__(self):
            self.pedidos = []
            self.status = 200
            self.corpo = b'{"aliquota": 2.0,   "como": "veio"}'
            self.cert, self.chave = do_cliente

        def ligar(self, senha: str | None = SENHA):
            monkeypatch.setenv("AGENTS_ISS_NFSE_CERTIFICADO", str(self.cert))
            monkeypatch.setenv("AGENTS_ISS_NFSE_CHAVE", str(self.chave))
            if senha is not None:
                monkeypatch.setenv("AGENTS_ISS_NFSE_SENHA", senha)

        def rodar(self):
            return projeto.rodar("nfse", "api", "--intervalo", "0")

    falso = Falso()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            falso.pedidos.append((self.path, self.connection.getpeercert()["subject"]))
            self.send_response(falso.status)
            self.end_headers()
            self.wfile.write(falso.corpo)

        def log_message(self, *args):
            pass

    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(*do_servidor)
    contexto.verify_mode = ssl.CERT_REQUIRED
    contexto.load_verify_locations(do_cliente[0])
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    servidor.socket = contexto.wrap_socket(servidor.socket, server_side=True)
    servidor.handle_error = lambda *args: None
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    monkeypatch.setenv("SSL_CERT_FILE", str(do_servidor[0]))
    projeto.gravar(
        "nfse.yaml",
        "extrato: https://a.test/e.zip\nlista_servicos: https://a.test/l.xlsx\n"
        f"api: https://127.0.0.1:{servidor.server_address[1]}/parametrizacao\n",
    )
    falso.projeto = projeto
    yield falso
    servidor.shutdown()
    servidor.server_close()


def respostas(projeto) -> list:
    pasta = projeto.pasta / "dados" / "api"
    return sorted(pasta.rglob("*")) if pasta.exists() else []


def test_A01_sem_certificado_fica_desligado(api):
    r = api.rodar()
    assert r.returncode == 0, r.stderr
    assert "desligado" in r.stdout
    assert api.pedidos == [] and respostas(api.projeto) == []


def test_A01_sem_certificado_nem_banco_nem_configuracao(projeto):
    (projeto.pasta / "config" / "nfse.yaml").unlink()
    r = projeto.rodar("nfse", "api")
    assert r.returncode == 0, r.stderr
    assert "desligado" in r.stdout
    assert not projeto.banco.exists()


@pytest.mark.parametrize("conteudo", [None, "isto não é um certificado"])
def test_A02_certificado_invalido(api, tmp_path, conteudo):
    api.cert = tmp_path / "errado.crt"
    if conteudo:
        api.cert.write_text(conteudo, encoding="utf-8")
    api.ligar()
    r = api.rodar()
    assert r.returncode == 1 and "certificado" in r.stderr and "Traceback" not in r.stderr
    assert api.pedidos == []


@pytest.mark.parametrize("senha", [None, "senha-errada"])
def test_A03_chave_cifrada_sem_a_senha(api, senha):
    api.ligar(senha=senha)
    r = api.rodar()  # o tempo limite de projeto.rodar acusaria uma pergunta no console
    assert r.returncode == 1 and "senha" in r.stderr
    assert api.pedidos == []


def test_A04_A07_consulta_e_guarda_como_veio(api):
    api.ligar()
    r = api.rodar()
    assert r.returncode == 0, r.stderr
    assert [p for p, _ in api.pedidos] == [
        f"/parametrizacao/parametros_municipais/{OSASCO}/{c.replace('.', '')}" for c in CODIGOS
    ]
    assert all(("commonName", "cliente") in [par[0] for par in sujeito] for _, sujeito in api.pedidos)
    indice = next(p for p in respostas(api.projeto) if p.name == "indice.json")
    entradas = json.loads(indice.read_text(encoding="utf-8"))
    assert len(entradas) == len(CODIGOS)
    for entrada in entradas:
        guardada = (indice.parent / entrada["arquivo"]).read_bytes()
        assert guardada == api.corpo
        assert entrada["sha256"] == hashlib.sha256(guardada).hexdigest()
        assert datetime.fromisoformat(entrada["consultado_em"]).utcoffset() is not None
    with api.projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM nfse_aliquota").fetchone()[0] == 0
    gravado = b"".join(p.read_bytes() for p in respostas(api.projeto) if p.is_file())
    chave = api.chave.read_text(encoding="ascii").splitlines()[1]
    for segredo in (SENHA, chave):
        assert segredo not in r.stdout + r.stderr
        assert segredo.encode() not in gravado


def test_A05_para_depois_de_cinco_recusas(api):
    api.status = 403
    api.ligar()
    r = api.rodar()
    assert r.returncode == 1 and "403" in r.stderr
    assert len(api.pedidos) == 5


def test_A06_sem_codigos(api):
    with api.projeto.sql() as con:
        con.execute("DELETE FROM codigo_nacional")
    api.ligar()
    r = api.rodar()
    assert r.returncode == 1 and "nfse carregar" in r.stderr
    assert api.pedidos == []
