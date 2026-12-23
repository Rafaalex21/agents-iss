"""Normaliza a fotografia mais nova de cada fonte ativa e escreve o relatório de cobertura (RF-05, RF-06)."""

import hashlib
import io
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import anydoc
import pypdfium2 as pdfium

from .. import banco, status
from . import ErroNormalizacao
from . import ocr
from .blocos import Bloco, Linha, de_html, de_markdown
from .trechos import ROTULOS_DE_LEI, segmentar

RELATORIO = "cobertura.md"


class Pendencia(Exception):
    """O documento não pode seguir para a extração; a mensagem diz por quê."""

    def __init__(self, motivo: str, paginas: list[ocr.PaginaLida] | None = None):
        super().__init__(motivo)
        self.paginas = paginas or []


@dataclass
class Conversao:
    blocos: list[Bloco]
    paginas: list[ocr.PaginaLida] = field(default_factory=list)  # as que passaram pelo OCR
    aviso: str | None = None  # páginas que ficaram para conferir


def _paginas(numeros: list[int]) -> str:
    faixas: list[list[int]] = []
    for n in sorted(numeros):
        if faixas and n == faixas[-1][1] + 1:
            faixas[-1][1] = n
        else:
            faixas.append([n, n])
    texto = ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in faixas)
    return f"{'página' if len(numeros) == 1 else 'páginas'} {texto}"


class _SemCamada(Exception):
    """Páginas sem camada de texto (contando de 1); vazio quando é o documento inteiro."""

    def __init__(self, paginas: list[int]):
        super().__init__(paginas)
        self.paginas = paginas


def _anydoc(conteudo: bytes) -> list[Bloco]:
    """PDF, DOC, DOCX, ODT ou RTF com camada de texto. Levanta _SemCamada quando falta a camada."""
    try:
        # "reject": o AnyDoc nunca manda o arquivo para o serviço de OCR dele na nuvem
        markdown = anydoc.to_markdown_bytes(conteudo, ocr="reject")
    except anydoc.NeedsOcrError as e:
        raise _SemCamada(sorted(getattr(e, "pages", None) or [])) from None
    except anydoc.UnsupportedError as e:
        if "no extractable text" in str(e).lower():
            raise _SemCamada([]) from None
        raise Pendencia(f"não foi possível converter o documento: {e}") from None
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as e:  # inclui o pânico do código nativo, que não herda de Exception
        raise Pendencia(f"não foi possível converter o documento: {e}") from None
    return de_markdown(markdown)


def _parte(documento: pdfium.PdfDocument, primeira: int, ultima: int) -> bytes:
    """As páginas de `primeira` a `ultima` (contando de 1) num PDF à parte."""
    novo = pdfium.PdfDocument.new()
    try:
        novo.import_pages(documento, list(range(primeira - 1, ultima)))
        saida = io.BytesIO()
        novo.save(saida)
        return saida.getvalue()
    finally:
        novo.close()


