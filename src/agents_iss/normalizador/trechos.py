"""Corta os blocos em trechos rotulados por artigo, item da lista de serviços ou linha de tabela (RF-05)."""

import re
from collections import Counter

from .blocos import Bloco, Linha, Tabela

PREAMBULO = "preâmbulo"
TAMANHO_MAXIMO = 3000
ROTULOS_DE_LEI = ("art. ", "item ", "tabela ")

_PALAVRA = r"(?:Art(?:igo)?|ART(?:IGO)?)"
# atômico: sem ele, a busca "desiste" do º para escapar da negativa que reconhece referência
_ARTIGO = re.compile(
    rf"^(?>{_PALAVRA}\.?\s*(\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:\s*(?:[ºª°]|o(?![A-Za-zÀ-ÿ])))?"
    r"(?:-([A-Z])(?![A-Za-zÀ-ÿ0-9])|\s([A-Z])[-–](?!\s*\d))?)"
    r"(?!\s*,)(?!\.?\s+(?:desta|deste|da|do|das|dos|e|ou|a|à|ao)\b)"
)
# artigo que começa no meio da linha, como nos PDFs
_ARTIGO_NO_MEIO = re.compile(rf"\s*(?={_PALAVRA}\.?\s*\d)")
_NUMERO = rf"{_PALAVRA}\.?\s*\d+(?:\.\d{{3}})*"
# depois de fim de frase basta a pontuação que segue o número
_APOS_PONTO = re.compile(rf"{_NUMERO}\s*(?:[ºª°.\-–—]|o\b)")
# depois de uma palavra, só quando o texto do artigo começa com maiúscula
_ABERTURA = re.compile(rf"{_NUMERO}\s*(?:[ºª°]|o\b)?(?:-[A-Z]\b)?\s*[.\-–—]?\s*[A-ZÀ-Ý]")
_ULTIMA_PALAVRA = re.compile(r"[^\W\d_]+$")
_ANTES_DE_REFERENCIA = frozenset(
    "o a os as do da dos das no na nos nas ao aos à às pelo pela pelos pelas de em e ou com por para que como "
    "ver vide cf conforme neste nesta nesse nessa deste desta desse dessa este esta esse essa aquele aquela "
    "novo nova referido referida citado citada mesmo mesma seu sua um uma".split()
)
# item que começa no meio da linha, depois de fim de frase
_ITEM_NO_MEIO = re.compile(
    r"(?<=[.;)])\s+(?=\d{1,2}\.\d{2}\s*[-–—]\s*[A-ZÀ-Ý(]|\d{1,2}\s*[-–—]\s*(?i:serviços)\b)"
)
# marcador de lista que sobra na extração de alguns PDFs
_MARCADOR = re.compile(r"^o\s+(?=(?:Art|ART)\.?\s*\d|ANEXO\b|TABELA\b)")
_ITEM = re.compile(
    r"^(\d{1,2}\.\d{2}(?:\.\d{1,3})?)(?!\d|,\d|\.\d|%)\s*[-–—.):]?\s*(?=[A-Za-zÀ-ÿ]|\((?i:vetado|revogado))"
)
_ITEM_INTEIRO = re.compile(r"^(\d{1,2})\s*[-–—.]\s*(?=(?i:serviços?)\b)")
# subitem de um dígito só vale antes de "Serviços": "2.5 vezes" não é item
_SUBITEM_CURTO = re.compile(r"^(\d{1,2}\.\d)(?!\d)\s*[-–—.]?\s*(?=(?i:serviços?)\b)")
# documento que é, ele mesmo, um anexo
_ABRE_ANEXO = re.compile(r"^ANEXO\s+(?:[IVXLC]+|\d+|ÚNICO)\b")
_DISPOSITIVO = re.compile(r"^(?:§|Par[áa]grafo\b|[IVXLC]+\s*[-–—])")
_ALINEA = re.compile(r"^[a-z]\)")
_DIVISAO = re.compile(
    r"^(?:LIVRO|T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|SUBSE[ÇC][ÃA]O|ANEXO|TABELA|"
    r"Livro|T[íi]tulo|Cap[íi]tulo|Se[çc][ãa]o|Subse[çc][ãa]o|Anexo)\b"
)
_NUMERO_DE_PAGINA = re.compile(r"^(?:p[áa]gina\s*)?\d+\s*(?:/|de)\s*\d+$", re.I)
_NAO_E_CABECALHO = re.compile(r"%|R\$|UPF|(?i:revogad|vetad)")
_CODIGO_DE_TABELA = re.compile(r"\d{1,2}\.\d{1,2}(?![\d%])")
_LINHA_DE_GRUPO = re.compile(r"(\d{1,2})\.(\d{1,2})(?![\d.,%])")
GRUPO_MAXIMO = 600
REPETICOES = 8
SUBTITULOS = 6  # linhas curtas que ainda contam como parte de um título


