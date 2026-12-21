"""Respostas do Bonsai, sem e com o adaptador, aos pares de `agents-iss treino contrastes`.

Mede quantas vezes o modelo cai na alíquota condicionada (ou ignora a própria) e, com --gravar, troca a resposta
errada escrita pela do próprio modelo (D08). Sobe um llama-server próprio na porta 8091, com o adaptador carregado e a
escala dele escolhida em cada pedido. Grava a cada 20 respostas e continua de onde parou.

    .venv/Scripts/python scripts/minerar_preferencia.py dados/treino/bonsai/contrastes.jsonl \\
        dados/treino/bonsai/respostas-contrastes.json --adaptador dados/treino/bonsai/agents-iss-bonsai-27b-lora.gguf
"""

import argparse
import json
import random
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
from agents_iss.indice.busca import Candidato
from agents_iss.treino import preferencia

sys.stdout.reconfigure(encoding="utf-8")
SERVIDOR = Path("C:/Users/Rafael/Documents/Graph Rag/infra/bin/llama-b13171-vulkan/llama-server.exe")
BASE = Path("C:/modelos/Ternary-Bonsai-2.5-27B-Q2_0.gguf")
PORTA = 8091
ESCALA = {"base": 0.0, "ajustado": 1.0}

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("pares", type=Path)
a.add_argument("saida", type=Path)
a.add_argument("--adaptador", type=Path, required=True)
a.add_argument("--lados", nargs="+", choices=tuple(ESCALA), default=["base", "ajustado"])
a.add_argument("--parte", choices=("treino", "validacao"))
a.add_argument("--maximo", type=int, help="só os primeiros N pares de cada parte")
a.add_argument("--amostras", type=int, default=0, help="além da resposta com temperatura 0")
a.add_argument("--vagas", type=int, default=4, help="pedidos ao mesmo tempo")
a.add_argument("--gravar", type=Path, help="pares com a errada do ajustado, quando ele errou")
args = a.parse_args()


class Cliente(llm.Cliente):
    def __init__(self, config, escala):
        super().__init__(config)
        self.escala = escala

    def _post(self, caminho, corpo, modelo):
        if caminho == "/v1/chat/completions":
            corpo = {**corpo, "lora": [{"id": 0, "scale": self.escala}]}
        return super()._post(caminho, corpo, modelo)


class Fichas:
    """O /tokenize deste servidor, sem o caminho do llama-swap."""

    def contar(self, texto):
        corpo = {"content": texto, "add_special": False, "parse_special": True}
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{PORTA}/tokenize", json.dumps(corpo).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(pedido, timeout=60) as r:
            return json.load(r)["tokens"]


def subir() -> subprocess.Popen:
    log = args.saida.with_suffix(".servidor.log").open("w", encoding="utf-8")
    p = subprocess.Popen(
        [str(SERVIDOR), "--host", "127.0.0.1", "--port", str(PORTA), "-m", str(BASE), "--lora", str(args.adaptador),
         "-c", str(3584 * args.vagas), "-np", str(args.vagas), "-ngl", "99", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
         "--cache-ram", "0", "--jinja"],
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


def aliquota(bruta: str):
    """A alíquota da resposta, None se não encontrou, ou 'ilegível'."""
    lido = extrator.ler_resposta(bruta, False)
    if not isinstance(lido, dict):
        return "ilegível"
    return lido["aliquota_percentual"] if lido["encontrou"] else None


def resultado(par: dict, bruta: str) -> str:
    dada = aliquota(bruta)
    if dada == par["certa"]["aliquota_percentual"]:
        return "certa"
    return "errada do par" if dada == par["errada"]["aliquota_percentual"] else "outra"


pares = [json.loads(x) for x in args.pares.read_text(encoding="utf-8").splitlines()]
por_parte = defaultdict(list)
for i, p in enumerate(pares):
    if args.parte in (None, p["parte"]):
        por_parte[p["parte"]].append(i)
# a ordem do arquivo agrupa os tipos: o embaralhamento fixo deixa --maximo representativo

escolhidos = []
for parte in sorted(por_parte):
    ids = por_parte[parte]
    random.Random(preferencia.SEMENTE).shuffle(ids)
    escolhidos += ids[: args.maximo]
res = json.loads(args.saida.read_text(encoding="utf-8")) if args.saida.exists() else {}
trava = threading.Lock()


def gravar() -> None:
    provisorio = args.saida.with_name(args.saida.name + ".tmp")
    provisorio.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    provisorio.replace(args.saida)


config = llm.carregar(Path("config")).model_copy(update={"servidor": f"http://127.0.0.1:{PORTA}"})
clientes = {lado: Cliente(config, ESCALA[lado]) for lado in args.lados}


def uma(i: int, lado: str, k: int) -> None:
    p = pares[i]
    chave = f"{p['codigo_ibge']} {p['subitem']} {p['inserido']} {p['molde']} {lado} {k}"
    if chave in res:
        return
    enviados = [Candidato(t, r, x, 0.0) for t, r, x in p["enviados"]]
    conversa = extrator.mensagens(p["municipio"], p["subitem"], p["descricao"], enviados)
    quente = {} if k == 0 else {"temperatura": config.geracao.temperatura_amostras, "semente": config.geracao.semente + k}
    bruta = clientes[lado].conversar("bonsai-lora", conversa, extrator.ESQUEMA, **quente)
    with trava:
        res[chave] = bruta
        if len(res) % 20 == 0:
            gravar()
            print(f"{len(res)} respostas, {time.time() - inicio:.0f} s", flush=True)


servidor = subir()
inicio = time.time()
try:
    tarefas = [(i, lado, k) for lado in args.lados for k in range(args.amostras + 1) for i in escolhidos]
    with ThreadPoolExecutor(args.vagas) as fila:
        list(fila.map(lambda t: uma(*t), tarefas))
    gravar()
    contas = defaultdict(Counter)
    trocadas = 0
    for i in escolhidos:
        p = pares[i]
        for lado in args.lados:
            brutas = [res[f"{p['codigo_ibge']} {p['subitem']} {p['inserido']} {p['molde']} {lado} {k}"]
                      for k in range(args.amostras + 1)]  # fmt: skip
            for b in brutas:
                contas[(p["parte"], p["tipo"], "", lado)][resultado(p, b)] += 1
                contas[(p["parte"], p["tipo"], p["molde"], lado)][resultado(p, b)] += 1
            if args.gravar and lado == "ajustado":
                trocadas += any(preferencia.trocar_errada(p, b, Fichas()) for b in brutas)
    for chave in sorted(contas):
        n = sum(contas[chave].values())
        print(" | ".join(x or "TODOS" for x in chave), f"| {n} |", ", ".join(f"{k} {v}" for k, v in contas[chave].most_common()))
    if args.gravar:
        preferencia.gravar(pares, args.gravar)
        print(f"{trocadas} erradas trocadas pela do modelo; gravado em {args.gravar.as_posix()}")
finally:
    servidor.terminate()
    servidor.wait(60)
