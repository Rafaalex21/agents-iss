"""De ponta a ponta, o Bonsai sem e com o adaptador da T-28, nos pares do gabarito e com os mesmos candidatos.

Uso, com o llama-swap sem modelos na GPU:
  .venv/Scripts/python scripts/ponta_bonsai.py SAIDA.json --adaptador ADAPTADOR.gguf [--nivel 2|3|4]
      [--candidatos-de dados/treino/reranker/ponta.json]
  Mistura de adaptadores: --adaptador A.gguf B.gguf --escalas 0.75 0.25
  --sem-gabarito roda os outros pares e lista onde os dois lados diferem; ali não há como dizer qual está certo.

Sobe um llama-server próprio na porta 8091, com os mesmos parâmetros do perfil do Bonsai no llama-swap mais
`--lora`, e muda só a escala do adaptador por pedido: 0 é o Bonsai base, 1 é o ajustado. Os candidatos são os do
reranker em uso (`ids_antes` da comparação da T-27), então os dois lados recebem pedidos idênticos. Só lê
dados/agents_iss.db. Grava a cada par e retoma de onde parou.
"""

import argparse
import json
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from agents_iss import llm
from agents_iss.agente import extrator

sys.stdout.reconfigure(encoding="utf-8")
SERVIDOR = Path("C:/Users/Rafael/Documents/Graph Rag/infra/bin/llama-b13171-vulkan/llama-server.exe")
BASE = Path("C:/modelos/Ternary-Bonsai-2.5-27B-Q2_0.gguf")
PORTA = 8091
NOME = "bonsai-lora"

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("saida", type=Path)
a.add_argument("--adaptador", type=Path, nargs="+", required=True)
a.add_argument("--escalas", type=float, nargs="+", help="a escala de cada adaptador no lado ajustado; sem ela, 1")
a.add_argument("--nivel", type=int, default=2, choices=(2, 3, 4))
a.add_argument("--candidatos-de", type=Path, default=Path("dados/treino/reranker/ponta.json"))
a.add_argument("--sem-gabarito", action="store_true", help="os pares que não estão no gabarito, em vez dos que estão")
args = a.parse_args()
args.escalas = args.escalas or [1.0] * len(args.adaptador)
if len(args.escalas) != len(args.adaptador):
    raise SystemExit("--escalas pede um número por adaptador")


class Cliente(llm.Cliente):
    """O cliente do projeto, com a escala do adaptador em cada pedido de conversa."""

    escalas = [0.0] * len(args.adaptador)

    def _post(self, caminho, corpo, modelo):
        if caminho == "/v1/chat/completions":
            corpo = {**corpo, "lora": [{"id": i, "scale": e} for i, e in enumerate(self.escalas)]}
        return super()._post(caminho, corpo, modelo)


def subir() -> subprocess.Popen:
    log = args.saida.with_suffix(".servidor.log").open("w", encoding="utf-8")
    p = subprocess.Popen(
        [str(SERVIDOR), "--host", "127.0.0.1", "--port", str(PORTA), "-m", str(BASE), "--lora", ",".join(map(str, args.adaptador)),
         "-c", "16384", "-np", "1", "-ngl", "99", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--jinja"],
        stdout=log, stderr=subprocess.STDOUT,
    )  # fmt: skip
    for _ in range(300):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/health", timeout=5) as r:
                if b"ok" in r.read():
                    return p
        except OSError:
            pass
        if p.poll() is not None:
            raise SystemExit(f"o llama-server saiu; veja {log.name}")
        time.sleep(2)
    raise SystemExit("o llama-server não ficou pronto em 10 minutos")


config = llm.carregar(Path("config"))
config = config.model_copy(update={"servidor": f"http://127.0.0.1:{PORTA}"})
con = sqlite3.connect("file:dados/agents_iss.db?mode=ro", uri=True)
nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
descricoes = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
gabarito = {f"{c} {s}": v for c, s, v in con.execute("SELECT codigo_ibge, subitem_lc116, aliquota FROM gabarito")}
candidatos = json.loads(args.candidatos_de.read_text(encoding="utf-8"))
pares = [(f"{c} {s}", c, s) for c, s in extrator._pares(con, [], []) if (f"{c} {s}" in gabarito) != args.sem_gabarito]
if args.sem_gabarito:  # sem trecho de lei o modelo não é chamado, e os dois lados não têm como diferir
    pares = [p for p in pares if candidatos[p[0]]["ids_antes"]]
res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}


