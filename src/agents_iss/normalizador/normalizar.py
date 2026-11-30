"""Normaliza a fotografia mais nova de cada fonte ativa e escreve o relatório de cobertura (RF-05, RF-06)."""

import hashlib
import sqlite3
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import anydoc

from .. import banco, status
from . import ErroNormalizacao
from .blocos import Bloco, de_html, de_markdown
from .trechos import ROTULOS_DE_LEI, segmentar

RELATORIO = "cobertura.md"


class Pendencia(Exception):
    """O documento não pode seguir para a extração; a mensagem diz por quê."""


def _paginas(numeros: list[int]) -> str:
    faixas: list[list[int]] = []
    for n in sorted(numeros):
        if faixas and n == faixas[-1][1] + 1:
            faixas[-1][1] = n
        else:
            faixas.append([n, n])
    texto = ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in faixas)
    return f"{'página' if len(numeros) == 1 else 'páginas'} {texto}"


def converter(conteudo: bytes, mime: str) -> list[Bloco]:
    if mime == "text/html":
        return de_html(conteudo)
    try:
        # "reject": o AnyDoc nunca manda o arquivo para o serviço de OCR dele na nuvem
        markdown = anydoc.to_markdown_bytes(conteudo, ocr="reject")
    except anydoc.NeedsOcrError as e:
        paginas = list(getattr(e, "pages", None) or [])
        onde = f": {_paginas(paginas)} sem camada de texto" if paginas else ""
        raise Pendencia(f"precisa de OCR{onde}") from None
    except anydoc.UnsupportedError as e:
        if "no extractable text" in str(e).lower():
            raise Pendencia("precisa de OCR: PDF sem camada de texto") from None
        raise Pendencia(f"não foi possível converter o documento: {e}") from None
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:  # inclui o pânico do código nativo, que não herda de Exception
        raise Pendencia(f"não foi possível converter o documento: {e}") from None
    return de_markdown(markdown)


def _trechos_de(sha256: str, mime: str, caminho: Path) -> list[tuple[str, str]]:
    conteudo = caminho.read_bytes()
    if hashlib.sha256(conteudo).hexdigest() != sha256:
        raise ErroNormalizacao(f"a fotografia {caminho.as_posix()} foi alterada no disco")
    trechos = segmentar(converter(conteudo, mime))
    if not any(rotulo.startswith(ROTULOS_DE_LEI) for rotulo, _ in trechos):
        raise Pendencia("nenhum artigo, item ou tabela reconhecido no documento")
    return trechos


def _normalizar_um(con: sqlite3.Connection, linha: tuple, refazer: bool) -> tuple[str, str]:
    """Devolve (situação, detalhe)."""
    ident, mime, caminho, sha256, antigos = linha
    if antigos and not refazer:
        return "já normalizado", ""
    citado = con.execute(
        "SELECT 1 FROM achado a JOIN trecho t ON t.id = a.trecho_id WHERE t.documento_id = ? LIMIT 1", (ident,)
    ).fetchone()
    if citado:
        return "erro", "há achado que cita um trecho deste documento; os trechos foram preservados"
    try:
        trechos = _trechos_de(sha256, mime, Path(caminho))
    except (ErroNormalizacao, OSError) as e:
        motivo = str(e) if isinstance(e, ErroNormalizacao) else f"não foi possível ler a fotografia {caminho}"
        con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (motivo, ident))
        return "erro", motivo
    except Pendencia as e:
        con.execute("DELETE FROM trecho WHERE documento_id = ?", (ident,))
        con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (str(e), ident))
        return "pendente", str(e)
    con.execute("DELETE FROM trecho WHERE documento_id = ?", (ident,))
    con.executemany(
        "INSERT INTO trecho (documento_id, ordem, rotulo, texto) VALUES (?, ?, ?, ?)",
        [(ident, ordem, rotulo, texto) for ordem, (rotulo, texto) in enumerate(trechos, 1)],
    )
    con.execute("UPDATE documento SET pendencia = NULL WHERE id = ?", (ident,))
    return "normalizado", f"{len(trechos)} trechos"


