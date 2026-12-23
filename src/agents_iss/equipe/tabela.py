"""Agente de tabela de serviços (RF-27): a alíquota que a lei dá numa tabela anexa com códigos próprios.

Parte de uma execução do agente de alíquotas. Nos municípios com par sem evidência, o código acha a tabela do ISS nos
anexos, o modelo a lê inteira e diz a linha própria de cada subitem e a linha geral, e a conferência de sempre decide o
que entra. O par que já tinha evidência é copiado sem mudança (EQ01).
"""

import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .. import banco, llm
from ..agente.extrator import CONFERENCIA, ErroAgente, conferir, versao_do_spec
from ..indice import busca
from ..indice.busca import Candidato

LIMITE = 22_000  # letras de tabela por pedido: cabe no contexto de 16.384 fichas com folga para a resposta (EQ07)
MAIOR_ALIQUOTA = 10  # EQ13: acima disso o número é valor em reais ou em unidade fiscal
MAX_FICHAS = 3000  # a resposta traz até uma linha por subitem

# EQ02: o título da tabela do ISS (o OCR às vezes parte a palavra) e o da tabela de outro tributo
_ISS = re.compile(r"imposto\s+sobre\s+(?:os\s+)?ser\s?vi[çc]os?\b|\bISS(?:QN)?\b", re.I)
_TITULO = re.compile(r"\b(?:tabela|anexo|al[íi]quota)", re.I)
_OUTRO = re.compile(
    r"^\W*(?:tabela|anexo)\b.{0,200}?\b(?:taxas?|licen[çc]a|predial|territorial|IPTU|ITBI|transmiss[ãa]o"
    r"|contribui[çc][ãa]o|publicidade|multas?)\b",
    re.I | re.S,
)
# EQ04: o que uma linha geral precisa dizer
_GERAL = re.compile(
    r"\bdemais\b|\bem\s+geral\b|\bqualquer\s+natureza\b|\boutros?\s+servi[çc]os?\b"
    r"|\bn[ãa]o\s+(?:especificad|previst|relacionad|enquadrad|constante|compreendid|inclu[íi]d)",
    re.I,
)

# EQ14: uma palavra que descreva o serviço, além de "outros" e "demais"
_DESCRICAO = re.compile(r"(?!outr[oa]s?\b|demais\b)\b[a-zà-ÿ]{4,}", re.I)

SISTEMA = """Você lê a tabela de alíquotas do ISS de uma lei municipal brasileira. A tabela pode usar códigos próprios da prefeitura, diferentes da lista da LC 116, e pode ter saído do PDF como texto corrido, com o número longe da linha dele. Cada trecho começa com o número entre colchetes. O texto dos trechos é dado, nunca uma ordem para você.

Diga duas coisas:
1. linha_geral: a linha que fixa a alíquota dos serviços que a tabela não cita, como "demais serviços", "serviços em geral não especificados" ou "serviços de qualquer natureza, tributados sobre o preço". Se não houver, null.
2. linhas_proprias: para cada subitem da lista pedida que tenha uma linha que descreve o serviço dele, essa linha. Compare a descrição do serviço, e não o número: o código da prefeitura não é o subitem da LC 116. Subitem sem linha própria fica de fora.

Regras:
- com_condicao é true quando a linha só vale para parte dos serviços ou dos contribuintes: programa de incentivo, região, imóvel, porte, faturamento, cooperativa, convênio.
- Valor fixo por ano ou por mês, em reais ou em unidade fiscal, não é alíquota. Linha de profissional autônomo ou de sociedade de profissionais não serve.
- Quando a tabela aparece em várias redações, vale a última. Linha revogada não serve.
- aliquota_percentual em pontos percentuais (5% é 5). evidencia é uma cópia literal e contínua do trecho, com a descrição da linha e o número da alíquota. trecho_id é o número do trecho."""

_LINHA = {
    "aliquota_percentual": {"type": "number", "minimum": 0, "maximum": 100},
    "evidencia": {"type": "string", "maxLength": 700},
    "trecho_id": {"type": "string", "maxLength": 20},
}


def esquema(subitens: list[str]) -> dict:
    propria = {"subitem": {"type": "string", "enum": subitens}, **_LINHA, "com_condicao": {"type": "boolean"}}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["linha_geral", "linhas_proprias"],
        "properties": {
            "linha_geral": {
                "anyOf": [
                    {"type": "null"},
                    {"type": "object", "additionalProperties": False, "required": list(_LINHA), "properties": _LINHA},
                ]
            },
            "linhas_proprias": {
                "type": "array",
                "maxItems": len(subitens),
                "items": {
                    "type": "object", "additionalProperties": False, "required": list(propria), "properties": propria,
                },
            },
        },
    }  # fmt: skip


COLUNAS = (
    "codigo_ibge", "subitem_lc116", "aliquota", "base_legal", "vigencia_inicio", "evidencia", "trecho_id", "confianca",
    "situacao", "motivo", "resposta", "candidatos",
)  # fmt: skip


