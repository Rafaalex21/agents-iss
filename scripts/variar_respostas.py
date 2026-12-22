"""Quanto as respostas do Bonsai variam no mesmo pedido, para saber se o GRPO tem com o que aprender (T-29, RF-23).

O GRPO compara respostas sorteadas para o mesmo pedido: se todas tiram a mesma nota, o pedido não ensina nada. Usa só a
parte de treino do ajuste (T-28) e dos contrastes (T-48), sem município do gabarito. Continua de onde parou.

    .venv/Scripts/python scripts/variar_respostas.py SAIDA.json --adaptador A.gguf --temperatura 1.0 --por-grupo 40
"""

import argparse
import json
import random
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agents_iss import llm
from agents_iss.agente import extrator

sys.stdout.reconfigure(encoding="utf-8")
SERVIDOR = Path("C:/Users/Rafael/Documents/Graph Rag/infra/bin/llama-b13171-vulkan/llama-server.exe")
BASE = Path("C:/modelos/Ternary-Bonsai-2.5-27B-Q2_0.gguf")
PORTA = 8091
DADOS = Path("dados/treino/bonsai")

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("saida", type=Path)
a.add_argument("--adaptador", type=Path, required=True)
a.add_argument("--temperatura", type=float, default=1.0)
a.add_argument("--amostras", type=int, default=4)
a.add_argument("--por-grupo", type=int, default=40, help="pedidos sorteados de cada grupo")
a.add_argument("--vagas", type=int, default=4, help="pedidos ao mesmo tempo")
args = a.parse_args()

NOTAS = {"certa": 1.0, "certa sem evidência": 0.0, "não encontrou": 0.0, "errada sem evidência": -0.5, "errada": -1.0, "ilegível": -1.0}


def ler(nome: str) -> list[dict]:
    linhas = [json.loads(x) for x in (DADOS / nome).read_text(encoding="utf-8").splitlines()]
    return [x for x in linhas if x["parte"] == "treino"]


con = sqlite3.connect("file:dados/treino.db?mode=ro", uri=True)
grupos = defaultdict(list)
for x in ler("ajuste.jsonl"):
    r = x["resposta"]
    if not r["encontrou"]:
        grupo = "ajuste: sem alíquota nos trechos"
    else:
        grupo = "ajuste: subitem citado" if x["subitem"] in (r["evidencia"] or "") else "ajuste: regra geral ou item"
    trechos = extrator._candidatos_gravados(con, ",".join(map(str, x["candidatos"])))
    grupos[grupo].append({"chave": f"ajuste {x['codigo_ibge']} {x['subitem']}", "ids": x["ids"][: x["inicio_resposta"]],
                          "subitem": x["subitem"], "trechos": trechos, "certa": r})  # fmt: skip
enviados = {(x["codigo_ibge"], x["subitem"], x["inserido"], x["molde"]): x["enviados"] for x in ler("contrastes.jsonl")}
for x in ler("pares-dpo.jsonl"):
    trechos = [extrator.busca.Candidato(i, rot, texto, 0.0) for i, rot, texto in enviados[x["codigo_ibge"], x["subitem"], x["inserido"], x["molde"]]]
    grupos[f"contraste: {x['tipo']}"].append(
        {"chave": f"contraste {x['codigo_ibge']} {x['subitem']} {x['inserido']} {x['molde']}", "ids": x["ids_pedido"],
         "subitem": x["subitem"], "trechos": trechos, "certa": x["certa"]})  # fmt: skip


def julgar(c: dict, lido) -> str:
    """RF-23: esquema, evidência conferida que contém a alíquota, alíquota certa (RN-01) e abstenção certa."""
    if not isinstance(lido, dict):
        return "ilegível"
    certa = c["certa"]["aliquota_percentual"]
    if not lido["encontrou"] or lido["aliquota_percentual"] is None:
        return "certa" if certa is None else "não encontrou"
    vale = extrator.conferir(lido, c["trechos"], c["subitem"]).situacao == "com evidência"
    if certa is not None and abs(lido["aliquota_percentual"] - certa) <= 0.01:
        return "certa" if vale else "certa sem evidência"
    return "errada" if vale else "errada sem evidência"


