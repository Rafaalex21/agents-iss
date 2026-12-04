"""Comando de status (RF-18): grava no SPEC.md a situação de cada município e os indicadores.

Só altera as células `Situação` da tabela de municípios e `Valor` da tabela de indicadores.
"""

import os
import re
import sqlite3
from pathlib import Path

from . import banco

ETAPAS = ("A mapear", "Fontes mapeadas", "Coletado", "Extraído", "Conciliado", "Validado")

# Uma consulta por etapa, na ordem da esteira: os municípios que cumprem a condição dela.
_CONDICOES = (
    "SELECT codigo_ibge FROM fonte WHERE ativa = 1",
    # coletado: nenhuma fonte ativa cuja fotografia mais nova esteja sem trecho ou com pendência,
    # como a página de OCR que ficou para conferir
    """SELECT codigo_ibge FROM fonte WHERE ativa = 1
       EXCEPT
       SELECT f.codigo_ibge FROM fonte f WHERE f.ativa = 1 AND (
         NOT EXISTS (
           SELECT 1 FROM trecho t
           WHERE t.documento_id = (SELECT MAX(d.id) FROM documento d WHERE d.fonte_id = f.id))
         OR EXISTS (
           SELECT 1 FROM documento d
           WHERE d.id = (SELECT MAX(id) FROM documento WHERE fonte_id = f.id) AND d.pendencia IS NOT NULL))""",
    """SELECT codigo_ibge FROM achado GROUP BY codigo_ibge
       HAVING COUNT(DISTINCT subitem_lc116) = (SELECT COUNT(*) FROM servico)""",
    """SELECT codigo_ibge FROM conciliacao GROUP BY codigo_ibge
       HAVING COUNT(*) = (SELECT COUNT(*) FROM servico)""",
    # validado: nenhum par da fila sem decisão; vale a última, e adiar não decide
    """SELECT codigo_ibge FROM municipio
       EXCEPT
       SELECT c.codigo_ibge FROM conciliacao c WHERE c.prioridade IS NOT NULL AND COALESCE((
         SELECT v.decisao FROM validacao v
         WHERE v.codigo_ibge = c.codigo_ibge AND v.subitem_lc116 = c.subitem_lc116
         ORDER BY v.id DESC LIMIT 1), '') NOT IN ('confirmar', 'corrigir', 'rejeitar')""",
)

# Células distintas que cobriram todos os pares, com ou sem adaptador. A célula é modelo, quantização, nível e
# adaptador (S14): a mesma célula reconferida ou rodada com outra conferência conta uma vez.
_EXECUCOES = """
SELECT COUNT(*) FROM (
  SELECT DISTINCT e.modelo, e.quantizacao,
         CASE WHEN instr(e.tecnicas, ':') > 0 THEN substr(e.tecnicas, 1, instr(e.tecnicas, ':')) ELSE e.tecnicas END,
         COALESCE(e.adaptador_sha256, '') AS adaptador
  FROM execucao e
  WHERE (SELECT COUNT(*) FROM (
           SELECT DISTINCT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = e.id))
        = (SELECT COUNT(*) FROM municipio) * (SELECT COUNT(*) FROM servico)
) WHERE (adaptador <> '') = ?
"""


class ErroStatus(Exception):
    pass


def _um(con: sqlite3.Connection, sql: str, *args) -> int:
    return con.execute(sql, args).fetchone()[0]


def situacoes(con: sqlite3.Connection) -> dict[int, str]:
    """A etapa mais avançada de cada município. A esteira é cumulativa."""
    cumprem = [{c for (c,) in con.execute(sql)} for sql in _CONDICOES]
    resultado = {}
    for (codigo,) in con.execute("SELECT codigo_ibge FROM municipio"):
        etapa = 0
        while etapa < len(cumprem) and codigo in cumprem[etapa]:
            etapa += 1
        resultado[codigo] = ETAPAS[etapa]
    return resultado


def indicadores(con: sqlite3.Connection, por_municipio: dict[int, str]) -> dict[str, int]:
    coletado = ETAPAS.index("Coletado")
    tem_treino = _um(con, "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'exemplo_treino'")
    return {
        "Pares com alíquota nacional carregada ou ausência registrada": _um(
            con,
            # o par conta quando todos os códigos nacionais do subitem têm linha, com alíquota ou sem
            "SELECT COUNT(*) FROM municipio m, servico s "
            "WHERE EXISTS (SELECT 1 FROM codigo_nacional c WHERE c.subitem_lc116 = s.subitem_lc116) "
            "AND NOT EXISTS (SELECT 1 FROM codigo_nacional c WHERE c.subitem_lc116 = s.subitem_lc116 "
            "AND NOT EXISTS (SELECT 1 FROM nfse_aliquota n "
            "WHERE n.codigo_ibge = m.codigo_ibge AND n.codigo_nacional = c.codigo))",
        ),
        "Municípios com legislação coletada": sum(ETAPAS.index(s) >= coletado for s in por_municipio.values()),
        "Pares com achado e evidência válida": _um(
            con,
            "SELECT COUNT(*) FROM (SELECT DISTINCT a.codigo_ibge, a.subitem_lc116 FROM achado a "
            "JOIN trecho t ON t.id = a.trecho_id WHERE a.situacao = 'com evidência' "
            "AND a.aliquota IS NOT NULL AND a.evidencia <> '' "
            "AND instr(t.texto, a.evidencia) > 0)",
        ),
        "Pares com situação na conciliação": _um(con, "SELECT COUNT(*) FROM conciliacao"),
        # o gabarito: última decisão do par é confirmar ou corrigir
        "Pares validados na tela": _um(
            con,
            "SELECT COUNT(*) FROM validacao WHERE decisao IN ('confirmar', 'corrigir') AND id IN "
            "(SELECT MAX(id) FROM validacao GROUP BY codigo_ibge, subitem_lc116)",
        ),
        "Execuções da matriz de experimentos": _um(con, _EXECUCOES, 0),
        "Exemplos de treino prata aprovados nos filtros": _um(
            con, "SELECT COUNT(*) FROM exemplo_treino WHERE origem = 'prata'"
        )
        if tem_treino
        else 0,
        "Execuções do eixo de treino": _um(con, _EXECUCOES, 1),
    }


