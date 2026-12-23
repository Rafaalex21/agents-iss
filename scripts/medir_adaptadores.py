"""Adaptadores do Bonsai, e misturas deles, na validação do ajuste (T-28) e na dos contrastes (T-48).

Nenhum dos dois conjuntos tem município do gabarito. O primeiro mostra se o modelo desaprendeu a tarefa, com destaque
para a regra geral; o segundo, se ainda cai na alíquota condicionada. Sobe um llama-server na porta 8091 com todos os
adaptadores e escolhe a escala de cada um por pedido. Continua de onde parou.

    .venv/Scripts/python scripts/medir_adaptadores.py SAIDA.json --adaptador sft=A.gguf --adaptador dpo=B.gguf \\
        --lado base= --lado sft=sft:1 --lado dpo=dpo:1 --lado meio=sft:0.5,dpo:0.5
"""

import argparse
import json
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
a.add_argument("--adaptador", action="append", required=True, metavar="NOME=GGUF")
a.add_argument("--lado", action="append", required=True, metavar="NOME=ADAPTADOR:ESCALA,...")
a.add_argument("--vagas", type=int, default=4, help="pedidos ao mesmo tempo")
args = a.parse_args()

adaptadores = dict(x.split("=", 1) for x in args.adaptador)
ordem = {nome: i for i, nome in enumerate(adaptadores)}
lados = {}
for x in args.lado:
    nome, escalas = x.split("=", 1)
    escalas = dict(e.split(":") for e in escalas.split(",") if e)
    # todos os adaptadores vão em cada pedido: o que não é citado fica em 0
    lados[nome] = [{"id": i, "scale": float(escalas.pop(n, 0))} for n, i in ordem.items()]
    if escalas:
        raise SystemExit(f"{nome}: adaptador desconhecido em {x}")


def ler(nome: str) -> list[dict]:
    linhas = [json.loads(x) for x in (DADOS / nome).read_text(encoding="utf-8").splitlines()]
    return [x for x in linhas if x["parte"] == "validacao"]


casos = []
for x in ler("ajuste.jsonl"):
    r = x["resposta"]
    if not r["encontrou"]:
        grupo = "ajuste: sem alíquota nos trechos"
    else:
        grupo = "ajuste: subitem citado" if x["subitem"] in (r["evidencia"] or "") else "ajuste: regra geral ou item"
    casos.append({"chave": f"ajuste {x['codigo_ibge']} {x['subitem']}", "grupo": grupo, "errada": None,
                  "ids": x["ids"][: x["inicio_resposta"]], "certa": r["aliquota_percentual"]})  # fmt: skip
for x in ler("pares-dpo.jsonl"):
    casos.append({"chave": f"contraste {x['codigo_ibge']} {x['subitem']} {x['inserido']} {x['molde']}",
                  "grupo": f"contraste: {x['tipo']}", "errada": x["errada"]["aliquota_percentual"],
                  "ids": x["ids_pedido"], "certa": x["certa"]["aliquota_percentual"]})  # fmt: skip
if len({c["chave"] for c in casos}) != len(casos):
    raise SystemExit("chave repetida")

res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
trava = threading.Lock()
g = llm.carregar(Path("config")).geracao


def gravar() -> None:
    provisorio = args.saida.with_name(args.saida.name + ".tmp")
    provisorio.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    provisorio.replace(args.saida)


def uma(lado: str, c: dict) -> None:
    # as escalas vão na chave: mudar a mistura não reaproveita resposta de outra
    chave = f"{lado} {[e['scale'] for e in lados[lado]]} {c['chave']}"
    c.setdefault("respostas", {})[lado] = chave
    if chave in res:
        return
    corpo = {"prompt": c["ids"], "temperature": g.temperatura, "seed": g.semente, "n_predict": g.max_tokens,
             "json_schema": extrator.ESQUEMA, "lora": lados[lado]}  # fmt: skip
    pedido = urllib.request.Request(
        f"http://127.0.0.1:{PORTA}/completion", json.dumps(corpo).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(pedido, timeout=600) as r:
        bruta = json.load(r)["content"]
    with trava:
        res[chave] = bruta
        if len(res) % 20 == 0:
            gravar()


def julgar(c: dict, bruta: str) -> str:
    lido = extrator.ler_resposta(bruta, False)
    if not isinstance(lido, dict):
        return "ilegível"
    dada = lido["aliquota_percentual"] if lido["encontrou"] else None
    if dada == c["certa"]:
        return "certa"
    if dada is None:
        return "não encontrou"
    return "condicionada" if c["grupo"] == "contraste: condicao" and dada == c["errada"] else "outra alíquota"


log = args.saida.with_suffix(".servidor.log").open("w", encoding="utf-8")
servidor = subprocess.Popen(
    [str(SERVIDOR), "--host", "127.0.0.1", "--port", str(PORTA), "-m", str(BASE),
     "--lora", ",".join(adaptadores.values()), "-c", str(3584 * args.vagas), "-np", str(args.vagas), "-ngl", "99",
     "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--cache-ram", "0", "--jinja"],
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
    for lado in lados:
        inicio = time.time()
        with ThreadPoolExecutor(args.vagas) as fila:
            list(fila.map(lambda c: uma(lado, c), casos))
        gravar()
        contas = defaultdict(Counter)
        for c in casos:
            contas[c["grupo"]][julgar(c, res[c["respostas"][lado]])] += 1
        print(f"{lado}: {time.time() - inicio:.0f} s", flush=True)
        for grupo in sorted(contas):
            n = contas[grupo]
            print(f"  {grupo} | {sum(n.values())} |", ", ".join(f"{k} {v}" for k, v in n.most_common()), flush=True)
finally:
    servidor.terminate()
    servidor.wait(60)
