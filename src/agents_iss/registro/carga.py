"""Carga do Registro: YAML validado, com erros que apontam arquivo, linha e campo (RF-01)."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from .modelos import ArquivoMunicipios, ArquivoServicos, Municipio, Servico

MENSAGENS = {
    "missing": "campo obrigatório ausente",
    "extra_forbidden": "campo desconhecido",
    "int_type": "deve ser um número inteiro, sem aspas",
    "string_type": "deve ser texto; ponha entre aspas o que parece número",
    "bool_type": "deve ser true ou false",
    "string_pattern_mismatch": "formato inválido; o subitem se escreve como \"1.01\"",
    "string_too_short": "não pode ficar vazio",
    "greater_than_equal": "o código do IBGE tem 7 dígitos",
    "greater_than": "deve ser maior que zero",
    "float_parsing": "deve ser um número",
    "int_parsing": "deve ser um número inteiro",
    "less_than_equal": "o código do IBGE tem 7 dígitos",
    "literal_error": "valor não aceito",
    "too_short": "a lista não pode ficar vazia",
    "list_type": "deve ser uma lista",
    "model_type": "deve ser um bloco com campos",
}


@dataclass(frozen=True)
class Problema:
    arquivo: str
    mensagem: str
    linha: int | None = None
    campo: str | None = None

    def __str__(self) -> str:
        onde = [self.arquivo]
        if self.linha is not None:
            onde.append(f"linha {self.linha}")
        if self.campo:
            onde.append(f"campo {self.campo}")
        return f"{', '.join(onde)}: {self.mensagem}"


class ErroRegistro(Exception):
    def __init__(self, problemas: list[Problema]):
        super().__init__("\n".join(str(p) for p in problemas))
        self.problemas = problemas


@dataclass(frozen=True)
class Documento:
    """Um arquivo do Registro: o caminho e a árvore YAML, para localizar linhas."""

    arquivo: str
    raiz: yaml.Node

    def linha(self, *caminho: str | int) -> int:
        """Linha do campo; se ele não existe, a do bloco mais próximo que o contém."""
        no, linha = self.raiz, self.raiz.start_mark.line + 1
        for parte in caminho:
            if isinstance(no, yaml.MappingNode):
                par = next(((c, v) for c, v in no.value if c.value == str(parte)), None)
                if par is None:
                    break
                linha, no = par[0].start_mark.line + 1, par[1]
            elif isinstance(no, yaml.SequenceNode) and isinstance(parte, int) and parte < len(no.value):
                no = no.value[parte]
                linha = no.start_mark.line + 1
            else:
                break
        return linha

    def problema(self, mensagem: str, *caminho: str | int) -> Problema:
        return Problema(self.arquivo, mensagem, self.linha(*caminho), nome_do_campo(caminho))


@dataclass(frozen=True)
class Registro:
    municipios: list[Municipio]
    servicos: list[Servico]
    doc_municipios: Documento
    doc_servicos: Documento


def nome_do_campo(caminho: tuple) -> str:
    nome = ""
    for parte in caminho:
        nome += f"[{parte}]" if isinstance(parte, int) else f".{parte}" if nome else str(parte)
    return nome


def _chaves_repetidas(no: yaml.Node, caminho: tuple, vistos: set) -> Iterator[tuple[int, tuple]]:
    if id(no) in vistos:
        return
    vistos.add(id(no))
    if isinstance(no, yaml.MappingNode):
        chaves = set()
        for chave, valor in no.value:
            nome = str(chave.value)
            if nome in chaves:
                yield chave.start_mark.line + 1, (*caminho, nome)
            chaves.add(nome)
            yield from _chaves_repetidas(valor, (*caminho, nome), vistos)
    elif isinstance(no, yaml.SequenceNode):
        for i, item in enumerate(no.value):
            yield from _chaves_repetidas(item, (*caminho, i), vistos)


def ler[T: BaseModel](caminho: Path, esquema: type[T]) -> tuple[T, Documento]:
    arquivo = caminho.as_posix()

    def falha(mensagem: str, linha: int | None = None, campo: str | None = None) -> ErroRegistro:
        return ErroRegistro([Problema(arquivo, mensagem, linha, campo)])

    try:
        bruto = caminho.read_bytes()
    except OSError as e:
        raise falha(f"não foi possível ler o arquivo ({e.strerror})") from None
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise falha("o arquivo não está em UTF-8", bruto[: e.start].count(b"\n") + 1) from None

    leitor = None
    try:
        leitor = yaml.SafeLoader(texto)
        raiz = leitor.get_single_node()
        if raiz is None:
            raise falha("arquivo vazio", 1)
        repetidas = list(_chaves_repetidas(raiz, (), set()))
        if repetidas:
            raise ErroRegistro(
                [Problema(arquivo, "chave repetida", linha, nome_do_campo(c)) for linha, c in repetidas]
            )
        dados = leitor.construct_document(raiz)
    except yaml.MarkedYAMLError as e:
        marca = e.problem_mark or e.context_mark
        raise falha(f"YAML inválido: {e.problem}", marca.line + 1 if marca else None) from None
    except (yaml.YAMLError, ValueError) as e:
        raise falha(f"YAML inválido: {e}") from None
    finally:
        if leitor is not None:
            leitor.dispose()

    doc = Documento(arquivo, raiz)
    try:
        return esquema.model_validate(dados), doc
    except ValidationError as e:
        problemas = []
        for erro in e.errors():
            mensagem = MENSAGENS.get(erro["type"], erro["msg"].removeprefix("Value error, "))
            if erro["type"] != "missing" and isinstance(erro["input"], (str, int, float)):
                mensagem += f" (valor lido: {erro['input']!r})"
            problemas.append(doc.problema(mensagem, *erro["loc"]))
        raise ErroRegistro(problemas) from None


def _repetidos(doc: Documento, itens: list[tuple[tuple, object]]) -> list[Problema]:
    primeiro: dict[object, tuple] = {}
    problemas = []
    for caminho, valor in itens:
        if valor in primeiro:
            linha = doc.linha(*primeiro[valor])
            problemas.append(doc.problema(f"valor {valor!r} repetido; já aparece na linha {linha}", *caminho))
        else:
            primeiro[valor] = caminho
    return problemas


def carregar(pasta: Path) -> Registro:
    """Lê municipios.yaml e servicos.yaml. Levanta ErroRegistro com todos os problemas achados."""
    problemas: list[Problema] = []
    lidos = []
    for nome, esquema in (("municipios.yaml", ArquivoMunicipios), ("servicos.yaml", ArquivoServicos)):
        try:
            lidos.append(ler(pasta / nome, esquema))
        except ErroRegistro as e:
            problemas += e.problemas
            lidos.append(None)

    if lidos[0]:
        dados, doc = lidos[0]
        municipios = list(enumerate(dados.municipios))
        problemas += _repetidos(doc, [(("municipios", i, "codigo_ibge"), m.codigo_ibge) for i, m in municipios])
        for i, m in municipios:
            problemas += _repetidos(
                doc, [(("municipios", i, "fontes", j, "url"), f.url) for j, f in enumerate(m.fontes)]
            )
    if lidos[1]:
        dados, doc = lidos[1]
        problemas += _repetidos(
            doc, [(("servicos", i, "subitem_lc116"), s.subitem_lc116) for i, s in enumerate(dados.servicos)]
        )

    if problemas:
        raise ErroRegistro(problemas)
    (municipios, doc_m), (servicos, doc_s) = lidos
    return Registro(municipios.municipios, servicos.servicos, doc_m, doc_s)
