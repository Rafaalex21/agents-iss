"""C5 · Agente extrator (RF-08, RF-09, RNF-04).

Para cada par (município, subitem): busca os candidatos no Índice, pede ao modelo a resposta no esquema da
seção 6 do SPEC (imposto por gramática no llama.cpp), confere o esquema e a evidência e grava o achado.
Cada par é gravado ao terminar, então uma execução interrompida continua com `--continuar`.
"""

import json
import math
import os
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .. import banco, llm

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl
from ..indice import busca
from .regra_geral import (
    clausulas, com_condicao, condicao_do_contribuinte, reducoes_com_condicao, regras_gerais, tem_percentual,
)  # fmt: skip
from .tolerancia import CONFERENCIA, CONFERENCIAS_ANTERIORES, Casamento, casar, casar_pedacos, localizar

# A34, A42, A45, A47
PEDIDO = "regra geral, alíquota com condição, condição do contribuinte e redução com condição marcadas no pedido"

NIVEIS = {
    0: "nível 0: resposta livre, sem gramática",
    1: "nível 1: gramática do esquema",
    2: "nível 2: gramática do esquema, evidência literal no trecho citado",
    3: "nível 3: gramática do esquema, evidência literal no trecho citado, autoconsistência",
    4: "nível 4: gramática do esquema, evidência literal no trecho citado, autoconsistência, refinamento",
}
EVIDENCIA_MINIMA = 20

ESQUEMA = {
    "type": "object",
    "required": ["encontrou", "aliquota_percentual", "base_legal", "evidencia", "trecho_id", "confianca"],
    "properties": {
        "encontrou": {"type": "boolean"},
        "aliquota_percentual": {"type": ["number", "null"], "minimum": 0, "maximum": 100},
        "base_legal": {"type": ["string", "null"], "maxLength": 300},
        "vigencia_inicio": {"type": ["string", "null"]},
        "evidencia": {"type": ["string", "null"], "maxLength": 1500},
        "trecho_id": {"type": ["string", "null"]},
        "confianca": {"type": "string", "enum": ["alta", "media", "baixa"]},
        "observacao": {"type": ["string", "null"], "maxLength": 300},
    },
    "additionalProperties": False,
}

SISTEMA = """Você lê legislação municipal brasileira e extrai a alíquota do ISS de um serviço da lista da LC 116/2003. Use somente os trechos fornecidos; cada um começa com o número entre colchetes.

- A alíquota do subitem pode vir de três jeitos, nesta ordem de preferência: (1) o trecho cita o subitem pelo número ou pela descrição; (2) o trecho cita o item a que ele pertence (o subitem 1.05 é do item 1), sem excluí-lo; (3) só há a regra geral, como "demais serviços" ou "demais atividades", e nenhum trecho dá alíquota própria ao subitem ou ao item dele.
- O trecho marcado "(regra geral)" fixa a alíquota dos serviços que a lei não cita. Se nenhum trecho dá alíquota \
própria ao subitem ou ao item dele, a alíquota do subitem é a da regra geral: responda encontrou true com ela, copie \
em evidencia a frase da regra geral que traz a alíquota e use o número desse trecho. Nesse caso, não responda que \
não encontrou só porque a regra geral não cita o subitem.
- Quando o trecho traz várias redações do mesmo dispositivo, vale a última.
- A alíquota mínima do imposto (o piso de 2%, "não poderá ser inferior a") não é a alíquota do subitem.
- Vale a alíquota sem condição. A que depende de condição do contribuinte (requerimento, certificado, \
estar em dia com o fisco, região, contratar com o município, programa de incentivo) não é a do subitem; \
cite-a em observacao e procure a que vale sem condição, que costuma ser a regra geral.
- Achando, responda encontrou true, a alíquota em pontos percentuais (5% é 5), a base legal (lei e artigo), o número do trecho em trecho_id e, em evidencia, uma cópia literal e contínua do trecho com a frase que fixa a alíquota. Nos casos (2) e (3), diga em observacao de qual deles veio e use confianca media ou baixa.
- Se nenhum trecho permite chegar à alíquota, responda encontrou false, com alíquota, evidência e trecho vazios (null).
- Valor fixo (em UFM, UFIR ou reais, por ano ou por mês) não é alíquota; a alíquota é um percentual do \npreço do serviço.
- confianca: alta, media ou baixa."""


# A25: no nível 0 não há gramática; o pedido descreve os campos
CAMPOS_LIVRES = """

Responda só com um objeto JSON, sem mais nada, com os campos: encontrou (true ou false), aliquota_percentual \
(número ou null), base_legal, vigencia_inicio, evidencia e trecho_id (texto ou null), confianca (alta, media ou \
baixa) e observacao (texto ou null)."""

REFINAR = (
    "A conferência recusou essa resposta: {motivo}. Releia os trechos. Se a alíquota estiver neles, responda de "
    "novo, com a evidência copiada literalmente do trecho que fixa a alíquota; se não estiver, responda encontrou false."
)


class ErroAgente(Exception):
    pass


class ParouNoMeio(ErroAgente):
    """O servidor do modelo falhou no meio da execução; os pares feitos ficaram gravados e dá para retomar."""


_BYTE_DA_TRAVA = 1 << 20  # longe do texto do arquivo: no Windows a região travada não pode ser lida


