"""Ajuste do reranker (T-27, RF-21): grupos de trechos, comparação e gravação do GGUF ajustado.

O treino em si usa PyTorch e fica em scripts/treinar_reranker.py. Modos de falha Q01 a Q10 em
testes/MODOS_DE_FALHA.md.
"""

import json
import random
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import banco, llm
from ..avaliacao.funil import traz
from ..avaliacao.metricas import REAMOSTRAGENS
from ..avaliacao.metricas import SEMENTE as SEMENTE_BOOTSTRAP
from ..indice import busca
from .rotulos import aliquota_do_extrato

SEMENTE = 27


class ErroReranker(Exception):
    pass


# ---------- grupos ----------


def _pares(con, fonte: str, excluir: set[int]) -> list[tuple[int, str, float]]:
    if fonte == "gabarito":
        return con.execute(
            "SELECT codigo_ibge, subitem_lc116, aliquota FROM gabarito ORDER BY codigo_ibge, subitem_lc116"
        ).fetchall()
    codigos = [c for (c,) in con.execute("SELECT codigo_ibge FROM municipio ORDER BY codigo_ibge")]
    if dos30 := sorted(excluir & set(codigos)):  # Q01
        raise ErroReranker(f"o banco tem municípios do Registro principal (RF-19): {', '.join(map(str, dos30))}")
    subitens = [s for (s,) in con.execute("SELECT subitem_lc116 FROM servico ORDER BY subitem_lc116")]
    pares = ((c, s, aliquota_do_extrato(con, c, s)[0]) for c in codigos for s in subitens)
    return [(c, s, a) for c, s, a in pares if a is not None]


def gravar_grupos(caminho: Path, cliente: llm.Cliente, fonte: str, excluir: set[int], saida: Path, avisar=None) -> dict:
    """Um JSON por par com lei coletada. Devolve as contagens."""
    contagem = {"pares": 0, "com_certo_na_lei": 0, "com_certo_no_grupo": 0}
    saida.parent.mkdir(parents=True, exist_ok=True)
    provisorio = saida.with_name(saida.name + ".tmp")
    with banco.conectar(caminho) as con, provisorio.open("w", encoding="utf-8", newline="\n") as f:
        pares = _pares(con, fonte, excluir)
        atual, trechos = None, {}
        for feitos, (codigo, subitem, aliquota) in enumerate(pares, 1):
            if codigo != atual:
                atual, trechos = codigo, busca.trechos_do_municipio(con, codigo)
            if not trechos:
                continue
            grupo = busca.montar_grupo(con, cliente, codigo, subitem, trechos)
            notas = cliente.reordenar(grupo.pergunta, [trechos[i][1] for i in grupo.ids])
            certos = {i for i, (_, texto) in trechos.items() if traz(texto, aliquota, subitem)}
            positivos = [i for i in grupo.ids if i in certos]
            f.write(json.dumps({
                "codigo": codigo, "subitem": subitem, "aliquota": aliquota, "grupo": grupo.ids, "notas": notas,
                "rrf": [grupo.rrf[i] for i in grupo.ids], "positivos": positivos, "na_lei": len(certos),
            }) + "\n")  # fmt: skip
            contagem["pares"] += 1
            contagem["com_certo_na_lei"] += bool(certos)
            contagem["com_certo_no_grupo"] += bool(positivos)
            if avisar:
                avisar(feitos, len(pares))
    provisorio.replace(saida)  # Q06
    return contagem


def ler_grupos(caminho: Path) -> list[dict]:
    if not caminho.is_file():
        raise ErroReranker(f"{caminho.as_posix()} não existe; rode primeiro: agents-iss treino grupos")
    return [json.loads(linha) for linha in caminho.read_text(encoding="utf-8").splitlines() if linha.strip()]


def dividir(codigos: set[int], fracao: float = 0.15, semente: int = SEMENTE) -> tuple[set[int], set[int]]:
    """Q07: municípios de treino e de validação."""
    ordem = sorted(codigos)
    random.Random(semente).shuffle(ordem)
    n = max(1, round(len(ordem) * fracao))
    return set(ordem[n:]), set(ordem[:n])


