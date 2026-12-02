"""C9 · Avaliação (RF-17, T-21): mede cada execução completa contra o gabarito prata (D-27).

A resposta que a execução entrega depende do nível de harness, lido de `execucao.tecnicas`: nos níveis 0 e 1
vale toda alíquota que o modelo deu; do nível 2 em diante, só a que passou na conferência da evidência.

Métricas, por execução:

- acurácia: pares do gabarito em que a resposta entregue é a do gabarito (tolerância de RN-01);
- cobertura: pares do gabarito com resposta entregue;
- precisão: acertos entre as respostas entregues;
- evidência válida: respostas entregues cuja evidência aparece literalmente no trecho citado;
- recuperação: pares do gabarito em que um trecho com a alíquota certa, achado por alguma execução, estava
  entre os candidatos que o modelo recebeu;
- abstenção correta: não medida, porque o gabarito prata não diz quais pares não têm alíquota na lei.

Os intervalos são de 95%, por bootstrap de percentil com 1.000 reamostragens dos pares e semente fixa.
"""

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import banco
from ..agente.extrator import localizar
from ..conciliador.conciliar import difere

REAMOSTRAGENS = 1000
SEMENTE = 42
SEM_ABSTENCAO = "não medida: o gabarito prata não diz quais pares não têm alíquota na lei"


class ErroAvaliacao(Exception):
    pass


@dataclass(frozen=True)
class Execucao:
    id: int
    modelo: str
    quantizacao: str
    tecnicas: str
    adaptador: str | None
    nivel: int


def _intervalo(amostras: np.ndarray) -> list[float]:
    validas = amostras[~np.isnan(amostras)]
    if validas.size == 0:
        return [None, None]
    baixo, alto = np.percentile(validas, [2.5, 97.5])
    return [round(float(baixo), 6), round(float(alto), 6)]


def _reamostras(n: int) -> np.ndarray:
    return np.random.default_rng(SEMENTE).integers(0, n, size=(REAMOSTRAGENS, n)) if n else np.zeros((0, 0), int)


def _media(vetor: np.ndarray, indices: np.ndarray) -> dict:
    if vetor.size == 0:
        return {"valor": None, "ic": [None, None], "n": 0}
    return {"valor": round(float(vetor.mean()), 6), "ic": _intervalo(vetor[indices].mean(axis=1)), "n": int(vetor.size)}


def _razao(numerador: np.ndarray, denominador: np.ndarray, indices: np.ndarray) -> dict:
    total = denominador.sum()
    if total == 0:
        return {"valor": None, "ic": [None, None], "n": 0}
    with np.errstate(invalid="ignore", divide="ignore"):
        amostras = numerador[indices].sum(axis=1) / denominador[indices].sum(axis=1)
    return {"valor": round(float(numerador.sum() / total), 6), "ic": _intervalo(amostras), "n": int(total)}


def _completas(con: sqlite3.Connection) -> tuple[dict[int, int], int, dict[int, int]]:
    """As execuções completas, o total de pares e quantos pares cada execução tem."""
    total = con.execute("SELECT (SELECT COUNT(*) FROM municipio) * (SELECT COUNT(*) FROM servico)").fetchone()[0]
    feitos = dict(
        con.execute(
            "SELECT execucao_id, COUNT(*) FROM (SELECT DISTINCT execucao_id, codigo_ibge, subitem_lc116 FROM achado) "
            "GROUP BY execucao_id"
        )
    )
    return {e: n for e, n in feitos.items() if n == total}, total, feitos


def _execucao(linha) -> Execucao:
    id_, modelo, quantizacao, tecnicas, adaptador = linha
    nivel = re.search(r"nível (\d)", tecnicas or "")
    if nivel is None:
        raise ErroAvaliacao(f"a execução {id_} não diz o nível de harness em tecnicas")
    return Execucao(id_, modelo, quantizacao, tecnicas, adaptador, int(nivel.group(1)))


def escolher(con: sqlite3.Connection, pedidas: list[int] | None) -> list[Execucao]:
    completas, total, feitos = _completas(con)
    linhas = {
        r[0]: r
        for r in con.execute("SELECT id, modelo, quantizacao, tecnicas, adaptador_sha256 FROM execucao ORDER BY id")
    }
    if pedidas:
        for e in pedidas:
            if e not in linhas:
                raise ErroAvaliacao(f"a execução {e} não existe")
            if e not in completas:
                faltam = total - feitos.get(e, 0)
                raise ErroAvaliacao(f"a execução {e} não está completa: faltam {faltam} pares")
        return [_execucao(linhas[e]) for e in pedidas]
    mais_nova: dict[tuple, int] = {}
    for e in sorted(completas):
        _, modelo, quantizacao, tecnicas, adaptador = linhas[e]
        mais_nova[(modelo, quantizacao, tecnicas, adaptador or "")] = e
    return [_execucao(linhas[e]) for e in sorted(mais_nova.values())]


