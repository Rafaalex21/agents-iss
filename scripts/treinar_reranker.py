"""Ajusta o Qwen3-Reranker-0.6B com LoRA sobre os pesos do GGUF local e grava outro GGUF (T-27).

Roda no Python que tem PyTorch com ROCm (não é o .venv do projeto), com o llama-swap sem modelos na GPU:

  python scripts/treinar_reranker.py conferir GRUPOS            notas daqui contra as do servidor
  python scripts/treinar_reranker.py treinar GRUPOS DESTINO     treina, escolhe a época na validação e grava

GRUPOS vem de `agents-iss treino grupos --fonte extrato`. Cada passo mostra ao modelo, por par, um trecho certo e
alguns errados do mesmo grupo, e a perda é a entropia cruzada entre as notas (sim menos não). A época é escolhida
pela recuperação nos 5 primeiros nos municípios de validação; o gabarito dos 30 não entra em lugar nenhum.
"""

import argparse
import json
import math
import random
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import torch
from tokenizers import Regex, Tokenizer, decoders, models, normalizers, pre_tokenizers
from torch import nn
from transformers import Qwen3Config, Qwen3Model

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
sys.path.append(str(RAIZ / ".venv" / "Lib" / "site-packages"))  # o que falta neste Python (pydantic); o PyTorch vem dele
from agents_iss.indice.busca import consulta  # noqa: E402
from agents_iss.treino import reranker as rr  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
CORTE_QWEN2 = (
    r"(?i:'s|'t|'re|'ve|'m|'ll|'d)|[^\r\n\p{L}\p{N}]?\p{L}+|\p{N}| ?[^\s\p{L}\p{N}]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+"
)
NOMES = {
    "attn_norm": "input_layernorm", "ffn_norm": "post_attention_layernorm", "attn_q": "self_attn.q_proj",
    "attn_k": "self_attn.k_proj", "attn_v": "self_attn.v_proj", "attn_output": "self_attn.o_proj",
    "attn_q_norm": "self_attn.q_norm", "attn_k_norm": "self_attn.k_norm", "ffn_gate": "mlp.gate_proj",
    "ffn_up": "mlp.up_proj", "ffn_down": "mlp.down_proj",
}  # fmt: skip


def fichas(kv: dict) -> Tokenizer:
    lista = kv["tokenizer.ggml.tokens"]
    t = Tokenizer(models.BPE({p: i for i, p in enumerate(lista)}, [tuple(m.split(" ", 1)) for m in kv["tokenizer.ggml.merges"]]))
    t.normalizer = normalizers.NFC()
    t.pre_tokenizer = pre_tokenizers.Sequence(
        [pre_tokenizers.Split(Regex(CORTE_QWEN2), "isolated"), pre_tokenizers.ByteLevel(False, use_regex=False)]
    )
    t.decoder = decoders.ByteLevel()
    tipos = kv["tokenizer.ggml.token_type"]
    t.add_special_tokens([p for p, tipo in zip(lista, tipos, strict=True) if tipo == 3])
    t.add_tokens([p for p, tipo in zip(lista, tipos, strict=True) if tipo == 4])
    return t


def nome_hf(nome: str) -> str:
    if nome == "token_embd.weight":
        return "embed_tokens.weight"
    if nome == "output_norm.weight":
        return "norm.weight"
    _, camada, resto, _ = nome.split(".")
    return f"layers.{camada}.{NOMES[resto]}.weight"


