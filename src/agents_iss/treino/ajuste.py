"""Exemplos do ajuste do Bonsai (T-28): o pedido em fichas do próprio llama.cpp e a resposta no formato do modelo.

O treino em si usa PyTorch e fica em scripts/treinar_bonsai.py. Modos de falha X01 a X10 e Z01 a Z04 em
testes/MODOS_DE_FALHA.md.
"""

import json
import random
import re
import sqlite3
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import banco, llm
from ..agente import extrator
from ..indice import busca
from .reranker import dividir
from .rotulos import NEGATIVOS_POR_PRATA

SEMENTE = 28
POR_TRECHO = 4  # X07: exemplos por município com o mesmo trecho citado
LIMITE = 2048  # fichas por exemplo: na RX 9070, 17 s por passo e pico de 12,6 GB; com 2.560, o Windows pagina a VRAM e vai a 40 s
FIM_DE_TURNO = "<|im_end|>"


class ErroAjuste(Exception):
    pass


@dataclass
class Resumo:
    exemplos: int = 0
    treino: int = 0
    validacao: int = 0
    cortados: int = 0
    base_legal_refeita: int = 0
    base_legal_nula: int = 0
    observacao_aparada: int = 0
    fora: Counter = field(default_factory=Counter)
    fichas: list[int] = field(default_factory=list)


# ---------- resposta ----------

_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
_COLCHETE = re.compile(r"\[\d+\]")
_TRECHO = re.compile(r"\btrechos?\b|\[\s*\d+\s*\]", re.I)  # o número do pedido, não o da lei
_INGLES = re.compile(r"\b(?:implied|the|by|of|and|from|section|article)\b", re.I)
_LC116 = re.compile(r"116\s*/\s*(?:20)?03|complementar\s+(?:federal\s+)?(?:n[º°o.]*\s*)?116\b", re.I)
_ROTULO_LEGAL = re.compile(r"^(?:art\.|item|anexo)", re.I)


def _numeros(texto: str) -> set[str]:
    return {re.sub(r"[.,]", "", n).lstrip("0") or "0" for n in _NUMERO.findall(texto)}


def base_legal(escrita: str | None, citado: busca.Candidato, enviados: list[busca.Candidato]) -> tuple[str | None, bool]:
    """X03: a base legal que o pedido sustenta, e se foi refeita."""
    if escrita:
        visto = set()
        for c in enviados:
            visto |= _numeros(_COLCHETE.sub(" ", f"{c.rotulo or ''} {c.texto}"))
        if not any(r.search(escrita) for r in (_LC116, _INGLES, _TRECHO)) and _numeros(escrita) <= visto:
            return escrita, False
    rotulo = (citado.rotulo or "").strip()
    return (rotulo if _ROTULO_LEGAL.match(rotulo) else None), True


def observacao(texto: str | None) -> tuple[str | None, bool]:
    """X04: observação cortada no limite do esquema fica até a última frase completa."""
    limite = extrator.ESQUEMA["properties"]["observacao"]["maxLength"]
    if texto is None or len(texto) < limite - 5:
        return texto, False
    fim = max(texto.rfind(". "), texto.rfind(".\n"))
    if fim == -1 and texto.endswith("."):
        return texto, False
    return (texto[: fim + 1] if fim > 0 else None), True


def escrever(dados: dict) -> str:
    """X05: como o Bonsai escreve sob a gramática do esquema."""
    ordem = list(extrator.ESQUEMA["properties"])
    return json.dumps({c: dados[c] for c in ordem if c in dados}, ensure_ascii=False, indent=2)


# ---------- pedido ----------


class Fichas:
    """X06: o modelo de conversa e as fichas do próprio servidor do Bonsai."""

    def __init__(self, cliente: llm.Cliente, modelo: str):
        self.cliente, self.modelo = cliente, modelo

    def _post(self, caminho: str, corpo: dict) -> dict:
        return self.cliente._post(f"/upstream/{self.modelo}{caminho}", corpo, self.modelo)

    def pedido(self, mensagens: list[dict]) -> str:
        corpo = {"messages": mensagens, "chat_template_kwargs": {"enable_thinking": False}}
        return self._post("/apply-template", corpo)["prompt"]

    def contar(self, texto: str) -> list[int]:
        return self._post("/tokenize", {"content": texto, "add_special": False, "parse_special": True})["tokens"]


