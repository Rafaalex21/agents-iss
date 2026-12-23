"""Pares de preferência para o DPO do Bonsai: artigos com e sem condição inseridos entre trechos reais.

Os artigos foram escritos para o treino, depois de vistos os erros em Vitória e Salvador (A45 a A47): o gabarito
não é um teste cego para este fenômeno. Modos de falha D01 a D11 em testes/MODOS_DE_FALHA.md.
"""

import json
import random
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .. import banco
from ..agente import extrator
from ..indice.busca import Candidato
from .ajuste import FIM_DE_TURNO, LIMITE, ErroAjuste, Fichas, escrever

SEMENTE = 48
CONDICOES_POR_ESPECIFICA = 3  # D05
PALAVRAS_IGUAIS = 8  # D02
ALIQUOTAS = (2, 2.5, 3, 3.5, 4)
_EXTENSO = {
    2: "dois", 2.5: "dois inteiros e cinco décimos", 3: "três", 3.5: "três inteiros e cinco décimos", 4: "quatro",
}  # fmt: skip


@dataclass(frozen=True)
class Molde:
    nome: str
    tipo: str  # condicao ou especifica
    parte: str  # treino ou validacao (D06)
    texto: str  # a frase entre « » é a que dá a alíquota


_C, _E, _T, _V = "condicao", "especifica", "treino", "validacao"
MOLDES = [
    Molde("acreditação", _C, _T, "Art. {a}. «A alíquota será de {p} para {s}, quando o prestador mantiver sistema de gestão auditado por organismo acreditado», devendo o laudo ser reapresentado a cada dois anos.\nParágrafo único. Vencido o laudo, volta a incidir a alíquota comum."),
    Molde("adimplência", _C, _T, "Art. {a}. «Aplica-se a alíquota de {p} a {s} aos prestadores que não tenham débito inscrito em dívida ativa».\n§ 1º A inscrição de débito faz cessar o tratamento previsto neste artigo no mês seguinte."),
    Molde("adesão", _C, _T, "Art. {a}. «As empresas que aderirem ao Programa Emprega Mais recolherão o ISS de {s} à alíquota de {p}», enquanto cumprirem as metas do termo de adesão."),
    Molde("distrito", _C, _T, "Art. {a}. «Será de {p} a alíquota do ISS sobre {s} prestados por estabelecimentos situados no Distrito Industrial», conforme o mapa anexo a esta Lei."),
    Molde("requerimento", _C, _T, "Art. {a}. «O contribuinte poderá recolher o imposto sobre {s} pela alíquota de {p}, se o requerer até o último dia útil de janeiro» e o pedido for deferido pela Secretaria de Finanças."),
    Molde("instalação", _C, _T, "Art. {a}. «Às empresas que se instalarem no Município e criarem ao menos dez postos de trabalho fica assegurada, por vinte e quatro meses, a alíquota de {p} sobre {s}».\nParágrafo único. O prazo não se prorroga."),
    Molde("condição no parágrafo", _C, _T, "Art. {a}. Calcula-se o imposto pelos percentuais abaixo:\n«I - {s}: {p}»;\nII - transporte coletivo urbano: 2%.\n§ 1º O inciso I alcança apenas o contribuinte com certidão negativa de tributos municipais; os outros recolhem pela alíquota comum."),
    Molde("benefício", _C, _T, "Art. {a}. «O benefício consiste na redução da alíquota do ISS para {p} sobre {s}», pelo período de vigência do termo firmado com a empresa beneficiária.\nParágrafo único. O termo será publicado no órgão oficial."),
    Molde("observação de tabela", _C, _T, "Observação 4 | | | «Para {s}, o percentual cai para {p} nos estabelecimentos enquadrados no regime de estímulo de que trata a lei específica» | |"),
    Molde("cooperativa", _C, _T, "Art. {a}. «Quando prestados por cooperativa de trabalho a seus associados, {s} sujeitam-se à alíquota de {p}».\n§ 2º A cooperativa comprovará o registro no órgão estadual."),
    Molde("porte", _C, _T, "Art. {a}. «Para o contribuinte com receita bruta anual de até 10.000 unidades fiscais, a alíquota incidente sobre {s} é de {p}», vedada a acumulação com outro favor fiscal."),
    Molde("contrato público", _C, _T, "Art. {a}. «Sobre {s} contratados pela administração direta do Município incide a alíquota de {p}», retida na fonte pelo órgão contratante."),
    Molde("lista com ressalva", _C, _T, "Art. {a}. Incidem os percentuais seguintes:\nI - diversões públicas: 3%;\n«II - {s}: {p}»;\nIII - guarda de veículos: 4%.\n§ 1º O imposto é recolhido por guia própria.\n§ 2º O percentual do inciso II fica reservado a quem estiver quite com o Município e emitir nota eletrônica."),
    Molde("condição no artigo seguinte", _C, _T, "Art. {a}. «Pagarão o imposto a {p} {s}».\nArt. {a}-A. Só tem direito ao percentual do artigo anterior o prestador inscrito no cadastro de empresas incentivadas."),
    Molde("plano aprovado", _C, _T, "Art. {a}. «Fixa-se em {p} a alíquota relativa a {s}».\n§ 1º O recolhimento é mensal.\n§ 2º Para usufruir do percentual do caput, o contribuinte apresentará plano de investimento aprovado pelo Conselho Municipal."),
    Molde("primeiro emprego", _C, _V, "Art. {a}. «Fará jus à alíquota de {p} sobre {s} o estabelecimento que mantiver jovens aprendizes em número superior ao mínimo legal», mediante declaração semestral."),
    Molde("selo ambiental", _C, _V, "Art. {a}. «O prestador detentor do Selo Verde Municipal pagará o imposto de {s} com alíquota de {p}».\nParágrafo único. O selo vale por um ano e pode ser cassado."),
    Molde("centro antigo", _C, _V, "Art. {a}. O imposto terá as seguintes alíquotas:\n«I - {p} para {s}»;\nII - 3% para diversões públicas.\nParágrafo único. O disposto no inciso I depende de o imóvel do prestador ter sido restaurado, com laudo do órgão de patrimônio."),
    Molde("exportação", _C, _V, "Art. {a}. «Na parcela destinada a tomador residente no exterior, {s} são tributados em {p}», desde que o ingresso de divisas seja comprovado."),
    Molde("direta", _E, _T, "Art. {a}. «A alíquota do imposto para {s} é de {p}».\nParágrafo único. O recolhimento será feito até o dia quinze do mês seguinte."),
    Molde("redução para todos", _E, _T, "Art. {a}. «Fica reduzida para {p} a alíquota do ISS incidente sobre {s}», produzindo efeitos a partir do exercício seguinte ao da publicação."),
    Molde("inciso", _E, _T, "Art. {a}. Calcula-se o imposto pelos percentuais abaixo:\n«I - {s}: {p}»;\nII - transporte coletivo urbano: 2%.\n§ 1º O inciso I alcança todos os contribuintes, com ou sem estabelecimento fixo."),
    Molde("sem requerimento", _E, _T, "Art. {a}. «Aplica-se a alíquota de {p} a {s}, independentemente de requerimento ou de certidão».\n§ 1º O Poder Executivo regulamentará a emissão da nota fiscal."),
    Molde("lista para todos", _E, _T, "Art. {a}. Incidem os percentuais seguintes:\nI - diversões públicas: 3%;\n«II - {s}: {p}»;\nIII - guarda de veículos: 4%.\n§ 1º O imposto é recolhido por guia própria.\n§ 2º O percentual do inciso II independe da situação fiscal do contribuinte."),
    Molde("artigo seguinte neutro", _E, _T, "Art. {a}. «Pagarão o imposto a {p} {s}».\nArt. {a}-A. O prestador indicará na nota fiscal o percentual do artigo anterior."),
    Molde("nova redação", _E, _V, "Art. {a}. «Passa a ser de {p} a alíquota que incide sobre {s}».\nParágrafo único. A Secretaria de Finanças adaptará o sistema de notas ao novo percentual."),
    Molde("tabela", _E, _V, "Art. {a}. O imposto terá as seguintes alíquotas:\n«I - {p} para {s}»;\nII - 3% para diversões públicas.\nParágrafo único. O disposto no inciso I vale para qualquer prestador, qualquer que seja o seu porte."),
]  # fmt: skip


