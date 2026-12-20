"""C4 · Índice de busca (RF-07), na linha do projeto de Graph RAG.

Três vias procuram, cada uma, os `por_via` melhores trechos do município:

- o número do subitem como expressão no FTS5 (`1.05` e `01.05`), porque tabela de alíquotas costuma citar só
  o número;
- as palavras da descrição do subitem, por BM25;
- o vetor da consulta (Qwen3-Embedding), por cosseno;
- a regra geral da lei (`demais serviços`, `demais atividades`), que vale para o subitem que a lei não cita.

Os candidatos das três vias vão juntos ao reranker (Qwen3-Reranker), e a ordem final é a nota dele; a fusão
por RRF (k = 60) e depois o id do trecho desempatam. Só contam os trechos do documento mais recente de cada
fonte ativa do município.

Depois do corte, cada candidato leva junto as outras partes do mesmo artigo (I11), e o trecho de regra geral
com a melhor nota entra como candidato a mais, se nenhum já estiver lá (I12). Por último entra o artigo que fixa
as alíquotas do ISS remetendo a um anexo, o de melhor nota e com as partes dele, se nenhum já estiver lá (I13 a
I16, D-31).
"""

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import banco, llm

# palavras da descrição que não ajudam a achar a alíquota
VAZIAS = frozenset(
    "a ao aos as com da das de do dos e em na nas no nos o os ou para por qualquer quaisquer que se sem sob "
    "sobre natureza outros outras congeneres demais inclusive exceto".split()
)


REGRA_GERAL = '"demais servicos" OR "demais atividades" OR "demais itens" OR "demais subitens"'
VIZINHAS = 3  # partes do mesmo artigo de cada lado da escolhida

# I13 a I15: o artigo de alíquota do ISS que remete a um anexo (lista ou tabela)
_ALIQUOTA = re.compile(r"al[íi]quota", re.I)
_ANEXO = re.compile(r"\banex[oa]s?\b", re.I)
_PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s*%|\bpor\s+cento\b", re.I)
_TABELA = re.compile(r"\btabelas?\b", re.I)
_OUTRO_TRIBUTO = re.compile(
    r"venal|predia|territoria|transmiss|\bITBI\b|\bIPTU\b|ilumina|contribui[çc][ãa]o\s+de\s+melhoria", re.I
)


class ErroIndice(Exception):
    pass


@dataclass(frozen=True)
class Candidato:
    trecho_id: int
    rotulo: str | None
    texto: str
    nota: float


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def consulta(subitem: str, descricao: str) -> str:
    return f"Alíquota do ISS para o subitem {subitem} da lista de serviços da LC 116/2003: {descricao}"


def _expressao_do_numero(subitem: str) -> str:
    item, sub = subitem.split(".")
    formas = dict.fromkeys([f"{int(item)} {sub}", f"{int(item):02d} {sub}"])
    return " OR ".join(f'"{f}"' for f in formas)


def _expressao_das_palavras(descricao: str) -> str | None:
    palavras = [
        p for p in re.findall(r"\w+", _sem_acento(descricao).lower()) if len(p) > 2 and p not in VAZIAS
    ]  # só letras e números: aspas, operadores e palavras reservadas do FTS5 não passam
    return " OR ".join(f'"{p}"' for p in dict.fromkeys(palavras)) or None


def trechos_do_municipio(con: sqlite3.Connection, codigo: int) -> dict[int, tuple[str | None, str]]:
    linhas = con.execute(
        "SELECT t.id, t.rotulo, t.texto FROM fonte f "
        "JOIN trecho t ON t.documento_id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) "
        "WHERE f.codigo_ibge = ? AND f.ativa = 1 ORDER BY t.id",
        (codigo,),
    )
    return {i: (rotulo, texto) for i, rotulo, texto in linhas}


def faltam_vetores(con: sqlite3.Connection, ids, modelo: str) -> int:
    com_vetor = {
        i for (i,) in con.execute("SELECT trecho_id FROM trecho_vetor WHERE modelo = ?", (modelo,))
    }
    return sum(1 for i in ids if i not in com_vetor)