def _municipio(mensagens: list[dict]) -> tuple[str, str, str]:
    """Nome, subitem e descrição de volta do pedido do extrator."""
    achado = re.match(r"Município: (.+)\nSubitem (\S+), do item \d+: (.+?)\n\nTrechos:", mensagens[1]["content"], re.S)
    if achado is None:
        raise ErroAjuste("pedido fora do formato do extrator")
    return achado.group(1), achado.group(2), achado.group(3)


def _ids_dos_candidatos(mensagens: list[dict]) -> list[int]:
    return [int(i) for i in re.findall(r"(?m)^\[(\d+)\] ", mensagens[1]["content"].split("\n\nTrechos:\n\n", 1)[1])]


def preparar(
    exemplos: Path, caminho_banco: Path, fichas: Fichas, excluir: set[int], saida: Path, limite: int = LIMITE
) -> Resumo:
    linhas = [json.loads(x) for x in exemplos.read_text(encoding="utf-8").splitlines() if x.strip()]
    if dos30 := sorted(excluir & {x["codigo_ibge"] for x in linhas}):  # X09
        raise ErroAjuste(f"exemplos de municípios do Registro principal (RF-19): {', '.join(map(str, dos30))}")
    resumo = Resumo()

    # X07: no máximo POR_TRECHO por município e trecho citado
    grupos = defaultdict(list)
    for x in linhas:
        resposta = json.loads(x["messages"][-1]["content"])
        grupos[(x["codigo_ibge"], resposta["trecho_id"], x["origem"])].append(x)
    sorteio = random.Random(SEMENTE)
    escolhidos = []
    for chave in sorted(grupos, key=str):
        g = grupos[chave]
        if chave[2] == "prata" and len(g) > POR_TRECHO:
            resumo.fora["mesmo trecho no município"] += len(g) - POR_TRECHO
            g = sorteio.sample(g, POR_TRECHO)
        escolhidos += g
    # P08 de novo: o corte das prata repetidas não pode deixar a abstenção passar de 1 para cada 4
    negativos = [x for x in escolhidos if x["origem"] == "negativo"]
    limite_neg = int(sum(x["origem"] == "prata" for x in escolhidos) * NEGATIVOS_POR_PRATA)
    if len(negativos) > limite_neg:
        sobram = {id(x) for x in sorteio.sample(negativos, limite_neg)}
        resumo.fora["abstenção acima de 1 para 4"] += len(negativos) - limite_neg
        escolhidos = [x for x in escolhidos if x["origem"] == "prata" or id(x) in sobram]
    escolhidos.sort(key=lambda x: (x["codigo_ibge"], [int(p) for p in x["subitem"].split(".")]))

    de_treino, _ = dividir({x["codigo_ibge"] for x in escolhidos}, semente=SEMENTE)  # X08
    saida.parent.mkdir(parents=True, exist_ok=True)
    provisorio = saida.with_name(saida.name + ".tmp")
    with banco.conectar(caminho_banco) as con, provisorio.open("w", encoding="utf-8", newline="\n") as f:
        for x in escolhidos:
            gravado = _um(con, fichas, x, limite, resumo)
            if gravado is None:
                continue
            gravado["parte"] = "treino" if x["codigo_ibge"] in de_treino else "validacao"
            resumo.treino += gravado["parte"] == "treino"
            resumo.validacao += gravado["parte"] == "validacao"
            resumo.exemplos += 1
            resumo.fichas.append(len(gravado["ids"]))
            f.write(json.dumps(gravado, ensure_ascii=False) + "\n")
    provisorio.replace(saida)  # X10
    return resumo


