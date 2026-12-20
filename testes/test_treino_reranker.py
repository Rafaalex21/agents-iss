"""Ajuste do reranker (T-27, RF-21): modos Q01 a Q10 de MODOS_DE_FALHA.md."""

import json
import struct

import numpy as np
import pytest

from agents_iss.treino import reranker

RIO_BRANCO = 1200401
SUBITEM = "1.05"
CERTO = ("art. 9", "O subitem 1.05 paga ISS à alíquota de 3% sobre o preço do licenciamento.")
DISTRATORES = [
    (f"art. {i}", f"O licenciamento de programas de computador segue a regra {i} do regulamento.") for i in range(10, 30)
]


def com_gabarito(p, *pares):
    with p.sql() as con:
        con.executemany("INSERT INTO gabarito VALUES (?, ?, ?, 'cadastro', NULL)", pares)


def grupos(p, saida, fonte="gabarito", *extra):
    return p.rodar("treino", "grupos", "--fonte", fonte, "--banco", "dados/agents_iss.db", "--saida", str(saida), *extra)


def test_q01_extrato_recusa_os_30(semente, llama, tmp_path):
    semente.documento(semente.fonte(RIO_BRANCO), CERTO)
    assert semente.projeto.rodar("indexar").returncode == 0
    r = grupos(semente.projeto, tmp_path / "g.jsonl", "extrato")
    assert r.returncode == 1 and str(RIO_BRANCO) in r.stderr and "RF-19" in r.stderr
    assert not llama.de("/v1/rerank") and not (tmp_path / "g.jsonl").exists()


def test_q02_mesmo_grupo_da_busca_e_q06_arquivo_inteiro(semente, llama, tmp_path):
    ids = semente.documento(semente.fonte(RIO_BRANCO), *DISTRATORES, CERTO)
    assert semente.projeto.rodar("indexar").returncode == 0
    com_gabarito(semente.projeto, (RIO_BRANCO, SUBITEM, 3.0), (RIO_BRANCO, "1.07", 4.0))
    saida = tmp_path / "g.jsonl"
    r = grupos(semente.projeto, saida)
    assert r.returncode == 0, r.stderr
    par, sem_certo = reranker.ler_grupos(saida)
    assert par["positivos"] == [ids[-1]] and sem_certo["positivos"] == []
    enviados = llama.de("/v1/rerank")[0]["documents"]
    b = semente.projeto.rodar("buscar", str(RIO_BRANCO), SUBITEM, "--json")
    assert llama.de("/v1/rerank")[2]["documents"] == enviados
    ordem = sorted(range(len(par["grupo"])), key=lambda j: (-par["notas"][j], -par["rrf"][j], par["grupo"][j]))
    assert [c["trecho_id"] for c in json.loads(b.stdout)][:5] == [par["grupo"][j] for j in ordem[:5]]

    antes = saida.read_bytes()
    llama.falhar_depois["/v1/rerank"] = 1
    r = grupos(semente.projeto, saida)
    assert r.returncode == 1 and saida.read_bytes() == antes


def par(codigo, subitem, notas, positivos):
    return {"codigo": codigo, "subitem": subitem, "grupo": list(range(len(notas))), "notas": notas,
            "rrf": [1 / (60 + i) for i in range(len(notas))], "positivos": positivos}  # fmt: skip


def test_q03_q04_q05_comparacao(tmp_path, projeto):
    ruim, bom = [9, 8, 7, 6, 5, 4, 0], [9, 8, 7, 6, 5, 4, 10]
    a = [par(c, s, ruim, [6]) for c in (1, 2) for s in ("1.01", "1.02")] + [par(3, "1.01", ruim, [])]
    b = [{**p, "notas": bom} for p in a]
    for nome, lado in (("a", a), ("b", b)):
        (tmp_path / nome).write_text("\n".join(map(json.dumps, lado)), encoding="utf-8")
    r = projeto.rodar("treino", "comparar-reranker", str(tmp_path / "a"), str(tmp_path / "b"), "--json")
    assert r.returncode == 0, r.stderr
    saida = json.loads(r.stdout)
    assert (saida["pares"], saida["sem_certo_no_grupo"]) == (4, 1)
    assert (saida["a"]["certos"], saida["b"]["certos"]) == (0, 4)
    assert saida["diferenca"]["ic_por_municipio"] == [1, 1] and saida["diferenca"]["ganhou"] == 4

    # o ganho todo num município só não é ganho garantido
    parcial = reranker.comparar(a, [p if p["codigo"] == 1 else a[i] for i, p in enumerate(b)])
    assert parcial["diferenca"]["ic_por_municipio"][0] == 0

    with pytest.raises(reranker.ErroReranker, match=r"1 1\.01"):
        reranker.comparar(a, [{**b[0], "grupo": [9] * 7}, *b[1:]])


