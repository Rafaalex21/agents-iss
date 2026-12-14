"""F6 · Pesos do Bonsai para o treino (T-47): modos B01 a B10 de MODOS_DE_FALHA.md.

Os tensores são pequenos e sintéticos, com as mesmas regras do GGUF do Bonsai: blocos de Hadamard, sinais por
largura de entrada e cabeças V reordenadas pelo llama.cpp. Nada aqui precisa do modelo de 27B.
"""

import numpy as np
import pytest

from agents_iss.treino import bonsai

BLOCO = 4
HP = {
    "num_hidden_layers": 2,
    "linear_num_key_heads": 2,
    "linear_num_value_heads": 6,
    "linear_key_head_dim": 3,
    "linear_value_head_dim": 2,
}
rng = np.random.default_rng(42)


def giro(*larguras):
    valores = np.concatenate([rng.choice([-1.0, 1.0], size=n) for n in larguras])
    return bonsai.Giro.de_metadados(
        {
            "prism.hadamard.block_size": BLOCO,
            "prism.hadamard.transform": "normalized-sylvester-walsh-hadamard",
            "prism.hadamard.axis": "input-last-dimension",
            "prism.hadamard.sign_mode": "explicit",
            "prism.hadamard.sign_widths": list(larguras),
            "prism.hadamard.sign_values": valores.tolist(),
        }
    )


def test_b01_giro_da_entrada_reproduz_o_peso_original():
    g = giro(8, 12)
    w = rng.normal(size=(5, 8))
    x = rng.normal(size=(3, 8))
    w_f = g.dobrar(w, "blk.0.ffn_up.weight")
    assert not np.allclose(w_f, w)
    assert np.allclose(g.girar_entrada(x, 8, "blk.0.ffn_up.weight") @ w_f.T, x @ w.T)
    h = bonsai.hadamard(BLOCO)
    assert np.allclose(h @ h, np.eye(BLOCO))


def test_b01_ordem_trocada_nao_reproduz():
    g = giro(8)
    w = rng.normal(size=(5, 8))
    x = rng.normal(size=(3, 8))
    w_f = g.dobrar(w, "w")
    s, h = g.sinais[8], bonsai.hadamard(BLOCO)
    errado = (x.reshape(3, 2, BLOCO) @ h).reshape(3, 8) * s
    assert not np.allclose(errado @ w_f.T, x @ w.T)


@pytest.mark.parametrize("largura", [16, 10])
def test_b02_largura_sem_sinais_ou_fora_do_bloco(largura):
    g = giro(8)
    with pytest.raises(bonsai.ErroConversao, match=rf"{largura}.*blk\.3\.attn_q\.weight"):
        g.girar_entrada(np.zeros((1, largura)), largura, "blk.3.attn_q.weight")


def test_b02_transformada_desconhecida():
    with pytest.raises(bonsai.ErroConversao, match="transformada"):
        bonsai.Giro.de_metadados({"prism.hadamard.transform": "outra", "prism.hadamard.block_size": 4})


def test_b03_embedding_volta_pela_regra_do_llama_cpp():
    g = giro(8)
    linhas = rng.normal(size=(6, 8))
    s, h = g.sinais[8], bonsai.hadamard(BLOCO)
    guardadas = ((linhas * s).reshape(6, 2, BLOCO) @ h).reshape(6, 8)
    assert np.allclose(g.desgirar_linhas(guardadas, "token_embd.weight"), linhas)


def test_b04_reordenacao_v_desfeita():
    nk, nvpk, hd = 2, 3, 2
    t = rng.normal(size=(nk * nvpk * hd, 5))
    ida = bonsai.reordenar_v(t, 0, nk, nvpk, hd)
    assert not np.allclose(ida, t)
    assert np.allclose(bonsai.desfazer_reordem_v(ida, 0, nk, nvpk, hd), t)
    colunas = rng.normal(size=(4, nk * nvpk * hd))
    assert np.allclose(bonsai.desfazer_reordem_v(bonsai.reordenar_v(colunas, 1, nk, nvpk, hd), 1, nk, nvpk, hd), colunas)