def _gabarito(con: sqlite3.Connection) -> list[tuple]:
    pares = con.execute(
        "SELECT codigo_ibge, subitem_lc116, aliquota FROM gabarito ORDER BY codigo_ibge, subitem_lc116"
    ).fetchall()
    if not pares:
        raise ErroAvaliacao("o gabarito está vazio; rode antes: agents-iss gabarito")
    return pares


def _trechos_certos(con: sqlite3.Connection, gabarito: list[tuple]) -> dict[tuple, set[int]]:
    """Para cada par do gabarito, os trechos que alguma execução usou como evidência da alíquota certa."""
    certa = {(c, s): a for c, s, a in gabarito}
    trechos: dict[tuple, set[int]] = {}
    for c, s, aliquota, trecho in con.execute(
        "SELECT codigo_ibge, subitem_lc116, aliquota, trecho_id FROM achado "
        "WHERE situacao = 'com evidência' AND trecho_id IS NOT NULL"
    ):
        par = (c, s)
        if par in certa and aliquota is not None and not difere(aliquota, certa[par]):
            trechos.setdefault(par, set()).add(trecho)
    return trechos


def _vetores(con: sqlite3.Connection, e: Execucao, gabarito: list[tuple], certos: dict) -> dict[str, np.ndarray]:
    achados = {
        (c, s): resto
        for c, s, *resto in con.execute(
            "SELECT a.codigo_ibge, a.subitem_lc116, a.situacao, a.aliquota, a.evidencia, t.texto, a.candidatos "
            "FROM achado a LEFT JOIN trecho t ON t.id = a.trecho_id WHERE a.execucao_id = ? ORDER BY a.id",
            (e.id,),
        )
    }
    entregue, acerto, valida, recuperado, medir = [], [], [], [], []
    for c, s, certa in gabarito:
        situacao, aliquota, evidencia, texto, candidatos = achados.get((c, s), (None, None, None, None, None))
        deu = aliquota is not None and (situacao == "com evidência" if e.nivel >= 2 else situacao is not None)
        entregue.append(deu)
        acerto.append(deu and not difere(aliquota, certa))
        valida.append(deu and bool(evidencia) and texto is not None and localizar(evidencia, texto) is not None)
        if (c, s) in certos:
            enviados = {int(x) for x in (candidatos or "").split(",") if x.strip()}
            medir.append(True)
            recuperado.append(bool(enviados & certos[(c, s)]))
        else:
            medir.append(False)
            recuperado.append(False)
    para = np.array
    return {
        "entregue": para(entregue, float),
        "acerto": para(acerto, float),
        "valida": para(valida, float),
        "recuperado": para(recuperado, float),
        "medir": para(medir, bool),
    }


def avaliar(caminho: Path, pedidas: list[int] | None = None) -> list[dict]:
    with banco.conectar(_pronto(caminho)) as con:
        gabarito = _gabarito(con)
        execucoes = escolher(con, pedidas)
        certos = _trechos_certos(con, gabarito)
        indices = _reamostras(len(gabarito))
        medidos = int(sum(1 for c, s, _ in gabarito if (c, s) in certos))
        indices_rec = _reamostras(medidos)
        resultado = []
        for e in execucoes:
            v = _vetores(con, e, gabarito, certos)
            resultado.append(
                {
                    "execucao": e.id,
                    "modelo": e.modelo,
                    "quantizacao": e.quantizacao,
                    "tecnicas": e.tecnicas,
                    "adaptador": e.adaptador,
                    "nivel": e.nivel,
                    "pares": len(gabarito),
                    "metricas": {
                        "acuracia": _media(v["acerto"], indices),
                        "cobertura": _media(v["entregue"], indices),
                        "precisao": _razao(v["acerto"], v["entregue"], indices),
                        "evidencia_valida": _razao(v["valida"], v["entregue"], indices),
                        "recuperacao": _media(v["recuperado"][v["medir"]], indices_rec),
                        "abstencao_correta": {"valor": None, "ic": [None, None], "motivo": SEM_ABSTENCAO},
                    },
                }
            )
    return resultado


def comparar(caminho: Path, a: int, b: int) -> dict[str, dict]:
    """B − A em acurácia e cobertura, por bootstrap pareado sobre os pares do gabarito."""
    with banco.conectar(_pronto(caminho)) as con:
        gabarito = _gabarito(con)
        ea, eb = escolher(con, [a, b])
        certos = _trechos_certos(con, gabarito)
        va, vb = _vetores(con, ea, gabarito, certos), _vetores(con, eb, gabarito, certos)
    indices = _reamostras(len(gabarito))
    saida = {}
    for nome, chave in (("acurácia", "acerto"), ("cobertura", "entregue")):
        diferenca = vb[chave] - va[chave]
        saida[nome] = {"valor": round(float(diferenca.mean()), 6), "ic": _intervalo(diferenca[indices].mean(axis=1))}
    return saida


def _pronto(caminho: Path) -> Path:
    if not caminho.exists():
        raise ErroAvaliacao(f"o banco {caminho.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    with banco.conectar(caminho) as con:
        if not banco.esquema_atual(con):
            raise ErroAvaliacao("o banco é de uma versão anterior; rode: agents-iss banco criar")
    return caminho