@contextmanager
def travar(caminho_banco: Path, o_que: str) -> Iterator[None]:
    """Uma extração por vez no banco. A trava é do sistema operacional: some quando o processo morre."""
    arquivo = caminho_banco.parent / "EXTRAINDO"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(arquivo, "a+b") as f:
        try:
            if sys.platform == "win32":
                f.seek(_BYTE_DA_TRAVA)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.seek(0)
            quem = f.read(500).decode("utf-8", "replace").strip() or "outro processo"
            raise ErroAgente(
                f"já há uma extração rodando neste banco ({quem}); espere ela terminar ou peça agents-iss pausar"
            ) from None
        try:
            f.seek(0)
            f.truncate()
            f.write(f"{o_que}, processo {os.getpid()}".encode())
            f.flush()
            yield
        finally:
            if sys.platform == "win32":
                f.seek(_BYTE_DA_TRAVA)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def arquivo_de_pausa(caminho_banco: Path) -> Path:
    """O pedido de pausa de `agents-iss pausar`: as etapas longas o olham entre um par e outro."""
    return caminho_banco.parent / "PAUSAR"


@dataclass
class Resumo:
    execucao_id: int
    modelo: str
    situacoes: Counter = field(default_factory=Counter)
    pausado: bool = False
    interrompido: bool = False
    avisos: list[str] = field(default_factory=list)


_TIPOS = {
    "boolean": lambda v: isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
    "string": lambda v: isinstance(v, str),
    "null": lambda v: v is None,
}


def fora_do_esquema(dados) -> str | None:
    """Motivo pelo qual a resposta não segue ESQUEMA, ou None."""
    if not isinstance(dados, dict):
        return "a resposta não é um objeto"
    regras = ESQUEMA["properties"]
    for campo in ESQUEMA["required"]:
        if campo not in dados:
            return f"falta o campo {campo}"
    for campo, valor in dados.items():
        regra = regras.get(campo)
        if regra is None:
            return f"campo a mais: {campo}"
        tipos = regra["type"] if isinstance(regra["type"], list) else [regra["type"]]
        if not any(_TIPOS[t](valor) for t in tipos):
            return f"{campo} com tipo errado"
        if isinstance(valor, str) and len(valor) > regra.get("maxLength", math.inf):
            return f"{campo} maior que {regra['maxLength']} caracteres"
        if "enum" in regra and valor not in regra["enum"]:
            return f"{campo} fora da lista"
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            if not regra.get("minimum", -math.inf) <= valor <= regra.get("maximum", math.inf):
                return f"{campo} fora da faixa"
    return None


_EXTENSO = {"dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "um": 1, "uma": 1, "seis": 6}


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


# A20: a evidência fala de valor fixo, não de percentual
_UNIDADE = re.compile(r"\b(?:ufm|ufir|ufib|upf|ufr|vrte|urm|reais)|r\$|por\s+(?:ano|m[eê]s)|\banua|\bmensa", re.I)
# A21: o número é de item, subitem, artigo, lei, inciso ou o segundo de uma enumeração
_ANTES = re.compile(
    r"(?:\b(?:itens?|subitens?|arts?|artigos?|lei|incisos?|anexos?|n|e)\.?\s*[º°o.]?\s*|,\s*"
    r"|(?:§|\bpar[áa]grafos?|\bpar\.)\s*)$",  # A50
    re.I,
)


# A46: o número é um prazo, como em `vigência por 05 (cinco) anos`
_PRAZO = re.compile(r"\s*(?:\([^)]{1,30}\)\s*)?(?:anos?|m[eê]s(?:es)?|dias?|horas?)\b", re.I)

# A22: a evidência fixa o piso do imposto, não a alíquota do serviço
_PISO = re.compile(r"al[ií]quota(?:\s+[^\s.;]+){0,3}?\s*,?\s+(?:no\s+)?m[ií]nim[ao]|inferior\s+a", re.I)


def contem_aliquota(evidencia: str, aliquota: float) -> bool:
    if _PISO.search(evidencia):
        return False
    for achado in re.finditer(r"\d+(?:[.,]\d+)?", evidencia):
        numero = achado.group(0)
        if abs(float(numero.replace(",", ".")) - aliquota) > 0.01:
            continue
        if re.match(r"\s*(?:%|por\s*cento)", evidencia[achado.end() :], re.I):
            return True
        solto_valido = (
            "." not in numero  # 2.01 é código de subitem
            and not _UNIDADE.search(evidencia)
            and not _ANTES.search(evidencia[: achado.start()])
            and not _PRAZO.match(evidencia, achado.end())
        )
        if solto_valido:
            return True
    simples = _sem_acento(evidencia.lower())
    for palavra, meio in re.findall(r"\b(" + "|".join(_EXTENSO) + r")( e meio)? por cento", simples):
        if abs(_EXTENSO[palavra] + (0.5 if meio else 0) - aliquota) <= 0.01:
            return True
    return False


@dataclass
class Conferencia:
    situacao: str
    motivo: str | None = None
    trecho_id: int | None = None
    evidencia: str | None = None


def _numero_citado(citado: str, por_id: dict) -> str | None:
    """A16: o modelo copia o cabeçalho do pedido, "[123]" ou "[123] art. 16", às vezes com "trecho" na frente."""
    achado = re.fullmatch(r"\s*(?:trecho\s*)?\[?\s*(\d+)\s*\]?\s*(.*?)\s*", citado, re.I | re.S)
    if achado is None or achado.group(1) not in por_id:
        return None
    resto = re.sub(r"\s*\(regra geral\)$", "", achado.group(2))  # A34: o cabeçalho marcado
    if resto and " ".join(resto.split()) != " ".join((por_id[achado.group(1)].rotulo or "").split()):
        return None
    return achado.group(1)


_CODIGO = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{2})(?![\d.])")
_ITENS = re.compile(r"\bitens?\s+((?:\d{1,2}(?![\d.])(?:\s*(?:,|\be\b)\s*)?)+)", re.I)
_ITEM = re.compile(r"\bitem\s+(\d{1,2})(?!\d|\.\d)", re.I)  # A48
# A49: só depois de "subitem" ou "subitens" um número com uma casa, como 11.2, é código
_SUBITENS = re.compile(r"\bsubite(?:m|ns)\s+((?:\d{1,2}\.\d{1,2}(?!\d|\.\d)(?:\s*(?:,|;|\be\b)\s*)*)+)", re.I)


