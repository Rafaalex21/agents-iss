"""Ajuste do Bonsai (T-28): modos X01 a X10 e Z03 de MODOS_DE_FALHA.md.

O banco de treino é montado à mão, com trechos curtos; o servidor do Bonsai é trocado por um contador de fichas que
conta palavras, para o corte por tamanho ser previsível.
"""

import json
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from agents_iss import banco, llm
from agents_iss.agente import extrator
from agents_iss.indice.busca import Candidato
from agents_iss.treino import ajuste, bonsai

FORA = [2100055 + i for i in range(20)]  # municípios fictícios fora do Registro principal
LEI = "Art. 10. Os serviços do subitem 1.05 pagam ISS à alíquota de 3% sobre o preço, conforme a Lei 1.234/2005."
OUTROS = [
    "Art. 1º Esta lei institui o Código Tributário do Município e dá outras providências sobre os tributos.",
    "Art. 2º O lançamento será feito pela autoridade fiscal competente no prazo de trinta dias.",
    "Art. 3º Os prazos contam-se em dias corridos, excluído o dia do começo e incluído o do vencimento.",
]


class Contador:
    """O modelo de conversa e as fichas, sem servidor: uma ficha por palavra."""

    def __init__(self):
        self.pedidos = []

    def pedido(self, mensagens):
        self.pedidos.append(mensagens)
        return "".join(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in mensagens) + "<|im_start|>assistant\n"

    def contar(self, texto):
        return list(range(len(texto.split())))


def resposta(**muda):
    dados = {
        "encontrou": True, "aliquota_percentual": 3, "base_legal": "Lei 1.234/2005, art. 10", "evidencia": LEI,
        "trecho_id": "1", "confianca": "alta", "observacao": None,
    }  # fmt: skip
    return {**dados, **muda}


@pytest.fixture
def db(tmp_path):
    caminho = tmp_path / "treino.db"
    con = sqlite3.connect(caminho)
    con.executescript(banco.ESQUEMA)
    con.execute("INSERT INTO servico VALUES ('1.05', 'licenciamento de programas')")
    for i, codigo in enumerate(FORA):
        con.execute("INSERT INTO municipio VALUES (?, ?, 'MA', 'Treino', 'Coletado')", (codigo, f"Vila {i}"))
    con.execute("INSERT INTO fonte VALUES (1, ?, 'lei_iss', 'https://x', 1, NULL)", (FORA[0],))
    con.execute("INSERT INTO documento VALUES (1, 1, 'https://x', '2026-12-15', 'h', 'application/pdf', 'x.pdf', NULL)")
    for i, texto in enumerate([LEI, *OUTROS], 1):
        con.execute("INSERT INTO trecho VALUES (?, 1, ?, ?, ?, NULL)", (i, i, f"art. {[10, 1, 2, 3][i - 1]}", texto))
    con.commit()
    con.close()
    return caminho


def exemplo(codigo=FORA[0], subitem="1.05", candidatos=(1, 2, 3, 4), origem="prata", **muda):
    cands = [Candidato(i, f"art. {[10, 1, 2, 3][i - 1]}", [LEI, *OUTROS][i - 1], 0.0) for i in candidatos]
    dados = resposta(**muda) if origem == "prata" else dict(ajuste_abstencao())
    mensagens = extrator.mensagens(f"Vila {FORA.index(codigo)}/MA", subitem, "licenciamento de programas", cands)
    return {"codigo_ibge": codigo, "subitem": subitem, "origem": origem,
            "messages": [*mensagens, {"role": "assistant", "content": json.dumps(dados, ensure_ascii=False)}]}  # fmt: skip


def ajuste_abstencao():
    from agents_iss.treino.rotulos import ABSTENCAO

    return ABSTENCAO


def rodar(db, tmp_path, linhas, limite=ajuste.LIMITE, excluir=frozenset()):
    entrada = tmp_path / "exemplos.jsonl"
    entrada.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in linhas), encoding="utf-8")
    saida = tmp_path / "ajuste.jsonl"
    r = ajuste.preparar(entrada, db, Contador(), set(excluir), saida, limite)
    return r, [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines()]


def test_x01_corta_candidatos_do_fim_e_nunca_o_citado(db, tmp_path):
    ex = exemplo(candidatos=(2, 3, 1, 4))
    _, [sem_corte] = rodar(db, tmp_path, [ex])
    assert sem_corte["candidatos"] == [2, 3, 1, 4]
    tamanho = len(sem_corte["ids"])
    r, [cortado] = rodar(db, tmp_path, [ex], limite=tamanho - 5)
    assert cortado["candidatos"] == [2, 3, 1] and r.cortados == 1
    r, [cortado] = rodar(db, tmp_path, [ex], limite=tamanho - 30)
    assert 1 in cortado["candidatos"] and len(cortado["ids"]) <= tamanho - 30 and len(cortado["candidatos"]) < 3
    r, gravados = rodar(db, tmp_path, [ex], limite=40)
    assert gravados == [] and r.fora["maior que o limite de fichas"] == 1


