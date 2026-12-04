"""C9 · Funil do recall (M10 a M13): em que etapa cada par do gabarito se perde.

O par em que o modelo deu a alíquota certa fica nas duas últimas etapas. Os outros vão para a primeira etapa em
que se perdem, nesta ordem: a lei do município não foi coletada; a lei
coletada não traz a alíquota certa; a alíquota está na lei, mas não chegou ao modelo entre os candidatos; o modelo
não deu alíquota; deu outra alíquota; deu a certa e a conferência recusou (só do nível 2 em diante); deu a certa e
ela foi entregue. O recall é a última etapa sobre os pares do gabarito.

"Traz a alíquota" quer dizer uma cláusula com a alíquota certa, pela mesma regra da conferência (A08, A20 a A22),
que cite o subitem, o item dele ou a regra geral (M11). A procura é cláusula por cláusula, para que o piso de uma
não esconda a alíquota de outra, e para que um 5% de retenção ou de multa não conte.
"""

import re
from pathlib import Path

from .. import banco
from ..agente.extrator import contem_aliquota
from ..agente.regra_geral import clausulas, regras_gerais
from ..conciliador.conciliar import difere
from ..indice.busca import trechos_do_municipio
from .metricas import _gabarito, _pronto, escolher

ETAPAS = (
    "lei não coletada",
    "lei coletada sem a alíquota certa",
    "alíquota na lei, mas fora dos candidatos",
    "modelo sem alíquota",
    "alíquota errada",
    "alíquota certa recusada na conferência",
    "alíquota certa entregue",
)
CERTA = ETAPAS[-1]
META_MUNICIPAL = 0.5


def _cita(clausula: str, subitem: str) -> bool:
    item, sub = subitem.split(".")
    return bool(
        re.search(rf"(?<![\d.]){int(item)}\.{sub}(?!\d)", clausula)
        or re.search(rf"\bite(?:m|ns)\s+(?:[\d\s,e]*?\D)?{int(item)}(?![\d.])", clausula, re.I)
    )


def traz(texto: str, aliquota: float, subitem: str) -> bool:
    return any(contem_aliquota(c, aliquota) and _cita(c, subitem) for c in clausulas(texto)) or any(
        contem_aliquota(r, aliquota) for r in regras_gerais(texto)  # A38: a regra geral da tabela vem do trecho inteiro
    )


def _etapa(achado, subitem: str, certa: float, nivel: int, lei: dict, texto_de) -> str:
    situacao, aliquota, candidatos = achado or (None, None, None)
    # o acerto não depende da procura no texto: o recall do funil é o mesmo da acurácia
    if aliquota is not None and not difere(aliquota, certa):
        return ETAPAS[5] if nivel >= 2 and situacao != "com evidência" else CERTA
    if not lei:
        return ETAPAS[0]
    if not any(traz(t, certa, subitem) for _, t in lei.values()):
        return ETAPAS[1]
    ids = [int(x) for x in (candidatos or "").split(",") if x.strip()]
    if not any(traz(texto_de(i), certa, subitem) for i in ids):
        return ETAPAS[2]
    if aliquota is None:
        return ETAPAS[3]
    return ETAPAS[4]


def funil(caminho: Path, pedidas: list[int] | None = None) -> list[dict]:
    with banco.conectar(_pronto(caminho)) as con:
        gabarito = _gabarito(con)
        nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
        leis = {c: trechos_do_municipio(con, c) for c in {c for c, _, _ in gabarito}}
        textos: dict[int, str] = {}

        def texto_de(i: int) -> str:
            if i not in textos:
                linha = con.execute("SELECT texto FROM trecho WHERE id = ?", (i,)).fetchone()
                textos[i] = linha[0] if linha else ""
            return textos[i]

        resultado = []
        for e in escolher(con, pedidas):
            achados = {
                (c, s): resto
                for c, s, *resto in con.execute(
                    "SELECT codigo_ibge, subitem_lc116, situacao, aliquota, candidatos FROM achado "
                    "WHERE execucao_id = ? ORDER BY id",
                    (e.id,),
                )
            }
            por_municipio: dict[int, dict[str, int]] = {}
            for c, s, certa in gabarito:
                etapa = _etapa(achados.get((c, s)), s, certa, e.nivel, leis[c], texto_de)
                contagem = por_municipio.setdefault(c, dict.fromkeys(ETAPAS, 0))
                contagem[etapa] += 1
            total = dict.fromkeys(ETAPAS, 0)
            municipios = []
            for c, contagem in por_municipio.items():
                pares = sum(contagem.values())
                for etapa, n in contagem.items():
                    total[etapa] += n
                municipios.append(
                    {
                        "codigo_ibge": c,
                        "nome": nomes.get(c, str(c)),
                        "pares": pares,
                        "certos": contagem[CERTA],
                        "recall": round(contagem[CERTA] / pares, 6),
                        "etapas": contagem,
                    }
                )
            municipios.sort(key=lambda m: (-m["recall"], m["nome"]))
            resultado.append(
                {
                    "execucao": e.id,
                    "modelo": e.modelo,
                    "nivel": e.nivel,
                    "pares": len(gabarito),
                    "etapas": total,
                    "recall": round(total[CERTA] / len(gabarito), 6),
                    "municipios": municipios,
                    "municipios_com_recall_de_50": sum(1 for m in municipios if m["recall"] >= META_MUNICIPAL),
                }
            )
    return resultado

