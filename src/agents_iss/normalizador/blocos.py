"""Transforma uma fotografia numa sequência de linhas e tabelas, sem o texto que não vale mais.

Fica de fora o texto riscado (revogado) e a "redação anterior" das leis consolidadas.
"""

import re
import unicodedata
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser


@dataclass
class Linha:
    texto: str
    titulo: bool = False
    italico: bool = False  # a maior parte das letras
    pagina: int | None = None  # a página, quando a linha veio do OCR


@dataclass
class Tabela:
    linhas: list[list[str]]


Bloco = Linha | Tabela

_INVISIVEIS = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")
_ENFEITES = re.compile("[♦◦▫◙♠▪■●]")  # marcadores de página de PDFs anotados
_LETRA = re.compile(r"[^\W_]")
# uma célula assim mostra que a "tabela" é só diagramação de um texto de lei
_CELULA_DE_TEXTO = re.compile(r"^(?:(?:Art|ART)(?:igo|IGO)?\.?\s*\d|§|Par[áa]grafo [úu]nico|(?:[IVXLC]+\s*[-–—]|[a-z]\))$)")
_CELULA_LONGA = 600
_REDACAO_ANTERIOR = re.compile(r"^\(?\s*reda[çc][ãa]o\s+(?:anterior|original)\b[\s:)]*", re.I)
_DIVISAO = re.compile(r"^(?:LIVRO|T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|SUBSE[ÇC][ÃA]O|ANEXO|ART)", re.I)


def limpar(texto: str) -> str:
    """Texto sem caracteres invisíveis nem espaços repetidos, para a evidência literal conferir."""
    texto = _INVISIVEIS.sub("", unicodedata.normalize("NFC", texto))
    return " ".join(_ENFEITES.sub(" ", texto).split())


def _tabela_ou_texto(linhas: list[list[str]]) -> tuple[list[Linha], Tabela | None]:
    """Separa o título da tabela. Sem tabela de dados, devolve (todas as células como texto, None)."""
    linhas = [linha for linha in linhas if any(linha)]
    celulas = [c for linha in linhas for c in linha if c]
    dados = sum(sum(bool(c) for c in linha) >= 2 for linha in linhas)
    # T33: uma nota longa aqui e ali não desfaz a tabela de alíquotas; texto longo em metade das linhas é diagramação
    longas = sum(len(c) > _CELULA_LONGA for c in celulas)
    if dados < 2 or longas * 2 >= dados or any(_CELULA_DE_TEXTO.match(c) for c in celulas):
        return [Linha(c) for c in celulas], None
    antes = []
    while sum(bool(c) for c in linhas[0]) < 2:
        antes += [Linha(c) for c in linhas.pop(0) if c]
    return antes, Tabela(linhas)


# ---------- HTML ----------

_FORA = "script, style, noscript, template, iframe, svg, select, button, nav, header, footer"
_RISCADO = re.compile(r"text-decoration(?:-line)?\s*:[^;]*line-through", re.I)
_PRINCIPAL = ("#div-conteudo-lei", ".bx-retornaLei", "main", "article")
_TITULOS = {f"h{i}" for i in range(1, 7)}
_BLOCOS = _TITULOS | set(
    "address article aside blockquote body br caption center dd div dl dt fieldset figure form hr li main ol p pre "
    "section table tbody td tfoot th thead tr ul".split()
)