def _via_fts(con: sqlite3.Connection, expressao: str | None, ids: set[int], limite: int) -> list[int]:
    if not expressao:
        return []
    achados = con.execute(
        "SELECT rowid FROM trecho_fts WHERE trecho_fts MATCH ? ORDER BY bm25(trecho_fts), rowid", (expressao,)
    )
    return [i for (i,) in achados if i in ids][:limite]


def _via_vetor(con: sqlite3.Connection, vetor: np.ndarray, ids: list[int], limite: int) -> list[int]:
    marcas = ",".join("?" * len(ids))
    linhas = con.execute(f"SELECT trecho_id, vetor FROM trecho_vetor WHERE trecho_id IN ({marcas})", ids).fetchall()
    if not linhas:
        return []
    matriz = np.stack([np.frombuffer(v, dtype="<f4") for _, v in linhas])
    if matriz.shape[1] != vetor.shape[0]:
        raise ErroIndice(
            f"vetores do índice com {matriz.shape[1]} dimensões e consulta com {vetor.shape[0]}; "
            "rode agents-iss indexar --refazer"
        )
    notas = matriz @ vetor
    ordem = sorted(range(len(linhas)), key=lambda k: (-notas[k], linhas[k][0]))
    return [linhas[k][0] for k in ordem[:limite]]


def _partes_do_artigo(con: sqlite3.Connection, trecho_id: int) -> list[int]:
    """I11: o trecho e as partes contíguas do mesmo documento com o mesmo rótulo, em ordem."""
    documento, ordem, rotulo = con.execute(
        "SELECT documento_id, ordem, rotulo FROM trecho WHERE id = ?", (trecho_id,)
    ).fetchone()
    if not rotulo:
        return [trecho_id]
    perto = con.execute(
        "SELECT id, ordem, rotulo FROM trecho WHERE documento_id = ? AND ordem BETWEEN ? AND ? ORDER BY ordem",
        (documento, ordem - VIZINHAS, ordem + VIZINHAS),
    ).fetchall()
    posicao = next(k for k, (i, _, _) in enumerate(perto) if i == trecho_id)
    inicio = fim = posicao
    while inicio > 0 and perto[inicio - 1][2] == rotulo and perto[inicio - 1][1] == perto[inicio][1] - 1:
        inicio -= 1
    while fim + 1 < len(perto) and perto[fim + 1][2] == rotulo and perto[fim + 1][1] == perto[fim][1] + 1:
        fim += 1
    return [i for i, _, _ in perto[inicio : fim + 1]]


def artigo_de_aliquota(rotulo: str | None, texto: str) -> bool:
    """I13 a I15: artigo que diz `alíquota`, cita um anexo e traz um percentual ou cita uma tabela, e não é de
    outro tributo."""
    return (
        (rotulo or "").lower().startswith("art")
        and bool(_ALIQUOTA.search(texto))
        and bool(_ANEXO.search(texto))
        and bool(_PERCENTUAL.search(texto) or _TABELA.search(texto))
        and not _OUTRO_TRIBUTO.search(texto)
    )


def _artigo_de_aliquota(
    con: sqlite3.Connection, cliente: llm.Cliente, trechos: dict, pergunta: str, final: list[int]
) -> list[int]:
    """I13, I16: as partes do artigo de alíquota de melhor nota (empate pelo id), se nenhum já for candidato."""
    artigos = sorted(i for i, (rotulo, texto) in trechos.items() if artigo_de_aliquota(rotulo, texto))
    if not artigos or set(artigos) & set(final):
        return []
    notas = cliente.reordenar(pergunta, [trechos[i][1] for i in artigos])
    melhor = min(zip(artigos, notas, strict=True), key=lambda par: (-par[1], par[0]))[0]
    return [j for j in _partes_do_artigo(con, melhor) if j not in final]


@dataclass(frozen=True)
class Grupo:
    """O que vai ao reranker: os trechos das quatro vias, na ordem da fusão."""

    pergunta: str
    ids: list[int]
    rrf: dict[int, float]
    geral: list[int]


def ordenar(ids: list[int], nota: dict[int, float], rrf: dict[int, float]) -> list[int]:
    """Pela nota do reranker; a fusão e depois o id desempatam."""
    return sorted(ids, key=lambda i: (-nota[i], -rrf[i], i))


