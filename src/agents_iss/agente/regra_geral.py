"""A regra geral da lei (`demais serviços: 5%`), que vale para o subitem que a lei não cita (A34 a A36)."""

import re

_DEMAIS = re.compile(r"\bdemais\s+(?:servi[çc]os|atividades|itens|subitens)\b", re.I)
_PROGRAMA = re.compile(r"\bno\s+[âa]mbito\s+do\s+programa\b", re.I)
_PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s*%|\bpor\s+cento\b", re.I)
_COLUNA = " | "  # o separador das células na linha de tabela (trechos.py)
_NUMERO_NA_CELULA = re.compile(r"\s*\d+(?:[.,]\d+)?(?![\d.,])")
# fim de cláusula: ponto e vírgula, ponto seguido de maiúscula ou parêntese, ou o começo de um inciso ou alínea
_CORTE = re.compile(r";|\.\s+(?=[A-ZÁÂÃÉÊÍÓÔÕÚ(§])|\s(?=(?:[IVXLC]+|\d{1,2}|[a-z])\s*[-–—)]\s)")


def clausulas(texto: str) -> list[str]:
    partes, inicio = [], 0
    for corte in _CORTE.finditer(texto):
        partes.append(texto[inicio : corte.start()])
        inicio = corte.end()
    partes.append(texto[inicio:])
    return [p.strip(" .;\n\t") for p in partes if p.strip(" .;\n\t")]


def _em_tabela(texto: str) -> list[str]:
    """A38: na linha de tabela, a célula dos demais serviços e, adiante, o número numa coluna com `%` no cabeçalho."""
    linhas = texto.split("\n")
    if len(linhas) < 2 or _COLUNA not in linhas[-1]:
        return []
    linha = linhas[-1]
    celulas = linha.split(_COLUNA)
    cabecalhos = [c.split(_COLUNA) for c in linhas[:-1] if _COLUNA in c]
    inicios = [0]
    for c in celulas[:-1]:
        inicios.append(inicios[-1] + len(c) + len(_COLUNA))
    saida = []
    for j, celula in enumerate(celulas):
        if not _DEMAIS.search(celula):
            continue
        for k in range(j + 1, len(celulas)):
            numero = _NUMERO_NA_CELULA.match(celulas[k])
            if numero and any(k < len(c) and "%" in c[k] for c in cabecalhos):
                saida.append(linha[inicios[j] + len(celula) - len(celula.lstrip()) : inicios[k] + numero.end()])
                break
    return saida


def regras_gerais(texto: str) -> list[str]:
    """As cláusulas do trecho que fixam a alíquota dos demais serviços, como estão no texto."""
    return [c for c in clausulas(texto) if _DEMAIS.search(c) and _PERCENTUAL.search(c)] + _em_tabela(texto)


def com_condicao(texto: str) -> bool:
    """A42: a linha de tabela cuja alíquota só vale num programa de incentivo do município."""
    return _COLUNA in texto and bool(_PROGRAMA.search(texto))


# A45: a alíquota que só vale para quem cumpre uma condição, na mesma frase ou como 1º inciso da lista de condições
_FRASE = r"(?:(?!\.\s)[^;])"
_CONDICOES = r"observad[ao]s\s+as\s+seguintes\s+condi[çc][õo]es"
_CONDICAO_DO_CONTRIBUINTE = re.compile(
    rf"al[íi]quota{_FRASE}{{0,300}}?\d+(?:[.,]\d+)?\s*%{_FRASE}{{0,200}}?{_CONDICOES}"
    rf"|{_CONDICOES}:\s*I\s*[-–—]\s*a\s+al[íi]quota",
    re.I,
)


def condicao_do_contribuinte(texto: str) -> bool:
    """A45: o trecho fixa uma alíquota que só vale para o contribuinte que cumpre as condições listadas."""
    return bool(_CONDICAO_DO_CONTRIBUINTE.search(texto))


# A47: a frase que reduz a alíquota só para quem está no programa, no imóvel ou no prazo do benefício
_FIM_DE_FRASE = re.compile(r";|\.\s+(?=[A-ZÁÂÃÉÊÍÓÔÕÚ(§])")
_REDUCAO = re.compile(r"redu[çc][ãa]o\s+d[ae]\s+al[íi]quota.{0,120}?\bpara\s+\d+(?:[.,]\d+)?\s*%", re.I | re.S)
_SO_SOB_CONDICAO = re.compile(
    r"\bvig[êe]ncia\s+por\b|\bper[íi]odo\s+de\s+vig[êe]ncia\b|\bbenef[íi]ci|\bincentiv|\bprograma\b|\bcondicionad"
    r"|\bdesde\s+que\b|\blocalizad[ao]s?\b",
    re.I,
)


def reducoes_com_condicao(texto: str) -> list[tuple[int, int]]:
    """A47: onde estão, no trecho, as frases com uma redução de alíquota que só vale sob condição."""
    cortes = [0, *(m.end() for m in _FIM_DE_FRASE.finditer(texto)), len(texto)]
    return [
        (i, f)
        for i, f in zip(cortes, cortes[1:])
        if _REDUCAO.search(texto[i:f]) and _SO_SOB_CONDICAO.search(texto[i:f])
    ]


def tem_percentual(texto: str) -> bool:
    return bool(_PERCENTUAL.search(texto))
