"""Leitura do extrato de alíquotas: leiaute, perfil e linhas de interesse (RF-10).

O texto tem centenas de megabytes: é lido linha a linha, direto do ZIP.
Qualquer desvio do leiaute esperado interrompe a leitura.
"""

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import ErroNfse

_MEMBRO = re.compile(r"aliquotas-municipios-(\d{8})\.txt")
_SERVICO = r"\d{2}\.\d{2}\.\d{2}\.\d{3}"
_DATA = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"

# (nome, formato, descrição do tipo)
COLUNAS = (
    ("codigo_ibge", r"\d{7}", "inteiro de 7 dígitos"),
    ("uf", r"[A-Z]{2}", "sigla de 2 letras"),
    ("nome_municipio", r"[^;]+", "texto"),
    ("codigo_servico", _SERVICO, "código NN.NN.NN.NNN"),
    ("incidencia", _SERVICO, "código NN.NN.NN.NNN"),
    ("aliquota", r"(?:\d{1,2}(?:,\d+)?|100(?:,0+)?)?", "percentual com vírgula decimal, ou vazio"),
    ("dt_ini", _DATA, "data e hora ISO"),
    ("dt_fim", f"(?:{_DATA})?", "data e hora ISO, ou vazio"),
)
CABECALHO = ";".join(nome for nome, _, _ in COLUNAS)
_LINHA = re.compile(";".join(f"({formato})" for _, formato, _ in COLUNAS))
UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()


@dataclass(frozen=True)
class Linha:
    codigo_ibge: int
    codigo_servico: str
    aliquota: float | None
    inicio: str  # AAAA-MM-DD
    fim: str  # AAAA-MM-DD, ou vazio


@dataclass
class Perfil:
    arquivo: str
    membro: str
    data_extrato: str
    linhas: int = 0
    vazios: Counter = field(default_factory=Counter)
    linhas_por_uf: Counter = field(default_factory=Counter)
    municipios_por_uf: dict[str, set[str]] = field(default_factory=dict)
    aliquotas: Counter = field(default_factory=Counter)

    @property
    def municipios(self) -> int:
        return sum(map(len, self.municipios_por_uf.values()))


def _leiaute(mensagem: str) -> ErroNfse:
    return ErroNfse(f"o leiaute do extrato mudou: {mensagem}")


def _explicar(numero: int, texto: str) -> ErroNfse:
    campos = texto.split(";")
    if len(campos) != len(COLUNAS):
        return _leiaute(f"linha {numero} com {len(campos)} campos; o esperado são {len(COLUNAS)}")
    for valor, (nome, formato, tipo) in zip(campos, COLUNAS):
        if not re.fullmatch(formato, valor):
            return _leiaute(f"linha {numero}, coluna {nome}: {valor!r} não é {tipo}")
    return _leiaute(f"linha {numero} fora do formato")


def ler(arquivo: Path, interesse: frozenset[int] = frozenset()) -> tuple[Perfil, list[Linha]]:
    """Confere o leiaute do arquivo inteiro. Devolve o perfil e as linhas dos municípios de interesse."""
    try:
        with zipfile.ZipFile(arquivo) as pacote:
            textos = [n for n in pacote.namelist() if n.lower().endswith(".txt")]
            nome = _MEMBRO.fullmatch(textos[0]) if len(textos) == 1 else None
            if nome is None:
                raise _leiaute(
                    f"esperado um único arquivo aliquotas-municipios-AAAAMMDD.txt no ZIP; há {textos or 'nenhum'}"
                )
            data_extrato = datetime.strptime(nome.group(1), "%Y%m%d").date().isoformat()
            with pacote.open(textos[0]) as bruto:
                return _percorrer(
                    io.TextIOWrapper(bruto, encoding="utf-8-sig"),
                    Perfil(arquivo.name, textos[0], data_extrato),
                    interesse,
                )
    except UnicodeDecodeError:
        raise ErroNfse(f"o texto do extrato {arquivo.name} não está em UTF-8") from None
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        raise ErroNfse(f"não foi possível ler o extrato {arquivo.as_posix()}: {e}") from None