def _artigo(texto: str) -> str | None:
    achado = _ARTIGO.match(texto)
    if not achado:
        return None
    numero, letra = achado[1].replace(".", ""), achado[2] or achado[3]
    return f"art. {numero}-{letra}" if letra else f"art. {numero}"


def _item(texto: str) -> str | None:
    achado = _ITEM.match(texto) or _ITEM_INTEIRO.match(texto) or _SUBITEM_CURTO.match(texto)
    return f"item {achado[1]}" if achado else None


def _titulo(linha: Linha) -> bool:
    if linha.texto[0].islower():
        return False  # é o fim de uma frase que o PDF marcou como título
    if _DISPOSITIVO.match(linha.texto) or _ALINEA.match(linha.texto):
        return False  # inciso, parágrafo ou alínea nunca é título
    return linha.titulo or bool(_DIVISAO.match(linha.texto) and len(linha.texto) <= 80 and linha.texto[-1] != ".")


def _sem_repeticoes(blocos: list[Bloco]) -> list[Bloco]:
    """Tira números de página e o cabeçalho que se repete em todas as páginas."""
    vezes = Counter(b.texto for b in blocos if isinstance(b, Linha))

    def cabecalho(texto: str) -> bool:
        if vezes[texto] < REPETICOES or not 8 <= len(texto) <= 150 or _NAO_E_CABECALHO.search(texto):
            return False
        estrutural = (_artigo, _item, _DISPOSITIVO.match, _ALINEA.match, _DIVISAO.match)
        return not any(reconhece(texto) for reconhece in estrutural)

    return [
        b
        for b in blocos
        if isinstance(b, Tabela) or not (_NUMERO_DE_PAGINA.match(b.texto) or cabecalho(b.texto))
    ]


def _comeca_artigo(antes: str, depois: str) -> bool:
    if antes.count("“") > antes.count("”") or not _artigo(depois):
        return False  # citação aberta ou simples referência
    if not antes:
        return False
    if antes[-1] in ".;:)”" or antes[-1].isdigit():
        return bool(_APOS_PONTO.match(depois))
    palavra = _ULTIMA_PALAVRA.search(antes)
    return bool(palavra and palavra[0].lower() not in _ANTES_DE_REFERENCIA and _ABERTURA.match(depois))


def _partir(linha: Linha) -> list[Linha]:
    """Separa os artigos e itens que começam no meio da linha."""
    texto, partes, inicio = _MARCADOR.sub("", linha.texto), [], 0
    cortes = [
        a for a in _ARTIGO_NO_MEIO.finditer(texto) if _comeca_artigo(texto[: a.start()], texto[a.end() :])
    ]
    cortes += [
        a for a in _ITEM_NO_MEIO.finditer(texto) if texto[: a.start()].count("“") <= texto[: a.start()].count("”")
    ]
    for achado in sorted(cortes, key=lambda a: a.start()):
        partes.append(texto[inicio : achado.start()].strip())
        inicio = achado.end()
    partes.append(texto[inicio:])
    return [Linha(p, linha.titulo and n == 0, linha.italico, linha.pagina) for n, p in enumerate(partes) if p]


