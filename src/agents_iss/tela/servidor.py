"""C8 · Tela de validação (RF-13, RF-14, RF-15).

Servidor HTTP da biblioteca padrão, só em 127.0.0.1, sem login. A página é um arquivo HTML com CSS e
JavaScript próprios, sem nada de fora da máquina. A API:

- `GET /api/fila`: os pares com prioridade, na ordem da fila, com a última decisão de cada um;
- `GET /api/par?codigo=&subitem=`: lei (achado, trecho e documento), cadastro nacional e histórico;
- `POST /api/decisao`: grava uma linha em `validacao`; nunca altera nem apaga as anteriores;
- `GET /fotografia/<documento>`: o arquivo fotografado, só de dentro de `dados/fotografias`.

Como qualquer site aberto no mesmo navegador pode mandar pedidos para 127.0.0.1, a tela recusa `Host`
diferente do seu (DNS rebinding), `Origin` de outro endereço e decisão que não venha em JSON.
"""

import json
import math
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PAGINA = Path(__file__).with_name("pagina.html")
FOTOGRAFIAS = Path("dados") / "fotografias"
DECISOES = ("confirmar", "corrigir", "rejeitar", "adiar")


class Recusa(Exception):
    def __init__(self, status: int, mensagem: str):
        super().__init__(mensagem)
        self.status = status


def _ordem(subitem: str) -> tuple[int, ...]:
    return tuple(int(p) for p in subitem.split("."))


def _linhas(con: sqlite3.Connection, sql: str, *args) -> list[dict]:
    cursor = con.execute(sql, args)
    nomes = [d[0] for d in cursor.description]
    return [dict(zip(nomes, r)) for r in cursor.fetchall()]


def _ultima_decisao(con, codigo, subitem):
    return con.execute(
        "SELECT decisao FROM validacao WHERE codigo_ibge = ? AND subitem_lc116 = ? ORDER BY id DESC LIMIT 1",
        (codigo, subitem),
    ).fetchone()


def fila(con: sqlite3.Connection) -> dict:
    if not con.execute("SELECT 1 FROM conciliacao LIMIT 1").fetchone():
        return {"conciliado": False, "pares": []}
    pares = _linhas(
        con,
        "SELECT c.codigo_ibge AS codigo, m.nome || '/' || m.uf AS municipio, c.subitem_lc116 AS subitem, "
        "s.descricao AS servico, c.situacao, c.prioridade, "
        "(SELECT v.decisao FROM validacao v WHERE v.codigo_ibge = c.codigo_ibge "
        " AND v.subitem_lc116 = c.subitem_lc116 ORDER BY v.id DESC LIMIT 1) AS decisao "
        "FROM conciliacao c JOIN municipio m ON m.codigo_ibge = c.codigo_ibge "
        "JOIN servico s ON s.subitem_lc116 = c.subitem_lc116 WHERE c.prioridade IS NOT NULL",
    )
    pares.sort(key=lambda p: (p["prioridade"], p["municipio"], _ordem(p["subitem"])))
    return {"conciliado": True, "pares": pares}


def par(con: sqlite3.Connection, codigo: int, subitem: str) -> dict:
    linhas = _linhas(
        con,
        "SELECT c.codigo_ibge AS codigo, m.nome || '/' || m.uf AS municipio, c.subitem_lc116 AS subitem, "
        "s.descricao AS servico, c.situacao, c.prioridade, c.aliquota_lei, c.aliquota_nfse, "
        "a.base_legal, a.vigencia_inicio, a.evidencia, a.confianca, a.situacao AS achado_situacao, a.motivo, "
        "t.id AS trecho_id, t.rotulo, t.texto, d.id AS documento_id, d.url, d.coletado_em "
        "FROM conciliacao c JOIN municipio m ON m.codigo_ibge = c.codigo_ibge "
        "JOIN servico s ON s.subitem_lc116 = c.subitem_lc116 "
        "LEFT JOIN achado a ON a.id = c.achado_id LEFT JOIN trecho t ON t.id = a.trecho_id "
        "LEFT JOIN documento d ON d.id = t.documento_id "
        "WHERE c.codigo_ibge = ? AND c.subitem_lc116 = ?",
        codigo,
        subitem,
    )
    if not linhas:
        raise Recusa(404, "par fora da conciliação")
    dados = linhas[0]
    dados["codigos"] = _linhas(
        con,
        "SELECT c.codigo, n.aliquota, n.extraido_em FROM codigo_nacional c "
        "LEFT JOIN nfse_aliquota n ON n.codigo_nacional = c.codigo AND n.codigo_ibge = ? "
        "WHERE c.subitem_lc116 = ? ORDER BY c.codigo",
        codigo,
        subitem,
    )
    dados["extrato"] = next((c["extraido_em"] for c in dados["codigos"] if c["extraido_em"]), None)
    dados["historico"] = _linhas(
        con,
        "SELECT decisao, aliquota_final, base_legal_final, nota, validado_em FROM validacao "
        "WHERE codigo_ibge = ? AND subitem_lc116 = ? ORDER BY id DESC",
        codigo,
        subitem,
    )
    return dados


def _aliquota(valor) -> float:
    if isinstance(valor, bool) or valor is None:
        raise Recusa(400, "informe a alíquota correta")
    if isinstance(valor, str):
        texto = valor.strip().replace("%", "").strip()
        if not re.fullmatch(r"\d+(?:[.,]\d+)?", texto):
            raise Recusa(400, "a alíquota precisa ser um número, como 4,5")
        valor = float(texto.replace(",", "."))
    if not isinstance(valor, (int, float)) or not math.isfinite(valor) or not 0 < valor <= 100:
        raise Recusa(400, "a alíquota precisa estar entre 0 e 100")
    return float(valor)


