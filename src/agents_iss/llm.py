"""Modelos locais da fase F3: config/modelos.yaml e o cliente do llama-swap.

O llama-swap fala a API do llama.cpp (parecida com a da OpenAI) e sobe o modelo pedido pelo nome. Tudo roda
nesta máquina; nenhum texto sai dela.
"""

import json
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Annotated

import numpy as np
from pydantic import Field, model_validator

from .registro import carga
from .registro.modelos import Base

Inteiro = Annotated[int, Field(gt=0)]
TENTATIVAS_NO_502 = 3
ESPERA_DO_502 = 3  # segundos
Texto = Annotated[str, Field(min_length=1)]


class Embeddings(Base):
    modelo: Texto
    modelo_lote: Texto
    dimensoes: Inteiro
    lote: Inteiro = 16
    instrucao: Texto


class Reranker(Base):
    modelo: Texto


class Busca(Base):
    por_via: Inteiro = 30
    rrf_k: Inteiro = 60
    candidatos: Inteiro = 5


class Geracao(Base):
    temperatura: Annotated[float, Field(ge=0)] = 0
    semente: int = 42
    max_tokens: Inteiro = 1024
    amostras: Inteiro = 3  # nível 3 e 4: autoconsistência
    temperatura_amostras: Annotated[float, Field(gt=0)] = 0.7


class Modelo(Base):
    nome_no_servidor: Texto
    arquivo: Texto
    quantizacao: Texto
    origem: Texto
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    # Z04: o adaptador LoRA que o servidor carrega com --lora sobre o mesmo arquivo (RF-22)
    adaptador: Texto | None = None
    adaptador_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None

    @model_validator(mode="after")
    def _adaptador_completo(self):
        if (self.adaptador is None) != (self.adaptador_sha256 is None):
            raise ValueError("adaptador e adaptador_sha256 vêm juntos")
        return self


class ArquivoModelos(Base):
    servidor: Texto
    tempo_limite: Inteiro = 600
    embeddings: Embeddings
    reranker: Reranker
    busca: Busca = Busca()
    geracao: Geracao = Geracao()
    modelos: dict[str, Modelo]
    matriz: list[Texto] = []  # células MODELO:NÍVEL de `agents-iss matriz`


def carregar(pasta: Path) -> ArquivoModelos:
    return carga.ler(pasta / "modelos.yaml", ArquivoModelos)[0]


class ErroServidor(Exception):
    pass


class ErroDePassagem(ErroServidor):
    """502: o llama-swap está de pé, mas perdeu a conexão com o modelo."""


class ContextoExcedido(ErroServidor):
    """O pedido não cabe no contexto do modelo."""


