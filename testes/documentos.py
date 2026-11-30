"""PDF e DOCX mínimos, montados na hora para os testes do Normalizador."""

import io
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw, ImageFont

FONTE_TTF = Path("C:/Windows/Fonts/arial.ttf")


def digitalizada(*linhas, angulo: float = 0.0, largura: int = 1240, altura: int = 877) -> Image.Image:
    """Uma página digitalizada a 150 dpi, meia folha A4.

    Cada linha é um texto, que começa na margem, ou uma tupla de (x, texto) para pôr colunas lado a lado.
    `angulo` gira a folha, como uma cópia torta.
    """
    if not FONTE_TTF.is_file():
        pytest.skip("fonte Arial não encontrada")
    fonte = ImageFont.truetype(str(FONTE_TTF), 30)
    imagem = Image.new("L", (largura, altura), 255)
    desenho = ImageDraw.Draw(imagem)
    for n, linha in enumerate(linhas):
        partes = [(70, linha)] if isinstance(linha, str) else linha
        for x, texto in partes:
            desenho.text((x, 70 + 46 * n), texto, font=fonte, fill=0)
    if angulo:
        imagem = imagem.rotate(angulo, resample=Image.Resampling.BICUBIC, fillcolor=255)
    return imagem


def em_branco() -> Image.Image:
    return Image.new("L", (1240, 877), 255)


def misto(*paginas: list[str] | Image.Image) -> bytes:
    """PDF com páginas de texto (lista de linhas) e páginas digitalizadas (imagem), na ordem dada."""
    final = pdfium.PdfDocument.new()
    partes = []
    for pagina in paginas:
        if isinstance(pagina, list):
            conteudo = pdf(pagina)
        else:
            saida = io.BytesIO()
            pagina.save(saida, "PDF", resolution=150)
            conteudo = saida.getvalue()
        parte = pdfium.PdfDocument(conteudo)
        partes.append(parte)
        final.import_pages(parte)
    saida = io.BytesIO()
    final.save(saida)
    for parte in [final, *partes]:
        parte.close()
    return saida.getvalue()


def _pdf(objetos: list[bytes]) -> bytes:
    saida = bytearray(b"%PDF-1.4\n")
    posicoes = []
    for numero, corpo in enumerate(objetos, 1):
        posicoes.append(len(saida))
        saida += b"%d 0 obj\n%s\nendobj\n" % (numero, corpo)
    tabela = len(saida)
    saida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    saida += b"".join(b"%010d 00000 n \n" % p for p in posicoes)
    saida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objetos) + 1, tabela)
    return bytes(saida)


def _fluxo(conteudo: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s>>\nstream\n%s\nendstream" % (len(conteudo), extra, conteudo)


def pdf(*paginas: list[str] | None, riscadas: tuple[str, ...] = ()) -> bytes:
    """Uma lista de linhas por página; None faz uma página que é só uma imagem, como a digitalizada.

    As linhas citadas em `riscadas` ganham um traço no meio, como o texto revogado.
    """
    # 1 catálogo, 2 árvore, 3 fonte, 4 imagem; depois, página e conteúdo de cada página
    filhos = b" ".join(b"%d 0 R" % (5 + 2 * i) for i in range(len(paginas)))
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (filhos, len(paginas)),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        _fluxo(
            bytes(range(256)) * 16,
            b"/Type /XObject /Subtype /Image /Width 64 /Height 64 /ColorSpace /DeviceGray /BitsPerComponent 8 ",
        ),
    ]
    for i, linhas in enumerate(paginas):
        if linhas is None:
            desenho = b"q 595 0 0 842 0 0 cm /Im0 Do Q"
        else:
            desenho = b"BT /F1 11 Tf 14 TL 50 800 Td\n"
            for linha in linhas:
                texto = linha.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                desenho += b"(%s) Tj T*\n" % texto
            desenho += b"ET"
            for n, linha in enumerate(linhas):
                if linha in riscadas:
                    y = 803.5 - 14 * n
                    desenho += b"\n0.7 w 50 %.1f m %.1f %.1f l S" % (y, 50 + 5.3 * len(linha), y)
        recursos = b"/XObject << /Im0 4 0 R >>" if linhas is None else b"/Font << /F1 3 0 R >>"
        objetos.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R /Resources << %s >> >>"
            % (6 + 2 * i, recursos)
        )
        objetos.append(_fluxo(desenho))
    return _pdf(objetos)


_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


_ESTILOS = {"": "", "riscado": "<w:strike/>", "italico": "<w:i/>", "negrito": "<w:b/>"}


def _paragrafo(partes) -> str:
    if isinstance(partes, str):
        partes = [(partes, "")]
    corridas = "".join(
        f'<w:r><w:rPr>{_ESTILOS[estilo]}</w:rPr><w:t xml:space="preserve">{escape(texto)}</w:t></w:r>'
        for texto, estilo in partes
    )
    return f"<w:p>{corridas}</w:p>"


def docx(*paragrafos, tabela: list[list[str]] | None = None) -> bytes:
    """Cada parágrafo é um texto ou uma lista de (texto, estilo): riscado, italico, negrito ou vazio."""
    corpo = "".join(_paragrafo(p) for p in paragrafos)
    if tabela:
        corpo += "<w:tbl>" + "".join(
            "<w:tr>" + "".join(f"<w:tc>{_paragrafo(c)}</w:tc>" for c in linha) + "</w:tr>" for linha in tabela
        )
        corpo += "</w:tbl>"
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        z.writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships '
            'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        )
        documento = f'<?xml version="1.0"?><w:document xmlns:w="{_W}"><w:body>{corpo}</w:body></w:document>'
        z.writestr("word/document.xml", documento)
    return saida.getvalue()
