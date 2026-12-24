"""Apoio aos testes de ponta a ponta: projeto temporário, linha de comando, IBGE falso e banco semeado."""

import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import zipfile
import zlib
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
EXTRATO = "extrato-20260903.zip"
LISTA = "lista-servicos.xlsx"


def zipado(**arquivos: str | bytes) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        for nome, conteudo in arquivos.items():
            z.writestr(nome, conteudo)
    return saida.getvalue()


def spec_zerado(texto: str) -> str:
    """O SPEC como no começo do projeto, para o teste não depender dos números reais já gravados."""
    texto = re.sub(r"(?m)^(\| \d{7} \|(?:[^|\n]*\|){3}) [^|\n]*\|", r"\1 A mapear |", texto)
    return re.sub(r"(?m)^(\| (?:Pares|Municípios|Execuções|Exemplos) [^|\n]*\|) [\d.]+ \|", r"\1 0 |", texto)


def sem_fontes(texto: str) -> str:
    """O Registro sem as URLs reais, para o teste não depender delas."""
    return re.sub(r"(?m)^    fontes:(?: \[\])?\n(?:      .*\n)*", "    fontes: []\n", texto)


class Projeto:
    """Cópia descartável do SPEC, do painel e do Registro."""

    def __init__(self, pasta: Path):
        self.pasta = pasta
        shutil.copytree(RAIZ / "config", pasta / "config")
        registro = (RAIZ / "config" / "municipios.yaml").read_text(encoding="utf-8")
        self.gravar("municipios.yaml", sem_fontes(registro))
        shutil.copy(RAIZ / "painel.html", pasta / "painel.html")
        texto = (RAIZ / "SPEC.md").read_text(encoding="utf-8")
        (pasta / "SPEC.md").write_text(spec_zerado(texto), encoding="utf-8", newline="\n")

    @property
    def spec(self) -> Path:
        return self.pasta / "SPEC.md"

    @property
    def banco(self) -> Path:
        return self.pasta / "dados" / "agents_iss.db"

    def rodar(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "agents_iss.cli", *args],
            cwd=self.pasta,
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"},
            timeout=60,
        )

    def iniciar(self, *args: str) -> subprocess.Popen:
        """Como `rodar`, mas sem esperar: para matar o processo no meio."""
        return subprocess.Popen(
            [sys.executable, "-m", "agents_iss.cli", *args],
            cwd=self.pasta,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "PYTHONUTF8": "1"},
        )

    def ler_yaml(self, nome: str) -> dict:
        return yaml.safe_load((self.pasta / "config" / nome).read_text(encoding="utf-8"))

    def gravar(self, nome: str, texto: str) -> None:
        (self.pasta / "config" / nome).write_text(texto, encoding="utf-8", newline="\n")

    @contextmanager
    def sql(self):
        con = sqlite3.connect(self.banco)
        con.execute("PRAGMA foreign_keys = ON")
        try:
            with con:
                yield con
        finally:
            con.close()


@pytest.fixture
def projeto(tmp_path: Path) -> Projeto:
    return Projeto(tmp_path)


@pytest.fixture
def com_banco(projeto: Projeto) -> Projeto:
    r = projeto.rodar("banco", "criar")
    assert r.returncode == 0, r.stderr
    return projeto


# ---------- certificados descartáveis ----------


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


# ---------- IBGE falso ----------


def resposta_ibge(codigo: int, nome: str, uf: str) -> dict:
    return {"id": codigo, "nome": nome, "microrregiao": {"mesorregiao": {"UF": {"sigla": uf}}}}


