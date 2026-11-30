"""Conferência dos municípios do Registro na API de localidades do IBGE (RF-02)."""

import gzip
import http.client
import json
import unicodedata
import urllib.error
import urllib.request

from .carga import Problema, Registro

URL_PADRAO = "https://servicodados.ibge.gov.br"
AGENTE = "agents-iss/0.1"
LOTE = 100


class ErroIBGE(Exception):
    """A conferência não pôde ser feita."""


def _baixar(url: str) -> object:
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            corpo = resposta.read()
        if corpo[:2] == b"\x1f\x8b":  # a API às vezes comprime sem ser pedida
            corpo = gzip.decompress(corpo)
        return json.loads(corpo)
    except urllib.error.HTTPError as e:
        raise ErroIBGE(f"a API do IBGE respondeu com o erro {e.code}") from None
    except (OSError, http.client.HTTPException) as e:
        raise ErroIBGE(f"não foi possível acessar a API do IBGE: {e}") from None
    except ValueError:
        raise ErroIBGE("a API do IBGE não respondeu em JSON") from None


def _uf(item: dict) -> str:
    # municípios criados recentemente vêm sem microrregião
    if item.get("microrregiao"):
        return item["microrregiao"]["mesorregiao"]["UF"]["sigla"]
    return item["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]


def consultar(codigos: list[int], base: str = URL_PADRAO) -> dict[int, tuple[str, str]]:
    """Devolve {código: (nome, UF)} para os códigos que o IBGE conhece."""
    achados: dict[int, tuple[str, str]] = {}
    for inicio in range(0, len(codigos), LOTE):
        ids = "%7C".join(str(c) for c in codigos[inicio : inicio + LOTE])
        dados = _baixar(f"{base.rstrip('/')}/api/v1/localidades/municipios/{ids}")
        if isinstance(dados, dict):  # um id só: a API devolve o objeto, sem lista
            dados = [dados]
        try:
            if not isinstance(dados, list):
                raise TypeError
            for item in dados:
                achados[int(item["id"])] = (str(item["nome"]), str(_uf(item)))
        except (KeyError, TypeError, ValueError):
            raise ErroIBGE("a resposta da API do IBGE não tem o formato esperado") from None
    return achados


def conferir(registro: Registro, base: str = URL_PADRAO) -> list[Problema]:
    oficiais = consultar([m.codigo_ibge for m in registro.municipios], base)
    doc = registro.doc_municipios
    problemas = []
    for i, m in enumerate(registro.municipios):
        if m.codigo_ibge not in oficiais:
            problemas.append(
                doc.problema(f"o código {m.codigo_ibge} não existe no IBGE", "municipios", i, "codigo_ibge")
            )
            continue
        for campo, local, oficial in zip(("nome", "uf"), (m.nome, m.uf), oficiais[m.codigo_ibge]):
            if unicodedata.normalize("NFC", local) != unicodedata.normalize("NFC", oficial):
                problemas.append(
                    doc.problema(
                        f"{campo} divergente no código {m.codigo_ibge}: Registro {local!r}, IBGE {oficial!r}",
                        "municipios",
                        i,
                        campo,
                    )
                )
    return problemas