class Cliente:
    def __init__(self, config: ArquivoModelos):
        self.config = config
        self.base = config.servidor.rstrip("/")

    def _post(self, caminho: str, corpo: dict, modelo: str) -> dict:
        for _ in range(TENTATIVAS_NO_502 - 1):  # I19
            try:
                return self._pedir(caminho, corpo, modelo)
            except ErroDePassagem:
                time.sleep(ESPERA_DO_502)
        return self._pedir(caminho, corpo, modelo)

    def _pedir(self, caminho: str, corpo: dict, modelo: str) -> dict:
        pedido = urllib.request.Request(
            self.base + caminho,
            data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        onde = f"{modelo} em {self.base}{caminho}"
        try:
            with urllib.request.urlopen(pedido, timeout=self.config.tempo_limite) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode("utf-8", "replace")[:500]
            if e.code == 400 and "context" in detalhe.lower():
                raise ContextoExcedido(f"{onde}: HTTP 400, {detalhe}") from e
            raise (ErroDePassagem if e.code == 502 else ErroServidor)(f"{onde}: HTTP {e.code}, {detalhe}") from e
        except (TimeoutError, socket.timeout) as e:
            raise ErroServidor(f"{onde}: sem resposta no tempo limite de {self.config.tempo_limite} s") from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                raise ErroServidor(f"{onde}: sem resposta no tempo limite de {self.config.tempo_limite} s") from e
            raise ErroServidor(f"{onde}: servidor fora do ar ({e.reason})") from e
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ErroServidor(f"{onde}: resposta que não é JSON") from e

    def descarregar(self) -> None:
        """Pede ao llama-swap que tire todos os modelos da memória (GPU e RAM)."""
        try:
            with urllib.request.urlopen(self.base + "/unload", timeout=30) as r:
                r.read()
        except (urllib.error.URLError, TimeoutError, socket.timeout) as e:
            raise ErroServidor(f"{self.base}/unload: {e}") from e

    def embutir(self, textos: list[str], lote: bool = False) -> np.ndarray:
        """Vetores de norma 1, um por linha, na ordem dos textos."""
        cfg = self.config.embeddings
        modelo = cfg.modelo_lote if lote else cfg.modelo
        dados = self._post("/v1/embeddings", {"model": modelo, "input": textos}, modelo)
        try:
            itens = sorted(dados["data"], key=lambda d: d["index"])
            vetores = np.array([d["embedding"] for d in itens], dtype=np.float32)
        except (KeyError, TypeError, ValueError) as e:
            raise ErroServidor(f"{modelo}: resposta de embeddings fora do formato") from e
        if [d["index"] for d in itens] != list(range(len(textos))):
            raise ErroServidor(f"{modelo}: {len(textos)} textos e {len(itens)} vetores")
        if vetores.shape[1] != cfg.dimensoes:
            raise ErroServidor(
                f"{modelo}: vetor com {vetores.shape[1]} dimensões, config/modelos.yaml espera {cfg.dimensoes}"
            )
        normas = np.linalg.norm(vetores, axis=1, keepdims=True)
        if not np.all(normas > 0):
            raise ErroServidor(f"{modelo}: vetor nulo")
        return vetores / normas

    def consulta(self, texto: str) -> np.ndarray:
        """Vetor de uma consulta, com a instrução que o Qwen3-Embedding pede."""
        return self.embutir([f"Instruct: {self.config.embeddings.instrucao}\nQuery: {texto}"])[0]

    def reordenar(self, consulta: str, documentos: list[str]) -> list[float]:
        """Nota do reranker para cada documento, na ordem dos documentos."""
        modelo = self.config.reranker.modelo
        dados = self._post("/v1/rerank", {"model": modelo, "query": consulta, "documents": documentos}, modelo)
        try:
            notas = {int(r["index"]): float(r["relevance_score"]) for r in dados["results"]}
            n = len(dados["results"])
        except (KeyError, TypeError, ValueError) as e:
            raise ErroServidor(f"reranker {modelo}: resposta fora do formato") from e
        if n != len(documentos) or set(notas) != set(range(len(documentos))):
            raise ErroServidor(
                f"reranker {modelo}: {len(documentos)} documentos, mas a resposta traz os índices {sorted(notas)}"
            )
        return [notas[i] for i in range(len(documentos))]

    def conversar(
        self,
        modelo: str,
        mensagens: list[dict],
        esquema: dict | None,
        temperatura: float | None = None,
        semente: int | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Conteúdo da resposta; com esquema, restrita a ele pela gramática do llama.cpp."""
        g = self.config.geracao
        corpo = {
            "model": modelo,
            "messages": mensagens,
            "temperature": g.temperatura if temperatura is None else temperatura,
            "seed": g.semente if semente is None else semente,
            "max_tokens": max_tokens or g.max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if esquema is not None:
            corpo["response_format"] = {"type": "json_schema", "json_schema": {"name": "achado", "schema": esquema}}
        dados = self._post("/v1/chat/completions", corpo, modelo)
        try:
            return dados["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ErroServidor(f"{modelo}: resposta de chat fora do formato") from e
