"""C5 · Agente extrator (RF-08, RF-09, RNF-04).

Para cada par (município, subitem): busca os candidatos no Índice, pede ao modelo a resposta no esquema da
seção 6 do SPEC (imposto por gramática no llama.cpp), confere o esquema e a evidência e grava o achado.
Cada par é gravado ao terminar, então uma execução interrompida continua com `--continuar`.
"""

import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .. import banco, llm
from ..indice import busca

NIVEL = "nível 2: gramática do esquema, evidência literal no trecho citado"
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
- Quando o trecho traz várias redações do mesmo dispositivo, vale a última.
- A alíquota mínima do imposto (o piso de 2%, "não poderá ser inferior a") não é a alíquota do subitem.
- Vale a alíquota sem condição. A que depende de condição do contribuinte (requerimento, certificado, \
estar em dia com o fisco, região, contratar com o município, programa de incentivo) não é a do subitem; \
cite-a em observacao e procure a que vale sem condição, que costuma ser a regra geral.
- Achando, responda encontrou true, a alíquota em pontos percentuais (5% é 5), a base legal (lei e artigo), o número do trecho em trecho_id e, em evidencia, uma cópia literal e contínua do trecho com a frase que fixa a alíquota. Nos casos (2) e (3), diga em observacao de qual deles veio e use confianca media ou baixa.
- Se nenhum trecho permite chegar à alíquota, responda encontrou false, com alíquota, evidência e trecho vazios (null).
- Valor fixo (em UFM, UFIR ou reais, por ano ou por mês) não é alíquota; a alíquota é um percentual do \npreço do serviço.
- confianca: alta, media ou baixa."""


class ErroAgente(Exception):
    pass


@dataclass
class Resumo:
    execucao_id: int
    modelo: str
    situacoes: Counter = field(default_factory=Counter)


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
    r"(?:\b(?:itens?|subitens?|arts?|artigos?|lei|incisos?|anexos?|n|e)\.?\s*[º°o.]?\s*|,\s*)$", re.I
)


# A22: a evidência fixa o piso do imposto, não a alíquota do serviço
_PISO = re.compile(r"al[ií]quota\s+m[ií]nima|inferior\s+a", re.I)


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
        )
        if solto_valido:
            return True
    simples = _sem_acento(evidencia.lower())
    for palavra, meio in re.findall(r"\b(" + "|".join(_EXTENSO) + r")( e meio)? por cento", simples):
        if abs(_EXTENSO[palavra] + (0.5 if meio else 0) - aliquota) <= 0.01:
            return True
    return False


def localizar(evidencia: str, texto: str) -> str | None:
    """A evidência como está no trecho, se aparece nele; só os espaços podem diferir."""
    palavras = evidencia.split()
    if not palavras:
        return None
    achado = re.search(r"\s+".join(map(re.escape, palavras)), texto)
    return achado.group(0) if achado else None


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
    resto = achado.group(2)
    if resto and " ".join(resto.split()) != " ".join((por_id[achado.group(1)].rotulo or "").split()):
        return None
    return achado.group(1)


_CODIGO = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{2})(?![\d.])")
_ITENS = re.compile(r"\bitens?\s+((?:\d{1,2}(?![\d.])(?:\s*(?:,|\be\b)\s*)?)+)", re.I)


def fora_da_lista(evidencia: str, subitem: str) -> bool:
    """A24: a evidência enumera subitens ou itens e não cita o subitem pedido nem o item dele."""
    lista = re.split(r"\b(?:exceto|salvo)\b", evidencia, maxsplit=1, flags=re.I)[0]
    codigos = {(int(i), int(s)) for i, s in _CODIGO.findall(lista)}
    itens = {int(n) for m in _ITENS.finditer(lista) for n in re.findall(r"\d+", m.group(1))}
    if len(codigos) < 2 and not itens:
        return False
    item, sub = (int(x) for x in subitem.split("."))
    return (item, sub) not in codigos and item not in itens


def conferir(dados: dict, candidatos: list[busca.Candidato], subitem: str | None = None) -> Conferencia:
    """RF-09: só fica `com evidência` a resposta coerente cuja evidência está no trecho citado e traz a alíquota."""
    aliquota, evidencia, citado = dados["aliquota_percentual"], dados["evidencia"], dados["trecho_id"]
    if not dados["encontrou"]:
        if aliquota is not None:
            return Conferencia("sem evidência", "respondeu que não encontrou, mas deu alíquota")
        return Conferencia("não encontrou")
    if aliquota is None or not evidencia or citado is None:
        return Conferencia("sem evidência", "encontrou sem alíquota, evidência ou trecho", evidencia=evidencia)
    por_id = {str(c.trecho_id): c for c in candidatos}
    candidato = por_id.get(_numero_citado(citado, por_id) or citado.strip())
    if candidato is None:
        return Conferencia("sem evidência", f"trecho {citado} não estava entre os candidatos", evidencia=evidencia)
    if len(" ".join(evidencia.split())) < EVIDENCIA_MINIMA:
        return Conferencia(
            "sem evidência", f"evidência com menos de {EVIDENCIA_MINIMA} caracteres", candidato.trecho_id, evidencia
        )
    literal = localizar(evidencia, candidato.texto)
    if literal is None:  # A18: a evidência pode estar em outra parte enviada, como a vizinha do artigo
        outro = next((c for c in candidatos if localizar(evidencia, c.texto) is not None), None)
        if outro is not None:
            candidato, literal = outro, localizar(evidencia, outro.texto)
    if literal is None:
        return Conferencia(
            "sem evidência", f"evidência não está no trecho {candidato.trecho_id}", candidato.trecho_id, evidencia
        )
    if not contem_aliquota(literal, aliquota):
        return Conferencia("sem evidência", f"evidência não contém a alíquota {aliquota}", candidato.trecho_id, literal)
    if subitem and fora_da_lista(literal, subitem):
        return Conferencia(
            "sem evidência", f"a evidência enumera subitens e não cita o {subitem}", candidato.trecho_id, literal
        )
    return Conferencia("com evidência", None, candidato.trecho_id, literal)


def mensagens(municipio: str, subitem: str, descricao: str, candidatos: list[busca.Candidato]) -> list[dict]:
    trechos = "\n\n".join(f"[{c.trecho_id}] {c.rotulo or ''}\n{c.texto}" for c in candidatos)
    item = int(subitem.split(".")[0])
    pedido = f"Município: {municipio}\nSubitem {subitem}, do item {item}: {descricao}\n\nTrechos:\n\n{trechos}"
    return [{"role": "system", "content": SISTEMA}, {"role": "user", "content": pedido}]


def versao_do_spec(spec: Path) -> str:
    achado = re.search(r"(?m)^versao:\s*(\S+)", spec.read_text(encoding="utf-8"))
    if achado is None:
        raise ErroAgente(f"{spec.as_posix()} sem a linha versao:")
    return achado.group(1)


def tecnicas(config: llm.ArquivoModelos) -> str:
    g, b = config.geracao, config.busca
    return (
        f"{NIVEL}; temperatura {g.temperatura:g}, semente {g.semente}; {b.candidatos} candidatos do Índice "
        f"({config.embeddings.modelo_lote}, {config.reranker.modelo}) com as partes do artigo e a regra geral; "
        "alíquota pelo subitem, pelo item ou pela regra geral"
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


def _um_par(cliente, modelo, con, nome, codigo, subitem, descricao):
    """Devolve (dados, conferência, resposta bruta, candidatos enviados)."""
    candidatos = busca.buscar(con, cliente, codigo, subitem)
    if not candidatos:
        return None, Conferencia("sem trechos"), None, []
    n = len(candidatos)
    while True:
        try:
            bruta = cliente.conversar(modelo, mensagens(nome, subitem, descricao, candidatos[:n]), ESQUEMA)
            break
        except llm.ContextoExcedido as e:
            if n == 1:
                return None, Conferencia("fora do esquema", "pedido maior que o contexto"), str(e), candidatos[:1]
            n -= 1
    enviados = candidatos[:n]
    try:
        dados = json.loads(bruta)
    except json.JSONDecodeError:
        return None, Conferencia("fora do esquema", "a resposta não é JSON"), bruta, enviados
    motivo = fora_do_esquema(dados)
    if motivo:
        return None, Conferencia("fora do esquema", motivo), bruta, enviados
    return dados, conferir(dados, enviados, subitem), bruta, enviados


def extrair(
    caminho: Path,
    spec: Path,
    config: llm.ArquivoModelos,
    nome_modelo: str,
    municipios: Iterable[int] = (),
    subitens: Iterable[str] = (),
    continuar: int | None = None,
    ao_terminar_par=None,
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
                "VALUES (?, ?, ?, ?, NULL, ?)",
                (
                    datetime.now(UTC).isoformat(timespec="seconds"), modelo.arquivo, modelo.quantizacao,
                    tecnicas(config), versao_do_spec(spec),
                ),
            ).lastrowid  # fmt: skip
            feitos = set()
        else:
            linha = con.execute("SELECT modelo FROM execucao WHERE id = ?", (continuar,)).fetchone()
            if linha is None:
                raise ErroAgente(f"execução {continuar} não existe")
            if linha[0] != modelo.arquivo:
                raise ErroAgente(f"execução {continuar} é do modelo {linha[0]}, não de {nome_modelo}")
            execucao = continuar
            feitos = set(con.execute("SELECT codigo_ibge, subitem_lc116 FROM achado WHERE execucao_id = ?", (continuar,)))
        nomes = dict(con.execute("SELECT codigo_ibge, nome || '/' || uf FROM municipio"))
        descricoes = dict(con.execute("SELECT subitem_lc116, descricao FROM servico"))
    resumo = Resumo(execucao, nome_modelo)
    for codigo, subitem in pares:
        if (codigo, subitem) in feitos:
            continue
        with banco.conectar(caminho) as con:
            try:
                dados, conferencia, bruta, enviados = _um_par(
                    cliente, modelo.nome_no_servidor, con, nomes[codigo], codigo, subitem, descricoes[subitem]
                )
            except (llm.ErroServidor, busca.ErroIndice) as e:
                raise ErroAgente(
                    f"execução {execucao} parou em {nomes[codigo]}, subitem {subitem}: {e}. "
                    f"Os pares já feitos ficaram gravados; retome com --continuar {execucao}"
                ) from e
            _gravar(con, execucao, codigo, subitem, dados, conferencia, bruta, enviados)
        resumo.situacoes[conferencia.situacao] += 1
        if ao_terminar_par:
            ao_terminar_par(codigo, subitem, conferencia.situacao)
    return resumo
