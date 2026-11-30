"""Coleta das fontes do Registro em fotografias imutáveis, com URL, data e SHA-256 (RF-03)."""

import hashlib
import os
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .. import banco
from . import ErroColeta
from .config import ArquivoColeta
from .rede import ClienteEducado, Pendencia

PASTA_PADRAO = Path("dados") / "fotografias"
PDF, HTML, DOC = "application/pdf", "text/html", "application/msword"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ODT = "application/vnd.oasis.opendocument.text"
RTF = "application/rtf"
EXTENSOES = {PDF: ".pdf", HTML: ".html", DOC: ".doc", DOCX: ".docx", ODT: ".odt", RTF: ".rtf"}

_OLE = bytes.fromhex("d0cf11e0a1b11ae1")
_MARCAS_HTML = ("<!doctype html", "<html", "<head", "<body", "<meta", "<div", "<p")
_MARCA_WORD = "urn:schemas-microsoft-com:office:word"


@dataclass(frozen=True)
class Fonte:
    id: int
    codigo_ibge: int
    municipio: str
    tipo: str
    url: str


def sha256_de(arquivo: Path) -> str:
    with arquivo.open("rb") as entrada:
        return hashlib.file_digest(entrada, "sha256").hexdigest()


def _inicio_como_texto(inicio: bytes) -> str:
    codificacao = "utf-16" if inicio.startswith((b"\xff\xfe", b"\xfe\xff")) else "latin-1"
    texto = inicio.decode(codificacao, errors="replace")
    return texto.removeprefix("\xef\xbb\xbf").lstrip().lower()


def _tipo_do_conteudo(arquivo: Path) -> str | None:
    """O tipo pelo que o arquivo contém; o que o servidor declara não é confiável."""
    with arquivo.open("rb") as entrada:
        inicio = entrada.read(8192)
    if inicio.startswith(_OLE):
        return DOC
    if inicio.startswith(b"{\\rtf"):
        return RTF
    if inicio.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(arquivo) as pacote:
                if "word/document.xml" in pacote.namelist():
                    return DOCX
                if "mimetype" in pacote.namelist() and pacote.read("mimetype") == ODT.encode():
                    return ODT
        except zipfile.BadZipFile:
            return None
        return None
    texto = _inicio_como_texto(inicio)
    if b"%PDF-" in inicio[:1024] and not texto.startswith("<"):
        return PDF
    if texto.startswith("<") and any(marca in texto for marca in _MARCAS_HTML):
        return HTML
    return None


def _conferir_tipo(arquivo: Path, urls: tuple[str, str], declarado: str) -> str:
    tipo = _tipo_do_conteudo(arquivo)
    if tipo is None:
        raise Pendencia("o que veio não é um documento aceito (PDF, HTML, DOC, DOCX, ODT ou RTF)")
    if tipo != HTML:
        return tipo
    extensoes = {Path(urlsplit(u).path).suffix.lower() for u in urls}
    esperava_arquivo = extensoes & {".pdf", ".docx", ".odt", ".rtf"} or declarado in (PDF, DOCX, ODT, RTF)
    esperava_doc = ".doc" in extensoes or declarado == DOC
    if esperava_doc and not esperava_arquivo:
        with arquivo.open("rb") as entrada:
            esperava_arquivo = _MARCA_WORD not in _inicio_como_texto(entrada.read(8192))
    if esperava_arquivo:
        raise Pendencia("veio uma página no lugar do arquivo (página de erro ou endereço antigo?)")
    return tipo


def _transferir(cliente: ClienteEducado, url: str, parcial: Path, limite_mb: int) -> tuple[str, int, str]:
    """Grava em blocos. Devolve (sha256, tamanho, tipo)."""
    limite = limite_mb * 1024 * 1024
    excedeu = f"o arquivo passa do limite de {limite_mb} MB (tamanho_maximo_mb em config/coleta.yaml)"
    resumo, tamanho = hashlib.sha256(), 0
    with cliente.abrir(url) as resposta:
        anunciado = resposta.headers.get("content-length", "")
        if anunciado.isdigit() and int(anunciado) > limite:
            raise Pendencia(excedeu)
        declarado = resposta.headers.get("content-type", "").split(";")[0].strip().lower()
        final = str(resposta.url)
        with parcial.open("wb") as saida:
            for bloco in resposta.iter_bytes(1 << 16):
                tamanho += len(bloco)
                if tamanho > limite:
                    raise Pendencia(excedeu)
                resumo.update(bloco)
                saida.write(bloco)
    return resumo.hexdigest(), tamanho, _conferir_tipo(parcial, (url, final), declarado)


