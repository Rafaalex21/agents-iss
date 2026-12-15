"""Gera notebooks/t47_bonsai_kaggle.ipynb, o teste de viabilidade do treino do Bonsai (T-47) no Kaggle.

O módulo `agents_iss.treino.bonsai` entra inteiro numa célula, para o notebook rodar sem instalar o projeto.
Rode de novo sempre que o módulo mudar:  .venv\\Scripts\\python scripts\\gerar_notebook_t47.py
"""

import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MODULO = (RAIZ / "src" / "agents_iss" / "treino" / "bonsai.py").read_text(encoding="utf-8")
SAIDA = RAIZ / "notebooks" / "t47_bonsai_kaggle.ipynb"

CELULAS = [
    ("markdown", """# T-47 · O Bonsai 27B cabe num treino LoRA gratuito?

Teste curto de viabilidade, sem dados de treino de verdade. Responde a quatro perguntas:

1. **Conversão.** Os pesos ternários do GGUF viram um modelo do Hugging Face que dá as mesmas respostas do llama.cpp? Os pesos dobrados com Hadamard ficam como estão, em NF4, e um gancho gira a entrada do peso base, como o llama.cpp faz.
2. **Memória.** O treino LoRA cabe nas 2 T4 do Kaggle com 2.048, 4.096 e 8.192 tokens?
3. **Tempo.** Quantas horas levaria um treino com 1.000 exemplos?
4. **Adaptador.** O LoRA treinado vira um GGUF que o llama.cpp carrega?

**Antes de rodar:** em *Settings*, escolha *Accelerator: GPU T4 x2* e ligue *Internet* (exige telefone verificado na conta). Rode as células em ordem com *Run All*. O notebook baixa uns 7,3 GB do Hugging Face e leva por volta de 1 hora.

**O que baixar no fim**, da pasta `/kaggle/working`: `t47_resultado.json`, `t47_referencia.json` e `t47_lora.gguf`. Os dois últimos são conferidos no PC, contra o llama.cpp local.

Gerado por `scripts/gerar_notebook_t47.py` do repositório Agents ISS; não edite à mão."""),
    ("code", """# Configuração
REPO_GGUF = "prism-ml/Ternary-Bonsai-2.5-27B-GGUF"
REVISAO_GGUF = "28a7093cc25bc151cc2b284c5570f12ce343fdcf"
ARQUIVO_GGUF = "Ternary-Bonsai-2.5-27B-Q2_0.gguf"
SHA256_GGUF = "84496171ca79d4d33fb45612a2afd8303ec494baf916281023b7dc9cb3b3b9fa"
REPO_BASE = "Qwen/Qwen3.8-27B"  # só config e tokenizador; os pesos vêm do GGUF
COMPRIMENTOS = [2048, 3072, 4096]  # 2.048 coube e 4.096 não na rodada de 14/12; 3.072 é o meio
PASSOS = 2
RANK = 8
USAR_FLA = False  # kernels Triton da atenção linear (fla): o backward pede 68 KB de memória compartilhada e a T4 tem 64 KB; sem eles, o transformers usa a versão em PyTorch puro
TOKENS_MEDIANA = 1900  # tamanho mediano do pedido do Agents ISS, para a projeção de tempo
EXEMPLOS = 1000

from pathlib import Path
TRABALHO = Path("/tmp/t47"); TRABALHO.mkdir(parents=True, exist_ok=True)
SAIDA = Path("/kaggle/working")
RESULTADO = {"revisao_gguf": REVISAO_GGUF}

# Diário em /kaggle/working/t47_log.txt: sobrevive quando o kernel reinicia por falta de memória.
# Depois de um reinício, rode numa célula nova:  !tail -20 /kaggle/working/t47_log.txt
import psutil, datetime
def ram():
    return f"RAM livre {psutil.virtual_memory().available / 2**30:.1f} GB"
def log(*partes):
    linha = f"{datetime.datetime.now():%H:%M:%S} | {ram()} | " + " ".join(str(p) for p in partes)
    print(linha)
    with open(SAIDA / "t47_log.txt", "a") as f:
        f.write(linha + chr(10))
log("início da rodada")"""),
    ("code", """# Pacotes. transformers 5 tem o qwen3_5; o gguf-py do llama.cpp tem o Q2_0.
# Na primeira vez, instala e reinicia o kernel (o pip troca o NumPy já carregado); depois, Run All de novo pula esta parte.
import importlib.metadata as md, os
def tem(pacote):
    try:
        return bool(md.version(pacote))
    except md.PackageNotFoundError:
        return False
def pronto():
    try:
        base = int(md.version("transformers").split(".")[0]) >= 5 and tem("peft") and tem("gguf") and os.path.isdir("/tmp/llama.cpp")
    except md.PackageNotFoundError:
        return False
    return base and tem("flash-linear-attention") == USAR_FLA
if not pronto():
    !pip -q install -U "transformers>=5" peft accelerate bitsandbytes huggingface_hub safetensors
    !rm -rf /tmp/llama.cpp && git clone -q --depth 1 https://github.com/ggml-org/llama.cpp /tmp/llama.cpp
    !pip -q install /tmp/llama.cpp/gguf-py
    if USAR_FLA:
        !pip -q install flash-linear-attention
    else:
        !pip -q uninstall -y flash-linear-attention fla-core
    print("Pacotes instalados. O kernel vai reiniciar agora: espere ele voltar e clique em Run All de novo.")
    os._exit(0)
!cd /tmp/llama.cpp && git rev-parse HEAD > /tmp/t47/llama_commit.txt
!nvidia-smi --query-gpu=name,memory.total --format=csv"""),
    ("code", "%%writefile bonsai.py\n" + MODULO),
    ("code", """import hashlib, json, time, gc, os
# Segmentos expansíveis: na rodada de 14/12, 1,4 GB ficaram reservados e sem uso quando faltou 1,5 GB
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
import numpy as np, torch
from huggingface_hub import hf_hub_download, snapshot_download
import transformers, peft, bitsandbytes as bnb, gguf
from gguf.quants import dequantize
import bonsai

RESULTADO["versoes"] = {"transformers": transformers.__version__, "peft": peft.__version__, "bitsandbytes": bnb.__version__,
                        "torch": torch.__version__, "llama_cpp": open("/tmp/t47/llama_commit.txt").read().strip()}
RESULTADO["gpus"] = [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
print(RESULTADO)
assert torch.cuda.device_count() == 2, "Escolha Accelerator: GPU T4 x2"

caminho = hf_hub_download(REPO_GGUF, ARQUIVO_GGUF, revision=REVISAO_GGUF, local_dir=TRABALHO)
h = hashlib.sha256()
with open(caminho, "rb") as f:
    for bloco in iter(lambda: f.read(1 << 24), b""):
        h.update(bloco)
assert h.hexdigest() == SHA256_GGUF, f"SHA-256 diferente: {h.hexdigest()}"
base = snapshot_download(REPO_BASE, allow_patterns=["*.json", "*.txt", "*.jinja"], local_dir=TRABALHO / "base")
from huggingface_hub import HfApi
RESULTADO["revisao_base"] = HfApi().model_info(REPO_BASE).sha
print("GGUF conferido:", caminho)"""),
    ("code", """# Metadados do GGUF e giro de Hadamard
log("lendo o GGUF")
leitor = gguf.GGUFReader(caminho)
log("ok")
kv = {}
for campo in leitor.fields.values():
    if campo.name.startswith(("prism.", "qwen35.")):
        kv[campo.name] = campo.contents()
giro = bonsai.Giro.de_metadados(kv)
dobrados = set(kv["prism.hadamard.weight_names"])
inversos = set(kv["prism.hadamard.inverse_weight_names"])
v_agrupado = bool(kv.get("prism.hadamard.gdn_v_grouped", False))
print("bloco", giro.bloco, "larguras", sorted(giro.sinais), "dobrados", len(dobrados), "inversos", inversos, "v agrupado", v_agrupado)"""),
    ("code", """# Modelo de texto vazio (meta), com o config do Qwen3.8-27B
import inspect
from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer
cfg = AutoConfig.from_pretrained(base)
tc = getattr(cfg, "text_config", cfg)
hp = tc.to_dict()
from accelerate import init_empty_weights
log("ok")
with init_empty_weights(include_buffers=True):
    modelo = AutoModelForCausalLM.from_config(tc, dtype=torch.float16)
log("ok")
print(type(modelo).__name__)
chaves = set(modelo.state_dict().keys())
prefixo = next(k for k in chaves if k.endswith("layers.0.mlp.gate_proj.weight")).split("layers.0.")[0]
fonte_norma = inspect.getsource(type(modelo.get_submodule(prefixo + "layers.0.input_layernorm")).forward)
norma_mais_um = "1.0 + self.weight" in fonte_norma or "(1 + self.weight" in fonte_norma
print("prefixo", prefixo, "| norma centrada em zero:", norma_mais_um)

destinos = {}
fora = []
for t in leitor.tensors:
    d = bonsai.nome_hf(t.name, hp, prefixo)
    (fora.append(t.name) if d is None else destinos.__setitem__(t.name, d))
bonsai.conferir_cobertura(set(destinos.values()), chaves)
RESULTADO["conversao"] = {"tensores": len(destinos), "fora": fora, "norma_mais_um": norma_mais_um, "prefixo": prefixo}
print("cobertura ok:", len(destinos), "tensores; fora do modelo de texto:", len(fora))"""),
    ("code", """# Carga: dequantiza tensor a tensor, NF4 nos pesos lineares, gancho de giro nos dobrados
from accelerate.utils import set_module_tensor_to_device
n_camadas = hp["num_hidden_layers"]
def gpu(nome_hf):
    if ".layers." in nome_hf:
        return 0 if int(nome_hf.split(".layers.")[1].split(".")[0]) < n_camadas // 2 else 1
    return 0 if "embed_tokens" in nome_hf else 1

H = {d: torch.tensor(bonsai.hadamard(giro.bloco), dtype=torch.float16, device=f"cuda:{d}") for d in (0, 1)}
S = {(d, n): torch.tensor(s, dtype=torch.float16, device=f"cuda:{d}") for d in (0, 1) for n, s in giro.sinais.items()}
def gancho(d, largura):
    s, h = S[(d, largura)], H[d]
    return lambda modulo, args: (bonsai.girar(args[0], s, h),) + tuple(args[1:])

LINHAS = 4096
NAO_QUANTIZADOS = (gguf.GGMLQuantizationType.F32, gguf.GGMLQuantizationType.F16)
def ler(t):
    # Dequantiza em fatias de linhas (o desempacotamento cria temporários bem maiores que o tensor) e devolve
    # fp16 para os tensores grandes; os pequenos ficam em fp32 para as contas de para_hf.
    dados = t.data
    if t.tensor_type in NAO_QUANTIZADOS or dados.ndim == 1:
        a = dequantize(dados, t.tensor_type).astype(np.float32)
        return giro.desgirar_linhas(a, t.name) if t.name in inversos else a
    partes = []
    for j in range(0, dados.shape[0], LINHAS):
        a = dequantize(np.asarray(dados[j:j + LINHAS]), t.tensor_type).astype(np.float32)
        if t.name in inversos:
            a = giro.desgirar_linhas(a, t.name)
        partes.append(a.astype(np.float16))
    return np.concatenate(partes)

erro_nf4 = None
inicio = time.time()
for i, t in enumerate(leitor.tensors):
    if t.name not in destinos:
        continue
    a = ler(t)
    nome, a = bonsai.para_hf(t.name, a, hp, norma_mais_um=norma_mais_um, v_agrupado_na_saida=v_agrupado, prefixo=prefixo)
    d = gpu(nome)
    caminho_mod = nome.rsplit(".", 1)[0]
    mod = modelo.get_submodule(caminho_mod)
    if isinstance(mod, torch.nn.Linear) and nome.endswith(".weight") and "embed" not in nome:
        novo = bnb.nn.Linear4bit(mod.in_features, mod.out_features, bias=False, compute_dtype=torch.float16,
                                 quant_type="nf4", compress_statistics=True, device="meta")
        w16 = torch.from_numpy(a).to(torch.float16)
        novo.weight = bnb.nn.Params4bit(w16, requires_grad=False, quant_type="nf4", compress_statistics=True)
        novo = novo.to(f"cuda:{d}")
        if erro_nf4 is None and t.name in dobrados:
            volta = bnb.functional.dequantize_4bit(novo.weight.data, novo.weight.quant_state).float().cpu()
            erro_nf4 = float((volta - w16.float()).abs().max() / w16.float().abs().max())
        if t.name in dobrados:
            novo.register_forward_pre_hook(gancho(d, mod.in_features))
        pai, filho = caminho_mod.rsplit(".", 1) if "." in caminho_mod else ("", caminho_mod)
        setattr(modelo.get_submodule(pai) if pai else modelo, filho, novo)
    else:
        if t.name in dobrados:
            raise RuntimeError(f"{t.name} é dobrado mas {caminho_mod} não é Linear")
        dtipo = torch.float32 if nome.endswith(("A_log", "dt_bias")) else torch.float16
        set_module_tensor_to_device(modelo, nome, f"cuda:{d}", value=torch.from_numpy(np.ascontiguousarray(a)).to(dtipo))
    del a
    if i % 100 == 0:
        gc.collect(); log(i, t.name, f"{time.time() - inicio:.0f}s", [f"{torch.cuda.memory_allocated(g) / 2**30:.1f} GB" for g in (0, 1)])

restos = [n for n, b in list(modelo.named_parameters()) + list(modelo.named_buffers()) if b.is_meta]
for n in {r.rsplit(".", 1)[0] for r in restos}:
    m = modelo.get_submodule(n)
    if "rotary" in type(m).__name__.lower():
        pai, filho = n.rsplit(".", 1) if "." in n else ("", n)
        setattr(modelo.get_submodule(pai) if pai else modelo, filho, type(m)(config=tc).to("cuda:0"))
restos = [n for n, b in list(modelo.named_parameters()) + list(modelo.named_buffers()) if b.is_meta]
assert not restos, f"ainda em meta: {restos[:10]}"
RESULTADO["carga"] = {"segundos": round(time.time() - inicio), "erro_nf4_relativo": erro_nf4,
                      "gb_por_gpu": [round(torch.cuda.memory_allocated(g) / 2**30, 2) for g in (0, 1)]}
print(RESULTADO["carga"])"""),
    ("code", """# Distribui entre as GPUs (os ganchos do accelerate movem as ativações)
from accelerate import dispatch_model
mapa = {prefixo + "embed_tokens": 0, prefixo + "norm": 1, "lm_head": 1}
mapa.update({f"{prefixo}layers.{i}": gpu(f"{prefixo}layers.{i}.x") for i in range(n_camadas)})
for n, m in modelo.get_submodule(prefixo.rstrip(".")).named_children():
    chave = prefixo + n
    if chave not in mapa and not n == "layers":
        mapa[chave] = 0
modelo = dispatch_model(modelo, device_map=mapa)
modelo.eval()
tok = AutoTokenizer.from_pretrained(base)"""),
    ("code", """# Conversão: perda num texto em português e as 5 primeiras fichas de 3 pedidos (comparadas depois com o llama.cpp)
TEXTO = ("O Imposto Sobre Serviços de Qualquer Natureza, de competência dos Municípios e do Distrito Federal, "
         "tem como fato gerador a prestação de serviços constantes da lista anexa, ainda que esses não se "
         "constituam como atividade preponderante do prestador. A alíquota mínima do imposto é de dois por cento.")
PEDIDOS = [
    "A alíquota máxima do ISS prevista na Lei Complementar 116 é de",
    "Pergunta: qual é a capital do Brasil?\\nResposta:",
    tok.apply_chat_template([{"role": "user", "content": "Responda só com um número: quanto é 17 + 25?"}],
                            tokenize=False, add_generation_prompt=True, enable_thinking=False),
]
def proximas(ids):
    with torch.no_grad():
        logits = modelo(input_ids=torch.tensor([ids], device="cuda:0")).logits[0, -1].float()
    lp = torch.log_softmax(logits, -1)
    top = torch.topk(lp, 5)
    return [[int(i), round(float(v), 4)] for v, i in zip(top.values, top.indices)]

with torch.no_grad():
    ids = tok(TEXTO, return_tensors="pt").input_ids.to("cuda:0")
    perda_texto = float(modelo(input_ids=ids, labels=ids).loss)
referencia = []
for p in PEDIDOS:
    ids = tok(p, add_special_tokens=False).input_ids
    top = proximas(ids)
    referencia.append({"pedido": p, "ids": ids, "top5": top})
    print(repr(p[-60:]), "->", [(tok.decode([i]), v) for i, v in top])
RESULTADO["sanidade"] = {"perda_texto": round(perda_texto, 3)}
json.dump(referencia, open(SAIDA / "t47_referencia.json", "w"), ensure_ascii=False, indent=1)
print("perda no texto:", perda_texto, "(algo entre 1 e 3 é saudável; acima de 6, a conversão está errada)")"""),
    ("code", """# LoRA e passos de treino com fichas aleatórias, para medir memória e tempo
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint
from peft import LoraConfig, get_peft_model
alvos = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj", "in_proj_qkv", "in_proj_z", "out_proj"]
modelo_peft = get_peft_model(modelo, LoraConfig(r=RANK, lora_alpha=2 * RANK, lora_dropout=0.05, target_modules=alvos, bias="none"))
modelo_peft.print_trainable_parameters()
modelo.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
modelo.enable_input_require_grads()
modelo_peft.train()
treinaveis = [p for p in modelo_peft.parameters() if p.requires_grad]
for p in treinaveis:
    p.data = p.data.float()
otimizador = torch.optim.AdamW(treinaveis, lr=1e-4)
escala = torch.amp.GradScaler("cuda")
espinha = modelo.get_submodule(prefixo.rstrip("."))
cabeca = modelo.lm_head
V = hp["vocab_size"]

def perda_em_pedacos(h, ids, pedaco=256):
    h, alvo = h[:, :-1], ids[:, 1:].to(h.device)
    total = 0.0
    for i in range(0, h.shape[1], pedaco):
        total = total + checkpoint(lambda hh, aa: F.cross_entropy(cabeca(hh).float().reshape(-1, V), aa.reshape(-1), reduction="sum"),
                                   h[:, i:i + pedaco], alvo[:, i:i + pedaco], use_reentrant=False)
    return total / alvo.numel()

import contextlib
def medir(L, na_cpu):
    for g in (0, 1):
        torch.cuda.reset_peak_memory_stats(g)
    gc.collect(); torch.cuda.empty_cache()
    # na_cpu: as ativações guardadas pelo checkpoint de cada camada vão para a RAM e voltam no backward
    guarda = torch.autograd.graph.save_on_cpu(pin_memory=True) if na_cpu else contextlib.nullcontext()
    h = perda = None
    try:
        tempos, perdas = [], []
        for passo in range(PASSOS):
            ids = torch.randint(0, 150000, (1, L), device="cuda:0")
            torch.cuda.synchronize(); t0 = time.time()
            with guarda, torch.autocast("cuda", dtype=torch.float16):
                h = espinha(input_ids=ids).last_hidden_state
                perda = perda_em_pedacos(h, ids)
            escala.scale(perda).backward()
            escala.step(otimizador); escala.update(); otimizador.zero_grad(set_to_none=True)
            torch.cuda.synchronize(); tempos.append(time.time() - t0); perdas.append(float(perda))
            h = perda = None
        return {"tokens": L, "ativacoes_na_cpu": na_cpu, "coube": True, "segundos_por_passo": round(min(tempos), 1),
                "perdas": perdas, "pico_gb": [round(torch.cuda.max_memory_allocated(g) / 2**30, 2) for g in (0, 1)],
                "perda_finita": all(np.isfinite(perdas))}
    except torch.OutOfMemoryError as e:
        h = perda = None
        otimizador.zero_grad(set_to_none=True)
        return {"tokens": L, "ativacoes_na_cpu": na_cpu, "coube": False, "erro": str(e)[:300]}
    finally:
        gc.collect(); torch.cuda.empty_cache()

medidas = []
for L in COMPRIMENTOS:
    # Primeiro como está; se não couber, de novo com as ativações na RAM
    for na_cpu in (False, True):
        m = medir(L, na_cpu)
        medidas.append(m); print(m); log(L, "fichas", "na CPU" if na_cpu else "na GPU", "coube" if m["coube"] else "não coube")
        if m["coube"]:
            break
    gc.collect(); torch.cuda.empty_cache()
RESULTADO["treino"] = medidas"""),
    ("code", """# Projeção: horas para EXEMPLOS pedidos de TOKENS_MEDIANA fichas, 1 época
ok = [m for m in medidas if m["coube"]]
if ok:
    m = min(ok, key=lambda m: abs(m["tokens"] - TOKENS_MEDIANA))
    horas = EXEMPLOS * TOKENS_MEDIANA / m["tokens"] * m["segundos_por_passo"] / 3600
    RESULTADO["projecao"] = {"base_tokens": m["tokens"], "horas_por_epoca": round(horas, 1),
                             "cabe_na_cota_semanal_de_30h": horas < 30}
    print(RESULTADO["projecao"])"""),
    ("code", """# Adaptador: salva no formato PEFT e converte para GGUF com o conversor do llama.cpp
dir_adaptador = TRABALHO / "adaptador"
modelo_peft.save_pretrained(dir_adaptador)
dir_cfg = TRABALHO / "base_texto"; dir_cfg.mkdir(exist_ok=True)
cfg_texto = tc.to_dict(); cfg_texto["architectures"] = ["Qwen3_5ForCausalLM"]
json.dump(cfg_texto, open(dir_cfg / "config.json", "w"), indent=1)
import shutil
for f in Path(base).glob("*"):
    if f.name not in ("config.json", "model.safetensors.index.json") and f.is_file():  # sem o índice: o conversor tentaria ler os pesos base
        shutil.copy(f, dir_cfg / f.name)
!pip -q install -r /tmp/llama.cpp/requirements/requirements-convert_lora_to_gguf.txt 2>/dev/null || true
!python /tmp/llama.cpp/convert_lora_to_gguf.py {dir_adaptador} --base {dir_cfg} --outtype f16 --outfile {SAIDA}/t47_lora.gguf
RESULTADO["adaptador_gguf"] = (SAIDA / "t47_lora.gguf").exists()
json.dump(RESULTADO, open(SAIDA / "t47_resultado.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(RESULTADO, ensure_ascii=False, indent=1))"""),
]


def celula(tipo, fonte, n=None):
    if tipo == "code" and n and n > 1 and not fonte.startswith("%%"):
        titulo = fonte.splitlines()[0].lstrip("# ").replace('"', "'")
        fonte = f'log("célula {n}: {titulo}")\n' + fonte
    linhas = fonte.splitlines(keepends=True)
    if tipo == "markdown":
        return {"cell_type": "markdown", "metadata": {}, "source": linhas}
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": linhas}


notebook = {
    "cells": [celula(t, f, n) for n, (t, f) in enumerate(CELULAS)],
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "kaggle": {"accelerator": "nvidiaTeslaT4", "isInternetEnabled": True, "isGpuEnabled": True},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
SAIDA.write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(SAIDA)
