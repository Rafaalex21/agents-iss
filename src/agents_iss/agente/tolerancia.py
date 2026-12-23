"""Conferência tolerante da evidência (A29 a A31, A40).

A conferência literal recusava cópias que o modelo fez com pequenas diferenças do trecho: o cabeçalho do pedido
ou a base legal na frente, acento, maiúscula, pontuação, hífen de quebra de linha, uma letra trocada. Aqui essas
cópias são casadas com o trecho e trocadas pelo pedaço da lei que casou, então a evidência gravada continua sendo
texto literal da lei, e é nele que a alíquota é procurada. Número diferente recusa sempre.
"""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

# A33, A37: a conferência usada fecha `execucao.tecnicas`; as anteriores são trocadas na reconferência
CONFERENCIA = (
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota "
    "de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem "
    "de um dígito lidos na lista, sem o número do parágrafo como alíquota e sem a regra geral onde o trecho dá "
    "alíquota própria"
)
CONFERENCIAS_ANTERIORES = (
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota "
    "de programa de incentivo nem de redução com condição e sem prazo como alíquota, com o item no singular e o subitem "
    "de um dígito lidos na lista",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos, sem alíquota "
    "de programa de incentivo nem de redução com condição e sem prazo como alíquota",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela, com o número do trecho nulo, com pedaços omitidos e sem alíquota "
    "de programa de incentivo",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela, com o número do trecho nulo e com pedaços omitidos",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela e com o número do trecho nulo",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota, também na linha de tabela",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto, com a regra geral como fonte "
    "da alíquota",
    "conferência tolerante a cabeçalho, acento, pontuação e cópia com 90% do texto",
)
SEMELHANCA = 0.9
MINIMO_APROXIMADO = 40  # abaixo disso, uma letra muda o sentido: só vale a cópia exata ou normalizada

_CABECALHO = re.compile(r"^\s*(?:trecho\s*)?\[\s*\d+\s*\]\s*[:.\-–—]?\s*", re.I)
_BASE_LEGAL = re.compile(r"^[^'\"“”‘’:\n]{0,120}?:\s*['\"“‘](.+?)['\"”’]?\s*$", re.S)
_SEPARADOR = re.compile(r"^\s*[:.\-–—]?\s*")
_OMISSAO = re.compile(r"\s*(?:\[\s*(?:\.{2,}|…)\s*\]|\(\s*(?:\.{2,}|…)\s*\)|\.{3,}|…)\s*")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass
class Casamento:
    texto: str  # o pedaço do trecho, como está na lei
    motivo: str | None  # a tolerância usada; None quando a cópia é literal


def localizar(evidencia: str, texto: str) -> str | None:
    """A evidência como está no trecho, se aparece nele; só os espaços podem diferir."""
    palavras = evidencia.split()
    if not palavras:
        return None
    achado = re.search(r"\s+".join(map(re.escape, palavras)), texto)
    return achado.group(0) if achado else None


def tirar_cabecalho(evidencia: str, rotulos=()) -> str:
    """A29: tira o `[123] art. 10` do pedido, ou a base legal com dois-pontos e aspas, da frente da citação."""
    sem = _CABECALHO.sub("", evidencia)
    base = _BASE_LEGAL.match(sem)
    if base:
        return base.group(1).strip()
    baixa = " ".join(sem.split()).lower()
    for rotulo in sorted({" ".join(r.split()).lower() for r in rotulos if r}, key=len, reverse=True):
        if baixa.startswith(rotulo) and not baixa[len(rotulo) : len(rotulo) + 1].isalnum():
            palavras = len(rotulo.split())
            partes = sem.split(None, palavras)
            resto = _SEPARADOR.sub("", partes[palavras]) if len(partes) > palavras else ""
            if resto:
                return resto
    return sem