@pytest.fixture
def ibge():
    """Servidor local no lugar da API do IBGE. Ajuste `municipios`, `status` ou `corpo` no teste."""

    class Falso:
        def __init__(self):
            registro = yaml.safe_load((RAIZ / "config" / "municipios.yaml").read_text(encoding="utf-8"))
            self.municipios = {
                m["codigo_ibge"]: resposta_ibge(m["codigo_ibge"], m["nome"], m["uf"])
                for m in registro["municipios"]
            }
            self.status = 200
            self.corpo = None
            self.pedidos = []
            self.url = ""

    falso = Falso()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            falso.pedidos.append(self.path)
            ids = [int(i) for i in unquote(self.path.rsplit("/", 1)[-1]).split("|")]
            achados = [falso.municipios[i] for i in ids if i in falso.municipios]
            # como a API real: um id só devolve objeto; id inexistente devolve lista vazia
            dados = achados[0] if len(ids) == 1 and achados else achados
            corpo = falso.corpo if falso.corpo is not None else json.dumps(dados).encode()
            self.send_response(falso.status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    falso.url = f"http://127.0.0.1:{servidor.server_address[1]}"
    yield falso
    servidor.shutdown()
    servidor.server_close()


# ---------- Portal da NFS-e falso ----------


@pytest.fixture
def portal(projeto):
    """Servidor local no lugar do Portal da NFS-e, já apontado em config/nfse.yaml."""

    class Falso:
        def __init__(self):
            self.arquivos = {EXTRATO: zipado(a="1"), LISTA: zipado(b="2")}
            self.status = {}
            self.anunciado = {}
            self.visualizacao = False  # página no endereço do arquivo, que só sai em /@@download/file
            self.pedidos = []
            self.url = ""

        def apontar(self, extrato: str | None = None, lista: str | None = None):
            projeto.gravar(
                "nfse.yaml",
                f"extrato: {extrato or self.url + '/' + EXTRATO}\n"
                f"lista_servicos: {lista or self.url + '/' + LISTA}\n",
            )

    falso = Falso()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            falso.pedidos.append((self.path, self.headers.get("User-Agent")))
            direto = self.path.endswith("/@@download/file")
            nome = self.path.removesuffix("/@@download/file").rsplit("/", 1)[-1]
            corpo = falso.arquivos.get(nome)
            if corpo is not None and falso.visualizacao and not direto:
                corpo = b"<!doctype html><html><body>Visualizar arquivo</body></html>"
            if corpo is None:
                self.send_error(404)
                return
            self.send_response(falso.status.get(nome, 200))
            self.send_header("Content-Length", str(falso.anunciado.get(nome, len(corpo))))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    falso.url = f"http://127.0.0.1:{servidor.server_address[1]}"
    falso.apontar()
    yield falso
    servidor.shutdown()
    servidor.server_close()


# ---------- dados de teste no banco ----------


class Semente:
    """Insere dados inventados, só para exercitar o comando de status."""

    def __init__(self, projeto: Projeto):
        self.projeto = projeto

    def fonte(self, codigo: int, url: str = "https://exemplo.test/lei", ativa: int = 1) -> int:
        with self.projeto.sql() as con:
            return con.execute(
                "INSERT INTO fonte (codigo_ibge, tipo, url, ativa) VALUES (?, 'html', ?, ?)", (codigo, url, ativa)
            ).lastrowid

    def trecho(self, fonte_id: int, texto: str = "A alíquota é de 2% para o subitem.") -> int:
        with self.projeto.sql() as con:
            doc = con.execute(
                "INSERT INTO documento (fonte_id, url, coletado_em, sha256, tipo_mime, caminho_local) "
                "VALUES (?, 'https://exemplo.test/lei', '2026-01-01T00:00:00', 'x', 'text/html', 'x')",
                (fonte_id,),
            ).lastrowid
            return con.execute(
                "INSERT INTO trecho (documento_id, ordem, rotulo, texto) VALUES (?, 1, 'art. 1', ?)", (doc, texto)
            ).lastrowid

    def documento(self, fonte_id: int, *trechos: tuple[str, str]) -> list[int]:
        """Uma fotografia nova da fonte, com os trechos (rótulo, texto) na ordem dada."""
        with self.projeto.sql() as con:
            doc = con.execute(
                "INSERT INTO documento (fonte_id, url, coletado_em, sha256, tipo_mime, caminho_local) "
                "VALUES (?, 'https://exemplo.test/lei', '2026-01-01T00:00:00', 'x', 'text/html', 'x')",
                (fonte_id,),
            ).lastrowid
            return [
                con.execute(
                    "INSERT INTO trecho (documento_id, ordem, rotulo, texto) VALUES (?, ?, ?, ?)",
                    (doc, ordem, rotulo, texto),
                ).lastrowid
                for ordem, (rotulo, texto) in enumerate(trechos, 1)
            ]

    def execucao(self, modelo: str = "m4b", tecnicas: str = "nivel-0", adaptador: str | None = None) -> int:
        with self.projeto.sql() as con:
            return con.execute(
                "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec) "
                "VALUES ('2026-01-01T00:00:00', ?, 'Q4', ?, ?, '0.3.0')",
                (modelo, tecnicas, adaptador),
            ).lastrowid

    def subitens(self) -> list[str]:
        with self.projeto.sql() as con:
            return [r[0] for r in con.execute("SELECT subitem_lc116 FROM servico ORDER BY subitem_lc116")]

    def achados(self, codigo, execucao_id, trecho_id, subitens=None, evidencia="alíquota é de 2%"):
        with self.projeto.sql() as con:
            con.executemany(
                "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, evidencia, trecho_id, execucao_id, situacao) "
                "VALUES (?, ?, 2.0, ?, ?, ?, 'com evidência')",
                [(codigo, s, evidencia, trecho_id, execucao_id) for s in (subitens or self.subitens())],
            )

    def conciliacoes(self, codigo, na_fila=()):
        with self.projeto.sql() as con:
            con.executemany(
                "INSERT INTO conciliacao (codigo_ibge, subitem_lc116, situacao, prioridade) VALUES (?, ?, ?, ?)",
                [
                    (codigo, s, "DIVERGE" if s in na_fila else "CONFERE", 1 if s in na_fila else None)
                    for s in self.subitens()
                ],
            )

    def decisao(self, codigo, subitem, decisao):
        with self.projeto.sql() as con:
            con.execute(
                "INSERT INTO validacao (codigo_ibge, subitem_lc116, decisao, validado_em) "
                "VALUES (?, ?, ?, '2026-01-01T00:00:00')",
                (codigo, subitem, decisao),
            )


@pytest.fixture
def semente(com_banco: Projeto) -> Semente:
    return Semente(com_banco)


# ---------- llama-swap falso (F3) ----------


def _palavras(texto: str) -> list[str]:
    """Palavras sem acento; número de subitem sem zero à esquerda (01.05 e 1.05 viram 1.05)."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return [
        ".".join(str(int(p)) for p in t.split(".")) if re.fullmatch(r"\d+(?:\.\d+)*", t) else t
        for t in re.findall(r"\d+(?:\.\d+)+|\w+", sem_acento)
    ]


def resposta(**campos) -> str:
    """Resposta do Agente no esquema da seção 6; por padrão, não encontrou."""
    base = {
        "encontrou": False,
        "aliquota_percentual": None,
        "base_legal": None,
        "vigencia_inicio": None,
        "evidencia": None,
        "trecho_id": None,
        "confianca": "baixa",
        "observacao": None,
    }
    return json.dumps({**base, **campos}, ensure_ascii=False)


@pytest.fixture
def llama(projeto):
    """Servidor local no lugar do llama-swap, já apontado em config/modelos.yaml.

    Embeddings: saco de palavras com hash. Reranker: palavras em comum, e o número do subitem vale 10.
    Chat: cada item de `respostas` atende um pedido (texto, (status, corpo), "lento" ou função do pedido);
    sem item, responde que não encontrou. `falhar[caminho] = (status, corpo)` derruba aquele caminho.
    """

    class Falso:
        def __init__(self):
            self.pedidos: list[tuple[str, dict]] = []
            self.respostas: list = []
            self.falhar: dict[str, tuple[int, str]] = {}
            self.falhar_depois: dict[str, int] = {}
            self.dimensoes = 64
            self.url = ""

        def de(self, caminho: str) -> list[dict]:
            return [c for p, c in self.pedidos if p == caminho]

    falso = Falso()

    def vetor(texto: str) -> list[float]:
        if "\nQuery: " in texto:
            texto = texto.split("\nQuery: ", 1)[1]
        v = [0.0] * falso.dimensoes
        for p in _palavras(texto):
            v[zlib.crc32(p.encode()) % falso.dimensoes] += 1.0
        norma = sum(x * x for x in v) ** 0.5 or 1.0
        return [x / norma for x in v]

    def nota(consulta: str, documento: str) -> float:
        q, d = set(_palavras(consulta)), set(_palavras(documento))
        return sum(10.0 if "." in p else 1.0 for p in q & d)

    class Handler(BaseHTTPRequestHandler):
        def _enviar(self, status: int, corpo: str | dict):
            dados = corpo if isinstance(corpo, str) else json.dumps(corpo, ensure_ascii=False)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(dados.encode())

        def do_GET(self):
            falso.pedidos.append((self.path, None))
            if self.path in falso.falhar:
                return self._enviar(*falso.falhar[self.path])
            if self.path == "/unload":
                return self._enviar(200, "OK")
            self._enviar(404, '{"error": "caminho desconhecido"}')

        def do_POST(self):
            corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            falso.pedidos.append((self.path, corpo))
            restam = falso.falhar_depois.get(self.path)
            if restam is not None:
                if restam <= 0:
                    return self._enviar(500, '{"error": "falha simulada"}')
                falso.falhar_depois[self.path] = restam - 1
            if self.path in falso.falhar:
                return self._enviar(*falso.falhar[self.path])
            if self.path == "/v1/embeddings":
                textos = corpo["input"] if isinstance(corpo["input"], list) else [corpo["input"]]
                dados = [{"index": i, "embedding": vetor(t)} for i, t in enumerate(textos)]
                return self._enviar(200, {"data": dados[::-1]})  # fora de ordem, como pode vir
            if self.path == "/v1/rerank":
                notas = [nota(corpo["query"], d) for d in corpo["documents"]]
                ordem = sorted(range(len(notas)), key=lambda i: -notas[i])
                return self._enviar(200, {"results": [{"index": i, "relevance_score": notas[i]} for i in ordem]})
            if self.path == "/v1/chat/completions":
                item = falso.respostas.pop(0) if falso.respostas else resposta()
                if callable(item):
                    item = item(corpo)
                if item == "lento":
                    time.sleep(3)
                    item = resposta()
                if isinstance(item, tuple):
                    return self._enviar(*item)
                return self._enviar(
                    200, {"choices": [{"index": 0, "message": {"role": "assistant", "content": item},
                                       "finish_reason": "stop"}]}
                )  # fmt: skip
            if self.path.endswith("/apply-template"):  # T-28: o modelo de conversa do llama.cpp
                texto = "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in corpo["messages"])
                return self._enviar(200, {"prompt": texto + "<|im_start|>assistant\n"})
            if self.path.endswith("/tokenize"):
                return self._enviar(200, {"tokens": list(range(len(corpo["content"].split())))})
            self._enviar(404, '{"error": "caminho desconhecido"}')

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    falso.url = f"http://127.0.0.1:{servidor.server_address[1]}"
    config = projeto.ler_yaml("modelos.yaml")
    config["servidor"] = falso.url
    config["tempo_limite"] = 2
    config["embeddings"]["dimensoes"] = falso.dimensoes
    projeto.gravar("modelos.yaml", yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
    yield falso
    servidor.shutdown()
    servidor.server_close()