def gravar() -> None:
    provisorio = args.saida.with_name(args.saida.name + ".tmp")
    provisorio.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    provisorio.replace(args.saida)


def certo(x: dict, valor: float) -> bool:
    return x["situacao"] == "com evidência" and x["aliquota"] is not None and abs(x["aliquota"] - valor) <= 0.01


servidor = subir()
try:
    cliente = Cliente(config)
    for n, (chave, codigo, subitem) in enumerate(pares, 1):
        r = res.setdefault(chave, {})
        enviados = extrator._candidatos_gravados(con, ",".join(map(str, candidatos[chave]["ids_antes"])))
        for lado, escalas in (("base", [0.0] * len(args.adaptador)), ("ajustado", args.escalas)):
            if lado in r:
                continue
            cliente.escalas = escalas
            t = extrator._responder(cliente, NOME, nomes[codigo], subitem, descricoes[subitem], enviados, args.nivel)
            r[lado] = {"situacao": t.conferencia.situacao, "aliquota": (t.dados or {}).get("aliquota_percentual"),
                       "trecho": t.conferencia.trecho_id, "motivo": t.conferencia.motivo,
                       "evidencia": t.conferencia.evidencia,
                       "enviados": len(t.enviados)}  # fmt: skip
            gravar()
        v = gabarito.get(chave)
        print(n, nomes[codigo], subitem, "gabarito", v, "| base", r["base"]["situacao"], r["base"]["aliquota"],
              "| ajustado", r["ajustado"]["situacao"], r["ajustado"]["aliquota"], flush=True)  # fmt: skip
finally:
    servidor.terminate()
    servidor.wait(60)

if args.sem_gabarito:
    # Sem a alíquota certa, só dá para contar onde a resposta que valeria muda.
    vale = {c: [r[x]["aliquota"] if r[x]["situacao"] == "com evidência" else None for x in ("base", "ajustado")]
            for c, r in res.items()}  # fmt: skip
    print(f"{len(pares)} pares sem gabarito: com evidência, base {sum(v[0] is not None for v in vale.values())}, "
          f"ajustado {sum(v[1] is not None for v in vale.values())}")  # fmt: skip
    for chave, codigo, subitem in pares:
        if vale[chave][0] != vale[chave][1]:
            print(f"  mudou: {nomes[codigo]} {subitem}: {vale[chave][0]} -> {vale[chave][1]}")
    raise SystemExit

base = sum(certo(res[p[0]]["base"], gabarito[p[0]]) for p in pares)
ajustado = sum(certo(res[p[0]]["ajustado"], gabarito[p[0]]) for p in pares)
ganhou = [p for p in pares if certo(res[p[0]]["ajustado"], gabarito[p[0]]) and not certo(res[p[0]]["base"], gabarito[p[0]])]
perdeu = [p for p in pares if certo(res[p[0]]["base"], gabarito[p[0]]) and not certo(res[p[0]]["ajustado"], gabarito[p[0]])]
print(f"{len(pares)} pares do gabarito: certos com evidência, base {base}, ajustado {ajustado}; "
      f"{len(ganhou)} ganhos, {len(perdeu)} perdidos")  # fmt: skip
for rotulo, lista in (("ganhou", ganhou), ("perdeu", perdeu)):
    for chave, codigo, subitem in lista:
        print(f"  {rotulo}: {nomes[codigo]} {subitem}")