# ---------- reescrita do Markdown ----------

_PIPE = re.compile(r"(?<!\\)\|")


def _linhas_da_tabela(linhas: list[str], bloco: str) -> tuple[list[str], range]:
    """Cabeçalho e índices das linhas de dados da tabela marcada com `painel:<bloco>`."""
    marca = re.compile(rf"^<!--\s*painel:\s*{bloco}\s*-->\s*$")
    cercado = False
    for i, linha in enumerate(linhas):
        if linha.lstrip().startswith("```"):
            cercado = not cercado
        if cercado or not marca.match(linha):
            continue
        inicio = i + 1
        while inicio < len(linhas) and not linhas[inicio].strip():
            inicio += 1
        fim = inicio
        while fim < len(linhas) and linhas[fim].startswith("|"):
            fim += 1
        if fim - inicio < 2:
            raise ErroStatus(f"o bloco painel:{bloco} não é seguido de uma tabela")
        cabecalho = [c.strip() for c in _PIPE.split(linhas[inicio].strip())[1:-1]]
        return cabecalho, range(inicio + 2, fim)
    raise ErroStatus(f"o SPEC.md não tem o bloco painel:{bloco}")


def _atualizar_tabela(
    linhas: list[str], bloco: str, coluna_chave: str, coluna_valor: str, valores: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Troca a coluna de valor nas linhas conhecidas. Devolve mudanças e avisos."""
    cabecalho, dados = _linhas_da_tabela(linhas, bloco)
    try:
        chave, valor = cabecalho.index(coluna_chave), cabecalho.index(coluna_valor)
    except ValueError:
        raise ErroStatus(f"a tabela painel:{bloco} precisa das colunas {coluna_chave} e {coluna_valor}") from None

    mudancas, avisos, vistos = [], [], set()
    for i in dados:
        partes = _PIPE.split(linhas[i])
        celulas = len(partes) - 2
        if celulas <= max(chave, valor):
            avisos.append(f"linha {i + 1} do SPEC.md incompleta: preservada")
            continue
        nome = partes[chave + 1].strip()
        if nome not in valores:
            avisos.append(f"{coluna_chave} {nome!r} está no SPEC.md, mas o banco não o conhece: preservado")
            continue
        vistos.add(nome)
        antes = partes[valor + 1].strip()
        if antes != valores[nome]:
            partes[valor + 1] = f" {valores[nome]} "
            linhas[i] = "|".join(partes)
            mudancas.append(f"{nome}: {antes} -> {valores[nome]}")
    avisos += [
        f"{coluna_chave} {nome!r} está no banco, mas não na tabela painel:{bloco}"
        for nome in valores
        if nome not in vistos
    ]
    return mudancas, avisos


def atualizar(spec: Path, caminho_banco: Path) -> tuple[list[str], list[str]]:
    """Regrava o SPEC.md a partir do banco. Devolve (mudanças, avisos)."""
    if not caminho_banco.is_file():
        raise ErroStatus(f"o banco {caminho_banco} não existe; rode primeiro: agents-iss banco criar")
    try:
        # newline="" preserva o fim de linha do arquivo, seja LF ou CRLF
        with spec.open(encoding="utf-8", newline="") as arquivo:
            original = arquivo.read()
    except (OSError, UnicodeDecodeError) as e:
        raise ErroStatus(f"não foi possível ler {spec}: {e}") from None

    try:
        with banco.conectar(caminho_banco) as con:
            por_municipio = situacoes(con)
            numeros = indicadores(con, por_municipio)
            linhas = original.split("\n")
            mudancas_m, avisos_m = _atualizar_tabela(
                linhas, "municipios", "IBGE", "Situação", {str(c): s for c, s in por_municipio.items()}
            )
            mudancas_i, avisos_i = _atualizar_tabela(
                linhas,
                "indicadores",
                "Indicador",
                "Valor",
                {nome: f"{n:,}".replace(",", ".") for nome, n in numeros.items()},
            )
            novo = "\n".join(linhas)
            if novo != original:
                _gravar(spec, novo)
            con.executemany(
                "UPDATE municipio SET situacao = ? WHERE codigo_ibge = ?",
                [(s, c) for c, s in por_municipio.items()],
            )
    except sqlite3.Error as e:
        raise ErroStatus(f"erro no banco {caminho_banco}: {e}") from None
    return mudancas_m + mudancas_i, avisos_m + avisos_i


def _gravar(spec: Path, texto: str) -> None:
    """Troca o arquivo de uma vez, para uma interrupção não o deixar pela metade."""
    provisorio = spec.with_name(spec.name + ".tmp")
    try:
        provisorio.write_text(texto, encoding="utf-8", newline="")
        os.replace(provisorio, spec)
    except OSError as e:
        provisorio.unlink(missing_ok=True)
        raise ErroStatus(f"não foi possível gravar {spec}: {e}") from None
