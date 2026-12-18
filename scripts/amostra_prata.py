"""T-26: sorteia exemplos prata de dados/treino.db e monta o Markdown para conferência à mão.

Para cada exemplo mostra o subitem, a resposta, o trecho citado inteiro e os outros trechos do
município que citam o número do subitem junto de um percentual, onde poderia estar uma alíquota
específica que o modelo não usou.

    .venv/Scripts/python scripts/amostra_prata.py [--n 50] [--semente 26] [--saida dados/relatorios/amostra-prata.md]
"""

import argparse
import json
import random
import re
import sqlite3
from pathlib import Path

from agents_iss.indice.busca import trechos_do_municipio

PERCENTUAL = re.compile(r"\d+(?:[.,]\d+)?\s*%|por\s+cento", re.I)


def principal() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--banco", type=Path, default=Path("dados") / "treino.db")
    p.add_argument("--n", type=int, default=50)
    p.add_argument("--semente", type=int, default=26)
    p.add_argument("--saida", type=Path, default=Path("dados") / "relatorios" / "amostra-prata.md")
    a = p.parse_args()
    con = sqlite3.connect(f"file:{a.banco}?mode=ro", uri=True)
    linhas = con.execute(
        "SELECT e.id, e.codigo_ibge, e.subitem_lc116, e.resposta, e.filtros, m.nome || '/' || m.uf, s.descricao "
        "FROM exemplo_treino e JOIN municipio m USING (codigo_ibge) JOIN servico s USING (subitem_lc116) "
        "WHERE e.origem = 'prata' ORDER BY e.id"
    ).fetchall()
    amostra = sorted(random.Random(a.semente).sample(linhas, a.n), key=lambda r: r[0])
    saida = [f"# Amostra de exemplos prata (T-26)\n\n{a.n} de {len(linhas)}, semente {a.semente}.\n"]
    for k, (eid, codigo, subitem, resposta, filtros, nome, descricao) in enumerate(amostra, 1):
        r = json.loads(resposta)
        trechos = trechos_do_municipio(con, codigo)
        tid = int(r["trecho_id"]) if r.get("trecho_id") else None
        citado = trechos.get(tid, (None, "(trecho fora do município)"))
        numero = re.compile(rf"(?<![\d.]){re.escape(subitem)}(?![\d])|(?<![\d.]){re.escape(subitem.replace('.', '.0', 1)) if len(subitem.split('.')[1]) == 1 else '$^'}(?![\d])")
        outros = [
            (i, rot, tx) for i, (rot, tx) in trechos.items()
            if i != tid and numero.search(tx) and PERCENTUAL.search(tx)
        ]  # fmt: skip
        saida.append(f"## {k}. {nome}, subitem {subitem} (exemplo {eid})\n")
        saida.append(f"**Serviço:** {descricao}\n")
        saida.append(
            f"**Resposta:** {r['aliquota_percentual']}% · {r['base_legal']} · trecho {tid} · confiança {r.get('confianca')}\n"
        )
        saida.append(f"**Filtros:** {filtros}\n")
        saida.append(f"**Evidência:** {r['evidencia']}\n")
        saida.append(f"**Trecho citado** [{tid}] `{citado[0]}`:\n\n> {citado[1]}\n")
        saida.append(f"**Outros trechos com o número do subitem e percentual:** {len(outros)}\n")
        for i, rot, tx in outros[:4]:
            m = numero.search(tx)
            ini = max(0, m.start() - 200)
            saida.append(f"- [{i}] `{rot}`: …{tx[ini : m.end() + 300]}…")
        saida.append("")
    a.saida.write_text("\n".join(saida), encoding="utf-8")
    print(f"{a.n} exemplos em {a.saida}")


if __name__ == "__main__":
    principal()