class Modelo(nn.Module):
    def __init__(self, gguf: Path, kv: dict, tensores: dict, tipo=torch.bfloat16):
        super().__init__()
        p = "qwen3."
        self.corpo = Qwen3Model(Qwen3Config(
            vocab_size=tensores["token_embd.weight"].forma[0], hidden_size=kv[p + "embedding_length"],
            intermediate_size=kv[p + "feed_forward_length"], num_hidden_layers=kv[p + "block_count"],
            num_attention_heads=kv[p + "attention.head_count"], num_key_value_heads=kv[p + "attention.head_count_kv"],
            head_dim=kv[p + "attention.key_length"], rms_norm_eps=kv[p + "attention.layer_norm_rms_epsilon"],
            rope_parameters={"rope_type": "default", "rope_theta": kv[p + "rope.freq_base"]},
            max_position_embeddings=kv[p + "context_length"], use_cache=False, attn_implementation="sdpa",
        ))  # fmt: skip
        pesos = {n: torch.from_numpy(rr.ler_tensor(gguf, t)) for n, t in tensores.items()}
        self.register_buffer("cabeca", pesos.pop("cls.output.weight"))
        pesos.pop("output.weight", None)
        self.corpo.load_state_dict({nome_hf(n): w for n, w in pesos.items()}, strict=True)
        self.to(tipo)

    def forward(self, ids, mascara):
        h = self.corpo(input_ids=ids, attention_mask=mascara).last_hidden_state
        ultimo = h[torch.arange(len(ids), device=ids.device), mascara.sum(1) - 1].float()
        sim, nao = (ultimo @ self.cabeca.float().T).unbind(-1)
        return sim - nao


class LoRA(nn.Module):
    def __init__(self, base: nn.Linear, posto: int, alfa: float):
        super().__init__()
        self.base, self.escala = base, alfa / posto
        self.a = nn.Parameter(torch.empty(posto, base.in_features, dtype=torch.float32, device=base.weight.device))
        self.b = nn.Parameter(torch.zeros(base.out_features, posto, dtype=torch.float32, device=base.weight.device))
        nn.init.kaiming_uniform_(self.a, a=math.sqrt(5))

    def forward(self, x):
        return self.base(x) + ((x.float() @ self.a.T) @ self.b.T * self.escala).to(x.dtype)


def por_lora(m: Modelo, posto: int, alfa: float) -> dict[str, LoRA]:
    for p in m.parameters():
        p.requires_grad_(False)
    camadas = {}
    for nome, modulo in list(m.corpo.named_modules()):
        if isinstance(modulo, nn.Linear):
            pai, filho = nome.rsplit(".", 1)
            camadas[nome] = LoRA(modulo, posto, alfa)
            setattr(m.corpo.get_submodule(pai), filho, camadas[nome])
    return camadas


class Dados:
    def __init__(self, banco: Path, kv: dict, limite: int):
        self.con = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
        self.descricao = dict(self.con.execute("SELECT subitem_lc116, descricao FROM servico"))
        self.t, self.limite, self.memoria = fichas(kv), limite, {}
        self.antes, resto = kv["tokenizer.chat_template.rerank"].split("{query}")
        self.meio, self.depois = resto.split("{document}")

    def texto(self, trecho: int) -> str:
        return self.con.execute("SELECT texto FROM trecho WHERE id = ?", (trecho,)).fetchone()[0]

    def ids(self, subitem: str, trecho: int) -> list[int]:
        chave = (subitem, trecho)
        if chave not in self.memoria:
            q = consulta(subitem, self.descricao[subitem])
            tudo = self.t.encode(self.antes + q + self.meio + self.texto(trecho) + self.depois, add_special_tokens=False).ids
            if len(tudo) > self.limite:  # corta o trecho, nunca o fim do pedido
                fim = self.t.encode(self.depois, add_special_tokens=False).ids
                tudo = tudo[: self.limite - len(fim)] + fim
            self.memoria[chave] = tudo
        return self.memoria[chave]


def lote(listas: list[list[int]], onde):
    n = max(map(len, listas))
    ids = torch.zeros(len(listas), n, dtype=torch.long)
    mascara = torch.zeros_like(ids)
    for i, x in enumerate(listas):
        ids[i, : len(x)] = torch.tensor(x)
        mascara[i, : len(x)] = 1
    return ids.to(onde), mascara.to(onde)


@torch.no_grad()
def pontuar(m: Modelo, dados: Dados, pares: list[dict], onde, fichas_por_lote: int = 24000) -> list[dict]:
    m.eval()
    itens = sorted(((len(dados.ids(p["subitem"], i)), k, j) for k, p in enumerate(pares) for j, i in enumerate(p["grupo"])))
    notas = [[0.0] * len(p["grupo"]) for p in pares]
    inicio = 0
    while inicio < len(itens):
        fim = inicio + 1
        while fim < len(itens) and itens[fim][0] * (fim + 1 - inicio) <= fichas_por_lote:
            fim += 1
        parte = itens[inicio:fim]
        saida = m(*lote([dados.ids(pares[k]["subitem"], pares[k]["grupo"][j]) for _, k, j in parte], onde)).tolist()
        for (_, k, j), nota in zip(parte, saida, strict=True):
            notas[k][j] = nota
        inicio = fim
    return [{**p, "notas": n} for p, n in zip(pares, notas, strict=True)]