def _percorrer(texto: io.TextIOBase, perfil: Perfil, interesse: frozenset[int]) -> tuple[Perfil, list[Linha]]:
    cabecalho = texto.readline().rstrip("\n")
    if cabecalho != CABECALHO:
        raise _leiaute(f"cabeçalho lido {cabecalho!r}; o esperado é {CABECALHO!r}")

    datas: dict[str, str] = {"": ""}  # são poucas datas distintas: cada uma é conferida uma vez
    alvo = {str(c) for c in interesse}
    escolhidas = []
    for numero, bruta in enumerate(texto, start=2):
        linha = bruta.rstrip("\n")
        achado = _LINHA.fullmatch(linha)
        if achado is None:
            raise _explicar(numero, linha)
        codigo, uf, _, servico, _, aliquota, inicio, fim = achado.groups()
        for coluna, valor in (("dt_ini", inicio), ("dt_fim", fim)):
            if valor not in datas:
                try:
                    datas[valor] = datetime.fromisoformat(valor).date().isoformat()
                except ValueError:
                    raise _leiaute(f"linha {numero}, coluna {coluna}: {valor!r} não é uma data") from None

        perfil.linhas += 1
        perfil.linhas_por_uf[uf] += 1
        perfil.municipios_por_uf.setdefault(uf, set()).add(codigo)
        perfil.aliquotas[aliquota] += 1
        if not aliquota:
            perfil.vazios["aliquota"] += 1
        if not fim:
            perfil.vazios["dt_fim"] += 1
        if codigo in alvo:
            valor = float(aliquota.replace(",", ".")) if aliquota else None
            escolhidas.append(Linha(int(codigo), servico, valor, datas[inicio], datas[fim]))

    if not perfil.linhas:
        raise _leiaute("o arquivo não tem nenhuma linha de dados")
    return perfil, escolhidas


def relatorio(perfil: Perfil, sha256: str) -> str:
    """Perfil em Markdown: colunas, tipos, contagem por UF e valores de alíquota."""
    milhar = lambda n: f"{n:,}".replace(",", ".")
    saida = [
        "# Perfil do extrato de alíquotas",
        "",
        f"- Arquivo: `{perfil.arquivo}`",
        f"- SHA-256: `{sha256}`",
        f"- Texto lido: `{perfil.membro}`",
        f"- Data do extrato: {perfil.data_extrato}",
        f"- Linhas de dados: {milhar(perfil.linhas)}",
        f"- Municípios: {milhar(perfil.municipios)}",
        "- Codificação UTF-8; separador `;`; uma linha de cabeçalho",
        "",
        "## Colunas",
        "",
        "| Coluna | Tipo | Preenchidos | Vazios |",
        "|--------|------|-------------|--------|",
    ]
    saida += [
        f"| {nome} | {tipo} | {milhar(perfil.linhas - perfil.vazios[nome])} | {milhar(perfil.vazios[nome])} |"
        for nome, _, tipo in COLUNAS
    ]
    saida += ["", "## Contagem por UF", "", "| UF | Linhas | Municípios |", "|----|--------|------------|"]
    saida += [
        f"| {uf} | {milhar(perfil.linhas_por_uf[uf])} | {milhar(len(perfil.municipios_por_uf[uf]))} |"
        for uf in sorted(perfil.linhas_por_uf)
    ]
    ausentes = [uf for uf in UFS if uf not in perfil.linhas_por_uf]
    saida += ["", f"Sem nenhuma linha: {', '.join(ausentes) if ausentes else 'nenhuma UF'}."]
    saida += ["", "## Valores de alíquota", "", "| Alíquota (%) | Linhas |", "|--------------|--------|"]
    saida += [f"| {valor or '(vazio)'} | {milhar(n)} |" for valor, n in perfil.aliquotas.most_common()]
    return "\n".join(saida) + "\n"
