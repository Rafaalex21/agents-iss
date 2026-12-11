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


def tem_percentual(texto: str) -> bool:
    return bool(_PERCENTUAL.search(texto))