_EXCECAO = re.compile(r"\b(?:exceto|salvo|com\s+(?:a\s+)?exce[çc][ãa]o)\b", re.I)  # A41, A44


def _codigos(lista: str) -> set[tuple[int, int]]:
    achados = _CODIGO.findall(lista)
    for m in _SUBITENS.finditer(lista):
        achados += re.findall(r"(\d+)\.(\d+)", m.group(1))
    return {(int(i), int(s)) for i, s in achados}


def enumera(evidencia: str) -> bool:
    """A evidência lista dois ou mais subitens, ou itens: costuma ser o caso de uma alíquota própria."""
    lista = _EXCECAO.split(evidencia, maxsplit=1)[0]
    return len(_codigos(lista)) >= 2 or bool(_ITENS.search(lista))


def fora_da_lista(evidencia: str, subitem: str) -> bool:
    """A24: a evidência enumera subitens ou itens e não cita o subitem pedido nem o item dele."""
    lista = _EXCECAO.split(evidencia, maxsplit=1)[0]
    codigos = _codigos(lista)
    itens = {int(n) for m in _ITENS.finditer(lista) for n in re.findall(r"\d+", m.group(1))}
    if len(codigos) < 2 and not itens:
        return False
    item, sub = (int(x) for x in subitem.split("."))
    itens |= {int(n) for n in _ITEM.findall(lista)}  # A48: cita o item, mas sozinho não faz da evidência uma lista
    return (item, sub) not in codigos and item not in itens


# A51: a cláusula que dá alíquota aos serviços de uma lista, sem descrever só uma parte deles
_SERVICOS_DA_LISTA = re.compile(
    r"\bservi[çc]os\s+(?:(?:previst|constant|descrit|inserid|enquadrad|enumerad|listad|relacionad|indicad)[oe]s\s+)?"
    r"(?:n[oa]s?\s+|d[oa]s?\s+)?(?:sub)?ite(?:m|ns)\b",
    re.I,
)
_SO_PARTE = re.compile(
    r"\b(?:exclusiv|somente\b|apenas\b|quando\b|desde\s+que\b|relativ|referente|prestad[oa]s?\b|modalidade|observad[ao]s?\b"
    r"|relacionad[oa]s?,?\s+(?:a|à|ao|aos|às|com)\b)",
    re.I,
)
# a frase que só dá a alíquota do artigo a quem requer ou cumpre condição
_SO_A_QUEM_CUMPRE = re.compile(
    r"\bal[íi]quota(?:(?!\.\s)[^;]){0,250}?\b(?:mediante\s+requerimento|depende\s+de\s+requerimento|desde\s+que\s+o\s+contribuinte"
    r"|contribuintes\s+que)\b",
    re.I,
)


def _lista(texto: str) -> tuple[set[tuple[int, int]], set[int]]:
    itens = {int(n) for m in _ITENS.finditer(texto) for n in re.findall(r"\d+", m.group(1))}
    return _codigos(texto), itens | {int(n) for n in _ITEM.findall(texto)}


def aliquota_propria(texto: str, subitem: str, aliquota: float, condicionada: float | None = None) -> str | None:
    """A51: a cláusula do trecho que dá ao subitem, ou ao item dele, alíquota diferente da regra geral.

    `condicionada` é a alíquota que já se provou só valer sob condição: a cláusula dela não vence a regra geral (EX11).
    """
    if _SO_A_QUEM_CUMPRE.search(texto) or condicao_do_contribuinte(texto):
        return None
    item, sub = (int(x) for x in subitem.split("."))
    for clausula in clausulas(texto):
        if not tem_percentual(clausula) or contem_aliquota(clausula, aliquota) or regras_gerais(clausula):
            continue
        if condicionada is not None and contem_aliquota(clausula, condicionada):
            continue
        if not _SERVICOS_DA_LISTA.search(clausula) or _SO_PARTE.search(clausula):
            continue
        lista, *excecao = _EXCECAO.split(clausula, maxsplit=1)
        codigos, itens = _lista(lista)
        fora, itens_fora = _lista(excecao[0]) if excecao else (set(), set())
        if ((item, sub) in codigos or item in itens) and (item, sub) not in fora and item not in itens_fora:
            return clausula
    return None