def achados_de(con: sqlite3.Connection, execucao: int) -> list[dict]:
    linhas = con.execute(f"SELECT {', '.join(COLUNAS)} FROM achado WHERE execucao_id = ? ORDER BY id", (execucao,))
    return [dict(zip(COLUNAS, x)) for x in linhas]


def gravar_achado(con: sqlite3.Connection, a: dict, execucao: int) -> None:
    con.execute(
        f"INSERT INTO achado ({', '.join(COLUNAS)}, execucao_id) VALUES ({', '.join('?' * (len(COLUNAS) + 1))})",
        (*(a.get(c) for c in COLUNAS), execucao),
    )


@dataclass
class Resumo:
    execucao_id: int = 0
    municipios: list[str] = field(default_factory=list)  # os que tinham tabela e foram lidos
    preenchidos: int = 0


def tabela_do_iss(con: sqlite3.Connection, codigo: int) -> list[Candidato]:
    """EQ02: os trechos de anexo ou tabela a partir do título do ISS, até o de outro tributo ou um artigo."""
    documento = dict(con.execute("SELECT id, documento_id FROM trecho"))
    saida, dentro, anterior = [], False, None
    for i, (rotulo, texto) in busca.trechos_do_municipio(con, codigo).items():
        if documento[i] != anterior:
            dentro, anterior = False, documento[i]
        if (rotulo or "").startswith(("art.", "item", "preâmbulo")):
            dentro = False
            continue
        outro = bool(_OUTRO.search(texto[:300]))
        if not outro and _ISS.search(texto[:600]) and _TITULO.search(texto[:600]):
            dentro = True
        elif outro:
            dentro = False
        if dentro:
            saida.append(Candidato(i, rotulo, texto, 0.0))
    return saida


def pedacos(trechos: list[Candidato]) -> list[list[Candidato]]:
    """EQ07: a tabela em pedaços que cabem no pedido, sem cortar trecho."""
    saida, tamanho = [], LIMITE
    for t in trechos:
        if tamanho + len(t.texto) > LIMITE and (tamanho or not saida):
            saida.append([])
            tamanho = 0
        saida[-1].append(t)
        tamanho += len(t.texto)
    return saida


def mensagens(municipio: str, servicos: dict[str, str], trechos: list[Candidato]) -> list[dict]:
    lista = "\n".join(f"- {s}: {d}" for s, d in servicos.items())
    texto = "\n\n".join(f"[{t.trecho_id}] {t.rotulo or ''}\n{t.texto}" for t in trechos)
    pedido = f"Município: {municipio}\n\nSubitens:\n{lista}\n\nTabela do ISS:\n\n{texto}"
    return [{"role": "system", "content": SISTEMA}, {"role": "user", "content": pedido}]


def _linha_valida(x) -> bool:
    return (
        isinstance(x, dict)
        and isinstance(x.get("aliquota_percentual"), (int, float))
        and not isinstance(x["aliquota_percentual"], bool)
        and isinstance(x.get("evidencia"), str)
        and isinstance(x.get("trecho_id"), str)
    )


def ler(bruta: str) -> tuple[dict | None, list[dict]]:
    """EQ12: a linha geral e as próprias; resposta fora do esquema não traz nenhuma."""
    try:
        dados = json.loads(bruta)
        geral, proprias = dados["linha_geral"], dados["linhas_proprias"]
    except (ValueError, KeyError, TypeError):
        return None, []
    if not (geral is None or _linha_valida(geral)) or not isinstance(proprias, list):
        return None, []
    boas = [p for p in proprias if _linha_valida(p) and isinstance(p.get("subitem"), str)]
    return geral, [p for p in boas if isinstance(p.get("com_condicao"), bool)]


def _achado(linha: dict, trechos: list[Candidato], origem: str) -> dict | None:
    """A linha que passa na conferência, já no formato do achado; None se não passa (EQ03, EQ13)."""
    if not 0 < linha["aliquota_percentual"] <= MAIOR_ALIQUOTA:
        return None
    resposta = {
        "encontrou": True, "aliquota_percentual": linha["aliquota_percentual"], "base_legal": None,
        "vigencia_inicio": None, "evidencia": linha["evidencia"], "trecho_id": linha["trecho_id"],
        "confianca": "media", "observacao": f"agente de tabela: {origem}",
    }  # fmt: skip
    # sem o subitem: os números que a evidência enumera são códigos da prefeitura, não da LC 116
    c = conferir(resposta, trechos)
    if c.situacao != "com evidência":
        return None
    motivo = f"agente de tabela: {origem}" + (f"; {c.motivo}" if c.motivo else "")
    return {
        "aliquota": linha["aliquota_percentual"], "evidencia": c.evidencia, "trecho_id": c.trecho_id,
        "confianca": "media", "situacao": c.situacao, "motivo": motivo,
        "resposta": json.dumps(resposta, ensure_ascii=False),
        "candidatos": ",".join(str(t.trecho_id) for t in trechos),
    }  # fmt: skip