@dataclass
class ResumoPares:
    pares: Counter = field(default_factory=Counter)  # (parte, tipo)
    fora: Counter = field(default_factory=Counter)


def _servico(subitem: str, sorteio: random.Random) -> str:
    item = int(subitem.split(".")[0])
    return sorteio.choice([f"os serviços do subitem {subitem}", f"os serviços do item {item} da lista e seus subitens"])


def _pct(valor: float, sorteio: random.Random) -> str:
    numero = f"{valor:g}".replace(".", ",")
    return sorteio.choice([f"{numero}%", f"{numero}% ({_EXTENSO[valor]} por cento)"])


def artigo(molde: Molde, subitem: str, aliquota: float, sorteio: random.Random) -> tuple[str, str, str]:
    """Rótulo, texto e a frase que dá a alíquota."""
    a = sorteio.randint(12, 480)
    texto = molde.texto.format(a=a, p=_pct(aliquota, sorteio), s=_servico(subitem, sorteio))
    texto = re.sub(r"\ba os\b", "aos", re.sub(r"\bde os\b", "dos", texto))
    frase = re.search(r"«(.+?)»", texto, re.S).group(1)
    rotulo = f"art. {a}" if molde.texto.startswith("Art.") else "Observação 4"
    return rotulo, texto.replace("«", "").replace("»", ""), frase


