"""Carga de nfse_aliquota e dos códigos nacionais (T-08).

Para cada município do Registro e cada código nacional dos serviços pesquisados, grava a alíquota
vigente na data do extrato ou, se não houver, uma linha com alíquota vazia: a ausência registrada.
A cada carga a tabela é substituída.
"""

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .. import banco
from . import ErroNfse, extrato, lista


@dataclass
class Resultado:
    perfil: extrato.Perfil
    municipios: int
    codigos: int
    com_aliquota: int = 0
    ausencias: int = 0
    fora_do_extrato: list[str] = field(default_factory=list)
    sem_vigente: list[str] = field(default_factory=list)
    parciais: list[tuple[str, int]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def linhas(self) -> int:
        return self.com_aliquota + self.ausencias


def _ler_registro(caminho: Path) -> tuple[dict[int, str], set[str]]:
    """Municípios e subitens do banco, que precisa existir com o esquema atual."""
    if not caminho.is_file():
        raise ErroNfse(f"o banco {caminho.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    try:
        with banco.conectar(caminho) as con:
            if not banco.esquema_atual(con):
                raise ErroNfse("o banco é de uma versão anterior; rode: agents-iss banco criar")
            municipios = {c: f"{n}/{uf}" for c, n, uf in con.execute("SELECT codigo_ibge, nome, uf FROM municipio")}
            subitens = {s for (s,) in con.execute("SELECT subitem_lc116 FROM servico")}
    except sqlite3.Error as e:
        raise ErroNfse(f"erro no banco {caminho.as_posix()}: {e}") from None
    return municipios, subitens


def carregar(caminho_banco: Path, arquivo_extrato: Path, sha256: str, arquivo_lista: Path) -> Resultado:
    municipios, subitens = _ler_registro(caminho_banco)

    codigos = {c.codigo: c for c in lista.ler(arquivo_lista) if c.subitem in subitens}
    faltam = sorted(subitens - {c.subitem for c in codigos.values()})
    if faltam:
        raise ErroNfse(f"a lista de serviços não tem código para o subitem {', '.join(faltam)}")

    perfil, linhas = extrato.ler(arquivo_extrato, frozenset(municipios))
    referencia = perfil.data_extrato
    resultado = Resultado(perfil, len(municipios), len(codigos))

    vigentes: dict[tuple[int, str], dict[str, extrato.Linha]] = defaultdict(dict)
    presentes = set()
    ignorados: set[str] = set()
    for linha in linhas:
        presentes.add(linha.codigo_ibge)
        codigo, complemento = linha.codigo_servico[:8], linha.codigo_servico[9:]
        subitem = f"{int(codigo[:2])}.{codigo[3:5]}"
        if subitem not in subitens:
            continue
        if codigo not in codigos:
            ignorados.add(f"código {codigo} do extrato não está na lista oficial: não carregado")
            continue
        if complemento != "000":
            ignorados.add(f"código {linha.codigo_servico} tem complemento municipal: não carregado")
            continue
        if not (linha.inicio <= referencia and (not linha.fim or linha.fim >= referencia)):
            continue
        do_codigo = vigentes[linha.codigo_ibge, codigo]
        outra = do_codigo.setdefault(linha.inicio, linha)
        if outra != linha:
            raise ErroNfse(
                f"o extrato traz duas linhas vigentes diferentes para o município {linha.codigo_ibge}, "
                f"código {codigo}, início {linha.inicio}"
            )
    resultado.avisos = sorted(ignorados)

    registros = []
    origem = f"extrato:{sha256}"
    for ibge, nome in sorted(municipios.items(), key=lambda m: m[1]):
        sem = 0
        for codigo in sorted(codigos):
            atuais = vigentes.get((ibge, codigo), {})
            if len(atuais) > 1:
                resultado.avisos.append(f"{nome}, código {codigo}: {len(atuais)} alíquotas vigentes; todas carregadas")
            for linha in atuais.values():
                registros.append((ibge, codigo, linha.aliquota, linha.inicio, linha.fim, referencia, origem))
            if not atuais:
                registros.append((ibge, codigo, None, "", "", referencia, origem))
            if not any(l.aliquota is not None for l in atuais.values()):
                sem += 1
        if ibge not in presentes:
            resultado.fora_do_extrato.append(nome)
        elif sem == len(codigos):
            resultado.sem_vigente.append(nome)
        elif sem:
            resultado.parciais.append((nome, sem))
    resultado.com_aliquota = sum(r[2] is not None for r in registros)
    resultado.ausencias = len(registros) - resultado.com_aliquota

    try:
        with banco.conectar(caminho_banco) as con:
            con.execute("DELETE FROM codigo_nacional")
            con.executemany(
                "INSERT INTO codigo_nacional (codigo, subitem_lc116, descricao) VALUES (?, ?, ?)",
                [(c.codigo, c.subitem, c.descricao) for c in codigos.values()],
            )
            con.execute("DELETE FROM nfse_aliquota")
            con.executemany("INSERT INTO nfse_aliquota VALUES (?, ?, ?, ?, ?, ?, ?)", registros)
    except sqlite3.Error as e:
        raise ErroNfse(f"erro no banco {caminho_banco.as_posix()}: {e}") from None
    return resultado


def resumo(r: Resultado) -> list[str]:
    saida = [
        f"nfse_aliquota: {r.linhas} linhas para {r.municipios} municípios e {r.codigos} códigos nacionais "
        f"({r.com_aliquota} com alíquota vigente em {r.perfil.data_extrato}, {r.ausencias} sem)."
    ]
    if r.fora_do_extrato:
        saida.append(f"Fora do extrato ({len(r.fora_do_extrato)}): {', '.join(r.fora_do_extrato)}.")
    if r.sem_vigente:
        saida.append(
            f"Sem alíquota vigente em nenhum código, embora estejam no extrato ({len(r.sem_vigente)}): "
            f"{', '.join(r.sem_vigente)}."
        )
    if r.parciais:
        partes = ", ".join(f"{nome} ({n} de {r.codigos})" for nome, n in r.parciais)
        saida.append(f"Códigos sem alíquota em municípios com as demais: {partes}.")
    return saida