def _com_ocr(conteudo: bytes, sem_texto: list[int], leitor: ocr.Leitor | None) -> Conversao:
    """Lê por OCR local só as páginas sem camada de texto; as outras seguem pelo AnyDoc, na ordem do documento."""
    onde = f"{_paginas(sem_texto)} sem camada de texto" if sem_texto else "PDF sem camada de texto"
    motivo = "OCR não configurado" if leitor is None else leitor.indisponivel
    if motivo:
        raise Pendencia(f"precisa de OCR: {onde}; OCR local indisponível: {motivo}")
    try:
        documento = pdfium.PdfDocument(conteudo)
    except pdfium.PdfiumError:
        raise Pendencia(f"precisa de OCR: {onde}") from None  # não é PDF: DOCX só de imagens, por exemplo

    blocos: list[Bloco] = []
    lidas: list[ocr.PaginaLida] = []

    def ler(numero: int) -> None:
        pagina = documento[numero - 1]
        try:
            imagem = pagina.render(scale=leitor.config.dpi / 72, grayscale=True).to_pil()
        finally:
            pagina.close()
        lida = leitor.ler(imagem, numero)
        lidas.append(lida)
        if lida.situacao == "lida":
            blocos.extend(Linha(texto, pagina=numero) for texto in lida.linhas)

    try:
        total = len(documento)
        a_ler = set(sem_texto) or set(range(1, total + 1))
        numero = 1
        while numero <= total:
            if numero in a_ler:
                ler(numero)
                numero += 1
                continue
            ultima = numero
            while ultima < total and ultima + 1 not in a_ler:
                ultima += 1
            try:
                blocos.extend(_anydoc(_parte(documento, numero, ultima)))
            except _SemCamada:
                for n in range(numero, ultima + 1):
                    ler(n)
            numero = ultima + 1
    except ocr.FalhaOcr as e:
        raise Pendencia(f"precisa de OCR: {onde}; OCR local indisponível: {e}") from None
    finally:
        documento.close()

    revisar = [p.numero for p in lidas if p.situacao == "revisar"]
    aviso = f"OCR para conferir à mão: {_paginas(revisar)} com qualidade baixa" if revisar else None
    if not any(isinstance(b, Linha) and b.texto for b in blocos) and not any(p.situacao == "lida" for p in lidas):
        raise Pendencia(aviso or f"precisa de OCR: {onde}; o OCR local não reconheceu texto", lidas)
    return Conversao(blocos, lidas, aviso)


def converter(conteudo: bytes, mime: str, leitor: ocr.Leitor | None = None) -> Conversao:
    if mime == "text/html":
        return Conversao(de_html(conteudo))
    try:
        return Conversao(_anydoc(conteudo))
    except _SemCamada as e:
        return _com_ocr(conteudo, e.paginas, leitor)


def _trechos_de(
    sha256: str, mime: str, caminho: Path, leitor: ocr.Leitor | None
) -> tuple[list[tuple[str, str, str | None]], Conversao]:
    conteudo = caminho.read_bytes()
    if hashlib.sha256(conteudo).hexdigest() != sha256:
        raise ErroNormalizacao(f"a fotografia {caminho.as_posix()} foi alterada no disco")
    conversao = converter(conteudo, mime, leitor)
    trechos = segmentar(conversao.blocos)
    if not any(rotulo.startswith(ROTULOS_DE_LEI) for rotulo, _, _ in trechos):
        motivo = "nenhum artigo, item ou tabela reconhecido no documento"
        raise Pendencia(f"{conversao.aviso}; {motivo}" if conversao.aviso else motivo, conversao.paginas)
    return trechos, conversao


def _gravar_paginas(con: sqlite3.Connection, documento: int, paginas: list[ocr.PaginaLida]) -> None:
    con.execute("DELETE FROM ocr_pagina WHERE documento_id = ?", (documento,))
    con.executemany(
        "INSERT INTO ocr_pagina (documento_id, pagina, confianca, cobertura, situacao) VALUES (?, ?, ?, ?, ?)",
        [(documento, p.numero, p.confianca, p.cobertura, p.situacao) for p in paginas],
    )


def _copiar_leitura(con: sqlite3.Connection, ident: int, sha256: str, caminho: Path) -> int:
    """O12: os trechos do mesmo arquivo já lido por OCR em outro documento; 0 se não há."""
    gemeo = con.execute(
        "SELECT id, pendencia FROM documento d WHERE sha256 = ? AND id <> ? "
        "AND EXISTS (SELECT 1 FROM ocr_pagina WHERE documento_id = d.id) AND EXISTS (SELECT 1 FROM trecho WHERE documento_id = d.id) "
        "ORDER BY id DESC LIMIT 1",
        (sha256, ident),
    ).fetchone()
    if gemeo is None or not caminho.is_file() or hashlib.sha256(caminho.read_bytes()).hexdigest() != sha256:
        return 0
    con.execute(
        "INSERT INTO ocr_pagina (documento_id, pagina, confianca, cobertura, situacao) "
        "SELECT ?, pagina, confianca, cobertura, situacao FROM ocr_pagina WHERE documento_id = ?",
        (ident, gemeo[0]),
    )
    con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (gemeo[1], ident))
    return con.execute(
        "INSERT INTO trecho (documento_id, ordem, rotulo, texto, paginas_ocr) "
        "SELECT ?, ordem, rotulo, texto, paginas_ocr FROM trecho WHERE documento_id = ? ORDER BY ordem",
        (ident, gemeo[0]),
    ).rowcount


