"""Adaptador opcional da API de Parâmetros Municipais do ADN NFS-e (RF-11).

Vem desligado: sem certificado configurado em variável de ambiente, nada é chamado.

O manual oficial documenta `GET /parametros_municipais/{codigoMunicipio}/{codigoServico}`. O formato
da resposta e o do código do serviço (aqui, 6 dígitos sem pontos) só aparecem no Swagger, que exige
certificado, e nunca foram conferidos contra a API real. Por isso as respostas são guardadas como
vieram, em dados/api, e nfse_aliquota não é alterada.
"""

import hashlib
import http.client
import json
import sqlite3
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from .. import banco
from ..registro.ibge import AGENTE
from . import ErroNfse

VARIAVEL_CERTIFICADO = "AGENTS_ISS_NFSE_CERTIFICADO"  # arquivo PEM
VARIAVEL_CHAVE = "AGENTS_ISS_NFSE_CHAVE"  # arquivo PEM; dispensável se a chave estiver no certificado
VARIAVEL_SENHA = "AGENTS_ISS_NFSE_SENHA"
PASTA_PADRAO = Path("dados") / "api"
LIMITE_DE_FALHAS = 5


def configurado(ambiente: Mapping[str, str]) -> bool:
    return bool(ambiente.get(VARIAVEL_CERTIFICADO))


def _contexto(ambiente: Mapping[str, str]) -> ssl.SSLContext:
    contexto = ssl.create_default_context()
    try:
        contexto.load_cert_chain(
            ambiente[VARIAVEL_CERTIFICADO],
            ambiente.get(VARIAVEL_CHAVE) or None,
            # uma função impede o OpenSSL de perguntar a senha no console
            password=lambda: ambiente.get(VARIAVEL_SENHA, ""),
        )
    except (OSError, ValueError) as e:  # ssl.SSLError é um OSError
        motivo = getattr(e, "strerror", None) or type(e).__name__
        raise ErroNfse(
            f"não foi possível abrir o certificado de {VARIAVEL_CERTIFICADO} ({motivo}); "
            f"confira os arquivos PEM e a senha em {VARIAVEL_SENHA}"
        ) from None
    return contexto


def _pares(caminho_banco: Path) -> list[tuple[int, str]]:
    if not caminho_banco.is_file():
        raise ErroNfse(f"o banco {caminho_banco.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    try:
        with banco.conectar(caminho_banco) as con:
            pares = con.execute(
                "SELECT codigo_ibge, codigo FROM municipio, codigo_nacional ORDER BY codigo_ibge, codigo"
            ).fetchall()
    except sqlite3.Error as e:
        raise ErroNfse(f"erro no banco {caminho_banco.as_posix()}: {e}") from None
    if not pares:
        raise ErroNfse("o banco ainda não tem os códigos nacionais; rode primeiro: agents-iss nfse carregar")
    return pares


def consultar(
    base: str, caminho_banco: Path, ambiente: Mapping[str, str], destino: Path, intervalo: float
) -> tuple[int, list[str], Path]:
    """Consulta cada município e código. Devolve (respostas guardadas, falhas, pasta da consulta)."""
    contexto = _contexto(ambiente)
    pares = _pares(caminho_banco)
    pasta = destino / datetime.now().strftime("%Y%m%dT%H%M%S")
    pasta.mkdir(parents=True, exist_ok=True)
    indice, falhas, seguidas = [], [], 0
    for posicao, (ibge, codigo) in enumerate(pares):
        if posicao:
            time.sleep(intervalo)
        url = f"{base.rstrip('/')}/parametros_municipais/{ibge}/{codigo.replace('.', '')}"
        pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=30, context=contexto) as resposta:
                corpo = resposta.read()
        except (OSError, http.client.HTTPException) as e:
            motivo = f"erro {e.code}" if isinstance(e, urllib.error.HTTPError) else str(e)
            falhas.append(f"município {ibge}, código {codigo}: {motivo}")
            seguidas += 1
            if seguidas == LIMITE_DE_FALHAS:
                falhas.append(f"interrompido depois de {LIMITE_DE_FALHAS} falhas seguidas")
                break
            continue
        seguidas = 0
        arquivo = f"{ibge}_{codigo}.resposta"
        (pasta / arquivo).write_bytes(corpo)
        indice.append(
            {
                "arquivo": arquivo,
                "url": url,
                "consultado_em": datetime.now().astimezone().isoformat(),
                "sha256": hashlib.sha256(corpo).hexdigest(),
            }
        )
        (pasta / "indice.json").write_text(json.dumps(indice, indent=2) + "\n", encoding="utf-8", newline="\n")
    return len(indice), falhas, pasta