# ---------- comparação ----------


def achou(par: dict, k: int, campo: str = "notas") -> bool:
    nota = dict(zip(par["grupo"], par[campo], strict=True))
    rrf = dict(zip(par["grupo"], par["rrf"], strict=True))
    return bool(set(busca.ordenar(par["grupo"], nota, rrf)[:k]) & set(par["positivos"]))


def _ic(amostras: np.ndarray) -> list[float]:
    return [round(float(x), 6) for x in np.percentile(amostras, [2.5, 97.5])]


def comparar(a: list[dict], b: list[dict], k: int = 5) -> dict:
    """Recuperação nos k primeiros de A e de B e a diferença B − A, com os intervalos (Q03 a Q05)."""
    por_par = {(p["codigo"], p["subitem"]): p for p in b}
    if len(a) != len(b):
        raise ErroReranker(f"{len(a)} pares de um lado e {len(b)} do outro")
    for p in a:
        outro = por_par.get((p["codigo"], p["subitem"]))
        if outro is None or any(p[c] != outro[c] for c in ("grupo", "positivos")):
            raise ErroReranker(f"o par {p['codigo']} {p['subitem']} não tem o mesmo grupo dos dois lados")
    uteis = [p for p in a if p["positivos"]]
    if not uteis:
        raise ErroReranker("nenhum par tem trecho com a alíquota certa no grupo")
    va = np.array([achou(p, k) for p in uteis], float)
    vb = np.array([achou(por_par[p["codigo"], p["subitem"]], k) for p in uteis], float)
    fusao = np.array([achou(p, k, "rrf") for p in uteis], float)
    n, sorteio = len(uteis), np.random.default_rng(SEMENTE_BOOTSTRAP)
    indices = sorteio.integers(0, n, size=(REAMOSTRAGENS, n))
    d = vb - va
    codigos = sorted({p["codigo"] for p in uteis})
    dono = np.array([codigos.index(p["codigo"]) for p in uteis])
    soma = np.bincount(dono, weights=d, minlength=len(codigos))
    quantos = np.bincount(dono, minlength=len(codigos))
    grupos = sorteio.integers(0, len(codigos), size=(REAMOSTRAGENS, len(codigos)))
    return {
        "k": k, "pares": n, "sem_certo_no_grupo": len(a) - n, "municipios": len(codigos),
        "a": {"certos": int(va.sum()), "valor": round(float(va.mean()), 6), "ic": _ic(va[indices].mean(axis=1))},
        "b": {"certos": int(vb.sum()), "valor": round(float(vb.mean()), 6), "ic": _ic(vb[indices].mean(axis=1))},
        "fusao": {"certos": int(fusao.sum()), "valor": round(float(fusao.mean()), 6)},
        "diferenca": {
            "valor": round(float(d.mean()), 6), "ic_por_par": _ic(d[indices].mean(axis=1)),
            "ic_por_municipio": _ic(soma[grupos].sum(axis=1) / quantos[grupos].sum(axis=1)),
            "ganhou": int((d > 0).sum()), "perdeu": int((d < 0).sum()),
        },
    }  # fmt: skip


# ---------- GGUF ----------

F32, F16, Q8_0 = 0, 1, 8
_SIMPLES = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_BLOCO = np.dtype([("d", "<f2"), ("q", "i1", (32,))])