def decodificar(conteudo: bytes) -> str:
    """O charset que a página declara nem sempre é o real: decide pelos bytes."""
    if conteudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        return conteudo.decode("utf-16", errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    texto = conteudo.decode("utf-8-sig", errors="replace")
    ruins = texto.count("\ufffd")
    bons = sum(c > "\x7f" for c in texto) - ruins
    # UTF-8 com um ou outro byte estragado; senão, é a codificação antiga do Windows
    return texto if bons > 10 * ruins else conteudo.decode("cp1252", errors="replace")


class _Leitor:
    def __init__(self):
        self.blocos: list[Bloco] = []
        self.tabelas_de_texto = set()
        self._partes: list[tuple[str, bool]] = []
        self._titulo = False

    def fechar_linha(self) -> None:
        texto = limpar("".join(t for t, _ in self._partes))
        if texto:
            letras = sum(len(_LETRA.findall(t)) for t, _ in self._partes)
            italicas = sum(len(_LETRA.findall(t)) for t, italico in self._partes if italico)
            self.blocos.append(Linha(texto, self._titulo, bool(letras) and italicas * 2 >= letras))
        self._partes = []

    def ler(self, no, italico: bool = False, pre: bool = False) -> None:
        for filho in no.iter(include_text=True):
            tag = filho.tag
            if tag == "-text":
                pedacos = filho.text_content.split("\n") if pre else [filho.text_content]
                for n, pedaco in enumerate(pedacos):
                    if n:
                        self.fechar_linha()
                    self._partes.append((pedaco, italico))
                continue
            if tag.startswith("-") or tag.startswith("_"):
                continue
            estilo = (filho.attributes.get("style") or "").replace(" ", "").lower()
            inclinado = italico or tag in ("i", "em") or "font-style:italic" in estilo
            if tag == "table" and self._ler_tabela(filho):
                continue
            if tag in _BLOCOS:
                self.fechar_linha()
                titulo_antes = self._titulo
                self._titulo = titulo_antes or tag in _TITULOS
                self.ler(filho, inclinado, pre or tag == "pre")
                self.fechar_linha()
                self._titulo = titulo_antes
            else:
                self.ler(filho, inclinado, pre)

    def _ler_tabela(self, tabela) -> bool:
        """Lê uma tabela de dados. Devolve False para a de diagramação, que é lida como texto comum."""
        if len(tabela.css("table")) > 1:  # o próprio nó conta
            return False
        linhas = []
        for tr in tabela.css("tr"):
            celulas = []
            for celula in tr.iter():
                if celula.tag in ("td", "th"):
                    interno = _Leitor()
                    interno.ler(celula)
                    interno.fechar_linha()
                    celulas.append(" ".join(b.texto for b in interno.blocos if isinstance(b, Linha)))
            linhas.append(celulas)
        antes, dados = _tabela_ou_texto(linhas)
        if dados is None:
            return False
        self.fechar_linha()
        legenda = tabela.css_first("caption")
        if legenda and limpar(legenda.text()):
            self.blocos.append(Linha(limpar(legenda.text())))
        self.blocos += [*antes, dados]
        return True


def de_html(conteudo: bytes) -> list[Bloco]:
    arvore = LexborHTMLParser(decodificar(conteudo))
    fora = arvore.css(_FORA)
    fora += arvore.css("strike, s, del")
    fora += [n for n in arvore.css("[style]") if _RISCADO.search(n.attributes.get("style") or "")]
    ordem = {no.mem_id: n for n, no in enumerate(arvore.root.traverse())}
    unicos = {no.mem_id: no for no in fora}
    # de trás para a frente, para o filho sair antes do pai
    for no in sorted(unicos.values(), key=lambda no: ordem.get(no.mem_id, 0), reverse=True):
        no.decompose()
    raiz = arvore.body or arvore.root
    for seletor in _PRINCIPAL:
        achados = arvore.css(seletor)
        if len(achados) == 1 and len(limpar(achados[0].text(separator=" "))) >= 200:
            raiz = achados[0]
            break
    leitor = _Leitor()
    leitor.ler(raiz)
    leitor.fechar_linha()
    return _sem_redacao_anterior(leitor.blocos)


# ---------- Markdown (saída do AnyDoc para PDF, DOC, DOCX, ODT e RTF) ----------

_RISCADOS_MD = (
    re.compile(r"(?<!\\)<(s|strike|del)>.*?</\1>", re.S),
    re.compile(r"(?<!\\)~~(?=\S)(?:(?!\n[ \t]*\n).)+?(?<=\S)~~", re.S),
)
# o endereço do link: <...>, um caractere comum ou (...). As alternativas não se sobrepõem (o "<" só abre a
# primeira, a barra só abre o escape), para o texto de um documento baixado não travar a expressão
_ENDERECO = r"\((?:<[^>]*>|[^()\s<]|\([^()]*\))*\)"
_IMAGEM = re.compile(r"(?<!\\)!\[[^\]]*\]" + _ENDERECO)
_LIGACAO = re.compile(r"(?<!\\)\[((?:\\.|[^\[\]\\])*)\]" + _ENDERECO)
_QUEBRA = re.compile(r"(?<!\\)<br\s*/?>", re.I)
_MARCA_HTML = re.compile(r"(?<!\\)</?(?:u|sup|sub|span|b|i|em|strong)\b[^<>]*>", re.I)
_BARRA = re.compile(r"(?<!\\)\|")
_SEPARADOR = re.compile(r"^\|[\s:|-]*\|$")
_ITEM_DE_LISTA = re.compile(r"^(?:[-+*]|>)\s+")
_ASTERISCOS = re.compile(r"\\.|\*+", re.S)
# notas de redação antiga entre dois traços compridos (modelo de Salvador)
_TRACO = re.compile(r"(\**(?:\\?_){10,}\**)")
_NOTA = re.compile(r"[\s*#]*(?:NOTA\b|Nota ?\d*:|(?i:reda[çc][ãa]o\s+(?:atual|anterior|original)))")
# artigo no começo de um parágrafo, possivelmente depois de títulos
_ARTIGO_EM_PARAGRAFO = re.compile(r"(?m)^[ \t*#]*(?:Art|ART)\.?\s*(\d+)(?:\s*[ºª°])?(?:-([A-Z])\b)?")


def _formatacao(texto: str) -> list[tuple[str, bool]]:
    """Tira os marcadores de negrito e itálico e os escapes. Devolve as linhas e se cada uma é itálica."""
    abertos: dict[int, list[int]] = {1: [], 2: []}
    cortes: dict[int, int] = {}  # posição -> quantos asteriscos saem
    italicos: list[tuple[int, int]] = []
    for achado in _ASTERISCOS.finditer(texto):
        if achado[0][0] != "*":
            continue
        inicio, fim = achado.span()
        abre = fim < len(texto) and not texto[fim].isspace()
        fecha = inicio > 0 and not texto[inicio - 1].isspace()
        for tamanho in (2, 1):
            if not (fim - inicio) & tamanho:
                continue
            if fecha and abertos[tamanho]:
                outro = abertos[tamanho].pop()
                for posicao in (outro, inicio):
                    cortes[posicao] = cortes.get(posicao, 0) + tamanho
                if tamanho == 1:
                    italicos.append((outro, inicio))
            elif abre:
                abertos[tamanho].append(inicio)

    linhas, atual, letras, inclinadas = [], [], 0, 0
    posicao = 0
    while posicao <= len(texto):
        c = texto[posicao] if posicao < len(texto) else "\n"
        if posicao in cortes:
            posicao += cortes[posicao]
            continue
        if c == "\\":
            seguinte = texto[posicao + 1 : posicao + 2]
            if seguinte in ("", "\n"):  # quebra de linha forçada
                posicao += 1
                continue
            if not seguinte.isalnum() and not seguinte.isspace():  # escape: fica só o caractere
                c = seguinte
                posicao += 1
        if c == "\n":
            linhas.append(("".join(atual), bool(letras) and inclinadas * 2 >= letras))
            atual, letras, inclinadas = [], 0, 0
        else:
            atual.append(c)
            if c.isalnum():
                letras += 1
                inclinadas += any(a < posicao < b for a, b in italicos)
        posicao += 1
    return linhas


def _bloco_de_texto(linhas: list[str]) -> list[Linha]:
    """As linhas de um parágrafo do Markdown. A frase quebrada no meio volta a ser uma linha."""
    saida: list[Linha] = []
    for texto, italico in _formatacao("\n".join(linhas)):
        titulo = re.match(r"^\s*#{1,6}\s+", texto)
        if titulo:
            texto = texto[titulo.end() :]
        texto = limpar(_ITEM_DE_LISTA.sub("", texto.strip()))
        if not _LETRA.search(texto):
            continue
        anterior = saida[-1] if saida else None
        continua = (
            anterior
            and not titulo
            and not anterior.titulo
            and anterior.italico == italico
            and anterior.texto[-1] not in ".;:!?"
            and texto[0].islower()
            and not re.match(r"^[a-z]\)", texto)
        )
        if continua:
            anterior.texto = f"{anterior.texto} {texto}"
        else:
            saida.append(Linha(texto, bool(titulo), italico))
    return saida


def _sem_notas(markdown: str) -> str:
    """Tira as notas. A que não tem traço de fecho acaba onde aparece um artigo posterior ao vigente."""
    partes = _TRACO.split(markdown)  # texto, traço, texto, traço, texto...
    vigente = (0, "")

    def numeros(texto: str):
        return ((a.start(), (int(a[1]), a[2] or "")) for a in _ARTIGO_EM_PARAGRAFO.finditer(texto))

    saida, posicao = [partes[0]], 2
    vigente = max((n for _, n in numeros(partes[0])), default=vigente)
    while posicao < len(partes):
        traco, texto = partes[posicao - 1], partes[posicao]
        fechada = posicao < len(partes) - 1
        if fechada and _NOTA.match(texto):
            volta = next((onde for onde, n in numeros(texto) if n > vigente), None)
            if volta is None:
                saida += ["\n\n", partes[posicao + 2]]  # o traço que fechou a nota não abre outra
                vigente = max([vigente, *(n for _, n in numeros(partes[posicao + 2]))])
                posicao += 4
                continue
            traco, texto = "\n\n", texto[volta:]
        saida += [traco, texto]
        vigente = max([vigente, *(n for _, n in numeros(texto))])
        posicao += 2
    return "".join(saida)


def de_markdown(markdown: str) -> list[Bloco]:
    markdown = _sem_notas(markdown.replace("\r\n", "\n"))
    for padrao in _RISCADOS_MD:
        markdown = padrao.sub("", markdown)
    markdown = _LIGACAO.sub(r"\1", _IMAGEM.sub("", markdown))
    markdown = _MARCA_HTML.sub("", markdown)

    blocos: list[Bloco] = []
    texto: list[str] = []
    tabela: list[list[str]] = []

    def fechar() -> None:
        if texto:
            blocos.extend(_bloco_de_texto(texto))
            texto.clear()
        if tabela:
            antes, dados = _tabela_ou_texto(tabela)
            blocos.extend([*antes, dados] if dados else antes)
            tabela.clear()

    for linha in markdown.split("\n"):
        aparada = linha.strip()
        if aparada.startswith("|"):
            if texto:
                fechar()
            if _SEPARADOR.match(aparada):
                continue
            partes = _BARRA.split(aparada.removeprefix("|").removesuffix("|"))
            celulas = [" ".join(t for t, _ in _formatacao(_QUEBRA.sub(" ", c))) for c in partes]
            tabela.append([limpar(c) if _LETRA.search(c) else "" for c in celulas])
            continue
        if tabela or not aparada:
            fechar()
        if aparada:
            texto.extend(_QUEBRA.split(aparada))
    fechar()
    return _sem_redacao_anterior(blocos)


# ---------- redação anterior ----------


def _sem_redacao_anterior(blocos: list[Bloco]) -> list[Bloco]:
    """Depois do aviso "Redação anterior", o texto antigo vem em itálico, ou ainda no próprio título."""
    saida: list[Bloco] = []
    pulando = titulo_longo = False
    for bloco in blocos:
        if isinstance(bloco, Linha):
            aviso = _REDACAO_ANTERIOR.match(bloco.texto)
            if aviso:
                pulando, titulo_longo = True, bloco.titulo and aviso.end() < len(bloco.texto)
                continue
            if pulando and (
                bloco.italico
                or (bloco.titulo and (bloco.texto[0].islower() or (titulo_longo and not _DIVISAO.match(bloco.texto))))
            ):
                continue
        pulando = False
        saida.append(bloco)
    return saida