def decidir(con: sqlite3.Connection, pedido: dict) -> dict:
    if not isinstance(pedido, dict):
        raise Recusa(400, "pedido inválido")
    decisao = pedido.get("decisao")
    if decisao not in DECISOES:
        raise Recusa(400, f"decisão desconhecida: {decisao}")
    try:
        codigo, subitem = int(pedido.get("codigo")), str(pedido.get("subitem"))
    except (TypeError, ValueError) as e:
        raise Recusa(400, "par inválido") from e
    linha = con.execute(
        "SELECT c.prioridade, c.aliquota_lei, a.base_legal FROM conciliacao c "
        "LEFT JOIN achado a ON a.id = c.achado_id WHERE c.codigo_ibge = ? AND c.subitem_lc116 = ?",
        (codigo, subitem),
    ).fetchone()
    if linha is None:
        raise Recusa(404, "par fora da conciliação")
    prioridade, aliquota_lei, base_lei = linha
    if prioridade is None:
        raise Recusa(409, "o par não está na fila")
    aliquota = base = None
    if decisao == "confirmar":
        if aliquota_lei is None:
            raise Recusa(400, "o par não tem alíquota da lei para confirmar; corrija ou rejeite")
        aliquota, base = aliquota_lei, base_lei
    elif decisao == "corrigir":
        aliquota = _aliquota(pedido.get("aliquota"))
        base = str(pedido.get("base_legal") or "").strip()
        if not base:
            raise Recusa(400, "informe a base legal da correção")
    nota = str(pedido.get("nota") or "").strip() or None
    quando = datetime.now().astimezone().isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO validacao (codigo_ibge, subitem_lc116, decisao, aliquota_final, base_legal_final, nota, "
        "validado_em) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (codigo, subitem, decisao, aliquota, base, nota, quando),
    )
    return {"decisao": decisao, "aliquota_final": aliquota, "base_legal_final": base, "validado_em": quando}


def fotografia(con: sqlite3.Connection, documento: str, raiz: Path) -> tuple[bytes, str]:
    if not documento.isdigit():
        raise Recusa(404, "documento inexistente")
    linha = con.execute("SELECT caminho_local, tipo_mime FROM documento WHERE id = ?", (int(documento),)).fetchone()
    if linha is None:
        raise Recusa(404, "documento inexistente")
    pasta = (raiz / FOTOGRAFIAS).resolve()
    arquivo = (raiz / linha[0]).resolve()
    if not arquivo.is_relative_to(pasta) or not arquivo.is_file():
        raise Recusa(404, "fotografia fora da pasta de fotografias")
    return arquivo.read_bytes(), linha[1] or "application/octet-stream"


def criar(banco: Path, porta: int = 8765, raiz: Path | None = None) -> ThreadingHTTPServer:
    raiz = (raiz or Path.cwd()).resolve()
    banco = banco.resolve()

    class Tratador(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _enviar(self, status: int, corpo: bytes, tipo: str):
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                "frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(corpo)

        def _json(self, status: int, dados):
            self._enviar(status, json.dumps(dados, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _local(self) -> bool:
            porta_atual = self.server.server_address[1]
            return self.headers.get("Host", "") in (f"127.0.0.1:{porta_atual}", f"localhost:{porta_atual}")

        def _atender(self, metodo):
            if not self._local():
                return self._json(403, {"erro": "a tela só atende a própria máquina"})
            try:
                metodo()
            except Recusa as e:
                self._json(e.status, {"erro": str(e)})

        def do_GET(self):
            self._atender(self._get)

        def do_POST(self):
            self._atender(self._post)

        def _get(self):
            url = urlsplit(self.path)
            if url.path in ("/", "/index.html"):
                return self._enviar(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
            with closing(sqlite3.connect(banco)) as con:
                if url.path == "/api/fila":
                    return self._json(200, fila(con))
                if url.path == "/api/par":
                    q = parse_qs(url.query)
                    try:
                        codigo = int(q["codigo"][0])
                        subitem = q["subitem"][0]
                    except (KeyError, ValueError) as e:
                        raise Recusa(400, "informe codigo e subitem") from e
                    return self._json(200, par(con, codigo, subitem))
                if url.path.startswith("/fotografia/"):
                    corpo, tipo = fotografia(con, url.path.removeprefix("/fotografia/"), raiz)
                    return self._enviar(200, corpo, tipo)
            raise Recusa(404, "não encontrado")

        def _post(self):
            if urlsplit(self.path).path != "/api/decisao":
                raise Recusa(404, "não encontrado")
            origem = self.headers.get("Origin")
            porta_atual = self.server.server_address[1]
            if origem and origem not in (f"http://127.0.0.1:{porta_atual}", f"http://localhost:{porta_atual}"):
                raise Recusa(403, "decisão vinda de outro endereço")
            if self.headers.get_content_type() != "application/json":
                raise Recusa(415, "a decisão vem em JSON")
            tamanho = int(self.headers.get("Content-Length") or 0)
            if tamanho > 64_000:
                raise Recusa(413, "pedido grande demais")
            try:
                pedido = json.loads(self.rfile.read(tamanho) or b"null")
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                raise Recusa(400, "JSON inválido") from e
            con = sqlite3.connect(banco)
            try:
                con.execute("PRAGMA foreign_keys = ON")
                with con:
                    gravada = decidir(con, pedido)
            finally:
                con.close()
            self._json(201, gravada)

    return ThreadingHTTPServer(("127.0.0.1", porta), Tratador)
