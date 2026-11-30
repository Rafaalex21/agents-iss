"""Configuração da base nacional: config/nfse.yaml."""

from pathlib import Path

from ..registro import carga
from ..registro.modelos import Base, UrlWeb


class ArquivoNfse(Base):
    extrato: UrlWeb
    lista_servicos: UrlWeb
    api: UrlWeb = "https://adn.nfse.gov.br/parametrizacao"


def carregar(pasta: Path) -> ArquivoNfse:
    return carga.ler(pasta / "nfse.yaml", ArquivoNfse)[0]