def montar_grupo(con: sqlite3.Connection, cliente: llm.Cliente, codigo: int, subitem: str, trechos: dict) -> Grupo:
    config = cliente.config
    faltam = faltam_vetores(con, trechos, config.embeddings.modelo_lote)
    if faltam:
        raise ErroIndice(f"{faltam} trechos do município {codigo} sem vetor; rode agents-iss indexar")
    linha = con.execute("SELECT descricao FROM servico WHERE subitem_lc116 = ?", (subitem,)).fetchone()
    if linha is None:
        raise ErroIndice(f"subitem {subitem} não está no Registro")
    descricao = linha[0]
    pergunta = consulta(subitem, descricao)
    ids = set(trechos)
    n = config.busca.por_via
    vias = [
        _via_fts(con, _expressao_do_numero(subitem), ids, n),
        _via_fts(con, _expressao_das_palavras(descricao), ids, n),
        _via_vetor(con, cliente.consulta(pergunta), sorted(ids), n),
    ]
    geral = _via_fts(con, REGRA_GERAL, ids, n)
    vias.append(geral)
    rrf: dict[int, float] = {}
    for via in vias:
        for posicao, i in enumerate(via):
            rrf[i] = rrf.get(i, 0.0) + 1 / (config.busca.rrf_k + posicao + 1)
    return Grupo(pergunta, sorted(rrf, key=lambda i: (-rrf[i], i)), rrf, geral)


def buscar(con: sqlite3.Connection, cliente: llm.Cliente, codigo: int, subitem: str) -> list[Candidato]:
    config = cliente.config
    trechos = trechos_do_municipio(con, codigo)
    if not trechos:
        return []
    grupo = montar_grupo(con, cliente, codigo, subitem, trechos)
    pergunta, geral = grupo.pergunta, grupo.geral
    notas = cliente.reordenar(pergunta, [trechos[i][1] for i in grupo.ids])
    nota = dict(zip(grupo.ids, notas, strict=True))
    ordem = ordenar(grupo.ids, nota, grupo.rrf)
    final: list[int] = []
    for i in ordem[: config.busca.candidatos]:
        for j in _partes_do_artigo(con, i):
            if j not in final:
                final.append(j)
                nota.setdefault(j, nota[i])  # parte fora do grupo do reranker leva a nota da escolhida
    if geral and not set(geral) & set(final):
        final.append(next(i for i in ordem if i in set(geral)))
    for j in _artigo_de_aliquota(con, cliente, trechos, pergunta, final):
        final.append(j)
        nota.setdefault(j, 0.0)
    return [Candidato(i, trechos[i][0], trechos[i][1], nota[i]) for i in final]


def indexar(caminho: Path, cliente: llm.Cliente, refazer: bool = False) -> tuple[int, int]:
    """Vetores dos trechos que ainda não têm; grava a cada lote, então retoma de onde parou.
    Devolve (indexados agora, que já estavam)."""
    modelo = cliente.config.embeddings.modelo_lote
    with banco.conectar(caminho) as con:
        if refazer:
            con.execute("DELETE FROM trecho_vetor")
        outros = [m for (m,) in con.execute("SELECT DISTINCT modelo FROM trecho_vetor WHERE modelo <> ?", (modelo,))]
        if outros:
            raise ErroIndice(
                f"o índice tem vetores de outro modelo ({', '.join(outros)}); rode agents-iss indexar --refazer"
            )
        faltam = con.execute(
            "SELECT id, texto FROM trecho WHERE id NOT IN (SELECT trecho_id FROM trecho_vetor) ORDER BY id"
        ).fetchall()
        ja = con.execute("SELECT COUNT(*) FROM trecho_vetor").fetchone()[0]
    tamanho = cliente.config.embeddings.lote
    for inicio in range(0, len(faltam), tamanho):
        grupo = faltam[inicio : inicio + tamanho]
        vetores = cliente.embutir([texto for _, texto in grupo], lote=True)
        with banco.conectar(caminho) as con:
            con.executemany(
                "INSERT INTO trecho_vetor (trecho_id, modelo, vetor) VALUES (?, ?, ?)",
                [(i, modelo, v.astype("<f4").tobytes()) for (i, _), v in zip(grupo, vetores, strict=True)],
            )
    return len(faltam), ja
