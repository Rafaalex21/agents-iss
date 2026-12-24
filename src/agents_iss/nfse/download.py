"""Download das fontes públicas da base nacional, com data e hash (RF-10).

Cada arquivo vira uma fotografia imutável em dados/extratos, com um registro `<arquivo>.json` ao lado.
"""

import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..registro.ibge import AGENTE
from . import ErroNfse

PASTA_PADRAO = Path("dados") / "extratos"
EXTENSOES = {"extrato": ".zip", "lista_servicos": ".xlsx"}
_NOME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_DIRETO = "/@@download/file"  # final do link direto no portal gov.br; sem ele vem a página do arquivo
_BLOCO = 1 << 16


@dataclass(frozen=True)
class Fotografia:
    tipo: str
    arquivo: Path
    url: str
    baixado_em: str
    sha256: str
    bytes: int


def sha256_de(arquivo: Path) -> str:
    with arquivo.open("rb") as entrada:
        return hashlib.file_digest(entrada, "sha256").hexdigest()


def fotografias(pasta: Path, tipo: str) -> list[Fotografia]:
    """Fotografias registradas de um tipo, da mais antiga para a mais nova."""
    achadas = []
    for registro in pasta.glob("*.json"):
        try:
            dados = json.loads(registro.read_text(encoding="utf-8"))
            if dados["tipo"] != tipo:
                continue
            achadas.append(
                Fotografia(
                    tipo,
                    registro.with_name(registro.name.removesuffix(".json")),
                    dados["url"],
                    dados["baixado_em"],
                    dados["sha256"],
                    dados["bytes"],
                )
            )
        except (OSError, ValueError, KeyError, TypeError):
            raise ErroNfse(f"o registro {registro.as_posix()} está ilegível") from None
    return sorted(achadas, key=lambda f: datetime.fromisoformat(f.baixado_em))


def escolher(pasta: Path, tipo: str, arquivo: Path | None = None) -> tuple[Path, str]:
    """O arquivo a usar e o seu hash: o indicado, ou a fotografia mais recente.

    Se houver registro do download, o conteúdo precisa continuar o mesmo.
    """
    registradas = fotografias(arquivo.parent if arquivo else pasta, tipo)
    if arquivo is None:
        if not registradas:
            raise ErroNfse(f"nenhum arquivo de {tipo} em {pasta.as_posix()}; rode primeiro: agents-iss nfse baixar")
        arquivo = registradas[-1].arquivo
    if not arquivo.is_file():
        raise ErroNfse(f"o arquivo {arquivo.as_posix()} não existe")
    resumo = sha256_de(arquivo)
    for foto in registradas:
        if foto.arquivo.name == arquivo.name and foto.sha256 != resumo:
            raise ErroNfse(f"o arquivo {arquivo.as_posix()} mudou depois do download: o SHA-256 não confere")
    return arquivo, resumo


def _nome_do_arquivo(url: str, extensao: str) -> str:
    nome = unquote(urlsplit(url).path.removesuffix(_DIRETO).rsplit("/", 1)[-1])
    if not _NOME.fullmatch(nome) or not nome.lower().endswith(extensao):
        raise ErroNfse(f"a URL não termina num nome de arquivo {extensao} aceitável: {url}")
    return nome


def _transferir(url: str, destino: Path) -> tuple[str, int]:
    """Grava em blocos, sem pôr o arquivo inteiro na memória. Devolve (sha256, tamanho)."""
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    resumo, tamanho = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(pedido, timeout=120) as resposta, destino.open("wb") as saida:
            anunciado = resposta.headers.get("Content-Length")
            while bloco := resposta.read(_BLOCO):
                saida.write(bloco)
                resumo.update(bloco)
                tamanho += len(bloco)
    except urllib.error.HTTPError as e:
        raise ErroNfse(f"o servidor respondeu com o erro {e.code} em {url}") from None
    except http.client.IncompleteRead:
        raise ErroNfse(f"download incompleto de {url}") from None
    except (OSError, http.client.HTTPException) as e:
        raise ErroNfse(f"não foi possível baixar {url}: {e}") from None
    # a biblioteca não avisa quando a conexão fecha antes do tamanho anunciado
    if anunciado is not None and anunciado.isdigit() and int(anunciado) != tamanho:
        raise ErroNfse(f"download incompleto de {url}: vieram {tamanho} de {anunciado} bytes")
    return resumo.hexdigest(), tamanho


def baixar(tipo: str, url: str, pasta: Path) -> tuple[Fotografia, bool]:
    """Baixa um arquivo. Devolve a fotografia e se ela é nova."""
    nome = _nome_do_arquivo(url, EXTENSOES[tipo])
    pasta.mkdir(parents=True, exist_ok=True)
    parcial = pasta / f"{nome}.parcial"
    try:
        sha256, tamanho = _transferir(url, parcial)
        if not zipfile.is_zipfile(parcial):
            raise ErroNfse(f"o que veio de {url} não é um arquivo {EXTENSOES[tipo]} (página de erro?)")
        for antiga in fotografias(pasta, tipo):
            if antiga.sha256 == sha256 and antiga.arquivo.is_file() and sha256_de(antiga.arquivo) == sha256:
                return antiga, False
        destino = pasta / nome
        if destino.exists() and sha256_de(destino) != sha256:
            destino = pasta / f"{Path(nome).stem}-{sha256[:8]}{Path(nome).suffix}"
        os.replace(parcial, destino)
        foto = Fotografia(tipo, destino, url, datetime.now().astimezone().isoformat(), sha256, tamanho)
        _registrar(foto)
        return foto, True
    except OSError as e:
        raise ErroNfse(f"não foi possível gravar em {pasta.as_posix()}: {e}") from None
    finally:
        parcial.unlink(missing_ok=True)


def _registrar(foto: Fotografia) -> None:
    dados = {
        "tipo": foto.tipo,
        "url": foto.url,
        "baixado_em": foto.baixado_em,
        "sha256": foto.sha256,
        "bytes": foto.bytes,
    }
    registro = foto.arquivo.with_name(foto.arquivo.name + ".json")
    registro.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
