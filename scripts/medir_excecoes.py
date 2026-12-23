"""O agente de exceções acha as alíquotas que não valem para todos, sem derrubar as certas? (T-52)

Ajuste só com municípios de treino, nunca com os 30: sorteia alíquotas com evidência da execução 1 de `dados/treino.db`,
separadas em certas e erradas pelo cadastro nacional, e conta o que o agente tira ou troca em cada grupo. Pede o modelo
ao llama-swap e continua de onde parou.

    .venv/Scripts/python scripts/medir_excecoes.py dados/f8exc/treino.json --certas 200 --erradas 150
"""

import argparse
import json
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from agents_iss import llm
from agents_iss.equipe import excecoes

sys.stdout.reconfigure(encoding="utf-8")
a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("saida", type=Path)
a.add_argument("--certas", type=int, default=200)
a.add_argument("--erradas", type=int, default=150)
a.add_argument("--semente", type=int, default=52)
a.add_argument("--modelo", default="bonsai-27b")
args = a.parse_args()

con = sqlite3.connect("file:dados/treino.db?mode=ro", uri=True)
cadastro = defaultdict(set)
for codigo, subitem, v in con.execute(
    "SELECT n.codigo_ibge, k.subitem_lc116, n.aliquota FROM nfse_aliquota n "
    "JOIN codigo_nacional k ON k.codigo = n.codigo_nacional WHERE n.aliquota IS NOT NULL"
):
    cadastro[codigo, subitem].add(v)
grupos = {"certa": [], "errada": []}
for x in con.execute(
    "SELECT a.id, m.nome || '/' || m.uf, a.codigo_ibge, a.subitem_lc116, s.descricao, a.aliquota, a.evidencia, a.trecho_id "
    "FROM achado a JOIN municipio m USING (codigo_ibge) JOIN servico s USING (subitem_lc116) "
    "WHERE a.execucao_id = 1 AND a.situacao = 'com evidência' ORDER BY a.id"
):
    if certas := cadastro[x[2], x[3]]:
        grupos["certa" if any(abs(x[5] - v) <= 0.01 for v in certas) else "errada"].append((*x, sorted(certas)))
sorteio = random.Random(args.semente)
casos = [(g, x) for g, n in (("certa", args.certas), ("errada", args.erradas)) for x in sorteio.sample(grupos[g], min(n, len(grupos[g])))]

args.saida.parent.mkdir(parents=True, exist_ok=True)
res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
config = llm.carregar(Path("config"))
cliente, servido = llm.Cliente(config), config.modelos[args.modelo].nome_no_servidor
contas, inicio = Counter(), time.time()
for grupo, (id_, municipio, _, subitem, descricao, aliquota, evidencia, trecho, certas) in casos:
    trechos = excecoes.dispositivo(con, trecho)
    if str(id_) not in res:
        conversa = excecoes.pedido(municipio, subitem, descricao, aliquota, evidencia, trechos)
        res[str(id_)] = cliente.conversar(
            servido, [{"role": "system", "content": excecoes.SISTEMA}, {"role": "user", "content": conversa}], excecoes.ESQUEMA
        )
        args.saida.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    lido = excecoes.ler(res[str(id_)])
    vale = lido["vale"] if lido else "fora do esquema"
    antes = {"aliquota": aliquota, "evidencia": evidencia, "trecho_id": trecho, "subitem_lc116": subitem, "situacao": "com evidência", "motivo": None}
    depois = excecoes.decidir(antes, res[str(id_)], trechos)
    if depois == antes:
        contas[grupo, "mantém" if vale == "sem_restricao" else f"mantém ({vale})"] += 1
        continue
    if depois["situacao"] != "com evidência":
        fim = "tira"
    else:
        fim = "troca pela " + ("certa" if any(abs(depois["aliquota"] - v) <= 0.01 for v in certas) else "errada")
    contas[grupo, fim] += 1
    print(f"{grupo} | {fim} | {municipio} {subitem}: {aliquota:g} (cadastro {certas}) | {depois['motivo'][:330]}", flush=True)
print(f"\n{time.time() - inicio:.0f} s")
for (grupo, fim), n in sorted(contas.items()):
    print(f"{grupo:7} {n:4} {fim}")
