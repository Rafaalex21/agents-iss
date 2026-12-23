"""De ponta a ponta, o reranker original contra o ajustado, com o Bonsai (T-27).

Uso: .venv/Scripts/python scripts/ponta_reranker.py SAIDA.json [--reranker agents-iss-rerank-0.6b]
      [--nivel 4] [--candidatos-de OUTRA.json] [--so-gabarito]

Só lê dados/agents_iss.db. Primeiro monta os candidatos dos 600 pares com cada reranker; depois chama o modelo nos
pares em que os candidatos mudam, com uma e com a outra lista. Grava a cada par e retoma de onde parou.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from agents_iss import llm
from agents_iss.agente import extrator
from agents_iss.indice import busca

sys.stdout.reconfigure(encoding="utf-8")
a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("saida", type=Path)
a.add_argument("--reranker", default="agents-iss-rerank-0.6b")
a.add_argument("--original", default="qwen3-rerank-0.6b")
a.add_argument("--nivel", type=int, default=2, choices=(2, 3, 4))
a.add_argument("--candidatos-de", type=Path, help="saída anterior de onde vêm os candidatos já montados")
a.add_argument("--so-gabarito", action="store_true")
args = a.parse_args()

config = llm.carregar(Path("config"))
modelo = config.modelos["bonsai-27b"].nome_no_servidor
con = sqlite3.connect("file:dados/agents_iss.db?mode=ro", uri=True)
nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
descricoes = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
pares = [(f"{c} {s}", c, s) for c, s in extrator._pares(con, [], [])]
gabarito = {f"{c} {s}": v for c, s, v in con.execute("SELECT codigo_ibge, subitem_lc116, aliquota FROM gabarito")}
res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
if args.so_gabarito:
    pares = [p for p in pares if p[0] in gabarito]
if args.candidatos_de:
    for chave, r in json.loads(args.candidatos_de.read_text(encoding="utf-8")).items():
        res.setdefault(chave, {k: r[k] for k in ("ids_antes", "ids_depois")})


def gravar() -> None:
    provisorio = args.saida.with_name(args.saida.name + ".tmp")
    provisorio.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    provisorio.replace(args.saida)


for lado, nome in (("antes", args.original), ("depois", args.reranker)):
    cliente = llm.Cliente(config.model_copy(update={"reranker": llm.Reranker(modelo=nome)}))
    for n, (chave, codigo, subitem) in enumerate(pares, 1):
        r = res.setdefault(chave, {})
        if f"ids_{lado}" not in r:
            r[f"ids_{lado}"] = [c.trecho_id for c in busca.buscar(con, cliente, codigo, subitem)]
        if n % 100 == 0:
            gravar()
            print(f"candidatos ({lado}): {n} de {len(pares)}", flush=True)
gravar()

cliente = llm.Cliente(config)
mudaram = [p for p in pares if res[p[0]]["ids_antes"] != res[p[0]]["ids_depois"]]
mudaram.sort(key=lambda p: p[0] not in gabarito)  # os que têm gabarito primeiro: são eles que dizem se algo piorou
print(f"{len(mudaram)} pares com candidatos diferentes", flush=True)
for n, (chave, codigo, subitem) in enumerate(mudaram, 1):
    r = res[chave]
    for lado in ("antes", "depois"):
        if lado in r:
            continue
        marcas = ",".join(map(str, r[f"ids_{lado}"]))
        t = extrator._responder(cliente, modelo, nomes[codigo], subitem, descricoes[subitem],
                                extrator._candidatos_gravados(con, marcas), args.nivel)  # fmt: skip
        r[lado] = {"situacao": t.conferencia.situacao, "aliquota": (t.dados or {}).get("aliquota_percentual"),
                   "trecho": t.conferencia.trecho_id, "motivo": t.conferencia.motivo,
                   "enviados": len(t.enviados)}  # fmt: skip
        gravar()
    print(n, nomes[codigo], subitem, "gabarito", gabarito.get(chave), "|", r["antes"]["situacao"], r["antes"]["aliquota"],
          "->", r["depois"]["situacao"], r["depois"]["aliquota"], flush=True)


def certo(x: dict, valor: float) -> bool:
    return x["situacao"] == "com evidência" and x["aliquota"] is not None and abs(x["aliquota"] - valor) <= 0.01


no_gabarito = [(p, res[p[0]], gabarito[p[0]]) for p in mudaram if p[0] in gabarito]
ganhou = [p for p, r, v in no_gabarito if certo(r["depois"], v) and not certo(r["antes"], v)]
perdeu = [p for p, r, v in no_gabarito if certo(r["antes"], v) and not certo(r["depois"], v)]
print(f"no gabarito: {len(no_gabarito)} pares mudaram de candidatos; {len(ganhou)} passaram a sair certos, "
      f"{len(perdeu)} deixaram de sair")  # fmt: skip
for rotulo, lista in (("ganhou", ganhou), ("perdeu", perdeu)):
    for chave, codigo, subitem in lista:
        print(f"  {rotulo}: {nomes[codigo]} {subitem}")
