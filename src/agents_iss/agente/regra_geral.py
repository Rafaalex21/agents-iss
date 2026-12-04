"""A regra geral da lei (`demais serviços: 5%`), que vale para o subitem que a lei não cita (A34 a A36)."""

import re

_DEMAIS = re.compile(r"\bdemais\s+(?:servi[çc]os|atividades|itens|subitens)\b", re.I)
_PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s*%|\bpor\s+cento\b", re.I)
# fim de cláusula: ponto e vírgula, ponto seguido de maiúscula ou parêntese, ou o começo de um inciso ou alínea
_CORTE = re.compile(r";|\.\s+(?=[A-ZÁÂÃÉÊÍÓÔÕÚ(§])|\s(?=(?:[IVXLC]+|\d{1,2}|[a-z])\s*[-–—)]\s)")


def clausulas(texto: str) -> list[str]:
    partes, inicio = [], 0
    for corte in _CORTE.finditer(texto):
        partes.append(texto[inicio : corte.start()])
        inicio = corte.end()
    partes.append(texto[inicio:])
    return [p.strip(" .;\n\t") for p in partes if p.strip(" .;\n\t")]


def regras_gerais(texto: str) -> list[str]:
    """As cláusulas do trecho que fixam a alíquota dos demais serviços, como estão no texto."""
    return [c for c in clausulas(texto) if _DEMAIS.search(c) and _PERCENTUAL.search(c)]


def tem_percentual(texto: str) -> bool:
    return bool(_PERCENTUAL.search(texto))
