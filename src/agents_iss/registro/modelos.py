"""Esquemas do Registro: o que será pesquisado."""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

UF = Literal[
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]  # fmt: skip

Texto = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
Subitem = Annotated[str, StringConstraints(strict=True, pattern=r"^[1-9][0-9]?\.[0-9]{2}$")]


def _url_web(url: str) -> str:
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.netloc:
        raise ValueError("a URL deve começar com http:// ou https:// e ter um domínio")
    return url


UrlWeb = Annotated[Texto, AfterValidator(_url_web)]


def _url_oficial(url: str) -> str:
    if not (urlsplit(url).hostname or "").endswith((".gov.br", ".leg.br")):
        raise ValueError("a página de partida deve ser de órgão público (.gov.br ou .leg.br)")
    return url


UrlOficial = Annotated[UrlWeb, AfterValidator(_url_oficial)]


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fonte(Base):
    tipo: Texto
    url: UrlWeb
    ativa: StrictBool = True
    # por que a fonte está desativada: a pendência que o relatório de cobertura mostra
    motivo: Texto | None = None

    @model_validator(mode="after")
    def _inativa_tem_motivo(self):
        if not self.ativa and not self.motivo:
            raise ValueError("fonte inativa precisa do campo motivo")
        return self


class Municipio(Base):
    codigo_ibge: Annotated[StrictInt, Field(ge=1_000_000, le=9_999_999)]
    nome: Texto
    uf: UF
    grupo: Texto
    # por onde o Investigador começa, quando a cidade foge do endereço padrão (IV18)
    paginas: list[UrlOficial] = []
    fontes: list[Fonte] = []


class Servico(Base):
    subitem_lc116: Subitem
    descricao: Texto
    grupo: Texto | None = None


class ArquivoMunicipios(Base):
    municipios: Annotated[list[Municipio], Field(min_length=1)]


class ArquivoServicos(Base):
    servicos: Annotated[list[Servico], Field(min_length=1)]
