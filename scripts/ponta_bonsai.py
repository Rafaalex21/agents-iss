"""De ponta a ponta, o Bonsai sem e com o adaptador da T-28, nos pares do gabarito e com os mesmos candidatos.

Uso, com o llama-swap sem modelos na GPU:
  .venv/Scripts/python scripts/ponta_bonsai.py SAIDA.json --adaptador ADAPTADOR.gguf [--nivel 2|3|4]
      [--candidatos-de dados/treino/reranker/ponta.json]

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
a.add_argument("--adaptador", type=Path, required=True)
a.add_argument("--nivel", type=int, default=2, choices=(2, 3, 4))
a.add_argument("--candidatos-de", type=Path, default=Path("dados/treino/reranker/ponta.json"))
args = a.parse_args()


class Cliente(llm.Cliente):
    """O cliente do projeto, com a escala do adaptador em cada pedido de conversa."""

    escala = 0.0

    def _post(self, caminho, corpo, modelo):
        if caminho == "/v1/chat/completions":
            corpo = {**corpo, "lora": [{"id": 0, "scale": self.escala}]}
        return super()._post(caminho, corpo, modelo)


def subir() -> subprocess.Popen:
    log = args.saida.with_suffix(".servidor.log").open("w", encoding="utf-8")
    p = subprocess.Popen(
        [str(SERVIDOR), "--host", "127.0.0.1", "--port", str(PORTA), "-m", str(BASE), "--lora", str(args.adaptador),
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
pares = [(f"{c} {s}", c, s) for c, s in extrator._pares(con, [], []) if f"{c} {s}" in gabarito]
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
        for lado, escala in (("base", 0.0), ("ajustado", 1.0)):
            if lado in r:
                continue
            cliente.escala = escala
            t = extrator._responder(cliente, NOME, nomes[codigo], subitem, descricoes[subitem], enviados, args.nivel)
            r[lado] = {"situacao": t.conferencia.situacao, "aliquota": (t.dados or {}).get("aliquota_percentual"),
                       "trecho": t.conferencia.trecho_id, "motivo": t.conferencia.motivo,
                       "evidencia": t.conferencia.evidencia,
                       "enviados": len(t.enviados)}  # fmt: skip
            gravar()
        v = gabarito[chave]
        print(n, nomes[codigo], subitem, "gabarito", v, "| base", r["base"]["situacao"], r["base"]["aliquota"],
              "| ajustado", r["ajustado"]["situacao"], r["ajustado"]["aliquota"], flush=True)  # fmt: skip
finally:
    servidor.terminate()
    servidor.wait(60)

base = sum(certo(res[p[0]]["base"], gabarito[p[0]]) for p in pares)
ajustado = sum(certo(res[p[0]]["ajustado"], gabarito[p[0]]) for p in pares)
ganhou = [p for p in pares if certo(res[p[0]]["ajustado"], gabarito[p[0]]) and not certo(res[p[0]]["base"], gabarito[p[0]])]
perdeu = [p for p in pares if certo(res[p[0]]["base"], gabarito[p[0]]) and not certo(res[p[0]]["ajustado"], gabarito[p[0]])]
print(f"{len(pares)} pares do gabarito: certos com evidência, base {base}, ajustado {ajustado}; "
      f"{len(ganhou)} ganhos, {len(perdeu)} perdidos")  # fmt: skip
for rotulo, lista in (("ganhou", ganhou), ("perdeu", perdeu)):
    for chave, codigo, subitem in lista:
        print(f"  {rotulo}: {nomes[codigo]} {subitem}")