def conferir(
    dados: dict, candidatos: list[busca.Candidato], subitem: str | None = None, condicionada: float | None = None
) -> Conferencia:
    """RF-09: só fica `com evidência` a resposta coerente cuja evidência está no trecho citado e traz a alíquota."""
    aliquota, evidencia, citado = dados["aliquota_percentual"], dados["evidencia"], dados["trecho_id"]
    if not dados["encontrou"]:
        if aliquota is not None:
            return Conferencia("sem evidência", "respondeu que não encontrou, mas deu alíquota")
        return Conferencia("não encontrou")
    if aliquota is None or not evidencia:
        return Conferencia("sem evidência", "encontrou sem alíquota ou evidência", evidencia=evidencia)
    citado = citado or ""  # A39: sem número, procura em todos os candidatos, como no número errado (A32)
    por_id = {str(c.trecho_id): c for c in candidatos}
    citado_c = por_id.get(_numero_citado(citado, por_id) or citado.strip())
    if len(" ".join(evidencia.split())) < EVIDENCIA_MINIMA:
        return Conferencia(
            "sem evidência", f"evidência com menos de {EVIDENCIA_MINIMA} caracteres",
            citado_c.trecho_id if citado_c else None, evidencia,
        )  # fmt: skip
    # A18, A32: o número citado só diz onde procurar primeiro; a evidência vale em qualquer candidato enviado,
    # e a cópia literal em qualquer um ganha da tolerada (A29 a A31)
    ordem = ([citado_c] if citado_c else []) + [c for c in candidatos if c is not citado_c]
    rotulos = [c.rotulo for c in candidatos]
    candidato, casamento = citado_c, None
    for c in ordem:
        if literal := localizar(evidencia, c.texto):
            candidato, casamento = c, Casamento(literal, None)
            break
    else:
        for c in ordem:
            if tolerado := casar(evidencia, c.texto, rotulos):
                candidato, casamento = c, tolerado
                break
    pedacos = [] if casamento is None else [casamento.texto]
    if casamento is None:  # A40: a cópia omite um pedaço do trecho com [...]
        for c in ordem:
            if pedacos := casar_pedacos(evidencia, c.texto, EVIDENCIA_MINIMA, rotulos):
                candidato = c
                casamento = Casamento("\n".join(pedacos), "evidência conferida por pedaços: a cópia omite texto do trecho")
                break
    if casamento is None:
        if citado_c is None:
            return Conferencia(
                "sem evidência", f"trecho {citado} não estava entre os candidatos e a evidência não está em nenhum",
                evidencia=evidencia,
            )  # fmt: skip
        return Conferencia("sem evidência", f"evidência não está no trecho {citado_c.trecho_id}", citado_c.trecho_id, evidencia)
    literal = casamento.texto
    if not contem_aliquota(literal, aliquota):
        # A36: a evidência identifica o subitem sem dar alíquota, e a alíquota está na regra geral enviada
        if not tem_percentual(literal) and not enumera(literal):
            for c in candidatos:
                for clausula in regras_gerais(c.texto):
                    if contem_aliquota(clausula, aliquota) and not (
                        subitem and (fora_da_lista(clausula, subitem) or aliquota_propria(c.texto, subitem, aliquota, condicionada))
                    ):
                        return Conferencia(
                            "com evidência",
                            f"alíquota pela regra geral do trecho {c.trecho_id}; a evidência do modelo, no trecho "
                            f"{candidato.trecho_id}, não traz alíquota: {literal[:200]}",
                            c.trecho_id, clausula,
                        )  # fmt: skip
        return Conferencia("sem evidência", f"evidência não contém a alíquota {aliquota}", candidato.trecho_id, literal)
    if subitem and fora_da_lista(literal, subitem):
        return Conferencia(
            "sem evidência", f"a evidência enumera subitens e não cita o {subitem}", candidato.trecho_id, literal
        )
    if subitem and regras_gerais(literal) and (
        propria := aliquota_propria(candidato.texto, subitem, aliquota, condicionada)
    ):
        return Conferencia(
            "sem evidência", f"a regra geral não vale para o {subitem}, que tem alíquota própria no mesmo trecho: {propria}",
            candidato.trecho_id, literal,
        )  # fmt: skip
    if com_condicao(candidato.texto) and not regras_gerais(candidato.texto):  # A43
        return Conferencia("sem evidência", "a alíquota só vale no programa de incentivo", candidato.trecho_id, literal)
    if not any(contem_aliquota(_sem_reducoes(p, candidato.texto), aliquota) for p in pedacos):  # A47
        return Conferencia(
            "sem evidência", "a alíquota é de uma redução que só vale sob condição", candidato.trecho_id, literal
        )
    trazem = [p for p in pedacos if contem_aliquota(p, aliquota)]  # o que se grava é contínuo na lei
    if not trazem:
        return Conferencia("sem evidência", f"evidência não contém a alíquota {aliquota}", candidato.trecho_id, literal)
    return Conferencia("com evidência", casamento.motivo, candidato.trecho_id, trazem[0])


def _sem_reducoes(pedaco: str, texto: str) -> str:
    """O pedaço da lei sem o que cai nas frases de redução com condição (A47)."""
    inicio = texto.find(pedaco)
    if inicio < 0:
        return pedaco
    fora = list(pedaco)
    for i, f in reducoes_com_condicao(texto):
        for k in range(max(i, inicio), min(f, inicio + len(pedaco))):
            fora[k - inicio] = " "
    return "".join(fora)


def _marca(texto: str) -> str:
    if regras_gerais(texto):
        return " (regra geral)"
    if com_condicao(texto):
        return " (alíquota com condição: só vale no programa de incentivo, não é a do subitem)"
    if condicao_do_contribuinte(texto):  # A45
        return " (alíquota com condição do contribuinte: só vale para quem cumpre as condições, não é a do subitem)"
    if reducoes_com_condicao(texto):  # A47
        return " (alíquota de redução com condição: só vale para quem tem o benefício, não é a do subitem)"
    return ""


