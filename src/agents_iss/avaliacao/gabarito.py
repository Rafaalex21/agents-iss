"""Gabarito prata (D-27, T-20): a alíquota de referência de cada par, que mede o Agente na F5.

Para cada par de município com lei coletada:

1. a última decisão da tela, se for confirmar ou corrigir;
2. senão, a conferência na lei feita pelo agente de desenvolvimento (`config/gabarito.yaml`); alíquota vazia
   tira o par do gabarito;
3. senão, a alíquota do cadastro nacional, se todos os códigos nacionais do subitem têm a mesma.

Par em DIVERGE na conciliação mais recente sem conferência nem decisão fica fora e aparece no resumo. A tabela
`gabarito` é refeita inteira a cada rodada.
"""

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from .. import banco
from ..registro import carga
from ..registro.modelos import Base

Subitem = Annotated[str, StringConstraints(strict=True, pattern=r"^[1-9][0-9]?\.[0-9]{2}$")]


class ErroGabarito(Exception):
    pass


class Conferencia(Base):
    codigo_ibge: int
    subitem: Subitem
    aliquota: float | None = Field(gt=0)
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    base_legal: str | None = None

    @field_validator("aliquota")
    @classmethod
    def _ate_cem(cls, valor: float | None) -> float | None:
        if valor is not None and valor > 100:
            raise ValueError("a alíquota vai até 100, em pontos percentuais")
        return valor


class ArquivoGabarito(Base):
    conferencias: list[Conferencia]


@dataclass
class Resumo:
    origens: dict[str, int] = field(default_factory=lambda: {"cadastro": 0, "conferência": 0, "tela": 0})
    sem_lei: int = 0
    codigos_divergentes: int = 0
    excluidos: int = 0
    pendentes: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.origens.values())


def ler(caminho: Path) -> list[Conferencia]:
    if not caminho.exists():
        return []
    return list(carga.ler(caminho, ArquivoGabarito)[0].conferencias)


def _conferencias(caminho: Path, con: sqlite3.Connection, com_lei: set[int]) -> dict[tuple, Conferencia]:
    if not caminho.exists():
        return {}
    arquivo, doc = carga.ler(caminho, ArquivoGabarito)
    municipios = {c for (c,) in con.execute("SELECT codigo_ibge FROM municipio")}
    servicos = {s for (s,) in con.execute("SELECT subitem_lc116 FROM servico")}
    problemas, vistos = [], {}
    for i, c in enumerate(arquivo.conferencias):
        if c.codigo_ibge not in municipios:
            problemas.append(doc.problema(f"município {c.codigo_ibge} fora do Registro", "conferencias", i, "codigo_ibge"))
        elif c.codigo_ibge not in com_lei:
            problemas.append(
                doc.problema(f"município {c.codigo_ibge} sem lei coletada", "conferencias", i, "codigo_ibge")
            )
        if c.subitem not in servicos:
            problemas.append(doc.problema(f"subitem {c.subitem} fora do Registro", "conferencias", i, "subitem"))
        par = (c.codigo_ibge, c.subitem)
        if par in vistos:
            problemas.append(
                doc.problema(f"par repetido; já aparece no item {vistos[par]}", "conferencias", i, "subitem")
            )
        vistos.setdefault(par, i)
    if problemas:
        raise carga.ErroRegistro(problemas)
    return {(c.codigo_ibge, c.subitem): c for c in arquivo.conferencias}


def gerar(caminho_banco: Path, caminho_conferencias: Path) -> Resumo:
    if not caminho_banco.exists():
        raise ErroGabarito(f"o banco {caminho_banco.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    with banco.conectar(caminho_banco) as con:
        if not banco.esquema_atual(con):
            raise ErroGabarito("o banco é de uma versão anterior; rode: agents-iss banco criar")
        if con.execute("SELECT COUNT(*) FROM nfse_aliquota").fetchone()[0] == 0:
            raise ErroGabarito("o extrato da NFS-e não foi carregado; rode: agents-iss nfse carregar")
        com_lei = {
            c
            for (c,) in con.execute(
                "SELECT DISTINCT f.codigo_ibge FROM fonte f "
                "JOIN trecho t ON t.documento_id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) "
                "WHERE f.ativa = 1"
            )
        }
        conferidos = _conferencias(caminho_conferencias, con, com_lei)
        # a última decisão de cada par (adiar não decide); só confirmar e corrigir dão alíquota
        tela = {
            (c, s): (decisao, aliquota)
            for c, s, decisao, aliquota in con.execute(
                "SELECT codigo_ibge, subitem_lc116, decisao, aliquota_final FROM validacao WHERE id IN "
                "(SELECT MAX(id) FROM validacao WHERE decisao <> 'adiar' GROUP BY codigo_ibge, subitem_lc116)"
            )
        }
        cadastro: dict[tuple, set] = {}
        for c, s, aliquota in con.execute(
            "SELECT m.codigo_ibge, k.subitem_lc116, n.aliquota FROM municipio m "
            "JOIN codigo_nacional k "
            "LEFT JOIN nfse_aliquota n ON n.codigo_ibge = m.codigo_ibge AND n.codigo_nacional = k.codigo"
        ):
            cadastro.setdefault((c, s), set()).add(aliquota)
        diverge = {
            (c, s) for c, s in con.execute("SELECT codigo_ibge, subitem_lc116 FROM conciliacao WHERE situacao = 'DIVERGE'")
        }
        nomes = dict(con.execute("SELECT codigo_ibge, nome FROM municipio"))

        resumo, linhas = Resumo(), []
        pares = con.execute(
            "SELECT m.codigo_ibge, s.subitem_lc116 FROM municipio m, servico s ORDER BY m.nome, s.subitem_lc116"
        ).fetchall()
        for par in pares:
            if par[0] not in com_lei:
                resumo.sem_lei += 1
                continue
            decisao, aliquota = tela.get(par, (None, None))
            if decisao in ("confirmar", "corrigir") and aliquota is not None:
                linhas.append((*par, aliquota, "tela", None))
                continue
            if par in conferidos:
                conferencia = conferidos[par]
                if conferencia.aliquota is None:
                    resumo.excluidos += 1
                else:
                    linhas.append((*par, conferencia.aliquota, "conferência", conferencia.motivo))
                continue
            if par in diverge:
                resumo.pendentes.append(f"{nomes[par[0]]} {par[1]}")
                continue
            valores = cadastro.get(par, set())
            if len(valores) != 1 or None in valores:
                resumo.codigos_divergentes += 1
                continue
            linhas.append((*par, valores.pop(), "cadastro", None))

        con.execute("DELETE FROM gabarito")
        con.executemany(
            "INSERT INTO gabarito (codigo_ibge, subitem_lc116, aliquota, origem, motivo) VALUES (?, ?, ?, ?, ?)", linhas
        )
    for linha in linhas:
        resumo.origens[linha[3]] += 1
    return resumo
