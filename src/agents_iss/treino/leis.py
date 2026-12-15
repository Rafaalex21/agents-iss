"""Leis de treino pelo SAPL das câmaras (T-24, RF-19).

Sorteia municípios fora do Registro principal que têm alíquota vigente no extrato, procura o SAPL da
câmara em `sapl.<cidade>.<uf>.leg.br`, busca as leis tributárias na API do SAPL e grava um Registro de
treino no mesmo formato de `config/municipios.yaml`. A coleta segue pelos comandos de sempre.
"""

import io
import json
import os
import random
import re
import shutil
import socket
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

import yaml

from ..coletor.config import ArquivoColeta
from ..coletor.rede import ClienteEducado, Pendencia
from ..nfse.extrato import CABECALHO
from ..registro.modelos import ArquivoMunicipios

SEMENTE = 24
MIN_SERVICOS = 10  # dos serviços do Registro, vigentes no extrato (L02)
MAX_PAGINAS = 5
TERMOS = ("tribut", "imposto sobre servi", "issqn")
MAX_ISS, MAX_ALTERACOES = 3, 2
GRUPO = "Treino"
# Arquivos de config/ que não vão para o Registro de treino: o gabarito e a lista de municípios são dos 30
NAO_COPIAR = {"municipios.yaml", "gabarito.yaml", "treino.yaml"}

_CODIGO = re.compile(r"c[óo]digo\s+tribut", re.IGNORECASE)
_ISS = re.compile(r"\bISS(?:QN)?\b|imposto\s+sobre\s+servi", re.IGNORECASE)
_ALTERA = re.compile(r"\b(?:altera|modifica|acrescenta|revoga|d[áa]\s+nova\s+reda)", re.IGNORECASE)


class ErroDescoberta(Exception):
    pass


# ---------- sorteio ----------