def mensagens(
    municipio: str, subitem: str, descricao: str, candidatos: list[busca.Candidato], livre: bool = False
) -> list[dict]:
    trechos = "\n\n".join(
        f"[{c.trecho_id}] {c.rotulo or ''}{_marca(c.texto)}\n{c.texto}"
        for c in candidatos
    )
    item = int(subitem.split(".")[0])
    pedido = f"Município: {municipio}\nSubitem {subitem}, do item {item}: {descricao}\n\nTrechos:\n\n{trechos}"
    sistema = SISTEMA + CAMPOS_LIVRES if livre else SISTEMA
    return [{"role": "system", "content": sistema}, {"role": "user", "content": pedido}]


def versao_do_spec(spec: Path) -> str:
    achado = re.search(r"(?m)^versao:\s*(\S+)", spec.read_text(encoding="utf-8"))
    if achado is None:
        raise ErroAgente(f"{spec.as_posix()} sem a linha versao:")
    return achado.group(1)


def tecnicas(config: llm.ArquivoModelos, nivel: int = 2) -> str:
    g, b = config.geracao, config.busca
    amostras = (
        f"; {g.amostras} amostras com temperatura {g.temperatura_amostras:g} e sementes a partir de {g.semente}"
        if nivel >= 3
        else ""
    )
    return (
        f"{NIVEIS[nivel]}; temperatura {g.temperatura:g}, semente {g.semente}{amostras}; {b.candidatos} candidatos do Índice "
        f"({config.embeddings.modelo_lote}, {config.reranker.modelo}) com as partes do artigo e a regra geral; "
        f"alíquota pelo subitem, pelo item ou pela regra geral; {PEDIDO}; {CONFERENCIA}"
    )


def _ordem_do_subitem(subitem: str) -> tuple[int, ...]:
    return tuple(int(p) for p in subitem.split("."))


def _pares(con: sqlite3.Connection, municipios: Iterable[int], subitens: Iterable[str]):
    todos_m = [c for (c,) in con.execute("SELECT codigo_ibge FROM municipio ORDER BY codigo_ibge")]
    todos_s = sorted((s for (s,) in con.execute("SELECT subitem_lc116 FROM servico")), key=_ordem_do_subitem)
    pedidos_m, pedidos_s = list(municipios), list(subitens)
    for codigo in pedidos_m:
        if codigo not in todos_m:
            raise ErroAgente(f"município {codigo} não está no Registro")
    for subitem in pedidos_s:
        if subitem not in todos_s:
            raise ErroAgente(f"subitem {subitem} não está no Registro")
    ms = [c for c in todos_m if not pedidos_m or c in pedidos_m]
    ss = [s for s in todos_s if not pedidos_s or s in pedidos_s]
    return [(c, s) for c in ms for s in ss]


def _gravar(con, execucao, codigo, subitem, dados, conferencia, bruta, candidatos):
    dados = dados or {}
    con.execute(
        "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, base_legal, vigencia_inicio, evidencia, "
        "trecho_id, confianca, execucao_id, situacao, motivo, resposta, candidatos) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            codigo, subitem, dados.get("aliquota_percentual"), dados.get("base_legal"), dados.get("vigencia_inicio"),
            conferencia.evidencia, conferencia.trecho_id, dados.get("confianca"), execucao, conferencia.situacao,
            conferencia.motivo, bruta, ",".join(str(c.trecho_id) for c in candidatos),
        ),
    )  # fmt: skip


def ler_resposta(bruta: str, livre: bool):
    """Os dados da resposta, ou a conferência `fora do esquema`. No nível 0 o JSON vem no meio do texto (A25)."""
    texto = bruta
    if livre:
        inicio, fim = bruta.find("{"), bruta.rfind("}")
        if inicio == -1 or fim < inicio:
            return Conferencia("fora do esquema", "a resposta não tem JSON")
        texto = bruta[inicio : fim + 1]
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError:
        return Conferencia("fora do esquema", "a resposta não é JSON")
    motivo = fora_do_esquema(dados)
    if motivo:
        return Conferencia("fora do esquema", motivo)
    return dados


@dataclass
class Tentativa:
    dados: dict | None
    conferencia: Conferencia
    bruta: str | None
    enviados: list
    conversa: list[dict] = field(default_factory=list)


def _tentar(cliente, modelo, nome, subitem, descricao, candidatos, nivel, temperatura=None, semente=None):
    livre = nivel == 0
    n = len(candidatos)
    while True:
        conversa = mensagens(nome, subitem, descricao, candidatos[:n], livre)
        try:
            bruta = cliente.conversar(modelo, conversa, None if livre else ESQUEMA, temperatura, semente)
            break
        except llm.ContextoExcedido as e:
            if n == 1:
                return Tentativa(None, Conferencia("fora do esquema", "pedido maior que o contexto"), str(e), candidatos[:1])
            n -= 1
    enviados = candidatos[:n]
    lido = ler_resposta(bruta, livre)
    if isinstance(lido, Conferencia):
        return Tentativa(None, lido, bruta, enviados, conversa)
    return Tentativa(lido, conferir(lido, enviados, subitem), bruta, enviados, conversa)


