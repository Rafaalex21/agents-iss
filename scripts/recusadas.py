"""Classifica as evidências recusadas pela conferência literal (RF-09): inventadas ou cópias imperfeitas.

Uso: python scripts/recusadas.py [EXECUCOES] [SAIDA.json], com EXECUCOES separadas por vírgula (padrão: 12,15).
Lê o banco em dados/agents_iss.db, não chama modelo nem altera nada. Imprime as classes por execução, com quantas
alíquotas recusadas estavam certas no gabarito, e simula duas conferências mais tolerantes. Resultados em RESULTADOS.md.
"""

import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
from agents_iss.agente.extrator import EVIDENCIA_MINIMA, contem_aliquota, fora_da_lista, localizar  # noqa: E402

BANCO = RAIZ / "dados" / "agents_iss.db"
sys.stdout.reconfigure(encoding="utf-8")
EXECUCOES = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else [12, 15]
SAIDA = sys.argv[2] if len(sys.argv) > 2 else None


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"(\w)-\s+(\w)", r"\1\2", t)  # hifenização de quebra de linha
    t = re.sub(r"[^\w%]+", " ", t)
    return " ".join(t.split())


def gramas(t: str, n=4) -> set:
    p = t.split()
    return {tuple(p[i : i + n]) for i in range(max(1, len(p) - n + 1))}


def cobertura(ev: str, texto: str) -> float:
    """Fração dos caracteres da evidência (normalizada) que aparecem em ordem no texto, em blocos de 4+."""
    if not ev:
        return 0.0
    sm = SequenceMatcher(None, ev, texto, autojunk=False)
    return sum(b.size for b in sm.get_matching_blocks() if b.size >= 4) / len(ev)


con = sqlite3.connect(BANCO)
texto_de = {}
doc_de = {}
por_doc = defaultdict(list)
rotulo_de = {}
for i, d, t, r in con.execute("SELECT id, documento_id, texto, rotulo FROM trecho"):
    texto_de[i] = t
    rotulo_de[i] = r
    doc_de[i] = d
    por_doc[d].append(i)
norm_de = {}


def n_de(i):
    if i not in norm_de:
        norm_de[i] = norm(texto_de[i])
    return norm_de[i]


gabarito = {(c, s): a for c, s, a in con.execute("SELECT codigo_ibge, subitem_lc116, aliquota FROM gabarito")}
modelo_de = dict(con.execute("SELECT id, modelo FROM execucao"))


def classificar(motivo, ev, aliquota, candidatos):
    pool_ids = list(dict.fromkeys(candidatos + [j for i in candidatos for j in por_doc[doc_de[i]]]))
    if motivo.startswith("a resposta não é JSON") or motivo.startswith("encontrou sem") or motivo.startswith("respondeu"):
        return "resposta incompleta", None
    if motivo.startswith("a evidência enumera"):
        return "lista sem o subitem (recusa certa)", None
    literal_cand = next((i for i in candidatos if localizar(ev, texto_de[i])), None)
    literal_pool = next((i for i in pool_ids if localizar(ev, texto_de[i])), None)
    if motivo.startswith("evidência não contém"):
        texto = texto_de[literal_pool or literal_cand] if (literal_pool or literal_cand) else ""
        return ("literal, mas recortada antes da alíquota" if contem_aliquota(texto, aliquota) else
                "literal, sem a alíquota no trecho"), None
    if motivo.startswith("evidência com menos"):
        return ("curta e literal" if literal_pool else "curta e não literal"), None
    citacao_ruim = "não estava entre os candidatos" in motivo
    if literal_cand or literal_pool:
        return ("literal; só o número do trecho errado" if citacao_ruim else "literal noutro trecho do documento"), None
    sem_cab = tirar_cabecalho(ev, pool_ids)
    cab = sem_cab != ev
    if any(localizar(sem_cab, texto_de[i]) for i in pool_ids):
        return "cópia: com o cabeçalho do trecho na frente", 1.0
    baixa = " ".join(sem_cab.lower().split())
    if any(baixa in " ".join(texto_de[i].lower().split()) for i in pool_ids):
        return "cópia: difere só em maiúscula" + (" e cabeçalho" if cab else ""), 1.0
    ne = norm(sem_cab)
    if not ne:
        return "vazia", None
    melhores = sorted(pool_ids, key=lambda i: len(gramas(ne) & gramas(n_de(i))), reverse=True)[:6]
    if any(ne in n_de(i) for i in melhores):
        return "cópia: difere em acento, pontuação ou hífen", 1.0
    pedacos = [norm(p) for p in re.split(r"\.\.\.|…|\[\s*\.\.\.\s*\]|\(\s*\.\.\.\s*\)", sem_cab)]
    pedacos = [p for p in pedacos if len(p) >= 8]
    if len(pedacos) > 1 and all(any(p in n_de(i) for i in melhores) for p in pedacos):
        return "colagem: pedaços literais ligados por reticências", 1.0
    if len(ne) < 40:
        if re.fullmatch(r"(art|item|lei|lc|inc|anexo|tabela|subitem|§)[\w\s,./ºo°-]*", ne + " ", re.I):
            return "referência à lei no lugar da citação", None
        return "curta e não literal", None
    melhor_cob, melhor_razao = 0.0, 0.0
    for i in melhores:
        nt = n_de(i)
        sm = SequenceMatcher(None, ne, nt, autojunk=False)
        blocos = [b for b in sm.get_matching_blocks() if b.size >= 4]
        if not blocos:
            continue
        cob = sum(b.size for b in blocos) / len(ne)
        ini = max(0, blocos[0].b - blocos[0].a)
        fim = blocos[-1].b + blocos[-1].size + (len(ne) - blocos[-1].a - blocos[-1].size)
        razao = SequenceMatcher(None, ne, nt[ini:fim], autojunk=False).ratio()
        if (cob, razao) > (melhor_cob, melhor_razao):
            melhor_cob, melhor_razao = cob, razao
    if melhor_razao >= 0.9:
        return "cópia com erros pequenos (letras ou palavras)", melhor_cob
    if melhor_cob >= 0.9:
        return "colagem: pedaços de lugares diferentes, sem marca", melhor_cob
    if melhor_cob >= 0.6:
        return "paráfrase ou cópia parcial (60–90%)", melhor_cob
    return "sem apoio no texto: inventada (< 60%)", melhor_cob


