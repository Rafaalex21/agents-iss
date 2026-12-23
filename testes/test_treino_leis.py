"""Leis de treino pelo SAPL das câmaras (T-24, RF-19). Cada teste cobre um item L de MODOS_DE_FALHA.md.

Servidores locais fazem o papel dos SAPLs: cada um responde a um endereço `sapl.<cidade>.<uf>.leg.br`
e anota quando foi chamado. Os links que a API devolve usam o endereço público, como no SAPL de verdade.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from agents_iss.coletor.config import ArquivoColeta
from agents_iss.registro import carga
from agents_iss.treino import leis

RAIZ = Path(__file__).resolve().parents[1]
CONFIG = ArquivoColeta(intervalo_segundos=0.01, tempo_limite_segundos=5, tamanho_maximo_mb=5)


def caminho_api(termo: str) -> str:
    return f"/api/norma/normajuridica/?ementa__icontains={quote(termo)}&page_size=100"


def norma(id_, ementa, data="2020-01-01", texto=True, esfera="M"):
    return {
        "id": id_,
        "__str__": f"Lei nº {id_}",
        "ementa": ementa,
        "data": data,
        "esfera_federacao": esfera,
        "texto_integral": f"http://HOST/media/sapl/public/normajuridica/{id_}.pdf" if texto else None,
    }


def pagina(normas, proxima=None):
    return json.dumps(
        {"pagination": {"links": {"next": proxima, "previous": None}}, "results": normas}
    ).encode()


class Sapl:
    """Um SAPL falso. Rotas pelo caminho com a consulta; busca sem rota devolve lista vazia."""

    def __init__(self, host: str):
        self.host = host
        self.rotas: dict[str, tuple[int, bytes, str]] = {}
        self.pedidos: list[tuple[float, str]] = []
        self.redirecionar: dict[str, str] = {}
        sapl = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                sapl.pedidos.append((time.monotonic(), self.path))
                if self.path in sapl.redirecionar:
                    self.send_response(302)
                    self.send_header("Location", sapl.redirecionar[self.path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status, corpo, tipo = sapl.rotas.get(self.path, (None, b"", ""))
                if status is None:
                    if self.path.startswith("/api/"):
                        status, corpo, tipo = 200, pagina([]), "application/json"
                    else:
                        self.send_error(404)
                        return
                self.send_response(status)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *args):
                pass

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.servidor.handle_error = lambda *args: None
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.origem = f"http://127.0.0.1:{self.servidor.server_address[1]}"

    def robots(self, texto: str):
        self.rotas["/robots.txt"] = (200, texto.encode(), "text/plain")

    def busca(self, termo: str, *normas, proxima: str | None = None, caminho: str | None = None):
        corpo = pagina([self._no_host(n) for n in normas], proxima)
        self.rotas[caminho or caminho_api(termo)] = (200, corpo, "application/json")

    def _no_host(self, n: dict) -> dict:
        if n.get("texto_integral"):
            return {**n, "texto_integral": n["texto_integral"].replace("HOST", self.host)}
        return n

    @property
    def caminhos(self) -> list[str]:
        return [p for _, p in self.pedidos]

    def fechar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture
def sapls(monkeypatch):
    for variavel in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.delenv(variavel, raising=False)
    criados: dict[str, Sapl] = {}

    def criar(nome: str, uf: str) -> Sapl:
        host = leis.endereco(nome, uf)
        criados[host] = Sapl(host)
        return criados[host]

    criar.todos = criados
    yield criar
    for s in criados.values():
        s.fechar()


def descobrir_um(sapls, nome="Anápolis", uf="GO"):
    return leis.descobrir_municipio(
        CONFIG,
        5201108,
        nome,
        uf,
        resolve=lambda host: host in sapls.todos,
        origem_de=lambda host: sapls.todos[host].origem,
    )


# ---------- L03 · endereço do SAPL ----------


@pytest.mark.parametrize(
    "nome, uf, host",
    [
        ("Santa Bárbara d'Oeste", "SP", "sapl.santabarbaradoeste.sp.leg.br"),
        ("Embu-Guaçu", "SP", "sapl.embuguacu.sp.leg.br"),
        ("Anápolis", "GO", "sapl.anapolis.go.leg.br"),
        ("São João del-Rei", "MG", "sapl.saojoaodelrei.mg.leg.br"),
    ],
)
def test_l03_endereco_sem_acento_espaco_apostrofo_nem_hifen(nome, uf, host):
    assert leis.endereco(nome, uf) == host


# ---------- L01, L02, L12 · sorteio ----------


def test_l01_l02_sorteio_fora_dos_30_e_com_servicos_vigentes():
    vigentes = {1100015: 20, 1100023: 9, 1100031: 10, 2704302: 20, 3534401: 20}
    escolhidos = leis.escolher(vigentes, excluir={2704302, 3534401})
    assert sorted(escolhidos) == [1100015, 1100031]


def test_l12_sorteio_com_semente_fixa():
    vigentes = {c: 20 for c in range(1100000, 1100300)}
    assert leis.escolher(vigentes, set()) == leis.escolher(dict(reversed(vigentes.items())), set())
    assert leis.escolher(vigentes, set()) != sorted(vigentes)


def test_l01_registro_principal_nao_entra_no_arquivo(tmp_path):
    resultados = [
        {"codigo_ibge": 2704302, "nome": "Maceió", "uf": "AL", "situacao": "com fontes",
         "fontes": [{"tipo": "lei_iss", "url": "https://sapl.maceio.al.leg.br/a.pdf", "norma": "x"}]},
    ]  # fmt: skip
    with pytest.raises(leis.ErroDescoberta, match="2704302"):
        leis.gravar_config(resultados, 10, RAIZ / "config", tmp_path / "treino", excluir={2704302})
    assert not (tmp_path / "treino").exists()


# ---------- L04, L05, L06, L07 · descoberta de um município ----------


def test_l04_sem_dns_nenhum_pedido(sapls):
    r = descobrir_um(sapls)
    assert r["situacao"] == "sem SAPL"
    assert r["host"] == "sapl.anapolis.go.leg.br"


def test_l05_robots_com_ai_train_no_descarta_sem_buscar(sapls):
    s = sapls("Anápolis", "GO")
    s.robots("User-agent: *\nContent-Signal: search=yes, ai-train=no\nAllow: /\n")
    r = descobrir_um(sapls)
    assert r["situacao"] == "descartado"
    assert "ai-train" in r["motivo"]
    assert s.caminhos == ["/robots.txt"]


def test_l05_robots_que_proibe_o_coletor_descarta(sapls):
    s = sapls("Anápolis", "GO")
    s.robots("User-agent: *\nDisallow: /api/\n")
    r = descobrir_um(sapls)
    assert r["situacao"] == "descartado"
    assert "robots" in r["motivo"]
    assert s.caminhos == ["/robots.txt"]


def test_l06_crawl_delay_entre_as_buscas(sapls):
    s = sapls("Anápolis", "GO")
    s.robots("User-agent: *\nCrawl-delay: 0.3\n")
    descobrir_um(sapls)
    tempos = [t for t, p in s.pedidos if p.startswith("/api/")]
    assert len(tempos) == len(leis.TERMOS)
    assert all(b - a >= 0.29 for a, b in zip(tempos, tempos[1:]))


@pytest.mark.parametrize(
    "status, corpo, tipo, trecho",
    [
        (500, b"erro", "text/plain", "500"),
        (200, b"<html><body>manutencao</body></html>", "text/html", "JSON"),
        (200, b'{"resultados": []}', "application/json", "formato"),
    ],
)
def test_l07_api_quebrada_descarta_com_motivo(sapls, status, corpo, tipo, trecho):
    s = sapls("Anápolis", "GO")
    s.rotas[caminho_api(leis.TERMOS[0])] = (status, corpo, tipo)
    r = descobrir_um(sapls)
    assert r["situacao"] == "descartado"
    assert trecho in r["motivo"]


# ---------- L08, L09, L10, L11 · escolha das normas ----------


def test_l08_l09_escolhe_so_normas_tributarias_municipais_com_texto(sapls):
    s = sapls("Anápolis", "GO")
    s.busca(
        "tribut",
        norma(1, "Institui o Código Tributário do Município", "2006-12-28"),
        norma(2, "Institui o Código Tributário do Município", "1990-01-01"),
        norma(3, "Altera a Lei Complementar 136, que institui o Código Tributário", "2025-12-30"),
        norma(4, "Altera o Código Tributário", "2024-06-01"),
        norma(5, "Altera o Código Tributário Municipal", "2023-06-01"),
        norma(6, "Altera o Código Tributário Municipal", "2026-01-01", texto=False),
        norma(7, "Dispõe sobre o Código Tributário do Estado", "2026-02-01", esfera="E"),
    )
    s.busca(
        "imposto sobre servi",
        norma(10, "Altera alíquotas do Imposto sobre Serviços de Qualquer Natureza", "2021-01-01"),
        norma(11, "Dispõe sobre o ISSQN das sociedades de profissionais", "2019-01-01"),
    )
    s.busca(
        "issqn",
        norma(11, "Dispõe sobre o ISSQN das sociedades de profissionais", "2019-01-01"),
        norma(12, "Concede isenção de ISSQN", "2018-01-01"),
        norma(13, "Altera o ISSQN", "2010-01-01"),
        norma(14, "Cria a Comissão de Finanças", "2026-03-01"),
    )
    r = descobrir_um(sapls)
    assert r["situacao"] == "com fontes"
    fontes = [(f["tipo"], f["url"].rsplit("/", 1)[1]) for f in r["fontes"]]
    assert fontes == [
        ("codigo_tributario", "1.pdf"),
        ("lei_iss", "10.pdf"),
        ("lei_iss", "11.pdf"),
        ("lei_iss", "12.pdf"),
        ("alteracao_codigo", "3.pdf"),
        ("alteracao_codigo", "4.pdf"),
    ]


def test_l09_sem_norma_tributaria_fica_sem_lei(sapls):
    s = sapls("Anápolis", "GO")
    s.busca("issqn", norma(14, "Cria a Comissão Permanente de Licitação"))
    r = descobrir_um(sapls)
    assert r["situacao"] == "sem lei"
    assert r["fontes"] == []


def test_l10_busca_segue_as_paginas(sapls):
    s = sapls("Anápolis", "GO")
    segunda = caminho_api("tribut") + "&page=2"
    s.busca("tribut", norma(4, "Altera o Código Tributário", "2024-06-01"),
            proxima=f"http://{s.host}{segunda}")  # fmt: skip
    s.busca("tribut", norma(1, "Institui o Código Tributário do Município"), caminho=segunda)
    r = descobrir_um(sapls)
    assert segunda in s.caminhos
    assert ("codigo_tributario", "1.pdf") in [(f["tipo"], f["url"].rsplit("/", 1)[1]) for f in r["fontes"]]


def test_l11_link_relativo_ou_em_http_vira_o_endereco_de_onde_veio(sapls):
    s = sapls("Anápolis", "GO")
    relativa = {**norma(1, "Institui o Código Tributário"), "texto_integral": "/media/sapl/1.pdf"}
    s.busca("tribut", relativa, norma(2, "Altera o ISSQN"))
    r = descobrir_um(sapls)
    assert sorted(f["url"] for f in r["fontes"]) == sorted(
        [f"{s.origem}/media/sapl/1.pdf", f"{s.origem}/media/sapl/public/normajuridica/2.pdf"]
    )


# ---------- L12, L13, L14 · várias descobertas e o arquivo gerado ----------


def municipios_de(sapls, *nomes):
    return {5200000 + i: (nome, "GO") for i, nome in enumerate(nomes)}


def rodar(sapls, tmp_path, nomes, alvo, trabalhadores=2):
    return leis.descobrir(
        CONFIG,
        list(nomes),
        nomes=lambda codigos: {c: nomes[c] for c in codigos},
        estado=tmp_path / "descoberta.json",
        alvo=alvo,
        trabalhadores=trabalhadores,
        resolve=lambda host: host in sapls.todos,
        origem_de=lambda host: sapls.todos[host].origem,
    )


def test_l14_para_ao_atingir_o_alvo(sapls, tmp_path):
    nomes = municipios_de(sapls, "Anápolis", "Goiânia", "Catalão", "Jataí")
    for nome, _ in nomes.values():
        sapls(nome, "GO").busca("tribut", norma(1, "Institui o Código Tributário"))
    resultados = rodar(sapls, tmp_path, nomes, alvo=2, trabalhadores=1)
    assert [r["nome"] for r in resultados] == ["Anápolis", "Goiânia"]
    assert sapls.todos[leis.endereco("Catalão", "GO")].pedidos == []


def test_l07_l12_um_municipio_quebrado_nao_para_os_outros_e_estado_e_reaproveitado(sapls, tmp_path):
    nomes = municipios_de(sapls, "Anápolis", "Goiânia", "Catalão")
    sapls("Anápolis", "GO").rotas[caminho_api("tribut")] = (500, b"x", "text/plain")
    sapls("Catalão", "GO").busca("tribut", norma(1, "Institui o Código Tributário"))
    resultados = rodar(sapls, tmp_path, nomes, alvo=5)
    assert [r["situacao"] for r in resultados] == ["descartado", "sem SAPL", "com fontes"]

    pedidos = {h: len(s.pedidos) for h, s in sapls.todos.items()}
    de_novo = rodar(sapls, tmp_path, nomes, alvo=5)
    assert de_novo == resultados
    assert {h: len(s.pedidos) for h, s in sapls.todos.items()} == pedidos
    assert json.loads((tmp_path / "descoberta.json").read_text(encoding="utf-8"))


def test_l13_arquivo_gerado_passa_no_registro_e_leva_os_outros_arquivos(sapls, tmp_path):
    nomes = municipios_de(sapls, "Anápolis", "Goiânia")
    for nome, _ in nomes.values():
        sapls(nome, "GO").busca("tribut", norma(1, "Institui o Código Tributário"), norma(2, "Altera o ISSQN"))
    resultados = rodar(sapls, tmp_path, nomes, alvo=2)
    destino = tmp_path / "config_treino"
    leis.gravar_config(resultados, 2, RAIZ / "config", destino, excluir=set())

    registro = carga.carregar(destino)
    assert [m.nome for m in registro.municipios] == ["Anápolis", "Goiânia"]
    assert all(len(m.fontes) == 2 for m in registro.municipios)
    for nome in ("servicos.yaml", "coleta.yaml", "ocr.yaml"):
        assert (destino / nome).read_bytes() == (RAIZ / "config" / nome).read_bytes()
    assert not (destino / "gabarito.yaml").exists()
    gerado = yaml.safe_load((destino / "municipios.yaml").read_text(encoding="utf-8"))
    assert {m["grupo"] for m in gerado["municipios"]} == {"Treino"}