def _votar(tentativas: list[Tentativa]) -> Tentativa:
    """A27: maioria entre as amostras com evidência válida, por alíquota; empate não decide."""
    validas = [t for t in tentativas if t.conferencia.situacao == "com evidência"]
    votos = Counter(round(t.dados["aliquota_percentual"], 2) for t in validas)
    placar = ", ".join(f"{a:g}: {n}" for a, n in votos.most_common())
    if votos:
        (primeira, n), *resto = votos.most_common()
        if resto and resto[0][1] == n:
            base = next(t for t in tentativas if t.dados and t.dados.get("aliquota_percentual") is not None)
            return Tentativa(
                base.dados, Conferencia("sem evidência", f"empate na votação ({placar})"), base.bruta, base.enviados,
                base.conversa,
            )  # fmt: skip
        escolhida = next(t for t in validas if round(t.dados["aliquota_percentual"], 2) == primeira)
        c = escolhida.conferencia
        return Tentativa(
            escolhida.dados, Conferencia(c.situacao, f"votos {placar}", c.trecho_id, c.evidencia), escolhida.bruta,
            escolhida.enviados, escolhida.conversa,
        )  # fmt: skip
    # nenhuma válida: a primeira que deu alíquota, senão a primeira
    return next((t for t in tentativas if t.dados and t.dados.get("aliquota_percentual") is not None), tentativas[0])


def _refinar(cliente, modelo, subitem, recusada: Tentativa) -> Tentativa:
    """A28: um pedido a mais, com a resposta recusada e o motivo, conferido de novo."""
    conversa = [
        *recusada.conversa,
        {"role": "assistant", "content": recusada.bruta},
        {"role": "user", "content": REFINAR.format(motivo=recusada.conferencia.motivo)},
    ]
    try:
        bruta = cliente.conversar(modelo, conversa, ESQUEMA)
    except llm.ContextoExcedido:
        return recusada
    lido = ler_resposta(bruta, False)
    if isinstance(lido, Conferencia):
        return recusada
    return Tentativa(lido, conferir(lido, recusada.enviados, subitem), bruta, recusada.enviados, conversa)


def _um_par(cliente, modelo, con, nome, codigo, subitem, descricao, nivel=2):
    """Devolve (dados, conferência, resposta bruta, candidatos enviados)."""
    candidatos = busca.buscar(con, cliente, codigo, subitem)
    if not candidatos:
        return None, Conferencia("sem trechos"), None, []
    t = _responder(cliente, modelo, nome, subitem, descricao, candidatos, nivel)
    return t.dados, t.conferencia, t.bruta, t.enviados


def _responder(cliente, modelo, nome, subitem, descricao, candidatos, nivel) -> Tentativa:
    """Uma resposta até o nível 2; amostras com votação no 3; no 4, mais um pedido se a votação não deu evidência."""
    if nivel < 3:
        return _tentar(cliente, modelo, nome, subitem, descricao, candidatos, nivel)
    g = cliente.config.geracao
    amostras = [
        _tentar(cliente, modelo, nome, subitem, descricao, candidatos, nivel, g.temperatura_amostras, g.semente + i)
        for i in range(g.amostras)
    ]
    t = _votar(amostras)
    if nivel >= 4 and t.conferencia.situacao == "sem evidência" and t.conversa and t.bruta:
        t = _refinar(cliente, modelo, subitem, t)
    return t


def extrair(
    caminho: Path,
    spec: Path,
    config: llm.ArquivoModelos,
    nome_modelo: str,
    municipios: Iterable[int] = (),
    subitens: Iterable[str] = (),
    continuar: int | None = None,
    ao_terminar_par=None,
    nivel: int = 2,
) -> Resumo:
    if nome_modelo not in config.modelos:
        raise ErroAgente(
            f"modelo {nome_modelo} não está em config/modelos.yaml (há: {', '.join(sorted(config.modelos))})"
        )
    modelo = config.modelos[nome_modelo]
    cliente = llm.Cliente(config)
    with banco.conectar(caminho) as con:
        pares = _pares(con, municipios, subitens)
        codigos = sorted({c for c, _ in pares})
        faltam = sum(
            busca.faltam_vetores(con, busca.trechos_do_municipio(con, c), config.embeddings.modelo_lote)
            for c in codigos
        )
        if faltam:
            raise ErroAgente(f"{faltam} trechos sem vetor; rode agents-iss indexar")
        if continuar is None:
            execucao = con.execute(
                "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(UTC).isoformat(timespec="seconds"), modelo.arquivo, modelo.quantizacao,
                    tecnicas(config, nivel), modelo.adaptador_sha256, versao_do_spec(spec),
                ),
            ).lastrowid  # fmt: skip
            feitos = set()
        else:
            linha = con.execute(
                "SELECT modelo, tecnicas, adaptador_sha256 FROM execucao WHERE id = ?", (continuar,)
            ).fetchone()
            if linha is None:
                raise ErroAgente(f"execução {continuar} não existe")
            if linha[0] != modelo.arquivo or linha[2] != modelo.adaptador_sha256:  # Z04
                raise ErroAgente(f"execução {continuar} é de outro modelo ou adaptador, não de {nome_modelo}")
            if not linha[1].startswith(f"nível {nivel}:"):
                raise ErroAgente(f"execução {continuar} é de outro nível ({linha[1].split(':')[0]}); use o mesmo --nivel")
            execucao = continuar
            feitos = set(con.execute("SELECT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = ?", (continuar,)))
        nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
        descricoes = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
    resumo = Resumo(execucao, nome_modelo)
    pausa = arquivo_de_pausa(caminho)
    try:
        for codigo, subitem in pares:
            if (codigo, subitem) in feitos:
                continue
            if pausa.exists():
                resumo.pausado = True
                break
            # cada par numa transação: interrompido no meio, nada dele fica gravado e a retomada o refaz
            with banco.conectar(caminho) as con:
                try:
                    dados, conferencia, bruta, enviados = _um_par(
                        cliente, modelo.nome_no_servidor, con, nomes[codigo], codigo, subitem, descricoes[subitem],
                        nivel,
                    )  # fmt: skip
                except (llm.ErroServidor, busca.ErroIndice) as e:
                    raise ParouNoMeio(
                        f"execução {execucao} parou em {nomes[codigo]}, subitem {subitem}: {e}. "
                        f"Os pares já feitos ficaram gravados; retome com --continuar {execucao}"
                    ) from e
                _gravar(con, execucao, codigo, subitem, dados, conferencia, bruta, enviados)
            resumo.situacoes[conferencia.situacao] += 1
            if ao_terminar_par:
                ao_terminar_par(codigo, subitem, conferencia.situacao)
    except KeyboardInterrupt:
        resumo.interrompido = True
    if resumo.pausado or resumo.interrompido:
        descarregar(cliente, resumo.avisos)
    return resumo


