"""Rótulos prata e exemplos de abstenção a partir de uma execução do Bonsai no nível 4 (T-25, RF-19, RF-20).

Modos de falha P01 a P12 em testes/MODOS_DE_FALHA.md.
"""

import json
import random
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .. import banco
from ..agente import extrator
from ..agente.regra_geral import regras_gerais, tem_percentual
from ..conciliador.conciliar import TOLERANCIA
from ..indice import busca

SEMENTE = 25
NEGATIVOS_POR_PRATA = 0.25  # P08: no máximo 1 negativo para cada 4 prata
MIN_CANDIDATOS_NEGATIVO = 2
MIN_VOTOS = 2

TABELA = """
CREATE TABLE IF NOT EXISTS exemplo_treino (
  id            INTEGER PRIMARY KEY,
  codigo_ibge   INTEGER NOT NULL REFERENCES municipio,
  subitem_lc116 TEXT NOT NULL REFERENCES servico,
  origem        TEXT NOT NULL CHECK (origem IN ('prata', 'negativo')),
  prompt        TEXT NOT NULL,
  resposta      TEXT NOT NULL,
  filtros       TEXT NOT NULL,
  execucao_id   INTEGER NOT NULL REFERENCES execucao(id)
);
"""

_PLACAR = re.compile(r"^votos (\d+(?:\.\d+)?): (\d+)$")
_ALIQUOTA = re.compile(r"al[íi]quota", re.I)
_DEMAIS = re.compile(r"\bdemais\s+(?:servi[çc]os|atividades|itens|subitens)\b", re.I)

ABSTENCAO = {
    "encontrou": False,
    "aliquota_percentual": None,
    "base_legal": None,
    "vigencia_inicio": None,
    "evidencia": None,
    "trecho_id": None,
    "confianca": "alta",
    "observacao": None,
}


class ErroRotulos(Exception):
    pass


@dataclass
class Resumo:
    execucao: int
    pares: int = 0
    prata: int = 0
    negativos: int = 0
    recusas: dict[str, int] = field(default_factory=dict)

    def recusar(self, motivo: str) -> None:
        self.recusas[motivo] = self.recusas.get(motivo, 0) + 1


def _conferir_execucao(con: sqlite3.Connection, execucao: int) -> None:
    """P01: só a execução do nível 4 que cobre todos os pares do banco."""
    linha = con.execute("SELECT tecnicas FROM execucao WHERE id = ?", (execucao,)).fetchone()
    if linha is None:
        raise ErroRotulos(f"execução {execucao} não existe")
    if not linha[0].startswith("nível 4:"):
        raise ErroRotulos(f"execução {execucao} não é do nível 4 ({linha[0].split(':')[0]})")
    pares = set(con.execute("SELECT m.codigo_ibge, s.subitem_lc116 FROM municipio m, servico s"))
    feitos = set(con.execute("SELECT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = ?", (execucao,)))
    if faltam := len(pares - feitos):
        raise ErroRotulos(f"execução {execucao} não terminou: faltam {faltam} pares; retome com extrair --continuar")


def placar_unanime(motivo: str | None) -> tuple[float, int] | None:
    """P03: a alíquota e os votos quando todas as amostras válidas deram a mesma, com ao menos 2 votos."""
    achado = _PLACAR.match(motivo or "")
    if achado is None or int(achado.group(2)) < MIN_VOTOS:
        return None
    return float(achado.group(1)), int(achado.group(2))


def aliquota_do_extrato(con: sqlite3.Connection, codigo: int, subitem: str) -> tuple[float | None, list[str]]:
    """P04: a alíquota única de todos os códigos nacionais do subitem, ou None com o motivo nos códigos."""
    codigos = [c for (c,) in con.execute(
        "SELECT codigo FROM codigo_nacional WHERE subitem_lc116 = ? ORDER BY codigo", (subitem,)
    )]  # fmt: skip
    valores = set()
    for c in codigos:
        linhas = [a for (a,) in con.execute(
            "SELECT aliquota FROM nfse_aliquota WHERE codigo_ibge = ? AND codigo_nacional = ?", (codigo, c)
        )]  # fmt: skip
        if not linhas or any(a is None for a in linhas):
            return None, codigos
        valores.update(round(a, 4) for a in linhas)
    if len(valores) != 1:
        return None, codigos
    return valores.pop(), codigos


def _candidatos(con: sqlite3.Connection, ids: str) -> list[busca.Candidato]:
    return extrator._candidatos_gravados(con, ids)


def _arriscado(c: busca.Candidato, subitem: str) -> str | None:
    """P07: o que, num candidato, pode levar a uma alíquota."""
    texto = c.texto
    if tem_percentual(texto):
        return "percentual"
    if _ALIQUOTA.search(texto) or _ALIQUOTA.search(c.rotulo or ""):
        return "alíquota"
    if regras_gerais(texto) or _DEMAIS.search(texto):
        return "regra geral"
    if re.search(rf"(?<![\d.]){re.escape(subitem)}(?![\d])", texto):
        return "número do subitem"
    return None


