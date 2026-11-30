"""Lista de serviços nacional (Anexo B): os códigos de 6 dígitos de cada subitem da LC 116/2003."""

import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import ErroNfse

ABA = "LISTA.SERV.NAC."
CABECALHO = ("CÓDIGO DE TRIBUTAÇÃO NACIONAL", "ITEM", "SUBITEM", "DESDOBRO NACIONAL", "DESCRIÇÃO")
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


@dataclass(frozen=True)
class Codigo:
    codigo: str  # 01.01.01
    subitem: str  # 1.01
    descricao: str


def _linhas(arquivo: Path) -> list[list[str]]:
    """As cinco primeiras colunas da aba da lista, como texto."""
    with zipfile.ZipFile(arquivo) as pacote:
        livro = ET.fromstring(pacote.read("xl/workbook.xml"))
        abas = {a.get("name"): a.get(_REL_ID) for a in livro.iter(f"{_NS}sheet")}
        if ABA not in abas:
            raise ErroNfse(f"o leiaute da lista de serviços mudou: não há a aba {ABA}")
        relacoes = ET.fromstring(pacote.read("xl/_rels/workbook.xml.rels"))
        destino = next(r.get("Target") for r in relacoes if r.get("Id") == abas[ABA])
        destino = destino.lstrip("/") if destino.startswith("/") else f"xl/{destino}"
        textos = []
        if "xl/sharedStrings.xml" in pacote.namelist():
            raiz = ET.fromstring(pacote.read("xl/sharedStrings.xml"))
            textos = ["".join(t.text or "" for t in si.iter(f"{_NS}t")) for si in raiz.findall(f"{_NS}si")]

        linhas = []
        for linha in ET.fromstring(pacote.read(destino)).iter(f"{_NS}row"):
            celulas = {}
            for c in linha.findall(f"{_NS}c"):
                valor = c.findtext(f"{_NS}v")
                if c.get("t") == "s" and valor is not None:
                    valor = textos[int(valor)]
                elif c.get("t") == "inlineStr":
                    valor = "".join(t.text or "" for t in c.iter(f"{_NS}t"))
                celulas[re.match(r"[A-Z]+", c.get("r")).group()] = " ".join((valor or "").split())
            linhas.append([celulas.get(coluna, "") for coluna in "ABCDE"])
        return linhas


def ler(arquivo: Path) -> list[Codigo]:
    """Os códigos nacionais da lista. Linhas de título, sem desdobro, ficam de fora."""
    try:
        linhas = _linhas(arquivo)
        if not linhas or tuple(linhas[0]) != CABECALHO:
            lido = linhas[0] if linhas else "nada"
            raise ErroNfse(f"o leiaute da lista de serviços mudou: cabeçalho lido {lido}; o esperado é {CABECALHO}")
        codigos = []
        for _, item, subitem, desdobro, descricao in linhas[1:]:
            if not (item.isdigit() and subitem.isdigit() and desdobro.isdigit()) or int(desdobro) == 0:
                continue
            codigos.append(
                Codigo(
                    f"{int(item):02d}.{int(subitem):02d}.{int(desdobro):02d}",
                    f"{int(item)}.{int(subitem):02d}",
                    descricao,
                )
            )
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError, IndexError, ValueError, StopIteration, AttributeError, TypeError) as e:
        raise ErroNfse(f"não foi possível ler a lista de serviços; o leiaute pode ter mudado ({e!r})") from None
    if not codigos:
        raise ErroNfse("o leiaute da lista de serviços mudou: nenhum código nacional encontrado")
    return codigos