def test_q07_divisao_por_municipio():
    treino, validacao = reranker.dividir(set(range(100)))
    assert not treino & validacao and treino | validacao == set(range(100)) and len(validacao) == 15
    assert (treino, validacao) == reranker.dividir(set(range(100)))


def gguf(caminho, tensores):
    def texto(s):
        return struct.pack("<Q", len(s)) + s.encode()

    cab = b"GGUF" + struct.pack("<IQQ", 3, len(tensores), 2)
    cab += texto("general.name") + struct.pack("<I", 8) + texto("teste")
    cab += texto("lista") + struct.pack("<IIQ", 9, 4, 2) + struct.pack("<II", 7, 8)
    dados = b""
    for nome, (a, tipo) in tensores.items():
        dados += b"\0" * (-len(dados) % 32)
        cab += texto(nome) + struct.pack(f"<I{a.ndim}QIQ", a.ndim, *a.shape[::-1], tipo, len(dados))
        dados += reranker.codificar(a, tipo)
    caminho.write_bytes(cab + b"\0" * (-len(cab) % 32) + dados)


def test_q08_q10_gguf_troca_so_o_pedido(tmp_path):
    rng = np.random.default_rng(0)
    pesos = {"a": (rng.normal(size=(3, 64)), 8), "b": (rng.normal(size=(5,)), 0), "c": (rng.normal(size=(2, 32)), 8),
             "d": (rng.normal(size=(2, 4)), 1)}  # fmt: skip
    origem, destino = tmp_path / "o.gguf", tmp_path / "d.gguf"
    gguf(origem, pesos)
    original = origem.read_bytes()
    novo = rng.normal(size=(2, 32))
    reranker.gravar_gguf(origem, destino, {"c": novo})
    kv, ts = reranker.ler_cabecalho(destino)
    assert kv == {"general.name": "teste", "lista": [7, 8]} and ts["a"].forma == (3, 64)
    saiu, t = destino.read_bytes(), ts["c"]
    assert len(saiu) == len(original)
    assert saiu[: t.inicio] == original[: t.inicio] and saiu[t.inicio + t.bytes :] == original[t.inicio + t.bytes :]
    assert np.abs(reranker.ler_tensor(destino, t) - novo).max() < 0.02
    assert np.allclose(reranker.ler_tensor(destino, ts["b"]), pesos["b"][0])

    outro = tmp_path / "x.gguf"
    for ruim in ({"zzz": novo}, {"c": novo.T}, {"c": np.full((2, 32), np.nan)}):
        with pytest.raises(reranker.ErroReranker):
            reranker.gravar_gguf(origem, outro, ruim)
    with pytest.raises(reranker.ErroReranker, match="sobrescrever"):
        reranker.gravar_gguf(origem, origem, {"c": novo})
    assert not outro.exists() and origem.read_bytes() == original


def test_q09_ida_e_volta_do_q8():
    a = np.random.default_rng(1).normal(size=(4, 64)).astype(np.float32)
    a[0, :32] = 0
    t = reranker.Tensor((4, 64), reranker.Q8_0, 0)
    volta = reranker.decodificar(reranker.codificar(a, reranker.Q8_0), t)
    passo = np.abs(a.reshape(-1, 32)).max(axis=1) / 127
    assert not volta[0, :32].any()
    assert (np.abs(volta - a).reshape(-1, 32).max(axis=1) <= passo * 0.5 + passo * 127 * 2**-11 + 1e-9).all()
