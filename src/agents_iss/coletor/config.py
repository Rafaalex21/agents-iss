"""Configuração do Coletor: config/coleta.yaml."""

from pathlib import Path
from typing import Annotated

from pydantic import Field

from ..registro import carga
from ..registro.modelos import Base

Positivo = Annotated[float, Field(gt=0)]


class ArquivoColeta(Base):
    intervalo_segundos: Positivo
    tempo_limite_segundos: Positivo = 60
    tamanho_maximo_mb: Annotated[int, Field(gt=0)] = 50


def carregar(pasta: Path) -> ArquivoColeta:
    return carga.ler(pasta / "coleta.yaml", ArquivoColeta)[0]