for grupo, casos in grupos.items():  # o juiz tem de aprovar a resposta de referência; onde não aprova, o pedido sai
    reprovados = [c for c in casos if julgar(c, c["certa"]) != "certa"]
    print(f"{grupo}: {len(casos)} pedidos, {len(reprovados)} com a referência reprovada pelo juiz", flush=True)
    grupos[grupo] = [c for c in casos if c not in reprovados]
sorteio = random.Random(29)
casos = [(g, c) for g, cs in grupos.items() for c in sorteio.sample(cs, min(args.por_grupo, len(cs)))]

res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
trava = threading.Lock()
geracao = llm.carregar(Path("config")).geracao


def gravar() -> None:
    provisorio = args.saida.with_name(args.saida.name + ".tmp")
    provisorio.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    provisorio.replace(args.saida)


def sortear(c: dict) -> None:
    chave = f"{args.temperatura} {c['chave']}"
    feitas = res.get(chave, [])
    for i in range(len(feitas), args.amostras):
        corpo = {"prompt": c["ids"], "temperature": args.temperatura, "seed": 1000 + i, "n_predict": geracao.max_tokens,
                 "json_schema": extrator.ESQUEMA, "top_k": 0, "top_p": 1.0, "min_p": 0.0, "cache_prompt": True}  # fmt: skip
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{PORTA}/completion", json.dumps(corpo).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(pedido, timeout=600) as r:
            lida = json.load(r)
        t = lida["timings"]
        feitas = [*feitas, {"bruta": lida["content"], "pedido_n": t["prompt_n"], "pedido_ms": t["prompt_ms"],
                            "gerou_n": t["predicted_n"], "gerou_ms": t["predicted_ms"]}]  # fmt: skip
        with trava:
            res[chave] = feitas
    with trava:
        gravar()


log = args.saida.with_suffix(".servidor.log").open("w", encoding="utf-8")
servidor = subprocess.Popen(
    [str(SERVIDOR), "--host", "127.0.0.1", "--port", str(PORTA), "-m", str(BASE), "--lora", str(args.adaptador),
     "-c", str(3584 * args.vagas), "-np", str(args.vagas), "-ngl", "99", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
     "--cache-ram", "0", "--jinja"],
    stdout=log, stderr=subprocess.STDOUT,
)  # fmt: skip
try:
    for _ in range(300):
        if servidor.poll() is not None:
            raise SystemExit(f"o llama-server saiu; veja {log.name}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/health", timeout=5) as r:
                if b"ok" in r.read():
                    break
        except OSError:
            pass
        time.sleep(2)
    else:
        raise SystemExit("o llama-server não ficou pronto em 10 minutos")
    inicio = time.time()
    with ThreadPoolExecutor(args.vagas) as fila:
        list(fila.map(lambda x: sortear(x[1]), casos))
    gasto = time.time() - inicio
finally:
    servidor.terminate()
    servidor.wait(60)

contas, variam, notas, amostras = defaultdict(Counter), Counter(), defaultdict(list), []
for grupo, c in casos:
    linhas = res[f"{args.temperatura} {c['chave']}"][: args.amostras]
    juizos = [julgar(c, extrator.ler_resposta(x["bruta"], False)) for x in linhas]
    contas[grupo].update(juizos)
    variam[grupo] += len({NOTAS[j] for j in juizos}) > 1
    notas[grupo] += [NOTAS[j] for j in juizos]
    amostras += linhas
print(f"\ntemperatura {args.temperatura}, {args.amostras} amostras por pedido, {gasto:.0f} s de geração nesta rodada")
for grupo in sorted(contas):
    n = sum(contas[grupo].values()) // args.amostras
    print(f"  {grupo} | {n} pedidos | variam {variam[grupo]} ({variam[grupo] / n:.0%}) | nota média {sum(notas[grupo]) / len(notas[grupo]):.2f} | "
          + ", ".join(f"{k} {v}" for k, v in contas[grupo].most_common()))  # fmt: skip
print(f"por amostra: {sum(x['pedido_n'] for x in amostras) / len(amostras):.0f} fichas de pedido em {sum(x['pedido_ms'] for x in amostras) / len(amostras) / 1000:.1f} s, "
      f"{sum(x['gerou_n'] for x in amostras) / len(amostras):.0f} geradas em {sum(x['gerou_ms'] for x in amostras) / len(amostras) / 1000:.1f} s")  # fmt: skip
