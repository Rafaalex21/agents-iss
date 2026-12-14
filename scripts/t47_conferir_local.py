"""Confere a conversão do notebook da T-47: as 5 primeiras fichas do modelo convertido contra o llama.cpp local.

Uso, com o llama-swap no ar:
    .venv\\Scripts\\python scripts\\t47_conferir_local.py t47_referencia.json [--url http://127.0.0.1:8080] [--modelo agents-iss-bonsai-27b]

A conversão está certa quando a primeira ficha bate nos três pedidos e as log-probabilidades ficam próximas
(NF4 e fp16 de um lado, Q2_0 e Vulkan do outro: diferenças de alguns centésimos são esperadas).
"""

import argparse
import json
import urllib.request


def top5_llama(url: str, modelo: str, ids: list[int]) -> list[tuple[int, float]]:
    corpo = json.dumps(
        {"model": modelo, "prompt": ids, "n_predict": 1, "n_probs": 5, "temperature": 0, "post_sampling_probs": False}
    ).encode()
    pedido = urllib.request.Request(f"{url}/upstream/{modelo}/completion", corpo, {"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=600) as r:
        resposta = json.load(r)
    probs = resposta["completion_probabilities"][0]
    lista = probs.get("top_logprobs") or probs.get("probs")
    return [(int(p["id"]), float(p.get("logprob", p.get("prob")))) for p in lista]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("referencia")
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--modelo", default="agents-iss-bonsai-27b")
    args = ap.parse_args()
    referencia = json.load(open(args.referencia, encoding="utf-8"))
    batem = 0
    for item in referencia:
        hf = [(int(i), float(v)) for i, v in item["top5"]]
        lc = top5_llama(args.url, args.modelo, item["ids"])
        bate = hf[0][0] == lc[0][0]
        batem += bate
        comuns = len({i for i, _ in hf} & {i for i, _ in lc})
        print(f"{'bate' if bate else 'NÃO BATE'} · {comuns}/5 fichas em comum · {item['pedido'][-50:]!r}")
        print("   convertido:", hf)
        print("   llama.cpp: ", [(i, round(v, 4)) for i, v in lc])
    print(f"\nprimeira ficha igual em {batem} de {len(referencia)} pedidos")


if __name__ == "__main__":
    main()