def test_x02_resposta_que_deixa_de_conferir_sai(db, tmp_path):
    r, gravados = rodar(db, tmp_path, [exemplo(evidencia="texto que não está em trecho nenhum da lei municipal")])
    assert gravados == [] and r.fora["resposta não confere depois do corte"] == 1
    r, gravados = rodar(db, tmp_path, [exemplo(trecho_id="99")])
    assert gravados == [] and r.fora["trecho citado fora dos candidatos"] == 1


@pytest.mark.parametrize(
    ("escrita", "esperada"),
    [
        ("Lei 1.234/2005, art. 10", "Lei 1.234/2005, art. 10"),
        ("Lei Complementar 116/2003, art. 10", "art. 10"),
        ("LC 116/03", "art. 10"),
        ("Lei 9.999/2010, art. 10", "art. 10"),
        ("trecho [1], art. 10", "art. 10"),
        ("art. 10, implied by the general rule", "art. 10"),
        (None, "art. 10"),
    ],
)
def test_x03_base_legal_so_com_o_que_o_pedido_mostra(escrita, esperada):
    citado = Candidato(1, "art. 10", LEI, 0.0)
    outros = [Candidato(i + 2, f"art. {i}", t, 0.0) for i, t in enumerate(OUTROS, 1)]
    legal, refeita = ajuste.base_legal(escrita, citado, [outros[0], citado, *outros[1:]])
    assert legal == esperada and refeita == (escrita != esperada)


def test_x03_numero_do_trecho_entre_colchetes_nao_conta():
    citado = Candidato(57182, "art. 22", "Art. 22. Alíquota de 3% para o item 1 [57182].", 0.0)
    assert ajuste.base_legal("trecho 57182", citado, [citado]) == ("art. 22", True)


def test_x03_rotulo_que_nao_e_dispositivo_vira_nulo():
    citado = Candidato(5, "tabela 7, linha 22", "1.05 | Licenciamento | 3%", 0.0)
    assert ajuste.base_legal("LC 116/2003", citado, [citado]) == (None, True)


def test_x04_observacao_cortada_no_limite():
    limite = extrator.ESQUEMA["properties"]["observacao"]["maxLength"]
    cortada = ("A alíquota veio do item 1. " + "Não há exceção para o subitem " * 20)[:limite]
    assert ajuste.observacao(cortada) == ("A alíquota veio do item 1.", True)
    assert ajuste.observacao("x" * limite) == (None, True)
    assert ajuste.observacao("Caso (2): pelo item.") == ("Caso (2): pelo item.", False)
    assert ajuste.observacao(None) == (None, False)


def test_x05_formato_do_bonsai(db, tmp_path):
    _, [g] = rodar(db, tmp_path, [exemplo(observacao="Caso (3): regra geral.", vigencia_inicio=None)])
    texto = ajuste.escrever(g["resposta"])
    assert texto.startswith('{\n  "encontrou": true,\n  "aliquota_percentual": 3,\n  "base_legal": ')
    assert list(json.loads(texto)) == [c for c in extrator.ESQUEMA["properties"] if c in g["resposta"]]
    assert "alíquota" in texto and "\\u" not in texto
    assert extrator.fora_do_esquema(json.loads(texto)) is None


def test_x06_pedido_do_servidor_e_fim_de_turno(db, tmp_path):
    contador = Contador()
    entrada = tmp_path / "e.jsonl"
    entrada.write_text(json.dumps(exemplo(), ensure_ascii=False) + "\n", encoding="utf-8")
    ajuste.preparar(entrada, db, contador, set(), tmp_path / "s.jsonl")
    [g] = [json.loads(x) for x in (tmp_path / "s.jsonl").read_text(encoding="utf-8").splitlines()]
    pedido = contador.pedido(contador.pedidos[-1])
    assert g["inicio_resposta"] == len(contador.contar(pedido))
    assert len(g["ids"]) == g["inicio_resposta"] + len(contador.contar(ajuste.escrever(g["resposta"]) + "<|im_end|>"))
    assert contador.pedidos[-1][0]["content"] == extrator.SISTEMA


def test_x06_cliente_pede_ao_servidor_sem_pensar(llama):
    cliente = llm.Cliente.__new__(llm.Cliente)
    cliente.base, cliente.config = llama.url, SimpleNamespace(tempo_limite=2)
    cliente = ajuste.Fichas(cliente, "agents-iss-bonsai-27b")
    cliente.pedido([{"role": "user", "content": "oi"}])
    cliente.contar("oi")
    [modelo] = llama.de("/upstream/agents-iss-bonsai-27b/apply-template")
    assert modelo["chat_template_kwargs"] == {"enable_thinking": False}
    [fichas] = llama.de("/upstream/agents-iss-bonsai-27b/tokenize")
    assert fichas["parse_special"] is True and fichas["add_special"] is False