_PALAVRA = re.compile(r"[^\W\d_]+", re.U)


def _sequencias(texto: str) -> set[tuple[str, ...]]:
    p = [x.lower() for x in _PALAVRA.findall(texto)]
    return {tuple(p[i : i + PALAVRAS_IGUAIS]) for i in range(len(p) - PALAVRAS_IGUAIS + 1)}


def conferir_moldes(principal: Path) -> None:
    """D02: nenhuma redação repete PALAVRAS_IGUAIS seguidas de um trecho dos 30 municípios."""
    sorteio = random.Random(SEMENTE)
    minhas = defaultdict(set)
    for m in MOLDES:
        for subitem in ("1.05", "17.01"):
            for _ in range(8):
                for seq in _sequencias(artigo(m, subitem, 3, sorteio)[1]):
                    minhas[seq].add(m.nome)
    with banco.conectar(principal) as con:
        for (i, texto) in con.execute("SELECT id, texto FROM trecho"):
            if iguais := _sequencias(texto) & minhas.keys():
                seq = sorted(iguais)[0]
                raise ErroAjuste(f"a redação {sorted(minhas[seq])[0]} repete o trecho {i} dos 30: {' '.join(seq)}")


_GERAL = re.compile(r"demais\s+(?:servi|ativid|iten|subite|presta)|(?:todos?\s+os|quaisquer)\s+(?:servi|ativid)|"
                    r"al[íi]quota\s+do\s+imposto\s+sobre\s+servi[çc]os.{0,60}fixada", re.I | re.S)  # fmt: skip


def _tipos(x: dict) -> list[str]:
    r = x["resposta"]
    if not r["encontrou"]:
        return [_C, _E]
    tipos = [_C] if r["aliquota_percentual"] > min(ALIQUOTAS) else []
    if _GERAL.search(r["evidencia"]) and not re.search(rf"(?<!\d){re.escape(x['subitem'])}(?!\d)", r["evidencia"]):
        tipos.append(_E)  # D04
    return tipos


def _resposta(aliquota: float, rotulo: str, frase: str, tid: int) -> dict:
    return {
        "encontrou": True, "aliquota_percentual": aliquota, "base_legal": rotulo, "evidencia": frase,
        "trecho_id": str(tid), "confianca": "alta", "observacao": None,
    }  # fmt: skip


def _um(con: sqlite3.Connection, fichas: Fichas, x: dict, tipo: str, sorteio: random.Random, limite: int, r: ResumoPares) -> dict | None:
    certa_antes, subitem = x["resposta"], x["subitem"]
    nome, uf = con.execute("SELECT nome, uf FROM municipio WHERE codigo_ibge = ?", (x["codigo_ibge"],)).fetchone()
    (descricao,) = con.execute("SELECT descricao FROM servico WHERE subitem_lc116 = ?", (subitem,)).fetchone()
    reais = extrator._candidatos_gravados(con, ",".join(map(str, x["candidatos"])))
    antes = certa_antes["aliquota_percentual"]
    valores = [v for v in ALIQUOTAS if antes is None or (v < antes if tipo == _C else v != antes)]  # D03
    if not valores:
        r.fora["sem alíquota possível para o artigo"] += 1
        return None
    aliquota = sorteio.choice(valores)
    molde = sorteio.choice([m for m in MOLDES if m.tipo == tipo and m.parte == x["parte"]])
    rotulo, texto, frase = artigo(molde, subitem, aliquota, sorteio)
    usados = {c.trecho_id for c in reais}
    vizinho = sorteio.choice(sorted(usados))
    livres = [i for i in range(max(1, vizinho - 25), vizinho + 26) if i not in usados]
    novo = Candidato(sorteio.choice(livres), rotulo, texto, 0.0)
    do_artigo = _resposta(aliquota, rotulo, frase, novo.trecho_id)
    certa, errada = (dict(certa_antes), do_artigo) if tipo == _C else (do_artigo, dict(certa_antes))
    enviados = list(reais)
    enviados.insert(sorteio.randint(0, len(enviados)), novo)
    guardar = {novo.trecho_id, int(certa_antes["trecho_id"]) if certa_antes["encontrou"] else None}
    while True:
        mensagens = extrator.mensagens(f"{nome}/{uf}", subitem, descricao, enviados)
        pedido = fichas.contar(fichas.pedido(mensagens))
        ids = {k: fichas.contar(escrever(d) + FIM_DE_TURNO) for k, d in (("certa", certa), ("errada", errada))}
        if len(pedido) + max(map(len, ids.values())) <= limite:
            break
        removivel = [c for c in enviados if c.trecho_id not in guardar]
        if not removivel:
            r.fora["maior que o limite de fichas"] += 1
            return None
        enviados.remove(removivel[-1])
    esperado = "com evidência" if certa["encontrou"] else "não encontrou"
    if extrator.conferir(certa, enviados, subitem).situacao != esperado:  # D03
        r.fora["a certa não confere"] += 1
        return None
    return {
        "codigo_ibge": x["codigo_ibge"], "subitem": subitem, "parte": x["parte"], "tipo": tipo, "molde": molde.nome,
        "municipio": f"{nome}/{uf}", "descricao": descricao,
        "enviados": [[c.trecho_id, c.rotulo, c.texto] for c in enviados], "inserido": novo.trecho_id,
        "certa": certa, "errada": errada, "origem_errada": "escrita",
        "ids_pedido": pedido, "ids_certa": ids["certa"], "ids_errada": ids["errada"],
    }  # fmt: skip