def _json(dados) -> str:
    return json.dumps(dados, ensure_ascii=False)


def rotular(caminho: Path, execucao: int, excluir: set[int], jsonl: Path | None = None) -> Resumo:
    resumo = Resumo(execucao)
    with banco.conectar(caminho) as con:
        _conferir_execucao(con, execucao)
        if dos30 := sorted(excluir & {c for (c,) in con.execute("SELECT codigo_ibge FROM municipio")}):
            raise ErroRotulos(f"o banco tem municípios do Registro principal (RF-19): {', '.join(map(str, dos30))}")
        nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
        descricoes = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
        achados = con.execute(
            "SELECT codigo_ibge, subitem_lc116, aliquota, evidencia, trecho_id, situacao, motivo, resposta, candidatos "
            "FROM achado WHERE execucao_id = ? ORDER BY codigo_ibge, subitem_lc116, id",
            (execucao,),
        ).fetchall()

        exemplos, sem_prata = [], []
        for codigo, subitem, aliquota, evidencia, trecho_id, situacao, motivo, bruta, ids in achados:
            resumo.pares += 1
            candidatos = _candidatos(con, ids)
            if situacao != "com evidência" or not evidencia or trecho_id is None:  # P02
                resumo.recusar("sem evidência conferida")
                sem_prata.append((codigo, subitem, candidatos))
                continue
            placar = placar_unanime(motivo)
            if placar is None:  # P03
                resumo.recusar("amostras sem concordância")
                continue
            do_extrato, codigos = aliquota_do_extrato(con, codigo, subitem)
            if do_extrato is None:  # P04
                resumo.recusar("extrato sem alíquota única")
                continue
            if aliquota is None or round(abs(aliquota - do_extrato), 9) > TOLERANCIA:
                resumo.recusar("alíquota diferente do extrato")
                continue
            dados = extrator.ler_resposta(bruta, False)
            if isinstance(dados, extrator.Conferencia):
                resumo.recusar("resposta gravada fora do esquema")
                continue
            dados = {**dados, "evidencia": evidencia, "trecho_id": str(trecho_id)}  # P05
            if extrator.fora_do_esquema(dados):
                resumo.recusar("evidência da lei maior que o esquema")
                continue
            exemplos.append((
                codigo, subitem, "prata", extrator.mensagens(nomes[codigo], subitem, descricoes[subitem], candidatos),
                dados, {"votos": placar[1], "aliquota_extrato": do_extrato, "codigos_nacionais": codigos},
            ))  # fmt: skip

        # P07, P08: abstenção montada com os candidatos sem nada que leve a uma alíquota
        sorteio = random.Random(SEMENTE)
        sorteio.shuffle(sem_prata)
        limite = int(len(exemplos) * NEGATIVOS_POR_PRATA)
        negativos = 0
        for codigo, subitem, candidatos in sem_prata:
            if negativos >= limite:
                break
            removidos = {c.trecho_id: m for c in candidatos if (m := _arriscado(c, subitem))}
            restantes = [c for c in candidatos if c.trecho_id not in removidos]
            if len(restantes) < MIN_CANDIDATOS_NEGATIVO:
                continue
            exemplos.append((
                codigo, subitem, "negativo",
                extrator.mensagens(nomes[codigo], subitem, descricoes[subitem], restantes),
                dict(ABSTENCAO), {"removidos": removidos, "restantes": [c.trecho_id for c in restantes]},
            ))  # fmt: skip
            negativos += 1

        # P11: refeita inteira na mesma transação
        con.execute(TABELA)  # executescript confirmaria a transação antes da hora
        con.execute("DELETE FROM exemplo_treino")
        con.executemany(
            "INSERT INTO exemplo_treino (codigo_ibge, subitem_lc116, origem, prompt, resposta, filtros, execucao_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(c, s, o, _json(p), _json(r), _json(f), execucao) for c, s, o, p, r, f in exemplos],
        )
    resumo.prata = sum(e[2] == "prata" for e in exemplos)
    resumo.negativos = negativos
    if jsonl is not None:
        jsonl.parent.mkdir(parents=True, exist_ok=True)
        provisorio = jsonl.with_suffix(".tmp")
        with provisorio.open("w", encoding="utf-8", newline="\n") as f:
            for c, s, o, p, r, _ in exemplos:
                f.write(_json({"codigo_ibge": c, "subitem": s, "origem": o,
                               "messages": [*p, {"role": "assistant", "content": _json(r)}]}) + "\n")
        provisorio.replace(jsonl)
    return resumo