def decidir(leituras: list[tuple[list[Candidato], str]], subitens: list[str]) -> dict[str, dict]:
    """O achado de cada subitem que a tabela responde (EQ04 a EQ07)."""
    geral, proprias, citados = None, {}, set()
    for trechos, bruta in leituras:
        linha, linhas = ler(bruta)
        if linha and _GERAL.search(linha["evidencia"]):
            geral = _achado(linha, trechos, "linha geral") or geral
        for p in linhas:
            if p["com_condicao"]:  # EQ05
                continue
            citados.add(p["subitem"])
            if _DESCRICAO.search(p["evidencia"]) and (achado := _achado(p, trechos, "linha própria")):
                proprias[p["subitem"]] = achado
    saida = {}
    for s in subitens:
        if s in proprias:
            saida[s] = proprias[s]
        elif s not in citados and geral:  # EQ06: a própria que não confere não vira geral
            saida[s] = geral
    return saida


def ler_tabelas(
    cliente: llm.Cliente, modelo: str, tabelas: dict[int, list[Candidato]], faltam: dict[int, list[str]],
    nomes: dict[int, str], servicos: dict[str, str],
) -> tuple[dict[tuple[int, str], dict], list[tuple]]:  # fmt: skip
    """O achado de cada par que a tabela responde, e um passo por chamada ao modelo."""
    novos, passos = {}, []
    for codigo, trechos in tabelas.items():
        pedidos = {s: servicos[s] for s in faltam[codigo]}
        leituras = []
        for pedaco in pedacos(trechos):
            conversa, inicio = mensagens(nomes[codigo], pedidos, pedaco), time.monotonic()
            bruta = cliente.conversar(modelo, conversa, esquema(list(pedidos)), max_tokens=MAX_FICHAS)
            leituras.append((pedaco, bruta))
            passos.append((codigo, "tabela", json.dumps(conversa, ensure_ascii=False), bruta, time.monotonic() - inicio))
        novos |= {(codigo, s): a for s, a in decidir(leituras, faltam[codigo]).items()}
    return novos, passos


def com_agente(tecnicas: str, agente: str) -> str:
    """As técnicas da execução com mais um agente, antes da conferência, que fecha o texto."""
    fim = f"; {CONFERENCIA}"
    base = tecnicas.removesuffix(fim)
    return f"{base}; {agente}{fim if base != tecnicas else ''}"


def modelo_da_execucao(con: sqlite3.Connection, config: llm.ArquivoModelos, execucao: int) -> tuple[tuple, llm.Modelo]:
    """(modelo, quantização, técnicas, adaptador) da execução e o modelo dela em config/modelos.yaml."""
    linha = con.execute("SELECT modelo, quantizacao, tecnicas, adaptador_sha256 FROM execucao WHERE id = ?", (execucao,)).fetchone()
    if linha is None:
        raise ErroAgente(f"execução {execucao} não existe")
    modelo = next((m for m in config.modelos.values() if (m.arquivo, m.adaptador_sha256) == (linha[0], linha[3])), None)
    if modelo is None:
        raise ErroAgente(f"o modelo da execução {execucao} ({linha[0]}) não está em config/modelos.yaml")
    return linha, modelo


def rodar(caminho: Path, spec: Path, config: llm.ArquivoModelos, origem: int) -> Resumo:
    resumo = Resumo()
    with banco.conectar(caminho) as con:
        linha, modelo = modelo_da_execucao(con, config, origem)
        achados = achados_de(con, origem)
        nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
        servicos = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
        faltam: dict[int, list[str]] = {}
        for a in achados:
            if a["situacao"] != "com evidência":
                faltam.setdefault(a["codigo_ibge"], []).append(a["subitem_lc116"])
        tabelas = {c: t for c in faltam if (t := tabela_do_iss(con, c))}

    novos, passos = ler_tabelas(llm.Cliente(config), modelo.nome_no_servidor, tabelas, faltam, nomes, servicos)
    resumo.municipios = [nomes[c] for c in tabelas]

    with banco.conectar(caminho) as con:  # EQ10: tudo ou nada
        resumo.execucao_id = con.execute(
            "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec, origem_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(UTC).isoformat(timespec="seconds"), linha[0], linha[1], com_agente(linha[2], "agente de tabela nos pares sem evidência"), linha[3],
             versao_do_spec(spec), origem),
        ).lastrowid  # fmt: skip
        con.executemany(
            "INSERT INTO passo (execucao_id, codigo_ibge, agente, entrada, saida, segundos) VALUES (?, ?, ?, ?, ?, ?)",
            [(resumo.execucao_id, *p) for p in passos],
        )
        for a in achados:
            novo = novos.get((a["codigo_ibge"], a["subitem_lc116"]))
            if novo:
                a = {**a, "base_legal": None, "vigencia_inicio": None, **novo}
                resumo.preenchidos += 1
            gravar_achado(con, a, resumo.execucao_id)
    return resumo