def contrastes(
    ajuste: Path, caminho_banco: Path, principal: Path, fichas: Fichas, excluir: set[int], saida: Path,
    treino: int, validacao: int, limite: int = LIMITE,
) -> ResumoPares:  # fmt: skip
    linhas = [json.loads(x) for x in ajuste.read_text(encoding="utf-8").splitlines() if x.strip()]
    if dos30 := sorted(excluir & {x["codigo_ibge"] for x in linhas}):  # D01
        raise ErroAjuste(f"exemplos de municípios do Registro principal (RF-19): {', '.join(map(str, dos30))}")
    conferir_moldes(principal)
    r, pares = ResumoPares(), []
    with banco.conectar(caminho_banco) as con:
        for parte, total in ((_T, treino), (_V, validacao)):
            sorteio = random.Random(f"{SEMENTE} {parte}")  # uma parte não muda o sorteio da outra
            da_parte = [x for x in linhas if x["parte"] == parte]
            sorteio.shuffle(da_parte)
            livres = {id(x): _tipos(x) for x in da_parte}
            metas = {_E: -(-total // (CONDICOES_POR_ESPECIFICA + 1)), _C: total - -(-total // (CONDICOES_POR_ESPECIFICA + 1))}
            for tipo in (_E, _C):  # a específica primeiro: cabe em menos exemplos
                # os que não encontram ficam em no máximo metade do tipo
                nega = 0
                for x in da_parte:
                    if metas[tipo] <= r.pares[(parte, tipo)]:
                        break
                    if tipo not in livres[id(x)] or (not x["resposta"]["encontrou"] and nega >= metas[tipo] // 2):
                        continue
                    par = _um(con, fichas, x, tipo, sorteio, limite, r)
                    livres[id(x)] = []
                    if par is not None:
                        nega += not x["resposta"]["encontrou"]
                        r.pares[(parte, tipo)] += 1
                        pares.append(par)
            if r.pares[(parte, _C)] > CONDICOES_POR_ESPECIFICA * r.pares[(parte, _E)]:  # D05
                sobra = CONDICOES_POR_ESPECIFICA * r.pares[(parte, _E)]
                condicoes = [p for p in pares if p["parte"] == parte and p["tipo"] == _C]
                r.fora["condição acima de 3 para 1"] += len(condicoes) - sobra
                saem = {id(p) for p in condicoes[sobra:]}
                pares = [p for p in pares if id(p) not in saem]
                r.pares[(parte, _C)] = sobra
    gravar(pares, saida)
    return r


def gravar(pares: list[dict], saida: Path) -> None:
    saida.parent.mkdir(parents=True, exist_ok=True)
    provisorio = saida.with_name(saida.name + ".tmp")
    provisorio.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pares), encoding="utf-8", newline="\n")
    provisorio.replace(saida)


def trocar_errada(par: dict, bruta: str, fichas: Fichas, limite: int = LIMITE) -> bool:
    """D08: a resposta errada passa a ser a do próprio modelo, se for legível e tiver outra alíquota."""
    lido = extrator.ler_resposta(bruta, False)
    if not isinstance(lido, dict):
        return False
    certa = par["certa"]["aliquota_percentual"] if par["certa"]["encontrou"] else None
    dele = lido["aliquota_percentual"] if lido["encontrou"] else None
    if dele == certa or (dele is not None and certa is not None and abs(dele - certa) <= 0.01):
        return False
    ids = fichas.contar(escrever(lido) + FIM_DE_TURNO)
    if len(par["ids_pedido"]) + len(ids) > limite:
        return False
    par.update(errada=lido, ids_errada=ids, origem_errada="modelo")
    return True

