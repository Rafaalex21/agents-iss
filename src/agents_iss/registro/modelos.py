"""Esquemas do Registro: o que será pesquisado."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, field_validator

UF = Literal[
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]  # fmt: skip

Texto = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Subitem = Annotated[str, StringConstraints(strict=True, pattern=r"^[1-9][0-9]?\.[0-9]{2}$")]


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fonte(_Base):
    tipo: Texto
    url: Texto
    ativa: StrictBool = True

    @field_validator("url")
    @classmethod
    def _url_web(cls, url: str) -> str:
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.netloc:
            raise ValueError("a URL deve começar com http:// ou https:// e ter um domínio")
        return url


class Municipio(_Base):
    codigo_ibge: Annotated[StrictInt, Field(ge=1_000_000, le=9_999_999)]
    nome: Texto
    uf: UF
    grupo: Texto
    fontes: list[Fonte] = []


class Servico(_Base):
    subitem_lc116: Subitem
    descricao: Texto
    grupo: Texto | None = None


class ArquivoMunicipios(_Base):
    municipios: Annotated[list[Municipio], Field(min_length=1)]


class ArquivoServicos(_Base):
    servicos: Annotated[list[Servico], Field(min_length=1)]