def _normalizar(texto: str) -> tuple[str, list[int]]:
    """Minúsculas sem acento, pontuação vira espaço, hífen de quebra de linha some; e a posição de cada letra no
    original."""
    saida: list[str] = []
    mapa: list[int] = []
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c in "-‐‑" and saida and saida[-1].isalnum():
            j = i + 1
            while j < n and texto[j].isspace():
                j += 1
            if j > i + 1 and j < n and texto[j].isalpha() and texto[j].islower():
                i = j  # servi-\nços: a palavra continua na linha de baixo
                continue
        for ch in unicodedata.normalize("NFKD", c):
            if unicodedata.combining(ch):
                continue
            ch = ch.lower()
            if ch.isalnum() or ch == "%":
                saida.append(ch)
                mapa.append(i)
            elif saida and saida[-1] != " ":
                saida.append(" ")
                mapa.append(i)
        i += 1
    while saida and saida[-1] == " ":
        saida.pop()
        mapa.pop()
    return "".join(saida), mapa


def _numeros(texto: str) -> list[str]:
    return [n.replace(",", ".") for n in _NUMERO.findall(texto)]


def _pedaco(texto: str, mapa: list[int], inicio: int, fim: int) -> str:
    """O trecho original entre as letras normalizadas inicio e fim (exclusive), estendido até o fim das palavras."""
    a, b = mapa[inicio], mapa[fim - 1] + 1
    while a > 0 and texto[a - 1].isalnum():
        a -= 1
    while b < len(texto) and texto[b].isalnum():
        b += 1
    return texto[a:b]


def casar(evidencia: str, texto: str, rotulos=()) -> Casamento | None:
    """O pedaço do trecho que a evidência copia, ou None."""
    literal = localizar(evidencia, texto)
    if literal:
        return Casamento(literal, None)
    sem = tirar_cabecalho(evidencia, rotulos)
    if sem != evidencia:
        literal = localizar(sem, texto)
        if literal:
            return Casamento(literal, "evidência conferida sem o cabeçalho ou a base legal copiados na frente")
    procurada, _ = _normalizar(sem)
    if not procurada:
        return None
    normal, mapa = _normalizar(texto)
    inicio = normal.find(procurada)
    if inicio >= 0:
        pedaco = _pedaco(texto, mapa, inicio, inicio + len(procurada))
        if _numeros(pedaco) == _numeros(sem):
            return Casamento(pedaco, "evidência conferida sem diferença de acento, maiúscula, pontuação ou hífen")
        return None
    if len(procurada) < MINIMO_APROXIMADO:
        return None
    longo = SequenceMatcher(None, procurada, normal, autojunk=False).find_longest_match(
        0, len(procurada), 0, len(normal)
    )
    if longo.size < 8:
        return None
    folga = len(procurada) // 5
    janela_ini = max(0, longo.b - longo.a - folga)
    janela = normal[janela_ini : min(len(normal), longo.b + len(procurada) - longo.a + folga)]
    blocos = [b for b in SequenceMatcher(None, procurada, janela, autojunk=False).get_matching_blocks() if b.size]
    if not blocos:
        return None
    ini, fim = blocos[0].b, blocos[-1].b + blocos[-1].size
    semelhanca = SequenceMatcher(None, procurada, janela[ini:fim], autojunk=False).ratio()
    if semelhanca < SEMELHANCA:
        return None
    pedaco = _pedaco(texto, mapa, janela_ini + ini, janela_ini + fim)
    if _numeros(pedaco) != _numeros(sem):
        return None
    return Casamento(pedaco, f"evidência conferida com {int(semelhanca * 100)}% do texto igual ao trecho")


def casar_pedacos(evidencia: str, texto: str, minimo: int, rotulos=()) -> list[str]:
    """A40: os pedaços do trecho que a evidência copia quando omite texto com `[...]`, na ordem da lei; ou nada."""
    pedacos = [p for p in _OMISSAO.split(evidencia) if p.strip()]
    if len(pedacos) < 2 or any(len(" ".join(p.split())) < minimo for p in pedacos):
        return []
    casados, resto = [], texto
    for pedaco in pedacos:
        casamento = casar(pedaco, resto, rotulos)
        if casamento is None:
            return []
        casados.append(casamento.texto)
        resto = resto[resto.index(casamento.texto) + len(casamento.texto) :]
    return casados
