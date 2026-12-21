"""Pesos do Ternary Bonsai (GGUF qwen35 com `prism.hadamard`) no formato do Hugging Face, para o treino (T-47).

O GGUF guarda cada peso dobrado como `W_f = W·D·H`: `D` são os sinais da largura de entrada e `H` a Hadamard
normalizada em blocos. O llama.cpp calcula `W·x = W_f·(H·(D·x))` e aplica o delta do LoRA sobre `x` sem giro.
Aqui os pesos dobrados ficam como estão (ternários, sem perda em NF4) e a entrada do peso base é girada por um
gancho; o LoRA, ao lado do peso base, lê a entrada original, como no llama.cpp. O resto desfaz o que a conversão
do llama.cpp faz no qwen35: o `+1` das normas, `-exp(A_log)`, o `squeeze` do conv1d e a ordem das cabeças V.

As funções valem para arrays do NumPy; `girar` também serve para tensores do PyTorch.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TRANSFORMADA = "normalized-sylvester-walsh-hadamard"


class ErroConversao(Exception):
    pass


def hadamard(n: int) -> np.ndarray:
    """Hadamard de Sylvester normalizada (simétrica e ortogonal: H·H = I)."""
    if n < 1 or n & (n - 1):
        raise ErroConversao(f"bloco de Hadamard {n} não é potência de 2")
    h = np.ones((1, 1))
    while h.shape[0] < n:
        h = np.block([[h, h], [h, -h]])
    return h / np.sqrt(n)


def girar(x, s, h):
    """`H·(D·x)` por blocos na última dimensão; `s` e `h` do mesmo tipo de `x` (NumPy ou PyTorch)."""
    forma = tuple(x.shape)
    b = h.shape[0]
    return ((x * s).reshape(*forma[:-1], forma[-1] // b, b) @ h).reshape(*forma)


@dataclass
class Giro:
    bloco: int
    sinais: dict[int, np.ndarray] = field(default_factory=dict)

    @classmethod
    def de_metadados(cls, kv: dict) -> Giro:
        transformada = kv.get("prism.hadamard.transform")
        if transformada != TRANSFORMADA:
            raise ErroConversao(f"transformada {transformada!r} desconhecida; esperada {TRANSFORMADA}")
        for chave, esperado in (("prism.hadamard.axis", "input-last-dimension"), ("prism.hadamard.sign_mode", "explicit")):
            if kv.get(chave) != esperado:
                raise ErroConversao(f"{chave} = {kv.get(chave)!r}; esperado {esperado!r}")
        bloco = int(kv["prism.hadamard.block_size"])
        hadamard(bloco)
        valores = np.asarray(kv["prism.hadamard.sign_values"], dtype=np.float64)
        larguras = [int(n) for n in kv["prism.hadamard.sign_widths"]]
        if sum(larguras) != len(valores):
            raise ErroConversao(f"sign_widths somam {sum(larguras)}, mas há {len(valores)} sinais")
        if not np.all(np.abs(valores) == 1):
            raise ErroConversao("sinal diferente de +1 ou -1 em prism.hadamard.sign_values")
        sinais, inicio = {}, 0
        for n in larguras:
            sinais[n] = valores[inicio : inicio + n]
            inicio += n
        return cls(bloco, sinais)

    def sinais_de(self, largura: int, nome: str) -> np.ndarray:
        if largura % self.bloco:
            raise ErroConversao(f"largura {largura} de {nome} não é múltipla do bloco {self.bloco}")
        if largura not in self.sinais:
            raise ErroConversao(f"largura {largura} de {nome} sem vetor de sinais (há {sorted(self.sinais)})")
        return self.sinais[largura]

    def girar_entrada(self, x: np.ndarray, largura: int, nome: str) -> np.ndarray:
        return girar(x, self.sinais_de(largura, nome), hadamard(self.bloco))

    def dobrar(self, w: np.ndarray, nome: str) -> np.ndarray:
        """`W·D·H`, como o GGUF guarda (usado nos testes e para conferir)."""
        n = w.shape[-1]
        return ((w * self.sinais_de(n, nome)).reshape(*w.shape[:-1], n // self.bloco, self.bloco) @ hadamard(self.bloco)).reshape(w.shape)

    def desgirar_linhas(self, z: np.ndarray, nome: str) -> np.ndarray:
        """Linhas de uma tabela latente (token_embd) de volta à base original: `h = s·(H·z)`."""
        n = z.shape[-1]
        s = self.sinais_de(n, nome)
        return (z.reshape(*z.shape[:-1], n // self.bloco, self.bloco) @ hadamard(self.bloco)).reshape(z.shape) * s


def reordenar_v(t: np.ndarray, dim: int, nk: int, nvpk: int, hd: int) -> np.ndarray:
    """O que a conversão do llama.cpp faz: cabeças V agrupadas por K viram lado a lado."""
    return _trocar(t, dim, (nk, nvpk, hd))


def desfazer_reordem_v(t: np.ndarray, dim: int, nk: int, nvpk: int, hd: int) -> np.ndarray:
    return _trocar(t, dim, (nvpk, nk, hd))


def _trocar(t: np.ndarray, dim: int, grupos: tuple[int, int, int]) -> np.ndarray:
    forma = list(t.shape)
    dim %= len(forma)
    nova = forma[:dim] + list(grupos) + forma[dim + 1 :]
    eixos = list(range(len(nova)))
    eixos[dim], eixos[dim + 1] = eixos[dim + 1], eixos[dim]
    return np.ascontiguousarray(t.reshape(nova).transpose(eixos)).reshape(forma)


GLOBAIS = {
    "token_embd.weight": "model.embed_tokens.weight",
    "output.weight": "lm_head.weight",
    "output_norm.weight": "model.norm.weight",
}
BLOCO_HF = {
    "attn_norm.weight": "input_layernorm.weight",
    "post_attention_norm.weight": "post_attention_layernorm.weight",
    "attn_qkv.weight": "linear_attn.in_proj_qkv.weight",
    "attn_gate.weight": "linear_attn.in_proj_z.weight",
    "ssm_alpha.weight": "linear_attn.in_proj_a.weight",
    "ssm_beta.weight": "linear_attn.in_proj_b.weight",
    "ssm_a": "linear_attn.A_log",
    "ssm_dt.bias": "linear_attn.dt_bias",
    "ssm_conv1d.weight": "linear_attn.conv1d.weight",
    "ssm_norm.weight": "linear_attn.norm.weight",
    "ssm_out.weight": "linear_attn.out_proj.weight",
    "attn_q.weight": "self_attn.q_proj.weight",
    "attn_k.weight": "self_attn.k_proj.weight",
    "attn_v.weight": "self_attn.v_proj.weight",
    "attn_output.weight": "self_attn.o_proj.weight",
    "attn_q_norm.weight": "self_attn.q_norm.weight",
    "attn_k_norm.weight": "self_attn.k_norm.weight",
    "ffn_gate.weight": "mlp.gate_proj.weight",
    "ffn_up.weight": "mlp.up_proj.weight",
    "ffn_down.weight": "mlp.down_proj.weight",
}
NORMAS_MAIS_UM = {"attn_norm.weight", "post_attention_norm.weight", "attn_q_norm.weight", "attn_k_norm.weight"}
_BLOCO = re.compile(r"^blk\.(\d+)\.(.+)$")


def nome_hf(nome: str, hp: dict, prefixo: str = "model.") -> str | None:
    """Nome do parâmetro no Hugging Face, ou None para o que fica fora do modelo de texto (visão, MTP)."""
    if nome in GLOBAIS:
        return GLOBAIS[nome]
    achado = _BLOCO.match(nome)
    if achado is None:
        if nome.startswith(("v.", "mm.", "mtp.")):
            return None
        raise ErroConversao(f"tensor {nome} sem destino no modelo do Hugging Face")
    bid, resto = int(achado.group(1)), achado.group(2)
    if bid >= hp["num_hidden_layers"]:
        return None
    if resto not in BLOCO_HF:
        raise ErroConversao(f"tensor {nome} sem destino no modelo do Hugging Face")
    return f"{prefixo}layers.{bid}.{BLOCO_HF[resto]}"


def para_hf(
    nome: str,
    a: np.ndarray,
    hp: dict,
    norma_mais_um: bool = True,
    v_agrupado_na_saida: bool = True,
    prefixo: str = "model.",
) -> tuple[str, np.ndarray] | None:
    """Um tensor do GGUF (já desquantizado, na forma do NumPy: [saída, entrada]) no nome e na forma do Hugging Face.

    Pesos dobrados continuam dobrados: o giro da entrada fica a cargo de quem monta o modelo. O token_embd
    precisa de `Giro.desgirar_linhas` antes de entrar no modelo.
    """
    destino = nome_hf(nome, hp, prefixo)
    if destino is None:
        return None
    resto = _BLOCO.match(nome).group(2) if nome.startswith("blk.") else nome
    nk, nv = hp["linear_num_key_heads"], hp["linear_num_value_heads"]
    dk, dv = hp["linear_key_head_dim"], hp["linear_value_head_dim"]
    nvpk = nv // nk if nk else 0
    reordena = nk and nv and nk != nv

    if norma_mais_um and (resto in NORMAS_MAIS_UM or nome == "output_norm.weight"):
        a = a - 1
    if resto == "ssm_a":
        if np.any(a >= 0):
            raise ErroConversao(f"{nome} tem valor zero ou positivo; esperado -exp(A_log) < 0")
        a = np.log(-a)
    if reordena:
        if resto == "attn_qkv.weight":
            qk = 2 * nk * dk
            a = np.concatenate([a[:qk], desfazer_reordem_v(a[qk:], 0, nk, nvpk, dv)])
        elif resto == "attn_gate.weight":
            a = desfazer_reordem_v(a, 0, nk, nvpk, dv)
        elif resto in ("ssm_alpha.weight", "ssm_beta.weight"):
            a = desfazer_reordem_v(a, 0, nk, nvpk, 1)
        elif resto in ("ssm_a", "ssm_dt.bias"):
            a = desfazer_reordem_v(a[:, None], 0, nk, nvpk, 1)[:, 0]
        elif resto == "ssm_conv1d.weight":
            qk = 2 * nk * dk
            a = np.concatenate([a[:qk], desfazer_reordem_v(a[qk:], 0, nk, nvpk, dv)])
        elif resto == "ssm_out.weight" and not v_agrupado_na_saida:
            a = desfazer_reordem_v(a, 1, nk, nvpk, dv)
    if resto == "ssm_conv1d.weight":
        a = a[:, None, :]
    return destino, a


def conferir_cobertura(origem: set[str], destino: set[str]) -> None:
    """Todo tensor convertido tem parâmetro no modelo, e todo parâmetro tem origem (B08)."""
    sobra, falta = sorted(origem - destino), sorted(destino - origem)
    if sobra or falta:
        raise ErroConversao(f"sem destino no modelo: {sobra or 'nenhum'}; sem origem no GGUF: {falta or 'nenhum'}")


# ---------- GGUF (T-28) ----------

F32, Q2_0 = 0, 42
BLOCO_Q2 = np.dtype([("d", "<f2"), ("q", "u1", (16,))])  # 64 pesos: escala e 2 bits por peso (0 a 3, menos 1)
_SIMPLES = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


@dataclass(frozen=True)
class Tensor:
    forma: tuple[int, ...]  # como no NumPy: [saída, entrada]
    tipo: int
    inicio: int

    @property
    def bytes(self) -> int:
        n = int(np.prod(self.forma))
        return 4 * n if self.tipo == F32 else n // 64 * BLOCO_Q2.itemsize


def ler_cabecalho(caminho: Path) -> tuple[dict, dict[str, Tensor]]:
    with caminho.open("rb") as f:

        def ler(formato: str):
            return struct.unpack("<" + formato, f.read(struct.calcsize("<" + formato)))

        def texto() -> str:
            return f.read(ler("Q")[0]).decode("utf-8", "surrogateescape")

        def valor(tipo: int):
            if tipo == 8:
                return texto()
            if tipo == 9:
                interno, n = ler("IQ")
                if interno in _SIMPLES:
                    return list(ler(f"{n}{_SIMPLES[interno]}"))
                return [valor(interno) for _ in range(n)]
            return ler(_SIMPLES[tipo])[0]

        if f.read(4) != b"GGUF":
            raise ErroConversao(f"{caminho.name} não é GGUF")
        _, tensores, chaves = ler("IQQ")
        kv = {}
        for _ in range(chaves):
            nome = texto()
            kv[nome] = valor(ler("I")[0])
        infos = []
        for _ in range(tensores):
            nome = texto()
            dimensoes = ler(f"{ler('I')[0]}Q")
            tipo, deslocamento = ler("IQ")
            if tipo not in (F32, Q2_0):  # B11
                raise ErroConversao(f"tensor {nome} de tipo {tipo}; só F32 e Q2_0")
            if tipo == Q2_0 and dimensoes[0] % 64:
                raise ErroConversao(f"tensor {nome} com largura {dimensoes[0]}, que não é múltipla de 64")
            infos.append((nome, dimensoes[::-1], tipo, deslocamento))
        alinhamento = kv.get("general.alignment", 32)
        base = -(-f.tell() // alinhamento) * alinhamento
    return kv, {n: Tensor(tuple(forma), tipo, base + d) for n, forma, tipo, d in infos}


def ler_tensor(caminho: Path, t: Tensor, nome: str) -> np.ndarray:
    """F32 como está; Q2_0 ainda empacotado, [saída, blocos] de BLOCO_Q2, que `para_hf` reordena por linha."""
    with caminho.open("rb") as f:
        f.seek(t.inicio)
        bruto = f.read(t.bytes)
    if len(bruto) != t.bytes:
        raise ErroConversao(f"tensor {nome} cortado: {len(bruto)} de {t.bytes} bytes")
    if t.tipo == F32:
        return np.frombuffer(bruto, "<f4").reshape(t.forma)
    return np.frombuffer(bruto, BLOCO_Q2).reshape(t.forma[0], t.forma[1] // 64)


def desempacotar(blocos: np.ndarray) -> np.ndarray:
    """Os pesos de blocos Q2_0, como `dequantize_row_q2_0` do llama.cpp."""
    q = (blocos["q"][..., None] >> np.array([0, 2, 4, 6], np.uint8)) & 3
    pesos = (q.reshape(*blocos.shape, 64).astype(np.float32) - 1) * blocos["d"].astype(np.float32)[..., None]
    return pesos.reshape(*blocos.shape[:-1], -1)


def configuracao(kv: dict, tensores: dict[str, Tensor]) -> dict:
    """Os argumentos de Qwen3_5TextConfig, tirados dos metadados do GGUF."""
    if kv.get("general.architecture") != "qwen35":
        raise ErroConversao(f"arquitetura {kv.get('general.architecture')!r}; esperada 'qwen35'")
    p = {c.removeprefix("qwen35."): v for c, v in kv.items() if c.startswith("qwen35.")}
    n, dk = p["block_count"], p["ssm.state_size"]
    nv = p["ssm.time_step_rank"]
    cabeca = p["attention.key_length"]
    return {
        "vocab_size": tensores["token_embd.weight"].forma[0],
        "hidden_size": p["embedding_length"],
        "intermediate_size": p["feed_forward_length"],
        "num_hidden_layers": n,
        "num_attention_heads": p["attention.head_count"],
        "num_key_value_heads": p["attention.head_count_kv"],
        "head_dim": cabeca,
        "rms_norm_eps": p["attention.layer_norm_rms_epsilon"],
        "max_position_embeddings": p["context_length"],
        "linear_conv_kernel_dim": p["ssm.conv_kernel"],
        "linear_key_head_dim": dk,
        "linear_value_head_dim": p["ssm.inner_size"] // nv,
        "linear_num_key_heads": p["ssm.group_count"],
        "linear_num_value_heads": nv,
        "layer_types": ["full_attention" if f"blk.{i}.attn_q.weight" in tensores else "linear_attention" for i in range(n)],
        "rope_parameters": {
            "rope_type": "default",
            "rope_theta": p["rope.freq_base"],
            "partial_rotary_factor": p["rope.dimension_count"] / cabeca,
            "mrope_section": list(p["rope.dimension_sections"])[:3],
        },
        "tie_word_embeddings": False,
    }