def test_b04_qkv_reordena_so_a_parte_v():
    nk, nv, dk, dv = 2, 6, 3, 2
    q, k, v = rng.normal(size=(nk * dk, 4)), rng.normal(size=(nk * dk, 4)), rng.normal(size=(nv * dv, 4))
    guardado = np.concatenate([q, k, bonsai.reordenar_v(v, 0, nk, nv // nk, dv)])
    nome, a = bonsai.para_hf("blk.0.attn_qkv.weight", guardado, HP)
    assert nome == "model.layers.0.linear_attn.in_proj_qkv.weight"
    assert np.allclose(a, np.concatenate([q, k, v]))


def test_b05_a_log():
    a_log = rng.normal(size=6)
    nk, nvpk = 2, 3
    guardado = bonsai.reordenar_v((-np.exp(a_log))[:, None], 0, nk, nvpk, 1)[:, 0]
    nome, a = bonsai.para_hf("blk.1.ssm_a", guardado, HP)
    assert nome == "model.layers.1.linear_attn.A_log"
    assert np.allclose(a, a_log)


def test_b05_a_log_com_valor_nao_negativo():
    with pytest.raises(bonsai.ErroConversao, match=r"blk\.1\.ssm_a"):
        bonsai.para_hf("blk.1.ssm_a", np.array([-1.0, 0.0, -2.0, -1, -1, -1]), HP)


def test_b06_normas():
    w = rng.normal(size=8)
    assert np.allclose(bonsai.para_hf("blk.0.attn_norm.weight", w + 1, HP)[1], w)
    assert bonsai.para_hf("blk.0.post_attention_norm.weight", w + 1, HP)[0] == "model.layers.0.post_attention_layernorm.weight"
    assert np.allclose(bonsai.para_hf("blk.1.attn_q_norm.weight", w + 1, HP)[1], w)
    assert np.allclose(bonsai.para_hf("output_norm.weight", w + 1, HP)[1], w)
    assert np.allclose(bonsai.para_hf("blk.0.ssm_norm.weight", w, HP)[1], w)
    assert np.allclose(bonsai.para_hf("blk.0.attn_norm.weight", w, HP, norma_mais_um=False)[1], w)


def test_b07_conv1d():
    nk, nv, dk, dv = 2, 6, 3, 2
    qk = rng.normal(size=(2 * nk * dk, 4))
    v = rng.normal(size=(nv * dv, 4))
    guardado = np.concatenate([qk, bonsai.reordenar_v(v, 0, nk, nv // nk, dv)])
    nome, a = bonsai.para_hf("blk.0.ssm_conv1d.weight", guardado, HP)
    assert nome == "model.layers.0.linear_attn.conv1d.weight"
    assert a.shape == (2 * nk * dk + nv * dv, 1, 4)
    assert np.allclose(a[:, 0, :], np.concatenate([qk, v]))


def test_b07_saida_da_atencao_linear_fica_agrupada():
    w = rng.normal(size=(5, 12))
    assert np.allclose(bonsai.para_hf("blk.0.ssm_out.weight", w, HP)[1], w)
    lado_a_lado = bonsai.reordenar_v(w, 1, 2, 3, 2)
    assert np.allclose(bonsai.para_hf("blk.0.ssm_out.weight", lado_a_lado, HP, v_agrupado_na_saida=False)[1], w)


def test_b08_cobertura():
    with pytest.raises(bonsai.ErroConversao) as erro:
        bonsai.conferir_cobertura({"a", "b"}, {"b", "c"})
    assert "a" in str(erro.value) and "c" in str(erro.value)
    bonsai.conferir_cobertura({"a"}, {"a"})


def test_b08_nome_desconhecido():
    with pytest.raises(bonsai.ErroConversao, match=r"blk\.0\.coisa\.weight"):
        bonsai.para_hf("blk.0.coisa.weight", np.zeros(2), HP)


@pytest.mark.parametrize("nome", ["blk.2.attn_q.weight", "v.blk.0.attn_q.weight", "mm.0.weight"])
def test_b09_mtp_e_visao_ficam_de_fora(nome):
    assert bonsai.para_hf(nome, np.zeros(2), HP) is None


def test_b10_base_girada_mais_lora_na_entrada_primal():
    g = giro(8)
    w = rng.normal(size=(5, 8))
    a, b = rng.normal(size=(2, 8)), rng.normal(size=(5, 2))
    x = rng.normal(size=(3, 8))
    w_f = g.dobrar(w, "w")
    y = g.girar_entrada(x, 8, "w") @ w_f.T + (x @ a.T) @ b.T
    assert np.allclose(y, x @ (w + b @ a).T)