def descarregar(cliente: llm.Cliente, avisos: list[str]) -> None:
    """Tira os modelos da GPU e da RAM; se o llama-swap não responder, fica só o aviso."""
    try:
        cliente.descarregar()
    except llm.ErroServidor as e:
        avisos.append(f"não consegui descarregar os modelos do llama-swap: {e}")


@dataclass
class ResumoMatriz:
    feitas: list[str] = field(default_factory=list)
    parada: str | None = None  # a célula em que a matriz pausou ou foi interrompida
    interrompida: bool = False
    avisos: list[str] = field(default_factory=list)


def ler_celula(texto: str, config: llm.ArquivoModelos) -> tuple[str, int]:
    nome, _, nivel = texto.partition(":")
    if not nivel.isdigit() or int(nivel) not in NIVEIS:
        raise ErroAgente(f"célula {texto} inválida: use MODELO:NÍVEL, com nível de 0 a 4 (como qwen3-4b:2)")
    if nome not in config.modelos:
        raise ErroAgente(
            f"célula {texto}: modelo {nome} não está em config/modelos.yaml (há: {', '.join(sorted(config.modelos))})"
        )
    return nome, int(nivel)


def _situacao_da_celula(con, config, nome_modelo: str, nivel: int, pares) -> tuple[int | None, bool]:
    """A execução da célula (mesmo modelo, adaptador e técnicas) e se ela já cobre todos os pares."""
    ids = [
        i
        for (i,) in con.execute(
            "SELECT id FROM execucao WHERE modelo = ? AND tecnicas = ? AND adaptador_sha256 IS ? ORDER BY id DESC",
            (config.modelos[nome_modelo].arquivo, tecnicas(config, nivel), config.modelos[nome_modelo].adaptador_sha256),
        )
    ]
    for i in ids:
        feitos = set(con.execute("SELECT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = ?", (i,)))
        if set(pares) <= feitos:
            return i, True
    return (ids[0] if ids else None), False


def matriz(
    caminho: Path,
    spec: Path,
    config: llm.ArquivoModelos,
    celulas: list[str],
    municipios: Iterable[int] = (),
    subitens: Iterable[str] = (),
    ao_terminar_par=None,
    avisar=print,
    tentativas: int = 3,
    espera: float = 30,
) -> ResumoMatriz:
    """Roda as células que faltam, uma por vez. Pode parar a qualquer hora: rodar de novo retoma de onde parou."""
    if not celulas:
        raise ErroAgente("nenhuma célula: liste em `matriz` no config/modelos.yaml ou passe --celula MODELO:NÍVEL")
    lidas = [ler_celula(c, config) for c in celulas]
    municipios, subitens = list(municipios), list(subitens)
    with banco.conectar(caminho) as con:
        pares = _pares(con, municipios, subitens)
    resumo = ResumoMatriz()
    pausa = arquivo_de_pausa(caminho)
    for nome_modelo, nivel in lidas:
        rotulo = f"{nome_modelo} nível {nivel}"
        falhas = 0
        while True:
            with banco.conectar(caminho) as con:
                execucao, completa = _situacao_da_celula(con, config, nome_modelo, nivel, pares)
            if completa:
                avisar(f"{rotulo}: execução {execucao} já completa")
                resumo.feitas.append(rotulo)
                break
            if pausa.exists():
                resumo.parada = rotulo
                descarregar(llm.Cliente(config), resumo.avisos)
                return resumo
            avisar(f"{rotulo}: " + (f"continua a execução {execucao}" if execucao else "nova execução"))
            try:
                parcial = extrair(
                    caminho, spec, config, nome_modelo, municipios, subitens, execucao, ao_terminar_par, nivel
                )
            except ParouNoMeio as e:
                falhas += 1
                if falhas > tentativas:
                    raise
                avisar(f"{rotulo}: {e}; nova tentativa ({falhas} de {tentativas}) em {espera:g} s")
                time.sleep(espera)
                continue
            resumo.avisos += parcial.avisos
            if parcial.pausado or parcial.interrompido:
                resumo.parada = f"{rotulo} (execução {parcial.execucao_id})"
                resumo.interrompida = parcial.interrompido
                return resumo
    descarregar(llm.Cliente(config), resumo.avisos)
    return resumo


@dataclass
class ResumoReconferencia:
    feitas: list[tuple[int, int, int]] = field(default_factory=list)  # (original, nova, pares que mudaram)
    puladas: list[str] = field(default_factory=list)