def _dividir(texto: str, limite: int = TAMANHO_MAXIMO) -> list[str]:
    """Partes de até TAMANHO_MAXIMO, cortando de preferência entre linhas, depois entre frases."""
    pedacos: list[tuple[str, str]] = []  # (texto, separador que vem antes)
    for linha in texto.split("\n"):
        separador = "\n"
        while len(linha) > limite:
            corte = max(linha.rfind(". ", 0, limite), linha.rfind("; ", 0, limite)) + 1
            if corte <= 0:
                corte = linha.rfind(" ", 0, limite + 1)
            if corte <= 0:
                corte = limite
            pedacos.append((linha[:corte].rstrip(), separador))
            linha, separador = linha[corte:].lstrip(), " "
        pedacos.append((linha, separador))
    partes: list[str] = []
    for pedaco, separador in pedacos:
        if partes and len(partes[-1]) + 1 + len(pedaco) <= limite:
            partes[-1] += separador + pedaco
        else:
            partes.append(pedaco)
    return partes


class _Montagem:
    def __init__(self):
        self.trechos: list[list] = []  # [rótulo, linhas, páginas lidas por OCR]
        self.secao = PREAMBULO  # o artigo (ou anexo) a que pertence o texto sem rótulo próprio
        self.aberto: list | None = None
        self.titulos: list[str] = []
        self.paginas_dos_titulos: set[int] = set()
        self.pagina: int | None = None  # a página lida por OCR de onde vem a linha atual
        self.subtitulos = 0
        self.ultima_tabela = 0  # a tabela depois da qual ainda não veio artigo

    def abrir(self, rotulo: str, *linhas: str) -> None:
        paginas = self.paginas_dos_titulos | ({self.pagina} if linhas and self.pagina else set())
        self.aberto = [rotulo, [*self.titulos, *linhas], paginas]
        self.titulos, self.paginas_dos_titulos = [], set()
        self.trechos.append(self.aberto)

    def titulo(self, texto: str) -> None:
        self.titulos.append(texto)
        if self.pagina:
            self.paginas_dos_titulos.add(self.pagina)

    def linha(self, linha: Linha) -> None:
        texto, self.pagina = linha.texto, linha.pagina
        artigo, item = _artigo(texto), _item(texto)
        if not self.trechos and _ABRE_ANEXO.match(texto):
            self.secao = "anexo"
            self.abrir(self.secao, texto)
            return
        if artigo:
            self.secao, self.ultima_tabela = artigo, 0
            self.abrir(artigo, texto)
        elif item:
            self.abrir(item, texto)
        elif self.secao != PREAMBULO and _titulo(linha):
            if texto.startswith(("ANEXO", "Anexo", "TABELA")):
                self.secao = "anexo"
            self.titulo(texto)
            self.aberto, self.subtitulos = None, 0
        elif (
            self.titulos
            and self.subtitulos < SUBTITULOS
            and (texto.isupper() or (len(texto) <= 80 and texto[-1] not in ".;:"))
        ):
            self.titulo(texto)  # subtítulo
            self.subtitulos += 1
        elif self.aberto is None or self.titulos:
            solto = self.ultima_tabela and not self.titulos and self.secao.startswith("art. ")
            if solto and not (_DISPOSITIVO.match(texto) or _ALINEA.match(texto)):
                self.abrir(f"após tabela {self.ultima_tabela}", texto)
            else:
                self.abrir(self.secao, texto)
        elif _DISPOSITIVO.match(texto) and self.aberto[0].startswith(("item ", "após tabela")):
            self.abrir(self.secao, texto)
        else:
            self.aberto[1].append(texto)
            if self.pagina:
                self.aberto[2].add(self.pagina)

    def tabela(self, numero: int, tabela: Tabela) -> None:
        self.pagina = None
        # T35: as linhas sem número no começo, até três, formam o cabeçalho (a segunda pode dizer a unidade)
        topo = 0
        while topo < min(3, len(tabela.linhas) - 1) and _cabecalho(tabela.linhas[topo]):
            topo += 1
        celulas = [*_destrocar(tabela.linhas[:topo], tabela.linhas[topo:]), *tabela.linhas[topo:]]
        linhas = [" | ".join(linha).rstrip(" |") for linha in celulas]
        cabecalho = "\n".join(linhas[:topo]) or None
        linhas = linhas[topo:]
        grupo = None  # T38: (N, a linha N.0 que abriu o grupo)
        for n, texto in enumerate(linhas, 1):
            codigo = _LINHA_DE_GRUPO.match(texto)
            abre = codigo and int(codigo[2]) == 0
            if not codigo or abre or not grupo or grupo[0] != codigo[1]:
                grupo = (codigo[1], texto) if abre and len(texto) <= GRUPO_MAXIMO else None
            do_grupo = [grupo[1]] if grupo and not abre else []
            self.abrir(f"tabela {numero}, linha {n}", *([cabecalho] if cabecalho else []), *do_grupo, texto)
            self.aberto.append(len(self.aberto[1]) - 1)  # T36: quantas linhas vêm antes da linha de dados
        self.aberto, self.ultima_tabela = None, numero

    def terminar(self) -> list[tuple[str, str, str | None]]:
        if self.titulos:
            self.abrir(self.secao)
        saida = []
        for rotulo, linhas, paginas, *antes in self.trechos:
            partes = _dividir("\n".join(linhas))
            topo = "\n".join(linhas[: antes[0]]) if antes else ""
            if len(partes) > 1 and topo and len(topo) <= TAMANHO_MAXIMO // 2:
                # T36: cada pedaço da linha de tabela leva o cabeçalho
                partes = [f"{topo}\n{p}" for p in _dividir(linhas[-1], TAMANHO_MAXIMO - len(topo) - 1)]
            saida += [(rotulo, parte, ",".join(map(str, sorted(paginas))) or None) for parte in partes]
        return saida