_CAB = re.compile(r"^\s*(?:trecho\s*)?\[\s*\d+\s*\]\s*[:.\-–]?\s*", re.I)


def tirar_cabecalho(ev, pool_ids):
    """O pedido mostra cada trecho como "[id] rótulo"; o modelo às vezes copia isso para a evidência."""
    sem = _CAB.sub("", ev)
    # "Art. 35, LC 116/2003: 'texto da lei'": a base legal na frente e a citação entre aspas
    m = re.match(r"^[^'\"“”]{0,90}?:\s*['\"“](.+?)['\"”]?\s*$", sem, re.S)
    if m:
        return m.group(1)
    baixa = sem.lower()
    for r in sorted({rotulo_de[i] for i in pool_ids if rotulo_de.get(i)}, key=len, reverse=True):
        r2 = " ".join(r.split()).lower()
        if baixa.startswith(r2):
            resto = sem[len(r2):]
            resto = re.sub(r"^\s*[:.\-–]?\s*", "", resto)
            # "art. 71. A alíquota" e o texto começa "Art. 71. A alíquota": não corta o que o texto também tem
            return resto if resto else sem
    return sem


linhas = []
for e in EXECUCOES:
    for c, s, aliq, ev, motivo, cand in con.execute(
        "SELECT codigo_ibge, subitem_lc116, aliquota, evidencia, motivo, candidatos FROM achado "
        "WHERE execucao_id = ? AND situacao = 'sem evidência' AND aliquota IS NOT NULL",
        (e,),
    ):
        candidatos = [int(x) for x in (cand or "").split(",") if x.strip()]
        classe, cob = classificar(motivo or "", ev or "", aliq, candidatos)
        pool = list(dict.fromkeys(candidatos + [j for i in candidatos for j in por_doc[doc_de[i]]]))
        sem_cab = tirar_cabecalho(ev or "", pool)
        traz = contem_aliquota(sem_cab, aliq) and not fora_da_lista(sem_cab, s)
        certa = gabarito.get((c, s))
        linhas.append(
            {
                "execucao": e,
                "codigo_ibge": c,
                "subitem": s,
                "aliquota": aliq,
                "gabarito": certa,
                "acerto": None if certa is None else abs(aliq - certa) <= 0.01,
                "classe": classe,
                "cobertura": cob,
                "motivo": motivo,
                "evidencia": ev,
                "traz_aliquota": traz,
            }
        )

for e in EXECUCOES:
    ls = [x for x in linhas if x["execucao"] == e]
    print(f"\n== execução {e} ({modelo_de[e]}): {len(ls)} recusadas com alíquota; "
          f"{sum(1 for x in ls if x['acerto'])} certas no gabarito")
    tudo = Counter(x["classe"] for x in ls)
    certas = Counter(x["classe"] for x in ls if x["acerto"])
    for classe, n in tudo.most_common():
        print(f"  {n:4d}  (certas {certas[classe]:3d})  {classe}")

if SAIDA:
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(linhas, f, ensure_ascii=False, indent=1)


SEGURAS = ("cópia: com o cabeçalho", "cópia: difere só em maiúscula", "cópia: difere em acento", "literal; só o número")
FROUXAS = SEGURAS + ("cópia com erros pequenos",)
print("\nSimulação: entregar também as recusadas destas classes, se a evidência traz a alíquota")
for e in EXECUCOES:
    aceitas = {(c, s): a for c, s, a in con.execute(
        "SELECT codigo_ibge, subitem_lc116, aliquota FROM achado WHERE execucao_id=? AND situacao='com evidência' "
        "AND aliquota IS NOT NULL", (e,))}
    for nome, classes in (("hoje", ()), ("segura", SEGURAS), ("frouxa", FROUXAS)):
        entregues = dict(aceitas)
        for x in linhas:
            if x["execucao"] == e and x["classe"].startswith(classes) and x["traz_aliquota"] and classes:
                entregues[(x["codigo_ibge"], x["subitem"])] = x["aliquota"]
        n_ent = sum(1 for k in gabarito if k in entregues)
        n_ok = sum(1 for k, a in gabarito.items() if k in entregues and abs(entregues[k] - a) <= 0.01)
        print(f"  exec {e} {nome:6s}: acurácia {n_ok / len(gabarito):.1%} ({n_ok}), cobertura {n_ent / len(gabarito):.1%}, "
              f"precisão {n_ok / max(n_ent, 1):.1%}")