def _um(con: sqlite3.Connection, fichas: Fichas, x: dict, limite: int, resumo: Resumo) -> dict | None:
    sistema, pedido_original, resposta_original = x["messages"]
    nome, subitem, descricao = _municipio(x["messages"])
    candidatos = extrator._candidatos_gravados(con, ",".join(map(str, _ids_dos_candidatos(x["messages"]))))
    dados = json.loads(resposta_original["content"])
    citado = None
    if dados["encontrou"]:
        citado = next((c for c in candidatos if str(c.trecho_id) == str(dados["trecho_id"])), None)
        if citado is None:
            resumo.fora["trecho citado fora dos candidatos"] += 1
            return None

    enviados = list(candidatos)
    while True:  # X01: tira candidatos inteiros do fim, nunca o citado
        mensagens = extrator.mensagens(nome, subitem, descricao, enviados)
        if dados["encontrou"]:
            conf = extrator.conferir(dados, enviados, subitem)  # X02
            if conf.situacao != "com evidência":
                resumo.fora["resposta não confere depois do corte"] += 1
                return None
            legal, refeita = base_legal(dados.get("base_legal"), citado, enviados)
            obs, aparada = observacao(dados.get("observacao"))
            final = {**dados, "base_legal": legal, "observacao": obs}
        else:
            final, refeita, aparada, legal = dados, False, False, None
        texto = fichas.pedido(mensagens)
        resposta = escrever(final) + FIM_DE_TURNO
        ids_pedido, ids_resposta = fichas.contar(texto), fichas.contar(resposta)
        if len(ids_pedido) + len(ids_resposta) <= limite:
            break
        removivel = [c for c in enviados if c is not citado]
        if len(removivel) <= (0 if dados["encontrou"] else 1):
            resumo.fora["maior que o limite de fichas"] += 1
            return None
        enviados.remove(removivel[-1])
    resumo.cortados += len(enviados) < len(candidatos)
    resumo.base_legal_refeita += refeita
    resumo.base_legal_nula += refeita and legal is None
    resumo.observacao_aparada += aparada
    return {
        "codigo_ibge": x["codigo_ibge"], "subitem": subitem, "origem": x["origem"],
        "candidatos": [c.trecho_id for c in enviados], "resposta": final,
        "ids": ids_pedido + ids_resposta, "inicio_resposta": len(ids_pedido),
    }  # fmt: skip


# ---------- adaptador em GGUF (Z03) ----------

_TIPOS_KV = {str: 8, float: 6, int: 4}


def gravar_lora(destino: Path, tensores: dict[str, np.ndarray], alfa: float, nome: str) -> None:
    """GGUF de adaptador LoRA para o llama.cpp: `blk.N.<tensor>.weight.lora_a` [posto, entrada] e `.lora_b`
    [saída, posto], em F32, como `convert_lora_to_gguf.py` grava."""
    for chave, a in tensores.items():
        if not re.fullmatch(r"blk\.\d+\.[a-z_0-9]+\.weight\.lora_[ab]", chave):
            raise ErroAjuste(f"nome de tensor {chave} fora do formato do llama.cpp")
        par = chave[:-1] + ("b" if chave.endswith("a") else "a")
        if par not in tensores:
            raise ErroAjuste(f"{chave} sem o par {par}")
        if a.ndim != 2 or not np.all(np.isfinite(a)):
            raise ErroAjuste(f"{chave} com forma {a.shape} ou valor que não é finito")
        if chave.endswith("a") and tensores[par].shape[1] != a.shape[0]:
            raise ErroAjuste(f"{chave} de posto {a.shape[0]} e {par} de posto {tensores[par].shape[1]}")
    kv = {
        "general.architecture": "qwen35", "general.type": "adapter", "general.name": nome,
        "adapter.type": "lora", "adapter.lora.alpha": float(alfa),
    }  # fmt: skip

    def texto(s: str) -> bytes:
        b = s.encode("utf-8")
        return struct.pack("<Q", len(b)) + b

    cabeca = [b"GGUF", struct.pack("<IQQ", 3, len(tensores), len(kv))]
    for chave, valor in kv.items():
        tipo = _TIPOS_KV[type(valor)]
        corpo = texto(valor) if tipo == 8 else struct.pack("<f" if tipo == 6 else "<I", valor)
        cabeca += [texto(chave), struct.pack("<I", tipo), corpo]
    deslocamento, dados = 0, []
    for chave in sorted(tensores):
        a = np.ascontiguousarray(tensores[chave], dtype="<f4")
        cabeca += [texto(chave), struct.pack("<I", 2), struct.pack("<QQ", a.shape[1], a.shape[0])]
        cabeca += [struct.pack("<IQ", 0, deslocamento)]
        bruto = a.tobytes()
        bruto += b"\0" * (-len(bruto) % 32)
        dados.append(bruto)
        deslocamento += len(bruto)
    inicio = b"".join(cabeca)
    inicio += b"\0" * (-len(inicio) % 32)
    destino.parent.mkdir(parents=True, exist_ok=True)
    provisorio = destino.with_name(destino.name + ".tmp")
    with provisorio.open("wb") as f:
        f.write(inicio)
        for bruto in dados:
            f.write(bruto)
    provisorio.replace(destino)