def preparar(banco: Path, grupos: list[dict]) -> list[dict]:
    """Soma a evidência das prata aos certos e tira os pares em que o Bonsai achou na lei outra alíquota."""
    con = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
    achados = {
        (c, s): (a, t)
        for c, s, a, t in con.execute(
            "SELECT codigo_ibge, subitem_lc116, aliquota, trecho_id FROM achado WHERE situacao = 'com evidência'"
        )
    }
    bons, fora = [], 0
    for p in grupos:
        a, t = achados.get((p["codigo"], p["subitem"]), (None, None))
        if a is not None and abs(a - p["aliquota"]) > 0.01:
            fora += 1
            continue
        if a is not None and t in p["grupo"] and t not in p["positivos"]:
            p = {**p, "positivos": [*p["positivos"], t]}
        if p["positivos"] and len(p["positivos"]) < len(p["grupo"]):
            bons.append(p)
    print(f"{len(grupos)} pares com lei; {fora} fora por a lei dar outra alíquota; {len(bons)} com trecho certo no grupo")
    return bons


def sortear(p: dict, negativos: int, sorteio: random.Random) -> list[int]:
    """Um certo e os errados: metade entre os que o original põe na frente, metade do resto do grupo."""
    certos = set(p["positivos"])
    errados = [i for _, i in sorted(zip(p["notas"], p["grupo"], strict=True), reverse=True) if i not in certos]
    frente, resto = errados[:12], errados[12:]
    escolha = sorteio.sample(frente, min(len(frente), (negativos + 1) // 2))
    escolha += sorteio.sample(resto, min(len(resto), negativos - len(escolha)))
    return [sorteio.choice(p["positivos"]), *escolha]


def conferir(args, kv, tensores, dados, grupos) -> None:
    import urllib.request

    m = Modelo(args.gguf, kv, tensores, torch.float32).eval().to("cuda")
    print("modelo na GPU", flush=True)
    sorteio = random.Random(1)
    for p in sorteio.sample(grupos, 4):
        trechos = p["grupo"][:6]
        texto = dados.antes + consulta(p["subitem"], dados.descricao[p["subitem"]]) + dados.meio + dados.texto(trechos[0]) + dados.depois
        corpo = json.dumps({"content": texto, "add_special": False, "parse_special": True}).encode()
        pedido = urllib.request.Request(
            "http://127.0.0.1:8080/upstream/qwen3-rerank-0.6b/tokenize", corpo, {"Content-Type": "application/json"}
        )
        iguais = json.load(urllib.request.urlopen(pedido))["tokens"] == dados.ids(p["subitem"], trechos[0])
        with torch.no_grad():
            daqui = torch.sigmoid(m(*lote([dados.ids(p["subitem"], i) for i in trechos], "cuda"))).tolist()
        print("fichas iguais:", iguais, "| aqui", [round(x, 4) for x in daqui], "| servidor", [round(x, 4) for x in p["notas"][:6]], flush=True)


def treinar(args, kv, tensores, dados, grupos) -> None:
    torch.manual_seed(rr.SEMENTE)
    sorteio = random.Random(rr.SEMENTE)
    pares = preparar(args.banco, grupos)
    de_treino, de_validacao = rr.dividir({p["codigo"] for p in pares})
    treino = [p for p in pares if p["codigo"] in de_treino]
    validacao = [p for p in pares if p["codigo"] in de_validacao]
    print(f"treino: {len(treino)} pares de {len(de_treino)} municípios; validação: {len(validacao)} de {len(de_validacao)}")
    m = Modelo(args.gguf, kv, tensores).to("cuda")
    camadas = por_lora(m, args.posto, 2 * args.posto)
    m.corpo.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    treinaveis = [x for c in camadas.values() for x in (c.a, c.b)]
    print(f"LoRA em {len(camadas)} camadas, {sum(x.numel() for x in treinaveis) / 1e6:.1f} M parâmetros", flush=True)
    opt = torch.optim.AdamW(treinaveis, lr=args.taxa, weight_decay=0.01)
    passos = args.epocas * math.ceil(len(treino) / args.acumular)
    agenda = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / (0.1 * passos)) * 0.5 * (1 + math.cos(math.pi * min(1, s / passos)))
    )

    def medir(nome: str) -> float:
        r = rr.comparar(validacao, pontuar(m, dados, validacao, "cuda"), 5)
        d = r["diferenca"]
        print(f"{nome}: validação R@5 {r['b']['valor']:.3f} (original no servidor {r['a']['valor']:.3f}, fusão "
              f"{r['fusao']['valor']:.3f}), ganhou {d['ganhou']}, perdeu {d['perdeu']}", flush=True)  # fmt: skip
        return r["b"]["valor"]

    melhor, guardado = medir("antes"), None
    inicio = time.time()
    for epoca in range(1, args.epocas + 1):
        m.train()
        sorteio.shuffle(treino)
        perdas = []
        for k, p in enumerate(treino, 1):
            notas = m(*lote([dados.ids(p["subitem"], i) for i in sortear(p, args.negativos, sorteio)], "cuda"))
            perda = -torch.log_softmax(notas, 0)[0]
            (perda / args.acumular).backward()
            perdas.append(perda.item())
            if k % args.acumular == 0 or k == len(treino):
                torch.nn.utils.clip_grad_norm_(treinaveis, 1.0)
                opt.step()
                opt.zero_grad(set_to_none=True)
                agenda.step()
            if k % 200 == 0:
                print(f"época {epoca}, {k}/{len(treino)}: perda {np.mean(perdas[-200:]):.3f}, {time.time() - inicio:.0f} s, "
                      f"pico {torch.cuda.max_memory_allocated() / 2**30:.1f} GB", flush=True)  # fmt: skip
        nota = medir(f"época {epoca}")
        if nota > melhor:
            melhor, guardado = nota, [x.detach().cpu().clone() for x in treinaveis]
    if guardado is None:
        print("nenhuma época passou o original na validação; nada gravado")
        return
    for x, bom in zip(treinaveis, guardado, strict=True):
        x.data.copy_(bom)
    destino_de = {nome_hf(n): n for n in tensores if n not in ("cls.output.weight", "output.weight")}
    novos = {}
    for nome, c in camadas.items():
        t = destino_de[nome + ".weight"]
        base = rr.ler_tensor(args.gguf, tensores[t])  # em precisão cheia, não o bf16 do treino
        novos[t] = base + (c.b @ c.a * c.escala).detach().float().cpu().numpy()
    rr.gravar_gguf(args.gguf, args.destino, novos)
    print(f"gravado {args.destino.as_posix()} com R@5 {melhor:.3f} na validação")


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("acao", choices=("conferir", "treinar"))
    a.add_argument("grupos", type=Path)
    a.add_argument("destino", type=Path, nargs="?")
    a.add_argument("--banco", type=Path, default=RAIZ / "dados" / "treino.db")
    a.add_argument("--gguf", type=Path, default=Path("C:/modelos/qwen3-reranker-0.6b-q8_0.gguf"))
    a.add_argument("--epocas", type=int, default=3)
    a.add_argument("--posto", type=int, default=16)
    a.add_argument("--taxa", type=float, default=1e-4)
    a.add_argument("--negativos", type=int, default=7)
    a.add_argument("--acumular", type=int, default=4)
    a.add_argument("--limite", type=int, default=1024, help="fichas por pedido")
    args = a.parse_args()
    if args.acao == "treinar" and args.destino is None:
        a.error("treinar pede o DESTINO")
    kv, tensores = rr.ler_cabecalho(args.gguf)
    dados = Dados(args.banco, kv, args.limite)
    {"conferir": conferir, "treinar": treinar}[args.acao](args, kv, tensores, dados, rr.ler_grupos(args.grupos))


if __name__ == "__main__":
    main()
