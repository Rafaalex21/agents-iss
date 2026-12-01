"""C7 · Conciliador (RF-12, RN-01, RN-02).

Para cada par do Registro, compara a alíquota que o Agente achou na lei com a do cadastro nacional e grava
a situação e a prioridade na fila da tela. A tabela `conciliacao` é refeita inteira a cada rodada; as
decisões em `validacao` não são tocadas.

Ordem das regras, da primeira que vale:

1. o achado não tem evidência válida: SEM_EVIDENCIA;
2. algum código nacional do subitem tem alíquota que difere da lei em mais de 0,01 ponto: DIVERGE;
3. a alíquota da lei está abaixo de 2% ou acima de 5%: FORA_DA_FAIXA (alerta, nunca descarte);
4. nenhum código nacional do subitem tem alíquota: AUSENTE_NA_BASE;
5. CONFERE, e 10% deles, sorteados pelo hash do par, entram na fila.
"""

import hashlib
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .. import banco

TOLERANCIA = 0.01  # RN-01, em pontos percentuais
FAIXA = (2.0, 5.0)  # RN-02
AMOSTRA_CONFERE = 0.10
PRIORIDADE = {"DIVERGE": 1, "FORA_DA_FAIXA": 2, "AUSENTE_NA_BASE": 3, "SEM_EVIDENCIA": 4, "CONFERE": 5}
SITUACOES = tuple(PRIORIDADE)


class ErroConciliacao(Exception):
    pass


@dataclass
class Resumo:
    execucao_id: int
    situacoes: Counter = field(default_factory=Counter)
    na_fila: int = 0


def difere(a: float, b: float) -> bool:
    """RN-01. Arredonda a diferença para não cair na armadilha do ponto flutuante (2,08 − 2,07)."""
    return round(abs(a - b), 9) > TOLERANCIA


def classificar(lei: float | None, cadastro: list[float]) -> tuple[str, float | None]:
    """Situação do par e a alíquota do cadastro que vai para a tela: a mais distante da lei."""
    distante = max(cadastro, key=lambda n: (abs(n - lei), n)) if cadastro and lei is not None else None
    if lei is None:
        return "SEM_EVIDENCIA", (cadastro[0] if len(set(cadastro)) == 1 else None)
    if any(difere(lei, n) for n in cadastro):
        return "DIVERGE", distante
    if lei < FAIXA[0] or lei > FAIXA[1]:
        return "FORA_DA_FAIXA", distante
    if not cadastro:
        return "AUSENTE_NA_BASE", None
    return "CONFERE", distante


def _sorteio(codigo: int, subitem: str) -> str:
    return hashlib.sha256(f"{codigo}:{subitem}".encode()).hexdigest()


def _execucao(con, pedida: int | None) -> int:
    total = con.execute("SELECT (SELECT COUNT(*) FROM municipio) * (SELECT COUNT(*) FROM servico)").fetchone()[0]
    feitos = "(SELECT COUNT(*) FROM (SELECT DISTINCT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = e.id))"
    if pedida is None:
        linha = con.execute(f"SELECT e.id FROM execucao e WHERE {feitos} = ? ORDER BY e.id DESC LIMIT 1", (total,))
        linha = linha.fetchone()
        if linha is None:
            raise ErroConciliacao(
                f"nenhuma execução tem achado nos {total} pares; rode agents-iss extrair "
                "(ou escolha uma com --execucao)"
            )
        return linha[0]
    linha = con.execute(f"SELECT {feitos} FROM execucao e WHERE e.id = ?", (pedida,)).fetchone()
    if linha is None:
        raise ErroConciliacao(f"a execução {pedida} não existe")
    if linha[0] != total:
        raise ErroConciliacao(
            f"a execução {pedida} tem achado em {linha[0]} dos {total} pares; faltam {total - linha[0]}. "
            f"Complete com agents-iss extrair --continuar {pedida}"
        )
    return pedida


def conciliar(caminho: Path, execucao: int | None = None) -> Resumo:
    if not caminho.exists():
        raise ErroConciliacao(f"o banco {caminho.as_posix()} não existe; rode primeiro: agents-iss banco criar")
    with banco.conectar(caminho) as con:
        if not banco.esquema_atual(con):
            raise ErroConciliacao("o banco é de uma versão anterior; rode: agents-iss banco criar")
        if not con.execute("SELECT 1 FROM nfse_aliquota LIMIT 1").fetchone():
            raise ErroConciliacao("o extrato da NFS-e não está carregado; rode agents-iss nfse carregar")
        escolhida = _execucao(con, execucao)

        cadastro: dict[tuple[int, str], list[float]] = {}
        for codigo, subitem, aliquota in con.execute(
            "SELECT n.codigo_ibge, c.subitem_lc116, n.aliquota FROM nfse_aliquota n "
            "JOIN codigo_nacional c ON c.codigo = n.codigo_nacional WHERE n.aliquota IS NOT NULL"
        ):
            cadastro.setdefault((codigo, subitem), []).append(aliquota)

        # o achado mais recente do par na execução (um só, a não ser que alguém o tenha gravado à mão)
        achados = {
            (c, s): (i, aliquota if situacao == "com evidência" else None)
            for i, c, s, aliquota, situacao in con.execute(
                "SELECT id, codigo_ibge, subitem_lc116, aliquota, situacao FROM achado "
                "WHERE execucao_id = ? ORDER BY id",
                (escolhida,),
            )
        }
        linhas = []
        for par, (achado_id, lei) in sorted(achados.items()):
            situacao, nfse = classificar(lei, cadastro.get(par, []))
            linhas.append([*par, achado_id, lei, nfse, situacao, PRIORIDADE[situacao]])

        confere = sorted((l for l in linhas if l[5] == "CONFERE"), key=lambda l: _sorteio(l[0], l[1]))
        for l in confere[math.ceil(len(confere) * AMOSTRA_CONFERE) :]:
            l[6] = None  # fora da amostra: não entra na fila

        con.execute("DELETE FROM conciliacao")
        con.executemany(
            "INSERT INTO conciliacao (codigo_ibge, subitem_lc116, achado_id, aliquota_lei, aliquota_nfse, "
            "situacao, prioridade) VALUES (?, ?, ?, ?, ?, ?, ?)",
            linhas,
        )
    return Resumo(escolhida, Counter(l[5] for l in linhas), sum(1 for l in linhas if l[6] is not None))
