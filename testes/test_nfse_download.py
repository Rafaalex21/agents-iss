"""Download das fontes da base nacional (RF-10). Cada teste cobre um item de MODOS_DE_FALHA.md."""

import hashlib
import json
from datetime import datetime

import pytest
from conftest import EXTRATO, LISTA, zipado


def gravados(projeto) -> list[str]:
    pasta = projeto.pasta / "dados" / "extratos"
    return sorted(p.name for p in pasta.iterdir()) if pasta.is_dir() else []


def registro(projeto, arquivo: str) -> dict:
    return json.loads((projeto.pasta / "dados" / "extratos" / f"{arquivo}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("codigo", [403, 404, 500])
def test_N01_erro_do_servidor(projeto, portal, codigo):
    portal.status = {EXTRATO: codigo, LISTA: codigo}
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert str(codigo) in r.stderr
    assert gravados(projeto) == []


def test_N02_download_cortado(projeto, portal):
    portal.anunciado = {n: len(c) + 100 for n, c in portal.arquivos.items()}
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "incompleto" in r.stderr
    assert gravados(projeto) == []


def test_N03_pagina_html_no_lugar_do_arquivo(projeto, portal):
    portal.arquivos = {n: b"<html><body>Acesso negado</body></html>" for n in portal.arquivos}
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "não é um arquivo" in r.stderr
    assert gravados(projeto) == []


def test_N04_baixar_de_novo_nao_duplica(projeto, portal):
    assert projeto.rodar("nfse", "baixar").returncode == 0
    antes = gravados(projeto), registro(projeto, EXTRATO)
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 0, r.stderr
    assert "sem mudança" in r.stdout
    assert (gravados(projeto), registro(projeto, EXTRATO)) == antes


def test_N05_conteudo_novo_nao_apaga_o_antigo(projeto, portal):
    assert projeto.rodar("nfse", "baixar").returncode == 0
    antigo = portal.arquivos[EXTRATO]
    portal.arquivos[EXTRATO] = zipado(a="outro conteúdo")
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 0, r.stderr
    pasta = projeto.pasta / "dados" / "extratos"
    extratos = [p.read_bytes() for p in pasta.glob("extrato-*.zip")]
    assert sorted(extratos) == sorted([antigo, portal.arquivos[EXTRATO]])
    assert len(list(pasta.glob("extrato-*.json"))) == 2


def test_N06_servidor_fora_do_ar(projeto, portal):
    portal.apontar(extrato=f"http://127.0.0.1:9/{EXTRATO}", lista=f"http://127.0.0.1:9/{LISTA}")
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "não foi possível baixar" in r.stderr
    assert "Traceback" not in r.stderr
    assert gravados(projeto) == []


def test_N07_registro_confere_com_o_arquivo(projeto, portal):
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 0, r.stderr
    assert gravados(projeto) == [EXTRATO, f"{EXTRATO}.json", LISTA, f"{LISTA}.json"]
    for nome, tipo in ((EXTRATO, "extrato"), (LISTA, "lista_servicos")):
        dados = registro(projeto, nome)
        conteudo = (projeto.pasta / "dados" / "extratos" / nome).read_bytes()
        assert dados["tipo"] == tipo
        assert dados["url"] == f"{portal.url}/{nome}"
        assert dados["sha256"] == hashlib.sha256(conteudo).hexdigest()
        assert dados["bytes"] == len(conteudo)
        assert datetime.fromisoformat(dados["baixado_em"]).utcoffset() is not None
    assert all(agente.startswith("agents-iss/") for _, agente in portal.pedidos)


@pytest.mark.parametrize(
    "final",
    ["..%2F..%2Ffora.zip", "..%5Cfora.zip", "", "arquivo.exe", "..%2Ffora.zip/@@download/file", "@@download/file"],
)
def test_N08_nome_de_arquivo_perigoso(projeto, portal, final):
    portal.apontar(extrato=f"{portal.url}/{final}")
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "nome de arquivo" in r.stderr
    assert not any("fora" in p for p, _ in portal.pedidos)
    assert not list(projeto.pasta.rglob("fora.zip"))


def test_N09_uma_falha_nao_leva_o_outro(projeto, portal):
    portal.status = {EXTRATO: 500}
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "extrato" in r.stderr
    assert gravados(projeto) == [LISTA, f"{LISTA}.json"]


def test_N11_link_direto_do_portal(projeto, portal):
    portal.visualizacao = True
    assert projeto.rodar("nfse", "baixar").returncode == 1  # o endereço sem o final só dá a página
    direto = {n: f"{portal.url}/{n}/@@download/file" for n in (EXTRATO, LISTA)}
    portal.apontar(extrato=direto[EXTRATO], lista=direto[LISTA])
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 0, r.stderr
    assert gravados(projeto) == [EXTRATO, f"{EXTRATO}.json", LISTA, f"{LISTA}.json"]
    for nome in (EXTRATO, LISTA):
        assert (projeto.pasta / "dados" / "extratos" / nome).read_bytes() == portal.arquivos[nome]
        assert registro(projeto, nome)["url"] == direto[nome]


def test_N10_configuracao_ausente(projeto):
    (projeto.pasta / "config" / "nfse.yaml").unlink(missing_ok=True)
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "nfse.yaml" in r.stderr


def test_N10_configuracao_com_erro(projeto):
    projeto.gravar("nfse.yaml", "extrato: ftp://x/y.zip\nlista_servico: https://x/y.xlsx\n")
    r = projeto.rodar("nfse", "baixar")
    assert r.returncode == 1
    assert "nfse.yaml, linha 1, campo extrato" in r.stderr
    assert "nfse.yaml, linha 2, campo lista_servico: campo desconhecido" in r.stderr