@dataclass(frozen=True)
class Tensor:
    forma: tuple[int, ...]  # como no NumPy: [saída, entrada]
    tipo: int
    inicio: int  # posição no arquivo

    @property
    def bytes(self) -> int:
        n = int(np.prod(self.forma))
        return {F32: 4 * n, F16: 2 * n, Q8_0: n // 32 * 34}[self.tipo]


def ler_cabecalho(caminho: Path) -> tuple[dict, dict[str, Tensor]]:
    with caminho.open("rb") as f:

        def ler(formato: str):
            return struct.unpack("<" + formato, f.read(struct.calcsize("<" + formato)))

        def texto() -> str:
            return f.read(ler("Q")[0]).decode("utf-8", "surrogateescape")

        def valor(tipo: int):
            if tipo == 8:
                return texto()
            if tipo == 9:
                interno, n = ler("IQ")
                return [valor(interno) for _ in range(n)]
            return ler(_SIMPLES[tipo])[0]

        if f.read(4) != b"GGUF":
            raise ErroReranker(f"{caminho.name} não é GGUF")
        _, tensores, chaves = ler("IQQ")
        kv = {}
        for _ in range(chaves):
            nome = texto()
            kv[nome] = valor(ler("I")[0])
        infos = []
        for _ in range(tensores):
            nome = texto()
            dimensoes = ler(f"{ler('I')[0]}Q")
            tipo, deslocamento = ler("IQ")
            if tipo not in (F32, F16, Q8_0):
                raise ErroReranker(f"tensor {nome} de tipo {tipo}; só F32, F16 e Q8_0")
            infos.append((nome, dimensoes[::-1], tipo, deslocamento))
        alinhamento = kv.get("general.alignment", 32)
        base = -(-f.tell() // alinhamento) * alinhamento
    return kv, {n: Tensor(tuple(forma), tipo, base + d) for n, forma, tipo, d in infos}


def ler_tensor(caminho: Path, t: Tensor) -> np.ndarray:
    with caminho.open("rb") as f:
        f.seek(t.inicio)
        return decodificar(f.read(t.bytes), t)


def decodificar(bruto: bytes, t: Tensor) -> np.ndarray:
    if t.tipo == Q8_0:
        blocos = np.frombuffer(bruto, _BLOCO)
        plano = blocos["q"].astype(np.float32) * blocos["d"].astype(np.float32)[:, None]
    else:
        plano = np.frombuffer(bruto, "<f4" if t.tipo == F32 else "<f2").astype(np.float32)
    return plano.reshape(t.forma)


def codificar(a: np.ndarray, tipo: int) -> bytes:
    """Como o llama.cpp: no Q8_0, o passo do bloco de 32 é o maior valor absoluto sobre 127."""
    a = np.asarray(a, np.float32)
    if tipo != Q8_0:
        return a.astype("<f4" if tipo == F32 else "<f2").tobytes()
    partes = a.reshape(-1, 32)
    passo = np.abs(partes).max(axis=1) / 127
    inverso = np.divide(1, passo, out=np.zeros_like(passo), where=passo > 0)
    blocos = np.empty(len(partes), _BLOCO)
    blocos["d"] = passo
    blocos["q"] = np.clip(np.rint(partes * inverso[:, None]), -127, 127)
    return blocos.tobytes()


def gravar_gguf(origem: Path, destino: Path, novos: dict[str, np.ndarray]) -> None:
    """Cópia de `origem` com os tensores de `novos` trocados, no mesmo tipo e lugar."""
    if origem.resolve() == destino.resolve():  # Q10
        raise ErroReranker("o GGUF ajustado não pode sobrescrever o original")
    _, tensores = ler_cabecalho(origem)
    for nome, a in novos.items():
        if nome not in tensores:
            raise ErroReranker(f"tensor {nome} não existe em {origem.name}")
        if tuple(a.shape) != tensores[nome].forma:
            raise ErroReranker(f"tensor {nome} com forma {tuple(a.shape)}; esperada {tensores[nome].forma}")
        if not np.all(np.isfinite(a)):
            raise ErroReranker(f"tensor {nome} tem valor que não é finito")
    destino.parent.mkdir(parents=True, exist_ok=True)
    provisorio = destino.with_name(destino.name + ".tmp")
    shutil.copyfile(origem, provisorio)
    with provisorio.open("r+b") as f:
        for nome, a in novos.items():
            f.seek(tensores[nome].inicio)
            f.write(codificar(a, tensores[nome].tipo))
    provisorio.replace(destino)
