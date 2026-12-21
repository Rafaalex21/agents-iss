"""Ajusta o Ternary Bonsai 2.5 27B com LoRA na GPU local e exporta o adaptador em GGUF (T-28, RF-22, RNF-06).

Roda no Python que tem PyTorch com ROCm (não é o .venv do projeto), com o llama-swap sem modelos na GPU:

  python scripts/treinar_bonsai.py conferir REFERENCIA          log-probabilidades daqui contra as do llama.cpp
  python scripts/treinar_bonsai.py medir --fichas 2048 3072     memória e tempo por passo
  python scripts/treinar_bonsai.py treinar EXEMPLOS PASTA       treina; interrompido, o mesmo comando retoma
  python scripts/treinar_bonsai.py exportar PASTA DESTINO.gguf  adaptador da melhor validação

Os pesos ficam em 2 bits, como no GGUF, e são desempacotados a cada conta; nada é quantizado de novo. A entrada dos
pesos dobrados é girada como no llama.cpp e o LoRA lê a entrada sem giro (src/agents_iss/treino/bonsai.py).
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import numpy as np

# Segmentos expansíveis: sem eles, o reservado passa dos 16 GB com 13 GB em uso, o Windows empresta RAM à GPU e o
# passo fica 3 vezes mais lento
os.environ.setdefault("PYTORCH_ALLOC_CONF", "expandable_segments:True")
import torch  # noqa: E402
import torch.nn.functional as F
from torch import nn
from torch.utils.checkpoint import checkpoint
from transformers import AttentionInterface, Qwen3_5ForCausalLM, Qwen3_5TextConfig

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
sys.path.append(str(RAIZ / ".venv" / "Lib" / "site-packages"))  # o que falta neste Python (pydantic)
from agents_iss.treino import ajuste, bonsai  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
TIPO = torch.bfloat16
GGUF = Path("C:/modelos/Ternary-Bonsai-2.5-27B-Q2_0.gguf")
SEMENTE = 28
FATIA = 32768  # linhas da cabeça de saída desempacotadas de uma vez


# ---------- pesos em 2 bits ----------


def desempacotar(q: torch.Tensor, d: torch.Tensor, tipo=TIPO) -> torch.Tensor:
    """`q` [saída, blocos, 16] em bytes e `d` [saída, blocos]: pesos [saída, 64 × blocos]."""
    desloca = torch.tensor([0, 2, 4, 6], dtype=torch.uint8, device=q.device)
    pesos = ((q.unsqueeze(-1) >> desloca) & 3).to(tipo).sub_(1).flatten(2)
    return pesos.mul_(d.to(tipo).unsqueeze(-1)).flatten(1)


class _Produto(torch.autograd.Function):
    """x·Wᵀ sem guardar W: o backward desempacota de novo."""

    @staticmethod
    def forward(ctx, x, q, d):
        ctx.save_for_backward(q, d)
        return x @ desempacotar(q, d, x.dtype).T

    @staticmethod
    def backward(ctx, g):
        q, d = ctx.saved_tensors
        return g @ desempacotar(q, d, g.dtype), None, None


class Linear2(nn.Module):
    def __init__(self, blocos: np.ndarray, sinais: torch.Tensor, h: torch.Tensor):
        super().__init__()
        self.register_buffer("q", torch.from_numpy(blocos["q"].copy()))
        self.register_buffer("d", torch.from_numpy(blocos["d"].copy()))
        self.out_features, self.in_features = blocos.shape[0], blocos.shape[1] * 64
        self.sinais, self.h = [sinais], [h]  # em listas: divididos por todas as camadas, fora do state_dict
        self.a = self.b = None
        self.escala = 0.0
        self.reaproveita = True  # a cabeça de saída não: o checkpoint dela recebe o mesmo tensor no recálculo

    def por_lora(self, posto: int, alfa: float) -> None:
        self.a = nn.Parameter(torch.empty(posto, self.in_features, device=self.q.device))
        self.b = nn.Parameter(torch.zeros(self.out_features, posto, device=self.q.device))
        nn.init.kaiming_uniform_(self.a, a=math.sqrt(5))
        self.escala = alfa / posto

    def forward(self, x):
        x = x.to(TIPO)
        rodado = girado(x, self.sinais[0], self.h[0]) if self.reaproveita else bonsai.girar(
            x, self.sinais[0].to(x.dtype), self.h[0].to(x.dtype))
        if self.out_features > FATIA:  # a cabeça de saída inteira em bf16 ocuparia 2,4 GB a cada chamada
            fatias = range(0, self.out_features, FATIA)
            y = torch.cat([_Produto.apply(rodado, self.q[i : i + FATIA], self.d[i : i + FATIA]) for i in fatias], -1)
        else:
            y = _Produto.apply(rodado, self.q, self.d)
        if self.a is not None:
            y = y + (x @ self.a.T.to(TIPO)) @ (self.b.T * self.escala).to(TIPO)
        return y


_GIRADO: dict[int, tuple[torch.Tensor, torch.Tensor]] = {}


def girado(x: torch.Tensor, sinais: torch.Tensor, h: torch.Tensor) -> torch.Tensor:
    """O giro da entrada, feito uma vez para as camadas que leem a mesma (qkv, z, a e b; gate e up). Em bf16: os
    sinais e a Hadamard de 1.024 (±1/32) são exatos, e a soma da multiplicação é em fp32."""
    anterior = _GIRADO.get(id(sinais))
    if anterior is not None and anterior[0] is x:
        return anterior[1]
    y = bonsai.girar(x, sinais.to(x.dtype), h.to(x.dtype))
    _GIRADO[id(sinais)] = (x, y)
    return y


class Embedding2(nn.Module):
    """Tabela latente na RAM; só as linhas pedidas são desempacotadas e desgiradas."""

    def __init__(self, blocos: np.ndarray, sinais: torch.Tensor, h: torch.Tensor):
        super().__init__()
        self.q, self.d = torch.from_numpy(blocos["q"].copy()), torch.from_numpy(blocos["d"].copy())
        self.sinais, self.h = [sinais], [h]

    def forward(self, ids):
        linhas = ids.flatten().cpu()
        z = desempacotar(self.q[linhas].to(ids.device), self.d[linhas].to(ids.device), torch.float32)
        z = (z.reshape(len(linhas), -1, self.h[0].shape[0]) @ self.h[0]).reshape(z.shape) * self.sinais[0]
        return z.reshape(*ids.shape, -1).to(TIPO)


# ---------- atenção linear ----------


def _inverter(s: torch.Tensor) -> torch.Tensor:
    """Inversa de matrizes triangulares inferiores de diagonal 1, pela metade (o trsm em lote falha neste ROCm)."""
    n = s.shape[-1]
    if n == 1:
        return torch.ones_like(s)
    k = n // 2
    a, b = _inverter(s[..., :k, :k]), _inverter(s[..., k:, k:])
    cima = torch.cat([a, a.new_zeros(*a.shape[:-1], n - k)], -1)
    return torch.cat([cima, torch.cat([-b @ s[..., k:, :k] @ a, b], -1)], -2)


def inverter(s: torch.Tensor) -> torch.Tensor:
    """O mesmo valor, com gradiente -X·dS·X sem guardar os passos da recursão."""
    with torch.no_grad():
        x = _inverter(s)
    return 2 * x - x @ s @ x


def regra_delta(query, key, value, g, beta, chunk_size=64, **_):
    """`torch_chunk_gated_delta_rule` do transformers, com o laço que monta (I − A)⁻¹ trocado pela
    inversa por blocos: o laço guarda 2 cópias da matriz por ficha do bloco para o backward, 5 GB com 3.072 fichas."""
    tipo, n = query.dtype, query.shape[1]
    query, key, value, beta, g = (t.transpose(1, 2).float() for t in (query, key, value, beta, g))
    query, key = (t * torch.rsqrt((t * t).sum(-1, keepdim=True) + 1e-6) for t in (query, key))
    falta = -n % chunk_size
    query, key, value = (F.pad(t, (0, 0, 0, falta)).unflatten(2, (-1, chunk_size)) for t in (query, key, value))
    beta, g = (F.pad(t, (0, falta)).unflatten(2, (-1, chunk_size)) for t in (beta, g))
    query = query / math.sqrt(query.shape[-1])
    g = g.cumsum(-1)
    decai = (g.unsqueeze(-1) - g.unsqueeze(-2)).tril().exp().tril()
    um = torch.eye(chunk_size, device=g.device)
    sistema = ((key * beta.unsqueeze(-1)) @ key.transpose(-1, -2) * decai).tril(-1) + um
    direita = torch.cat([value * beta.unsqueeze(-1), key * (beta * g.exp()).unsqueeze(-1)], -1)
    resolvido = inverter(sistema) @ direita
    v, k_decai = resolvido.split([value.shape[-1], key.shape[-1]], -1)
    local = (query @ key.transpose(-1, -2) * decai).tril()
    q_decai = query * g.exp().unsqueeze(-1)
    fim = g[..., -1:]
    k_fim = (key * (fim - g).exp().unsqueeze(-1)).transpose(-1, -2)
    estado = value.new_zeros(*value.shape[:2], key.shape[-1], value.shape[-1])
    saidas = []
    for i in range(value.shape[2]):
        novo = v[:, :, i] - k_decai[:, :, i] @ estado
        saidas.append(q_decai[:, :, i] @ estado + local[:, :, i] @ novo)
        estado = estado * fim[:, :, i].exp().unsqueeze(-1) + k_fim[:, :, i] @ novo
    return torch.cat(saidas, 2)[:, :, :n].transpose(1, 2).to(tipo), None


# ---------- atenção completa ----------


BLOCO_ATENCAO = 512


def _notas(q, k, inicio: int, escala: float):
    n = k.shape[-2]
    notas = (q @ k.transpose(-1, -2)) * escala
    linhas = torch.arange(inicio, inicio + q.shape[-2], device=q.device)[:, None]
    return notas.masked_fill(torch.arange(n, device=q.device)[None, :] > linhas, float("-inf"))


class _Atencao(torch.autograd.Function):
    """Atenção causal por blocos de consultas, como a FlashAttention: guarda só q, k, v, a saída e o logsumexp, e
    o backward refaz as notas de cada bloco. Um checkpoint por bloco, dentro do checkpoint da camada, fazia o
    PyTorch recalcular a camada a cada bloco (95 s por passo com 2.048 fichas, contra 12 s com 1.024)."""

    @staticmethod
    def forward(ctx, q, k, v, escala):
        q, k, v = q.float(), k.float(), v.float()
        saidas, lses = [], []
        for i in range(0, q.shape[-2], BLOCO_ATENCAO):
            notas = _notas(q[..., i : i + BLOCO_ATENCAO, :], k, i, escala)
            lse = notas.logsumexp(-1, keepdim=True)
            saidas.append((notas - lse).exp() @ v)
            lses.append(lse)
        saida, lse = torch.cat(saidas, -2), torch.cat(lses, -2)
        ctx.save_for_backward(q, k, v, saida, lse)
        ctx.escala = escala
        return saida

    @staticmethod
    def backward(ctx, g):
        q, k, v, saida, lse = ctx.saved_tensors
        g = g.float()
        d = (g * saida).sum(-1, keepdim=True)
        dq, dk, dv = torch.zeros_like(q), torch.zeros_like(k), torch.zeros_like(v)
        for i in range(0, q.shape[-2], BLOCO_ATENCAO):
            fim = i + BLOCO_ATENCAO
            p = (_notas(q[..., i:fim, :], k, i, ctx.escala) - lse[..., i:fim, :]).exp()
            gb = g[..., i:fim, :]
            dv += p.transpose(-1, -2) @ gb
            ds = p * (gb @ v.transpose(-1, -2) - d[..., i:fim, :]) * ctx.escala
            dq[..., i:fim, :] = ds @ k
            dk += ds.transpose(-1, -2) @ q[..., i:fim, :]
        return dq, dk, dv, None


def atencao_em_blocos(module, query, key, value, attention_mask, scaling=None, dropout=0.0, **_):
    grupos = query.shape[1] // key.shape[1]
    key, value = key.repeat_interleave(grupos, 1), value.repeat_interleave(grupos, 1)
    escala = scaling if scaling is not None else query.shape[-1] ** -0.5
    saida = _Atencao.apply(query, key, value, escala).to(query.dtype)
    return saida.transpose(1, 2).contiguous(), None


# ---------- modelo ----------


AttentionInterface.register("agents_iss_blocos", atencao_em_blocos)


def montar(gguf: Path, onde: str = "cuda") -> tuple[Qwen3_5ForCausalLM, dict[str, Linear2]]:
    """O modelo de texto com os pesos do GGUF e, por nome do tensor, as camadas em 2 bits."""
    livre, total = torch.cuda.mem_get_info()
    torch.cuda.set_per_process_memory_fraction(min(0.97, (livre - 0.4 * 2**30) / total))  # falta de memória, não RAM
    kv, tensores = bonsai.ler_cabecalho(gguf)
    hp = bonsai.configuracao(kv, tensores)
    with torch.device("meta"):
        m = Qwen3_5ForCausalLM(Qwen3_5TextConfig(**hp, use_cache=False, attn_implementation="agents_iss_blocos"))
    giro = bonsai.Giro.de_metadados(kv)
    h = torch.tensor(bonsai.hadamard(giro.bloco), dtype=torch.float32, device=onde)
    sinais = {n: torch.tensor(s, dtype=torch.float32, device=onde) for n, s in giro.sinais.items()}
    dobrados, agrupado = set(kv["prism.hadamard.weight_names"]), bool(kv.get("prism.hadamard.gdn_v_grouped"))
    camadas, feitos = {}, set()
    for nome, t in tensores.items():
        saida = bonsai.para_hf(nome, bonsai.ler_tensor(gguf, t, nome), hp, v_agrupado_na_saida=agrupado)
        if saida is None:
            continue
        destino, a = saida
        feitos.add(destino)
        caminho, campo = destino.rsplit(".", 1)
        pai, filho = caminho.rsplit(".", 1) if "." in caminho else ("", caminho)
        if nome == "token_embd.weight":
            setattr(m.get_submodule(pai), filho, Embedding2(a, sinais[t.forma[1]], h))
        elif t.tipo == bonsai.Q2_0:
            if nome not in dobrados:
                raise bonsai.ErroConversao(f"{nome} em 2 bits e fora de prism.hadamard.weight_names")
            camadas[nome] = Linear2(a, sinais[t.forma[1]], h).to(onde)
            camadas[nome].reaproveita = nome != "output.weight"
            setattr(m.get_submodule(pai), filho, camadas[nome])
        else:
            tipo = torch.float32 if campo in ("A_log", "dt_bias") or "norm" in caminho else TIPO
            valor = torch.from_numpy(np.ascontiguousarray(a)).to(onde, tipo)
            setattr(m.get_submodule(caminho), campo, nn.Parameter(valor, requires_grad=False))
    with torch.device("meta"):
        esperados = set(Qwen3_5ForCausalLM(m.config).state_dict())
    bonsai.conferir_cobertura(feitos, esperados)
    m.model.rotary_emb = type(m.model.rotary_emb)(m.config).to(onde)
    for modulo in m.modules():
        if hasattr(modulo, "chunk_gated_delta_rule"):
            modulo.chunk_gated_delta_rule = regra_delta
    return m, camadas


def estados(m, ids: list[int]) -> torch.Tensor:
    """Última camada; no treino, cada camada é um checkpoint (o modelo do transformers pede use_reentrant=False)."""
    return m.model(input_ids=torch.tensor([ids], device="cuda")).last_hidden_state[0]


def perda(m, ids: list[int], resposta: int) -> torch.Tensor:
    """Entropia cruzada média só nas fichas da resposta, que começa em `resposta`."""
    _GIRADO.clear()
    h = estados(m, ids)[resposta - 1 : -1]
    alvo = torch.tensor(ids[resposta:], device="cuda")

    def parte(hh, aa):
        return F.cross_entropy(m.lm_head(hh).float(), aa, reduction="sum")

    partes = [checkpoint(parte, h[i : i + 128], alvo[i : i + 128], use_reentrant=False) for i in range(0, len(alvo), 128)]
    return torch.stack(partes).sum() / len(alvo)


def pico() -> str:
    return f"pico {torch.cuda.max_memory_allocated() / 2**30:.1f} GB, reservado {torch.cuda.max_memory_reserved() / 2**30:.1f} GB"


def por_lora(m, camadas: dict[str, Linear2], posto: int) -> dict[str, Linear2]:
    torch.manual_seed(SEMENTE)
    alvos = {n: c for n, c in camadas.items() if n != "output.weight"}
    for c in alvos.values():
        c.por_lora(posto, 2 * posto)
    m.model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    return alvos


def carregar_lora(alvos: dict[str, Linear2], caminho: Path) -> dict:
    estado = torch.load(caminho, map_location="cuda", weights_only=True)
    if set(estado["lora"]) != set(alvos):
        raise SystemExit(f"{caminho.as_posix()} não tem as mesmas camadas do modelo")
    for nome, (a, b) in estado["lora"].items():
        alvos[nome].a.data.copy_(a)
        alvos[nome].b.data.copy_(b)
    return estado


def _lora(alvos: dict[str, Linear2]) -> dict:
    return {n: (c.a.detach().clone(), c.b.detach().clone()) for n, c in alvos.items()}


def conferir(args) -> None:
    """Sem adaptador: contra a referência do llama.cpp. Com adaptador: grava as 10 primeiras de cada posição."""
    m, camadas = montar(args.gguf)
    if args.adaptador:
        carregar_lora(por_lora(m, camadas, args.posto), args.adaptador)
    m.eval()
    print("modelo na GPU,", pico(), flush=True)
    saida = []
    for r in json.loads(args.referencia.read_text(encoding="utf-8")):
        ids, n = r["ids"] + r["saida"], len(r["ids"])
        t0 = time.time()
        with torch.no_grad():
            lp = torch.log_softmax(m.lm_head(estados(m, ids)[n - 1 : -1]).float(), -1)
        topo = torch.topk(lp, 10)
        saida.append({"ids": ids, "n": n, "top": topo.indices.tolist(), "lp": topo.values.tolist()})
        daqui = lp[torch.arange(len(r["saida"])), torch.tensor(r["saida"])].cpu().numpy()
        iguais = (lp.argmax(-1).cpu().numpy() == np.array(r["saida"])).sum()
        print(f"{n} fichas, {time.time() - t0:.1f} s: 1ª opção igual em {iguais} de {len(daqui)}; diferença da "
              f"log-probabilidade: média {np.abs(daqui - r['lp']).mean():.4f}, máxima {np.abs(daqui - r['lp']).max():.4f}; "
              f"{pico()}", flush=True)  # fmt: skip
    if args.saida:
        args.saida.write_text(json.dumps(saida), encoding="utf-8")


def medir(args) -> None:
    m, camadas = montar(args.gguf)
    alvos = por_lora(m, camadas, args.posto)
    m.train()
    treinaveis = [x for c in alvos.values() for x in (c.a, c.b)]
    print(f"LoRA em {len(alvos)} camadas, {sum(x.numel() for x in treinaveis) / 1e6:.1f} M parâmetros; {pico()}", flush=True)
    opt = torch.optim.AdamW(treinaveis, lr=1e-4)
    for n in args.fichas:
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        for _ in range(2):
            ids = torch.randint(0, 150000, (n,)).tolist()
            torch.cuda.synchronize()
            t0 = time.time()
            p = perda(m, ids, n - 250)
            p.backward()
            opt.step()
            opt.zero_grad(set_to_none=True)
            torch.cuda.synchronize()
            print(f"{n} fichas: {time.time() - t0:.1f} s, perda {p.item():.2f}, {pico()}", flush=True)


# ---------- treino (Z01) ----------


def _ordem(n: int, epoca: int) -> list[int]:
    ordem = list(range(n))
    np.random.default_rng(SEMENTE + epoca).shuffle(ordem)
    return ordem


def _validar(m, exemplos: list[dict]) -> float:
    """Perda média por ficha da resposta, nos municípios de validação."""
    m.eval()
    total = fichas = 0.0
    with torch.no_grad():
        for x in exemplos:
            k = len(x["ids"]) - x["inicio_resposta"]
            total += perda(m, x["ids"], x["inicio_resposta"]).item() * k
            fichas += k
    m.train()
    return total / fichas


def _gravar(caminho: Path, dados: dict) -> None:
    provisorio = caminho.with_name(caminho.name + ".tmp")
    torch.save(dados, provisorio)
    provisorio.replace(caminho)


def treinar(args) -> None:
    linhas = [json.loads(x) for x in args.exemplos.read_text(encoding="utf-8").splitlines() if x.strip()]
    treino = [x for x in linhas if x["parte"] == "treino"]
    validacao = [x for x in linhas if x["parte"] == "validacao"]
    args.pasta.mkdir(parents=True, exist_ok=True)
    ponto, melhor_arq, diario = args.pasta / "checkpoint.pt", args.pasta / "melhor.pt", args.pasta / "diario.jsonl"
    pausa = args.pasta / "PAUSAR"
    pausa.unlink(missing_ok=True)

    m, camadas = montar(args.gguf)
    alvos = por_lora(m, camadas, args.posto)
    m.train()
    treinaveis = [x for c in alvos.values() for x in (c.a, c.b)]
    opt = torch.optim.AdamW(treinaveis, lr=args.taxa, weight_decay=0.0)
    passos = args.epocas * math.ceil(len(treino) / args.acumular)
    aquecer = max(1, int(0.05 * passos))
    agenda = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / aquecer) * 0.5 * (1 + math.cos(math.pi * min(1, s / passos)))
    )
    epoca, posicao, melhor = 1, 0, math.inf
    if ponto.exists():
        estado = carregar_lora(alvos, ponto)
        opt.load_state_dict(estado["otimizador"])
        agenda.load_state_dict(estado["agenda"])
        epoca, posicao, melhor = estado["epoca"], estado["posicao"], estado["melhor"]
        print(f"retomado na época {epoca}, exemplo {posicao} de {len(treino)}", flush=True)
    else:
        melhor = _validar(m, validacao)
        print(f"validação antes do treino: perda {melhor:.4f}", flush=True)
        with diario.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"epoca": 0, "validacao": melhor}) + "\n")
        _gravar(melhor_arq, {"lora": _lora(alvos), "validacao": melhor, "epoca": 0})
    print(f"treino: {len(treino)} exemplos; validação: {len(validacao)}; {passos} passos de {args.acumular}; "
          f"LoRA {sum(x.numel() for x in treinaveis) / 1e6:.1f} M; {pico()}", flush=True)  # fmt: skip

    def guardar():
        _gravar(ponto, {"lora": _lora(alvos), "otimizador": opt.state_dict(), "agenda": agenda.state_dict(),
                        "epoca": epoca, "posicao": posicao, "melhor": melhor})  # fmt: skip

    inicio, recentes = time.time(), []
    while epoca <= args.epocas:
        ordem = _ordem(len(treino), epoca)
        while posicao < len(ordem):
            x = treino[ordem[posicao]]
            p = perda(m, x["ids"], x["inicio_resposta"])
            (p / args.acumular).backward()
            recentes.append(p.item())
            posicao += 1
            if posicao % args.acumular == 0 or posicao == len(ordem):
                torch.nn.utils.clip_grad_norm_(treinaveis, 1.0)
                opt.step()
                opt.zero_grad(set_to_none=True)
                agenda.step()
                passo = agenda.last_epoch
                if passo % args.guardar_a_cada == 0 or posicao == len(ordem):
                    guardar()
                if passo % 10 == 0:
                    with diario.open("a", encoding="utf-8") as f:
                        f.write(json.dumps({"epoca": epoca, "posicao": posicao, "passo": passo,
                                            "perda": float(np.mean(recentes)), "taxa": agenda.get_last_lr()[0],
                                            "segundos": round(time.time() - inicio)}) + "\n")  # fmt: skip
                    print(f"época {epoca}, {posicao}/{len(ordem)}, passo {passo}/{passos}: perda {np.mean(recentes):.4f}, "
                          f"{time.time() - inicio:.0f} s, {pico()}", flush=True)  # fmt: skip
                    recentes = []
                if pausa.exists():
                    guardar()
                    print(f"pausado na época {epoca}, exemplo {posicao}; rode o mesmo comando para continuar", flush=True)
                    return
        nota = _validar(m, validacao)
        with diario.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"epoca": epoca, "validacao": nota}) + "\n")
        print(f"época {epoca}: validação {nota:.4f} (melhor até aqui {melhor:.4f})", flush=True)
        if nota < melhor:
            melhor = nota
            _gravar(melhor_arq, {"lora": _lora(alvos), "validacao": nota, "epoca": epoca})
        epoca, posicao = epoca + 1, 0
        guardar()
    print(f"fim: melhor validação {melhor:.4f}, em {melhor_arq.as_posix()}", flush=True)


# ---------- preferência, DPO (D09 a D11) ----------


def log_prob(m, pedido: list[int], resposta: list[int]) -> torch.Tensor:
    """Log-probabilidade da resposta inteira, somada nas fichas."""
    return -perda(m, pedido + resposta, len(pedido)) * len(resposta)


def passo_dpo(certa, errada, ref_certa: float, ref_errada: float, beta: float, escala: float) -> tuple[float, float, float]:
    """D10: o gradiente do DPO com uma resposta por vez na memória.

    A perda é softplus(-u), com u = beta * ((lc - ref_c) - (le - ref_e)). A derivada em lc é -beta * sigmoid(-u) e em le
    é o oposto: com os dois valores conhecidos, cada resposta faz a sua passada para trás sozinha. `certa` e `errada`
    são funções que devolvem a log-probabilidade.
    """
    with torch.no_grad():
        le = errada().item()
    torch.cuda.empty_cache()  # respostas de tamanhos diferentes fragmentam a reserva até o Windows paginar a GPU
    lc = certa()
    u = beta * ((lc.item() - ref_certa) - (le - ref_errada))
    peso = beta / (1 + math.exp(min(u, 60)))
    (-peso * escala * lc).backward()
    valor = lc.item()
    del lc
    torch.cuda.empty_cache()
    (peso * escala * errada()).backward()
    return F.softplus(torch.tensor(-u)).item(), valor, le


def conferir_dpo(args) -> None:
    """D10 num modelo pequeno, na CPU: duas passadas contra a perda calculada de uma vez."""
    torch.manual_seed(SEMENTE)
    m = torch.nn.Sequential(torch.nn.Embedding(50, 16), torch.nn.Linear(16, 32), torch.nn.Tanh(), torch.nn.Linear(32, 50)).double()

    def lp(ids):
        x = torch.tensor(ids)
        return torch.log_softmax(m(x[:-1]), -1)[torch.arange(len(ids) - 1), x[1:]].sum()

    pior = 0.0
    for beta, rc, re_ in ((0.1, -30.0, -40.0), (0.1, -80.0, -10.0), (1.0, -20.0, -21.0)):
        c, e = torch.randint(0, 50, (12,)).tolist(), torch.randint(0, 50, (9,)).tolist()
        m.zero_grad()
        inteira = F.softplus(-beta * ((lp(c) - rc) - (lp(e) - re_)))
        inteira.backward()
        esperado = [x.grad.clone() for x in m.parameters()]
        m.zero_grad()
        valor, _, _ = passo_dpo(lambda: lp(c), lambda: lp(e), rc, re_, beta, 1.0)
        pior = max(pior, abs(valor - inteira.item()), *((x.grad - y).abs().max().item() for x, y in zip(m.parameters(), esperado)))
    print(f"maior diferença entre as duas passadas e a perda inteira: {pior:.2e}")
    if pior > 1e-6:
        raise SystemExit("o gradiente em duas passadas não é o do DPO")


def _sha256(caminho: Path) -> str:
    with caminho.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _referencias(m, pares: list[dict], pasta: Path, origem: dict) -> list[list[float]]:
    """D09: log-probabilidades com o adaptador de partida, uma vez só, com a origem gravada."""
    arq = pasta / "referencias.json"
    guardado = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {"origem": origem, "valores": []}
    valores, inicio, antes = guardado["valores"], time.time(), len(guardado["valores"])
    m.eval()
    with torch.no_grad():
        for i in range(antes, len(pares)):
            x = pares[i]
            valores.append([log_prob(m, x["ids_pedido"], x[k]).item() for k in ("ids_certa", "ids_errada")])
            if len(valores) % 20 == 0 or len(valores) == len(pares):
                provisorio = arq.with_name(arq.name + ".tmp")
                provisorio.write_text(json.dumps({"origem": origem, "valores": valores}), encoding="utf-8")
                provisorio.replace(arq)
                print(f"referência {len(valores)}/{len(pares)}, {time.time() - inicio:.0f} s, {pico()}", flush=True)
                if (pasta / "PAUSAR").exists():
                    print("pausado nas referências; rode o mesmo comando para continuar", flush=True)
                    return []
    m.train()
    return valores


def _validar_dpo(m, pares: list[dict], refs: list[list[float]], beta: float) -> dict:
    """Perda, fração em que a certa é mais provável e quanto a certa mudou por ficha (D11), por tipo de par."""
    m.eval()
    linhas = []
    with torch.no_grad():
        for x, (rc, re_) in zip(pares, refs):
            lc, le = (log_prob(m, x["ids_pedido"], x[k]).item() for k in ("ids_certa", "ids_errada"))
            u = beta * ((lc - rc) - (le - re_))
            linhas.append((x["tipo"], F.softplus(torch.tensor(-u)).item(), lc > le, (lc - rc) / len(x["ids_certa"])))
    m.train()
    saida = {"perda": float(np.mean([v[1] for v in linhas])), "certa_por_ficha": float(np.mean([v[3] for v in linhas]))}
    for tipo in sorted({v[0] for v in linhas}):
        saida[f"prefere_a_certa_{tipo}"] = float(np.mean([v[2] for v in linhas if v[0] == tipo]))
    return saida


def _espalhados(pares: list[dict], n: int | None) -> list[dict]:
    """N pares ao longo do arquivo, que vem agrupado por tipo."""
    return pares if n is None or n >= len(pares) else [pares[i * len(pares) // n] for i in range(n)]


def preferir(args) -> None:
    linhas = [json.loads(x) for x in args.pares.read_text(encoding="utf-8").splitlines() if x.strip()]
    treino, validacao = (_espalhados([x for x in linhas if x["parte"] == parte], args.maximo) for parte in ("treino", "validacao"))
    args.pasta.mkdir(parents=True, exist_ok=True)
    ponto, melhor_arq, diario = args.pasta / "checkpoint.pt", args.pasta / "melhor.pt", args.pasta / "diario.jsonl"
    pausa = args.pasta / "PAUSAR"
    pausa.unlink(missing_ok=True)
    origem = {"partida": _sha256(args.partida), "pares": _sha256(args.pares), "maximo": args.maximo}

    for arq in (args.pasta / "referencias.json", ponto):  # D09, antes de carregar o modelo
        if arq.exists():
            lido = json.loads(arq.read_text(encoding="utf-8")) if arq.suffix == ".json" else torch.load(arq, map_location="cpu", weights_only=True)
            if lido["origem"] != origem:
                raise SystemExit(f"{arq.as_posix()} é de outro adaptador de partida ou de outros pares; use outra pasta")

    def anotar(**dados):
        with diario.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dados) + "\n")

    m, camadas = montar(args.gguf)
    livre, total = torch.cuda.mem_get_info()
    cabe = (torch.cuda.memory_reserved() + livre) / 2**30 - 0.4
    teto = inicial = min(args.teto, cabe)  # D12: no teto o alocador devolve a sobra; sem ele o Windows pagina e o par vai de 30 s a 90 s
    torch.cuda.set_per_process_memory_fraction(teto * 2**30 / total)
    alvos = por_lora(m, camadas, args.posto)
    carregar_lora(alvos, args.partida)
    m.train()
    refs = _referencias(m, treino + validacao, args.pasta, origem)
    if not refs:
        return
    refs_treino, refs_valid = refs[: len(treino)], refs[len(treino) :]
    treinaveis = [x for c in alvos.values() for x in (c.a, c.b)]
    opt = torch.optim.AdamW(treinaveis, lr=args.taxa, weight_decay=0.0)
    passos = args.epocas * math.ceil(len(treino) / args.acumular)
    aquecer = max(1, int(0.1 * passos))
    agenda = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / aquecer) * 0.5 * (1 + math.cos(math.pi * min(1, s / passos)))
    )
    epoca, posicao, melhor = 1, 0, math.inf
    if ponto.exists():
        estado = carregar_lora(alvos, ponto)
        opt.load_state_dict(estado["otimizador"])
        agenda.load_state_dict(estado["agenda"])
        epoca, posicao, melhor = estado["epoca"], estado["posicao"], estado["melhor"]
        print(f"retomado na época {epoca}, par {posicao} de {len(treino)}", flush=True)
    else:
        nota = {"perda": math.log(2), "certa_por_ficha": 0.0}
        for tipo in sorted({x["tipo"] for x in validacao}):
            nota[f"prefere_a_certa_{tipo}"] = float(np.mean([c > e for x, (c, e) in zip(validacao, refs_valid) if x["tipo"] == tipo]))
        melhor = nota["perda"]
        anotar(epoca=0, **nota)
        print(f"antes do treino: {nota}", flush=True)
        _gravar(melhor_arq, {"lora": _lora(alvos), "validacao": melhor, "epoca": 0})
    print(f"treino: {len(treino)} pares; validação: {len(validacao)}; {passos} passos de {args.acumular}; beta {args.beta}; "
          f"{pico()}", flush=True)  # fmt: skip

    def guardar():
        _gravar(ponto, {"lora": _lora(alvos), "otimizador": opt.state_dict(), "agenda": agenda.state_dict(),
                        "epoca": epoca, "posicao": posicao, "melhor": melhor, "origem": origem})  # fmt: skip

    inicio, recentes = time.time(), []
    while epoca <= args.epocas:
        ordem = _ordem(len(treino), epoca)
        while posicao < len(ordem):
            x, (rc, re_) = treino[ordem[posicao]], refs_treino[ordem[posicao]]
            feito = None
            try:
                feito = passo_dpo(
                    lambda: log_prob(m, x["ids_pedido"], x["ids_certa"]), lambda: log_prob(m, x["ids_pedido"], x["ids_errada"]),
                    rc, re_, args.beta, 1 / args.acumular,
                )  # fmt: skip
            except torch.OutOfMemoryError:
                if teto >= cabe:
                    raise
            if feito is None:  # D12: fora do except, que segura os tensores; o gradiente do grupo pode estar pela metade
                opt.zero_grad(set_to_none=True)
                _GIRADO.clear()
                torch.cuda.empty_cache()
                voltar = posicao % args.acumular
                posicao, recentes = posicao - voltar, recentes[: len(recentes) - voltar]
                teto = min(teto + 0.2, cabe)
                torch.cuda.set_per_process_memory_fraction(teto * 2**30 / total)
                print(f"faltou memória; teto em {teto:.1f} GB, de volta ao par {posicao}", flush=True)
                continue
            p, lc, le = feito
            recentes.append((p, lc > le, (lc - rc) / len(x["ids_certa"]), (le - re_) / len(x["ids_errada"])))
            posicao += 1
            if posicao % args.acumular == 0 or posicao == len(ordem):
                torch.nn.utils.clip_grad_norm_(treinaveis, 1.0)
                opt.step()
                opt.zero_grad(set_to_none=True)
                agenda.step()
                if teto > inicial:  # D12: o teto maior só vale para o grupo que precisou dele
                    teto = inicial
                    torch.cuda.empty_cache()
                    torch.cuda.set_per_process_memory_fraction(teto * 2**30 / total)
                passo = agenda.last_epoch
                if passo % args.guardar_a_cada == 0 or posicao == len(ordem):
                    guardar()
                if passo % 5 == 0:
                    r = np.mean(np.array(recentes, dtype=float), axis=0)
                    anotar(epoca=epoca, posicao=posicao, passo=passo, perda=r[0], prefere_a_certa=r[1], certa_por_ficha=r[2],
                           errada_por_ficha=r[3], segundos=round(time.time() - inicio))  # fmt: skip
                    print(f"época {epoca}, {posicao}/{len(ordem)}, passo {passo}/{passos}: perda {r[0]:.4f}, prefere a certa "
                          f"{r[1]:.0%}, por ficha: certa {r[2]:+.3f}, errada {r[3]:+.3f}; {time.time() - inicio:.0f} s, {pico()}",
                          flush=True)  # fmt: skip
                    recentes = []
                if pausa.exists():
                    guardar()
                    print(f"pausado na época {epoca}, par {posicao}; rode o mesmo comando para continuar", flush=True)
                    return
        nota = _validar_dpo(m, validacao, refs_valid, args.beta)
        anotar(epoca=epoca, **nota)
        print(f"época {epoca}: {nota}", flush=True)
        _gravar(args.pasta / f"epoca{epoca}.pt", {"lora": _lora(alvos), "validacao": nota["perda"], "epoca": epoca})
        if nota["certa_por_ficha"] < -args.queda_maxima:  # D11
            print(f"a certa caiu {-nota['certa_por_ficha']:.3f} por ficha, além de {args.queda_maxima}: não vira o melhor", flush=True)
        elif nota["perda"] < melhor:
            melhor = nota["perda"]
            _gravar(melhor_arq, {"lora": _lora(alvos), "validacao": melhor, "epoca": epoca})
        epoca, posicao = epoca + 1, 0
        guardar()
    print(f"fim: melhor validação {melhor:.4f}, em {melhor_arq.as_posix()}", flush=True)


# ---------- adaptador (Z02, Z03) ----------


def exportar(args) -> None:
    """O adaptador no formato do llama.cpp: linhas do B de attn_qkv e attn_gate de volta à ordem do GGUF."""
    kv, tensores = bonsai.ler_cabecalho(args.gguf)
    hp = bonsai.configuracao(kv, tensores)
    giro = bonsai.Giro.de_metadados(kv)
    nk, nv = hp["linear_num_key_heads"], hp["linear_num_value_heads"]
    dk, dv = hp["linear_key_head_dim"], hp["linear_value_head_dim"]
    if args.aleatorio:
        gerador = torch.Generator().manual_seed(SEMENTE)
        estado = {"lora": {}}
        for nome, t in tensores.items():
            if t.tipo == bonsai.Q2_0 and nome not in ("output.weight", "token_embd.weight"):
                saida, entrada = t.forma
                a = torch.randn(args.posto, entrada, generator=gerador) / math.sqrt(entrada)
                b = torch.randn(saida, args.posto, generator=gerador) * args.aleatorio
                if args.so and not re.search(args.so, nome):
                    b.zero_()
                estado["lora"][nome] = (a, b)
        torch.save(estado, args.origem)
        print(f"adaptador aleatório gravado em {args.origem.as_posix()}")
    else:
        estado = torch.load(args.origem, map_location="cpu", weights_only=True)
    saida = {}
    for nome, (a, b) in estado["lora"].items():
        a, b = a.float().numpy(), b.float().numpy()
        if nome.endswith("attn_qkv.weight"):
            qk = 2 * nk * dk
            b = np.concatenate([b[:qk], bonsai.reordenar_v(b[qk:], 0, nk, nv // nk, dv)])
        elif nome.endswith("attn_gate.weight"):
            b = bonsai.reordenar_v(b, 0, nk, nv // nk, dv)
        elif nome.endswith("ssm_out.weight"):  # a entrada do ssm_out no llama.cpp tem as cabeças V lado a lado
            a = bonsai.reordenar_v(a, 1, nk, nv // nk, dv)
        if args.entrada_girada:
            a = giro.dobrar(a.astype(np.float64), nome).astype(np.float32)
        saida[nome + ".lora_a"], saida[nome + ".lora_b"] = a, b
    posto = next(iter(estado["lora"].values()))[0].shape[0]
    ajuste.gravar_lora(args.destino, saida, 2 * posto, "agents-iss-bonsai-27b")
    print(f"{len(estado['lora'])} pares A e B, posto {posto}, gravados em {args.destino.as_posix()}")


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="acao", required=True)
    p = sub.add_parser("conferir")
    p.add_argument("referencia", type=Path)
    p.add_argument("--adaptador", type=Path, help="LoRA em .pt, de treinar ou exportar --aleatorio")
    p.add_argument("--saida", type=Path)
    p = sub.add_parser("medir")
    p.add_argument("--fichas", type=int, nargs="+", default=[1024, 2048, 3072])
    p = sub.add_parser("treinar")
    p.add_argument("exemplos", type=Path)
    p.add_argument("pasta", type=Path)
    p.add_argument("--epocas", type=int, default=2)
    p.add_argument("--taxa", type=float, default=1e-4)
    p.add_argument("--acumular", type=int, default=8)
    p.add_argument("--guardar-a-cada", type=int, default=4, help="passos de otimização entre checkpoints")
    p = sub.add_parser("preferir", help="DPO a partir de um adaptador")
    p.add_argument("pares", type=Path)
    p.add_argument("pasta", type=Path)
    p.add_argument("--partida", type=Path, required=True, help="melhor.pt de treinar; é também a referência")
    p.add_argument("--epocas", type=int, default=2)
    p.add_argument("--taxa", type=float, default=2e-5)
    p.add_argument("--beta", type=float, default=0.1)
    p.add_argument("--acumular", type=int, default=4)
    p.add_argument("--guardar-a-cada", type=int, default=5, help="passos de otimização entre checkpoints")
    p.add_argument("--queda-maxima", type=float, default=0.1, help="quanto a certa pode cair, em média, por ficha (D11)")
    p.add_argument("--teto", type=float, default=13.2, help="GB que o PyTorch pode reservar na GPU")
    p.add_argument("--maximo", type=int, help="só os primeiros N pares de cada parte, para teste")
    sub.add_parser("conferir-dpo", help="D10, num modelo pequeno na CPU")
    p = sub.add_parser("exportar")
    p.add_argument("origem", type=Path, help="melhor.pt do treino")
    p.add_argument("destino", type=Path)
    p.add_argument("--aleatorio", type=float, help="grava em ORIGEM um adaptador aleatório com B desta escala")
    p.add_argument("--so", help="com --aleatorio: B zerado nos tensores que não casam com esta expressão")
    p.add_argument("--entrada-girada", action="store_true", help="A dobrado como os pesos base (W·D·H)")
    for p in sub.choices.values():
        p.add_argument("--gguf", type=Path, default=GGUF)
        p.add_argument("--posto", type=int, default=8)
    args = a.parse_args()
    acoes = {"conferir": conferir, "medir": medir, "treinar": treinar, "exportar": exportar, "preferir": preferir,
             "conferir-dpo": conferir_dpo}  # fmt: skip
    acoes[args.acao](args)
    # Neste ROCm no Windows, o processo às vezes trava ao liberar a GPU na saída normal e fica girando na CPU
    sys.stdout.flush()
    if torch.cuda.is_initialized():
        torch.cuda.synchronize()
    os._exit(0)


if __name__ == "__main__":
    main()