def _fotografar(
    cliente: ClienteEducado, config: ArquivoColeta, caminho_banco: Path, destino: Path, fonte: Fonte, atualizar: bool
) -> tuple[str, str]:
    """Devolve (situação, detalhe). Levanta Pendencia se a fonte não puder ser fotografada."""
    with banco.conectar(caminho_banco) as con:
        ultimo = con.execute(
            "SELECT sha256, caminho_local FROM documento WHERE fonte_id = ? ORDER BY id DESC LIMIT 1", (fonte.id,)
        ).fetchone()
    anterior = Path(ultimo[1]) if ultimo else None
    if anterior and anterior.is_file():
        if sha256_de(anterior) != ultimo[0]:
            raise Pendencia(f"a fotografia {anterior.as_posix()} foi alterada no disco; ela não foi sobrescrita")
        if not atualizar:
            return "já coletada", ""

    destino.mkdir(parents=True, exist_ok=True)
    parcial = destino / f"{fonte.id}.parcial"
    try:
        sha256, tamanho, tipo = _transferir(cliente, fonte.url, parcial, config.tamanho_maximo_mb)
        sem_mudanca = bool(ultimo) and sha256 == ultimo[0]
        arquivo = anterior if sem_mudanca else destino / str(fonte.codigo_ibge) / f"{sha256[:20]}{EXTENSOES[tipo]}"
        if not arquivo.is_file():
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            os.replace(parcial, arquivo)
        elif sha256_de(arquivo) != sha256:
            raise Pendencia(f"a fotografia {arquivo.as_posix()} foi alterada no disco; ela não foi sobrescrita")
    finally:
        parcial.unlink(missing_ok=True)
    if sem_mudanca:
        return "sem mudança", ""
    with banco.conectar(caminho_banco) as con:
        con.execute(
            "INSERT INTO documento (fonte_id, url, coletado_em, sha256, tipo_mime, caminho_local) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (fonte.id, fonte.url, datetime.now().astimezone().isoformat(), sha256, tipo, arquivo.as_posix()),
        )
    return "nova", f"{tipo}, {format(tamanho, ',').replace(',', '.')} bytes"


def _fontes(caminho_banco: Path, municipios: list[int]) -> tuple[list[Fonte], int]:
    """Fontes ativas a coletar e a quantidade de inativas ignoradas."""
    if not caminho_banco.is_file():
        raise ErroColeta(f"o banco {caminho_banco.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    with banco.conectar(caminho_banco) as con:
        if not banco.esquema_atual(con):
            raise ErroColeta("o banco é de uma versão anterior; rode: agents-iss banco criar")
        conhecidos = {c for (c,) in con.execute("SELECT codigo_ibge FROM municipio")}
        estranhos = sorted(set(municipios) - conhecidos)
        if estranhos:
            raise ErroColeta(f"município que não está no banco: {', '.join(map(str, estranhos))}")
        linhas = con.execute(
            "SELECT f.id, f.codigo_ibge, m.nome || '/' || m.uf, f.tipo, f.url, f.ativa "
            "FROM fonte f JOIN municipio m USING (codigo_ibge) ORDER BY m.uf, m.nome, f.id"
        ).fetchall()
    escolhidas = [linha for linha in linhas if not municipios or linha[1] in municipios]
    return [Fonte(*linha[:5]) for linha in escolhidas if linha[5]], sum(not linha[5] for linha in escolhidas)


def coletar(
    config: ArquivoColeta,
    caminho_banco: Path,
    destino: Path,
    municipios: list[int],
    atualizar: bool,
    avisar: Callable[[Fonte, str, str], None],
) -> tuple[Counter, int]:
    """Fotografa cada fonte ativa. Uma pendência não interrompe as demais."""
    contagem: Counter = Counter()
    try:
        fontes, inativas = _fontes(caminho_banco, municipios)
        with ClienteEducado(config) as cliente:
            for fonte in fontes:
                try:
                    situacao, detalhe = _fotografar(cliente, config, caminho_banco, destino, fonte, atualizar)
                    pendencia = None
                except Pendencia as e:
                    situacao, detalhe = "pendente", str(e)
                    pendencia = detalhe
                with banco.conectar(caminho_banco) as con:
                    con.execute("UPDATE fonte SET pendencia = ? WHERE id = ?", (pendencia, fonte.id))
                contagem[situacao] += 1
                avisar(fonte, situacao, detalhe)
    except sqlite3.Error as e:
        raise ErroColeta(f"erro no banco {caminho_banco.as_posix()}: {e}") from None
    except OSError as e:
        raise ErroColeta(f"não foi possível gravar a fotografia: {e}") from None
    return contagem, inativas