def _cabecalho(celulas: list[str]) -> bool:
    """T35: linha de cabeçalho é a que não tem célula começando por número (`BASE DE CÁLCULO 2026` é cabeçalho)."""
    return not any(c.strip()[:1].isdigit() for c in celulas)


def _destrocar(cabecalho: list[list[str]], dados: list[list[str]]) -> list[list[str]]:
    """T37: desfaz a troca dos títulos CÓDIGO e ALÍQUOTA que a conversão do PDF faz, se a tabela a comprova."""
    if len(cabecalho) < 2:
        return cabecalho
    titulos = [c.strip().lower() for c in cabecalho[0]]
    if titulos.count("alíquota") != 1 or titulos.count("código") != 1:
        return cabecalho
    aliquota, codigo = titulos.index("alíquota"), titulos.index("código")

    def coluna(linhas: list[list[str]], n: int) -> list[str]:
        return [linha[n] for linha in linhas if n < len(linha) and linha[n]]

    if any("%" in c for c in coluna(cabecalho, aliquota)) or not any("%" in c for c in coluna(cabecalho, codigo)):
        return cabecalho
    valores = coluna(dados, aliquota)
    codigos = [achado[0] for v in valores if (achado := _CODIGO_DE_TABELA.match(v))]
    if len(codigos) < 3 or len(codigos) < 0.8 * len(valores) or len(set(codigos)) < 0.9 * len(codigos):
        return cabecalho
    primeira = list(cabecalho[0])
    primeira[aliquota], primeira[codigo] = primeira[codigo], primeira[aliquota]
    return [primeira, *cabecalho[1:]]


def _continuacoes(blocos: list[Bloco]) -> list[Bloco]:
    """T34: a tabela que o PDF partiu na virada da página volta a ser uma, com o cabeçalho da primeira parte."""
    saida: list[Bloco] = []
    for bloco in blocos:
        anterior = saida[-1] if saida else None
        if (
            isinstance(bloco, Tabela)
            and isinstance(anterior, Tabela)
            and max(map(len, bloco.linhas)) == max(map(len, anterior.linhas))
            and not _cabecalho(bloco.linhas[0])
        ):
            saida[-1] = Tabela(anterior.linhas + bloco.linhas)
        else:
            saida.append(bloco)
    return saida


def segmentar(blocos: list[Bloco]) -> list[tuple[str, str, str | None]]:
    """(rótulo, texto, páginas lidas por OCR) na ordem do documento. As páginas vêm como "3,4", ou None."""
    montagem = _Montagem()
    tabelas = 0
    for bloco in _continuacoes(_sem_repeticoes(blocos)):
        if isinstance(bloco, Tabela):
            tabelas += 1
            montagem.tabela(tabelas, bloco)
            continue
        for linha in _partir(bloco):
            montagem.linha(linha)
    return montagem.terminar()