def test_x07_no_maximo_4_por_trecho_e_municipio(db, tmp_path):
    with sqlite3.connect(db) as con:
        con.executemany("INSERT INTO servico VALUES (?, 'serviço')", [(f"1.{i:02d}",) for i in range(10, 20)])
    linhas = [exemplo(subitem=f"1.{i:02d}") for i in range(10, 20)] + [exemplo(codigo=FORA[1])]
    r, gravados = rodar(db, tmp_path, linhas)
    assert sum(g["codigo_ibge"] == FORA[0] for g in gravados) == 4
    assert r.fora["mesmo trecho no município"] == 6
    assert rodar(db, tmp_path, linhas)[1] == gravados


def test_x07_abstencao_no_maximo_1_para_4(db, tmp_path):
    linhas = [exemplo(codigo=c) for c in FORA[:8]] + [exemplo(codigo=c, origem="negativo", candidatos=(2, 3, 4)) for c in FORA[8:]]
    r, gravados = rodar(db, tmp_path, linhas)
    assert sum(g["origem"] == "negativo" for g in gravados) == 2 and r.fora["abstenção acima de 1 para 4"] == 10


def test_x08_validacao_por_municipio(db, tmp_path):
    _, gravados = rodar(db, tmp_path, [exemplo(codigo=c) for c in FORA])
    partes = {}
    for g in gravados:
        partes.setdefault(g["codigo_ibge"], set()).add(g["parte"])
    assert all(len(p) == 1 for p in partes.values())
    assert {"treino", "validacao"} == set().union(*partes.values())


def test_x09_municipio_dos_30(db, tmp_path):
    with pytest.raises(ajuste.ErroAjuste, match=rf"RF-19.*{FORA[0]}"):
        rodar(db, tmp_path, [exemplo()], excluir={FORA[0]})
    assert not (tmp_path / "ajuste.jsonl").exists()


def test_x10_arquivo_so_aparece_inteiro(db, tmp_path, monkeypatch):
    rodar(db, tmp_path, [exemplo()])
    antes = (tmp_path / "ajuste.jsonl").read_bytes()

    def falha(*_):
        raise RuntimeError("servidor caiu")

    monkeypatch.setattr(Contador, "contar", falha)
    with pytest.raises(RuntimeError):
        rodar(db, tmp_path, [exemplo()])
    assert (tmp_path / "ajuste.jsonl").read_bytes() == antes


def test_abstencao_passa_como_esta(db, tmp_path):
    _, gravados = rodar(db, tmp_path, [exemplo(codigo=c) for c in FORA[1:5]] + [exemplo(origem="negativo", candidatos=(2, 3, 4))])
    [g] = [g for g in gravados if g["origem"] == "negativo"]
    assert g["resposta"]["encontrou"] is False and g["origem"] == "negativo"


def test_z03_adaptador_le_de_volta(tmp_path):
    a, b = np.arange(16, dtype=np.float32).reshape(2, 8), np.ones((5, 2), np.float32)
    destino = tmp_path / "lora.gguf"
    ajuste.gravar_lora(destino, {"blk.0.attn_qkv.weight.lora_a": a, "blk.0.attn_qkv.weight.lora_b": b}, 16, "teste")
    kv, tensores = bonsai.ler_cabecalho(destino)
    assert kv["general.type"] == "adapter" and kv["adapter.type"] == "lora" and kv["general.architecture"] == "qwen35"
    assert kv["adapter.lora.alpha"] == 16
    t = tensores["blk.0.attn_qkv.weight.lora_a"]
    assert t.forma == (2, 8) and np.array_equal(bonsai.ler_tensor(destino, t, "a"), a)
    assert np.array_equal(bonsai.ler_tensor(destino, tensores["blk.0.attn_qkv.weight.lora_b"], "b"), b)


@pytest.mark.parametrize(
    "tensores",
    [
        {"blk.0.attn_qkv.weight.lora_a": np.ones((2, 8))},
        {"attn_qkv.lora_a": np.ones((2, 8)), "attn_qkv.lora_b": np.ones((5, 2))},
        {"blk.0.attn_qkv.weight.lora_a": np.ones((2, 8)), "blk.0.attn_qkv.weight.lora_b": np.ones((5, 3))},
        {"blk.0.attn_qkv.weight.lora_a": np.full((2, 8), np.nan), "blk.0.attn_qkv.weight.lora_b": np.ones((5, 2))},
    ],
)
def test_z03_adaptador_invalido_nao_grava(tmp_path, tensores):
    with pytest.raises(ajuste.ErroAjuste):
        ajuste.gravar_lora(tmp_path / "lora.gguf", tensores, 16, "teste")
    assert not list(tmp_path.iterdir())


def test_b11_q2_0_desempacotado_como_no_llama_cpp():
    blocos = np.zeros((1, 1), bonsai.BLOCO_Q2)
    blocos["d"] = 0.5
    blocos["q"][0, 0, 0] = 0b11_10_01_00  # pesos 0 a 3: -1, 0, +1, +2
    pesos = bonsai.desempacotar(blocos)
    assert pesos.shape == (1, 64)
    assert pesos[0, :4].tolist() == [-0.5, 0.0, 0.5, 1.0] and pesos[0, 4:].tolist() == [-0.5] * 60