def _nivel_de(tecnicas: str) -> int | None:
    achado = re.match(r"nível (\d)", tecnicas or "")
    return int(achado.group(1)) if achado else None


def _candidatos_gravados(con: sqlite3.Connection, ids: str) -> list[busca.Candidato]:
    candidatos = []
    for texto in (ids or "").split(","):
        if not texto.strip():
            continue
        linha = con.execute("SELECT rotulo, texto FROM trecho WHERE id = ?", (int(texto),)).fetchone()
        if linha is None:
            raise ErroAgente(f"o trecho {texto} de um achado não existe mais no banco; nada foi reconferido")
        candidatos.append(busca.Candidato(int(texto), linha[0], linha[1], 0.0))
    return candidatos


def _reconferir_uma(caminho: Path, spec: Path, origem: int) -> tuple[int, int]:
    """E01, E04, E05: copia a execução numa transação, passando de novo pela conferência as respostas lidas."""
    with banco.conectar(caminho) as con:
        modelo, quantizacao, velhas, adaptador = con.execute(
            "SELECT modelo, quantizacao, tecnicas, adaptador_sha256 FROM execucao WHERE id = ?", (origem,)
        ).fetchone()
        nivel = _nivel_de(velhas)
        nova = con.execute(
            "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, adaptador_sha256, versao_spec, origem_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                datetime.now(UTC).isoformat(timespec="seconds"), modelo, quantizacao, _com_conferencia_atual(velhas),
                adaptador, versao_do_spec(spec), origem,
            ),
        ).lastrowid  # fmt: skip
        mudaram = 0
        linhas = con.execute(
            "SELECT codigo_ibge, subitem_lc116, aliquota, base_legal, vigencia_inicio, evidencia, trecho_id, confianca, "
            "situacao, motivo, resposta, candidatos FROM achado WHERE execucao_id = ? ORDER BY id",
            (origem,),
        ).fetchall()
        for codigo, subitem, *resto in linhas:
            situacao, bruta, ids = resto[6], resto[8], resto[9]
            lido = ler_resposta(bruta, nivel == 0) if situacao in _CONFERIDAS and bruta else None
            if lido is None or isinstance(lido, Conferencia):
                con.execute(
                    "INSERT INTO achado (codigo_ibge, subitem_lc116, aliquota, base_legal, vigencia_inicio, evidencia, "
                    "trecho_id, confianca, situacao, motivo, resposta, candidatos, execucao_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (codigo, subitem, *resto, nova),
                )
                continue
            candidatos = _candidatos_gravados(con, ids)
            conferencia = conferir(lido, candidatos, subitem)
            mudaram += conferencia.situacao != situacao
            _gravar(con, nova, codigo, subitem, lido, conferencia, bruta, candidatos)
    return nova, mudaram


_CONFERIDAS = ("com evidência", "sem evidência", "não encontrou")


def _conferencia_atual(tecnicas: str) -> bool:
    return tecnicas.endswith(f"; {CONFERENCIA}")


def _com_conferencia_atual(tecnicas: str) -> str:
    """A37: troca a conferência anterior, se houver, pela atual."""
    for anterior in CONFERENCIAS_ANTERIORES:
        if tecnicas.endswith(f"; {anterior}"):
            tecnicas = tecnicas[: -len(f"; {anterior}")]
    return f"{tecnicas}; {CONFERENCIA}"


def reconferir(caminho: Path, spec: Path, pedidas: list[int] | None = None) -> ResumoReconferencia:
    """Aplica a conferência atual às respostas gravadas, sem chamar o modelo (E01 a E06)."""
    with banco.conectar(caminho) as con:
        execucoes = {
            i: (tecnicas, origem)
            for i, tecnicas, origem in con.execute("SELECT id, tecnicas, origem_id FROM execucao ORDER BY id")
        }
    reconferidas = {
        origem: i for i, (tecnicas, origem) in execucoes.items() if origem is not None and _conferencia_atual(tecnicas)
    }
    for i in pedidas or []:
        if i not in execucoes:
            raise ErroAgente(f"execução {i} não existe")
        nivel = _nivel_de(execucoes[i][0])
        if nivel is not None and nivel >= 3 and not _conferencia_atual(execucoes[i][0]):
            raise ErroAgente(
                f"a execução {i} é do nível {nivel}: ela guarda só a amostra escolhida, e a votação depende das "
                "outras; para medir a conferência atual, rode a célula de novo com agents-iss matriz"
            )
    resumo = ResumoReconferencia()
    originais = [i for i, (tecnicas, origem) in execucoes.items() if origem is None and not _conferencia_atual(tecnicas)]
    for i in pedidas or originais:
        tecnicas, _ = execucoes[i]
        nivel = _nivel_de(tecnicas)
        if _conferencia_atual(tecnicas):
            resumo.puladas.append(f"execução {i} já usa a conferência atual")
        elif i in reconferidas:
            resumo.puladas.append(f"execução {i} já reconferida (execução {reconferidas[i]})")
        elif nivel is None:
            resumo.puladas.append(f"execução {i} não diz o nível de harness")
        elif nivel >= 3:
            resumo.puladas.append(
                f"execução {i} é do nível {nivel} e guarda só a amostra escolhida; rode de novo com agents-iss matriz"
            )
        else:
            nova, mudaram = _reconferir_uma(caminho, spec, i)
            resumo.feitas.append((i, nova, mudaram))
    return resumo