def endereco(nome: str, uf: str) -> str:
    """O endereço do SAPL da câmara pelo padrão do Interlegis (L03)."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return f"sapl.{re.sub(r'[^a-z0-9]', '', sem_acento)}.{uf.lower()}.leg.br"


def vigentes_no_extrato(arquivo: Path, servico_de: dict[str, str]) -> dict[int, int]:
    """Quantos serviços do Registro cada município tem com alíquota vigente no extrato.

    `servico_de` leva o código nacional (NN.NN.NN) ao subitem da LC 116.
    """
    contagem: dict[int, set[str]] = {}
    with zipfile.ZipFile(arquivo) as pacote:
        textos = [n for n in pacote.namelist() if n.lower().endswith(".txt")]
        if len(textos) != 1:
            raise ErroDescoberta(f"o extrato {arquivo.name} deveria ter um único arquivo de texto")
        with pacote.open(textos[0]) as bruto:
            texto = io.TextIOWrapper(bruto, encoding="utf-8-sig")
            if texto.readline().rstrip("\n") != CABECALHO:
                raise ErroDescoberta(f"o extrato {arquivo.name} não tem o leiaute esperado; rode: agents-iss nfse perfilar")
            for linha in texto:
                partes = linha.rstrip("\n").split(";")
                codigo, servico, aliquota, fim = partes[0], partes[3], partes[5], partes[7]
                subitem = servico_de.get(servico[:8])
                if subitem and aliquota and not fim and servico[9:] == "000":
                    contagem.setdefault(int(codigo), set()).add(subitem)
    return {c: len(s) for c, s in contagem.items()}


def escolher(vigentes: dict[int, int], excluir: set[int], semente: int = SEMENTE) -> list[int]:
    """Candidatos em ordem de sorteio fixa (L01, L02, L12)."""
    codigos = sorted(c for c, n in vigentes.items() if n >= MIN_SERVICOS and c not in excluir)
    random.Random(semente).shuffle(codigos)
    return codigos


# ---------- API do SAPL ----------


def _no_endereco(link: str, host: str, origem: str) -> str:
    """URL absoluta, no esquema e no endereço de onde veio a resposta (L11)."""
    partes = urlsplit(urljoin(origem + "/", link))
    if (partes.hostname or "").lower() == host.lower():
        o = urlsplit(origem)
        partes = partes._replace(scheme=o.scheme, netloc=o.netloc)
    return urlunsplit(partes)


def _json(cliente: ClienteEducado, url: str) -> object:
    with cliente.abrir(url) as resposta:
        corpo = resposta.read()
    try:
        return json.loads(corpo)
    except ValueError:
        raise Pendencia("a API do SAPL não respondeu em JSON") from None


def buscar(cliente: ClienteEducado, origem: str, host: str, termo: str) -> Iterator[dict]:
    """Normas cuja ementa contém o termo, seguindo as páginas (L10)."""
    url = f"{origem}/api/norma/normajuridica/?ementa__icontains={quote(termo)}&page_size=100"
    for _ in range(MAX_PAGINAS):
        dados = _json(cliente, url)
        try:
            resultados = dados["results"]
            proxima = dados["pagination"]["links"]["next"]
            if not isinstance(resultados, list) or not all(isinstance(n, dict) for n in resultados):
                raise TypeError
        except (KeyError, TypeError):
            raise Pendencia("a API do SAPL respondeu fora do formato esperado") from None
        yield from resultados
        if not proxima:
            return
        url = _no_endereco(str(proxima), host, origem)


def classificar(normas: list[dict], host: str, origem: str) -> list[dict]:
    """O código tributário mais recente, as leis do ISS e as alterações do código (L08, L09)."""
    unicas: dict[object, dict] = {}
    for n in normas:
        if (n.get("esfera_federacao") or "M") == "M" and n.get("texto_integral"):
            unicas.setdefault(n.get("id"), n)
    recentes = sorted(unicas.values(), key=lambda n: str(n.get("data") or ""), reverse=True)

    def ementa(n: dict) -> str:
        return str(n.get("ementa") or "")

    codigos = [n for n in recentes if _CODIGO.search(ementa(n)) and not _ALTERA.search(ementa(n))]
    iss = [n for n in recentes if _ISS.search(ementa(n))]
    alteracoes = [n for n in recentes if _CODIGO.search(ementa(n)) and _ALTERA.search(ementa(n)) and n not in iss]
    escolhidas = (
        [("codigo_tributario", n) for n in codigos[:1]]
        + [("lei_iss", n) for n in iss[:MAX_ISS]]
        + [("alteracao_codigo", n) for n in alteracoes[:MAX_ALTERACOES]]
    )
    fontes, vistas = [], set()
    for tipo, n in escolhidas:
        url = _no_endereco(str(n["texto_integral"]), host, origem)
        if url not in vistas:
            vistas.add(url)
            fontes.append({"tipo": tipo, "url": url, "norma": str(n.get("__str__") or n.get("id"))})
    return fontes


def tem_dns(host: str) -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except (socket.gaierror, UnicodeError):
        return False


def descobrir_municipio(
    config: ArquivoColeta,
    codigo: int,
    nome: str,
    uf: str,
    resolve: Callable[[str], bool] = tem_dns,
    origem_de: Callable[[str], str] = lambda host: f"https://{host}",
) -> dict:
    host = endereco(nome, uf)
    resultado = {"codigo_ibge": codigo, "nome": nome, "uf": uf, "host": host, "motivo": None, "fontes": []}
    if not resolve(host):
        return {**resultado, "situacao": "sem SAPL", "motivo": "o endereço não existe no DNS"}  # L04
    origem = origem_de(host)
    try:
        with ClienteEducado(config) as cliente:
            proibido = cliente.treino_proibido(f"{origem}/api/norma/normajuridica/")
            if proibido:
                return {**resultado, "situacao": "descartado", "motivo": proibido}  # L05
            normas = [n for termo in TERMOS for n in buscar(cliente, origem, host, termo)]
    except Pendencia as e:
        return {**resultado, "situacao": "descartado", "motivo": str(e)}  # L07
    fontes = classificar(normas, host, origem)
    return {**resultado, "situacao": "com fontes" if fontes else "sem lei", "fontes": fontes}


# ---------- várias descobertas ----------


def _gravar_estado(caminho: Path, estado: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    parcial = caminho.with_suffix(".parcial")
    parcial.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(parcial, caminho)


def descobrir(
    config: ArquivoColeta,
    candidatos: list[int],
    nomes: Callable[[list[int]], dict[int, tuple[str, str]]],
    estado: Path,
    alvo: int,
    trabalhadores: int = 8,
    resolve: Callable[[str], bool] = tem_dns,
    origem_de: Callable[[str], str] = lambda host: f"https://{host}",
    avisar: Callable[[dict], None] = lambda r: None,
    lote: int = 100,
) -> list[dict]:
    """Descobre em paralelo, um SAPL por tarefa, até `alvo` municípios com fonte (L12, L14)."""
    feitos: dict[str, dict] = json.loads(estado.read_text(encoding="utf-8")) if estado.is_file() else {}
    pendentes = iter([c for c in candidatos if str(c) not in feitos])
    conhecidos: dict[int, tuple[str, str]] = {}

    def com_fonte() -> int:
        return sum(r["situacao"] == "com fontes" for r in feitos.values())

    def proximo() -> int | None:
        for codigo in pendentes:
            if codigo not in conhecidos:
                faltam = [c for c in candidatos if str(c) not in feitos and c not in conhecidos][:lote]
                conhecidos.update(nomes(faltam))
                for c in faltam:
                    conhecidos.setdefault(c, None)
            if conhecidos[codigo] is None:
                r = {"codigo_ibge": codigo, "nome": None, "uf": None, "host": None, "situacao": "sem nome",
                     "motivo": "o IBGE não conhece o código", "fontes": []}  # fmt: skip
                feitos[str(codigo)] = r
                avisar(r)
                continue
            return codigo
        return None

    with ThreadPoolExecutor(max_workers=trabalhadores) as executor:
        ativos: dict[Future, int] = {}
        while True:
            while len(ativos) < trabalhadores and com_fonte() + len(ativos) < alvo:
                codigo = proximo()
                if codigo is None:
                    break
                nome, uf = conhecidos[codigo]
                ativos[executor.submit(descobrir_municipio, config, codigo, nome, uf, resolve, origem_de)] = codigo
            if not ativos:
                break
            prontos, _ = wait(ativos, return_when=FIRST_COMPLETED)
            for tarefa in prontos:
                codigo = ativos.pop(tarefa)
                feitos[str(codigo)] = tarefa.result()
                _gravar_estado(estado, feitos)
                avisar(feitos[str(codigo)])
    return [feitos[str(c)] for c in candidatos if str(c) in feitos]


def gravar_config(resultados: list[dict], alvo: int, origem: Path, destino: Path, excluir: set[int]) -> int:
    """Grava o Registro de treino e copia os outros arquivos da configuração (L01, L13).

    Devolve quantos municípios entraram.
    """
    escolhidos = [r for r in resultados if r["situacao"] == "com fontes"][:alvo]
    proibidos = sorted(r["codigo_ibge"] for r in escolhidos if r["codigo_ibge"] in excluir)
    if proibidos:
        raise ErroDescoberta(f"município do Registro principal no treino: {', '.join(map(str, proibidos))} (RF-19)")
    dados = {
        "municipios": [
            {
                "codigo_ibge": r["codigo_ibge"],
                "nome": r["nome"],
                "uf": r["uf"],
                "grupo": GRUPO,
                "fontes": [{"tipo": f["tipo"], "url": f["url"]} for f in r["fontes"]],
            }
            for r in escolhidos
        ]
    }
    if not escolhidos:
        raise ErroDescoberta("nenhum município com fonte; nada a gravar")
    ArquivoMunicipios.model_validate(dados)
    destino.mkdir(parents=True, exist_ok=True)
    cabecalho = (
        "# Registro de treino (T-24): gerado por `agents-iss treino descobrir`; não edite à mão.\n"
        "# Municípios fora dos 30, sorteados entre os que têm alíquota vigente no extrato, com as leis\n"
        "# achadas na API do SAPL da câmara. O detalhe de cada busca fica em dados/treino/descoberta.json.\n"
    )
    texto = cabecalho + yaml.safe_dump(dados, allow_unicode=True, sort_keys=False, width=200)
    (destino / "municipios.yaml").write_text(texto, encoding="utf-8", newline="\n")
    for arquivo in sorted(origem.glob("*.yaml")):
        if arquivo.name not in NAO_COPIAR:
            shutil.copyfile(arquivo, destino / arquivo.name)
    return len(escolhidos)
