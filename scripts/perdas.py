"""Onde o modelo perde pares do gabarito: abstenções e recusas por evidência sem a alíquota.

Uso: python scripts/perdas.py EXECUCAO SAIDA.json. Lê dados/agents_iss.db só para leitura e não chama modelo.
Classifica os "não encontrou" pelo que o modelo recebeu e mede as recusas `evidência não contém a alíquota`.
Resultados em RESULTADOS.md.
"""

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
from agents_iss.agente.extrator import contem_aliquota  # noqa: E402

BANCO = (RAIZ / "dados" / "agents_iss.db").as_posix()
EXEC = int(sys.argv[1])
SAIDA = sys.argv[2]
con = sqlite3.connect(f"file:{BANCO}?mode=ro", uri=True)
texto_de = {i: (r, t) for i, r, t in con.execute("SELECT id, rotulo, texto FROM trecho")}
gab = {(c, s): (a, o) for c, s, a, o in con.execute("SELECT codigo_ibge, subitem_lc116, aliquota, origem FROM gabarito")}
desc = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
nome = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
# trechos que alguma execução aceitou como evidência da alíquota certa
certos = {}
for c, s, a, t in con.execute(
    "SELECT codigo_ibge, subitem_lc116, aliquota, trecho_id FROM achado WHERE situacao='com evidência' AND trecho_id IS NOT NULL"
):
    if (c, s) in gab and a is not None and abs(a - gab[(c, s)][0]) <= 0.01:
        certos.setdefault((c, s), set()).add(t)

REGRA = re.compile(r"demais\s+(servi|atividade|itens|casos)|n[aã]o\s+(especificad|previst|constante)|qualquer\s+outr", re.I)


def menciona(texto, subitem):
    item = subitem.split(".")[0]
    return bool(
        re.search(rf"(?<![\d.]){re.escape(subitem)}(?![\d])", texto)
        or re.search(rf"(?<![\d.]){item}\.{int(subitem.split('.')[1])}(?![\d])", texto)
        or re.search(rf"\bitens?\s+(?:[\d,\se]*\b)?{item}\b", texto, re.I)
    )


linhas = []
for c, s, situacao, aliq, motivo, resposta, cand in con.execute(
    "SELECT codigo_ibge, subitem_lc116, situacao, aliquota, motivo, resposta, candidatos FROM achado WHERE execucao_id=?",
    (EXEC,),
):
    if (c, s) not in gab:
        continue
    certa, origem = gab[(c, s)]
    ids = [int(x) for x in (cand or "").split(",") if x.strip()]
    com_aliq = [i for i in ids if contem_aliquota(texto_de[i][1], certa)]
    subitem_e_aliq = [i for i in com_aliq if menciona(texto_de[i][1], s)]
    regra = [i for i in com_aliq if REGRA.search(texto_de[i][1])]
    enviado_certo = bool(set(ids) & certos.get((c, s), set()))
    obs = None
    try:
        obs = json.loads(resposta[resposta.find("{") : resposta.rfind("}") + 1]).get("observacao")
    except Exception:
        pass
    linhas.append(
        dict(
            par=f"{nome[c]} {s}", codigo=c, subitem=s, situacao=situacao, aliquota=aliq, certa=certa, origem=origem,
            motivo=motivo, n_cand=len(ids), com_aliq=len(com_aliq), subitem_e_aliq=len(subitem_e_aliq),
            regra=len(regra), enviado_certo=enviado_certo, alguem_achou=(c, s) in certos, obs=obs,
        )
    )

ab = [x for x in linhas if x["situacao"] == "não encontrou"]
print(f"execução {EXEC}: {len(ab)} 'não encontrou' em pares do gabarito")
k = Counter()
for x in ab:
    if x["enviado_certo"]:
        x["classe"] = "a: recebeu um trecho que outra execução usou com a alíquota certa"
    elif x["subitem_e_aliq"]:
        x["classe"] = "b: recebeu trecho que cita o subitem/item e traz a alíquota certa"
    elif x["regra"]:
        x["classe"] = "c: recebeu a regra geral com a alíquota certa"
    elif x["com_aliq"]:
        x["classe"] = "d: a alíquota certa aparece nos candidatos, sem subitem nem regra geral"
    else:
        x["classe"] = "e: a alíquota certa não aparece em nenhum candidato"
    k[x["classe"]] += 1
for cl, n in sorted(k.items()):
    print(f"  {n:3d}  {cl}")
print("  por origem do gabarito:", Counter(x["origem"] for x in ab))

rec = [x for x in linhas if x["situacao"] == "sem evidência" and (x["motivo"] or "").startswith("evidência não contém")]
certas = [x for x in rec if x["aliquota"] is not None and abs(x["aliquota"] - x["certa"]) <= 0.01]
print(f"\n'evidência não contém a alíquota': {len(rec)} ({len(certas)} com a alíquota certa)")
print("  certas com regra geral de mesma alíquota entre os candidatos:", sum(1 for x in certas if x["regra"]))
print("  certas com algum candidato que traz a alíquota:", sum(1 for x in certas if x["com_aliq"]))
erradas = [x for x in rec if x not in certas]
json.dump(linhas, open(SAIDA, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