def _normalizar_um(
    con: sqlite3.Connection, linha: tuple, refazer: bool, leitor: ocr.Leitor | None
) -> tuple[str, str]:
    """Devolve (situação, detalhe). `antigos` conta trechos e páginas lidas por OCR: o documento que já
    passou pelo OCR não é lido de novo sem --refazer, mesmo pendente, porque o OCR é demorado."""
    ident, mime, caminho, sha256, antigos = linha
    if antigos and not refazer:
        return "já normalizado", ""
    citado = con.execute(
        "SELECT 1 FROM achado a JOIN trecho t ON t.id = a.trecho_id WHERE t.documento_id = ? LIMIT 1", (ident,)
    ).fetchone()
    if citado:
        return "erro", "há achado que cita um trecho deste documento; os trechos foram preservados"
    if not refazer and (copiados := _copiar_leitura(con, ident, sha256, Path(caminho))):
        return "normalizado", f"{copiados} trechos, da leitura já feita do mesmo arquivo"
    try:
        trechos, conversao = _trechos_de(sha256, mime, Path(caminho), leitor)
    except (ErroNormalizacao, OSError) as e:
        motivo = str(e) if isinstance(e, ErroNormalizacao) else f"não foi possível ler a fotografia {caminho}"
        con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (motivo, ident))
        return "erro", motivo
    except Pendencia as e:
        con.execute("DELETE FROM trecho WHERE documento_id = ?", (ident,))
        _gravar_paginas(con, ident, e.paginas)
        con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (str(e), ident))
        return "pendente", str(e)
    con.execute("DELETE FROM trecho WHERE documento_id = ?", (ident,))
    con.executemany(
        "INSERT INTO trecho (documento_id, ordem, rotulo, texto, paginas_ocr) VALUES (?, ?, ?, ?, ?)",
        [(ident, ordem, *trecho) for ordem, trecho in enumerate(trechos, 1)],
    )
    _gravar_paginas(con, ident, conversao.paginas)
    con.execute("UPDATE documento SET pendencia = ? WHERE id = ?", (conversao.aviso, ident))
    lidas = sum(p.situacao == "lida" for p in conversao.paginas)
    detalhe = f"{len(trechos)} trechos" + (f", {lidas} páginas por OCR" if conversao.paginas else "")
    return "normalizado", detalhe + (f"; pendente: {conversao.aviso}" if conversao.aviso else "")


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
        "ativas têm trechos na fotografia mais nova, sem pendência.\n\n"
        "| Município | Situação | Fontes ativas | Trechos | Pendências |\n"
        "|---|---|---|---|---|\n" + "\n".join(linhas) + "\n"
    )


def normalizar(
    caminho_banco: Path,
    relatorios: Path,
    refazer: bool,
    avisar: Callable[[str, str, str], None],
    config_ocr: ocr.ArquivoOcr | None = None,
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
                "+ (SELECT COUNT(*) FROM ocr_pagina o WHERE o.documento_id = d.id) "
                "FROM fonte f JOIN municipio m USING (codigo_ibge) "
                "JOIN documento d ON d.id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) "
                "WHERE f.ativa = 1 ORDER BY m.uf, m.nome, f.id"
            ).fetchall()
        leitor = ocr.Leitor(config_ocr) if config_ocr else None
        for nome, *linha in documentos:
            with banco.conectar(caminho_banco) as con:
                situacao, detalhe = _normalizar_um(con, tuple(linha), refazer, leitor)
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