def _pendencias(con: sqlite3.Connection, codigo: int) -> list[str]:
    fontes = con.execute(
        "SELECT f.tipo, f.ativa, f.pendencia, d.id, d.pendencia, "
        "(SELECT COUNT(*) FROM trecho t WHERE t.documento_id = d.id) "
        "FROM fonte f LEFT JOIN documento d ON d.id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) "
        "WHERE f.codigo_ibge = ? ORDER BY f.id",
        (codigo,),
    ).fetchall()
    if not fontes:
        return ["nenhuma fonte cadastrada"]
    motivos = []
    for tipo, ativa, da_fonte, documento, do_documento, trechos in fontes:
        if not ativa:
            motivos.append(f"{tipo} (inativa): {da_fonte or 'saiu do Registro'}")
        elif documento is None:
            motivos.append(f"{tipo}: não coletada{f' ({da_fonte})' if da_fonte else ''}")
        else:
            if do_documento:
                motivos.append(f"{tipo}: {do_documento}")
            elif not trechos:
                motivos.append(f"{tipo}: não normalizada")
            if da_fonte:
                motivos.append(f"{tipo}: a última coleta falhou ({da_fonte})")
    return motivos


def cobertura(con: sqlite3.Connection) -> str:
    """Todos os municípios, com a situação e o motivo de cada pendência."""
    situacoes = status.situacoes(con)
    coletado = status.ETAPAS.index("Coletado")
    linhas, prontos = [], 0
    for codigo, nome in con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio ORDER BY uf, nome"):
        pronto = status.ETAPAS.index(situacoes[codigo]) >= coletado
        prontos += pronto
        fontes, trechos = con.execute(
            "SELECT COUNT(*), COALESCE(SUM((SELECT COUNT(*) FROM trecho t WHERE t.documento_id = "
            "(SELECT MAX(id) FROM documento WHERE fonte_id = f.id))), 0) "
            "FROM fonte f WHERE f.codigo_ibge = ? AND f.ativa = 1",
            (codigo,),
        ).fetchone()
        motivos = "; ".join(_pendencias(con, codigo)).replace("|", "/").replace("\n", " ")
        linhas.append(f"| {nome} | {'Coletado' if pronto else 'Pendente'} | {fontes} | {trechos} | {motivos or '—'} |")
    return (
        "# Cobertura da legislação\n\n"
        f"{prontos} de {len(linhas)} municípios coletados. Um município conta como coletado quando todas as fontes "
        "ativas têm trechos na fotografia mais nova.\n\n"
        "| Município | Situação | Fontes ativas | Trechos | Pendências |\n"
        "|---|---|---|---|---|\n" + "\n".join(linhas) + "\n"
    )


def normalizar(
    caminho_banco: Path, relatorios: Path, refazer: bool, avisar: Callable[[str, str, str], None]
) -> tuple[Counter, Path]:
    """Um documento por transação: uma pendência ou um erro não interrompe os demais."""
    if not caminho_banco.is_file():
        raise ErroNormalizacao(f"o banco {caminho_banco.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    contagem: Counter = Counter()
    destino = relatorios / RELATORIO
    try:
        with banco.conectar(caminho_banco) as con:
            if not banco.esquema_atual(con):
                raise ErroNormalizacao("o banco é de uma versão anterior; rode: agents-iss banco criar")
            documentos = con.execute(
                "SELECT m.nome || '/' || m.uf || ', ' || f.tipo, d.id, d.tipo_mime, d.caminho_local, d.sha256, "
                "(SELECT COUNT(*) FROM trecho t WHERE t.documento_id = d.id) "
                "FROM fonte f JOIN municipio m USING (codigo_ibge) "
                "JOIN documento d ON d.id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) "
                "WHERE f.ativa = 1 ORDER BY m.uf, m.nome, f.id"
            ).fetchall()
        for nome, *linha in documentos:
            with banco.conectar(caminho_banco) as con:
                situacao, detalhe = _normalizar_um(con, tuple(linha), refazer)
            contagem[situacao] += 1
            avisar(nome, situacao, detalhe)
        with banco.conectar(caminho_banco) as con:
            texto = cobertura(con)
        relatorios.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8", newline="\n")
    except sqlite3.Error as e:
        raise ErroNormalizacao(f"erro no banco {caminho_banco.as_posix()}: {e}") from None
    except OSError as e:
        raise ErroNormalizacao(f"não foi possível gravar o relatório em {destino.as_posix()}: {e}") from None
    return contagem, destino
