"""Perfil do extrato (RF-10) e carga de nfse_aliquota (T-08). Cada teste cobre um item de MODOS_DE_FALHA.md.

Os extratos daqui são inventados; o servidor falso está em conftest.py.
"""

import sqlite3
from xml.sax.saxutils import escape

import pytest
import yaml
from conftest import EXTRATO, LISTA, RAIZ, zipado

OSASCO, RIO_BRANCO, FORA = 3534401, 1200401, 1200013
SUBITENS = [
    s["subitem_lc116"] for s in yaml.safe_load((RAIZ / "config" / "servicos.yaml").read_text("utf-8"))["servicos"]
]
CABECALHO = "codigo_ibge;uf;nome_municipio;codigo_servico;incidencia;aliquota;dt_ini;dt_fim"
CABECALHO_LISTA = ["CÓDIGO DE TRIBUTAÇÃO NACIONAL", "ITEM", "SUBITEM", "DESDOBRO NACIONAL", "DESCRIÇÃO"]
MEMBRO = "aliquotas-municipios-20260903.txt"


def codigo(subitem: str, desdobro: int = 1) -> str:
    item, sub = subitem.split(".")
    return f"{int(item):02d}.{sub}.{desdobro:02d}"


# um código por subitem, mais um segundo desdobro no 1.09 e um subitem que o Registro não tem
CODIGOS = [(s, 1) for s in SUBITENS] + [("1.09", 2), ("2.01", 1)]
NO_REGISTRO = len(SUBITENS) + 1


def linha(ibge=OSASCO, servico="01.01.01.000", aliquota="5", ini="2026-01-01", fim="", uf="SP", nome="Osasco") -> str:
    hora = lambda d: f"{d}T00:00:00" if len(d) == 10 else d
    return ";".join([str(ibge), uf, nome, servico, servico, aliquota, hora(ini), hora(fim) if fim else ""])


def extrato(linhas: list[str], cabecalho: str = CABECALHO, membro: str = MEMBRO, bom: str = "﻿") -> bytes:
    return zipado(**{membro: (bom + "\r\n".join([cabecalho, *linhas]) + "\r\n").encode("utf-8"), "SP.csv": b""})


def lista(codigos=CODIGOS, cabecalho=CABECALHO_LISTA, aba: str = "LISTA.SERV.NAC.") -> bytes:
    """Planilha mínima no formato do Anexo B: texto compartilhado e números."""
    textos: list[str] = []

    def celula(coluna: str, n: int, valor) -> str:
        if isinstance(valor, int):
            return f'<c r="{coluna}{n}"><v>{valor}</v></c>'
        textos.append(valor)
        return f'<c r="{coluna}{n}" t="s"><v>{len(textos) - 1}</v></c>'

    linhas = [list(cabecalho)]
    for subitem, desdobro in codigos:
        item, sub = (int(p) for p in subitem.split("."))
        if desdobro == 1:  # linha de título do subitem, sem código
            linhas.append([None, item, sub, 0, f"Título {subitem}"])
        linhas.append([item * 10000 + sub * 100 + desdobro, item, sub, desdobro, f"Serviço {subitem}.{desdobro}"])
    corpo = "".join(
        f'<row r="{n}">' + "".join(celula(c, n, v) for c, v in zip("ABCDE", valores) if v is not None) + "</row>"
        for n, valores in enumerate(linhas, 1)
    )
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    return zipado(
        **{
            "xl/workbook.xml": f'<workbook {ns} xmlns:r="{rel}"><sheets>'
            f'<sheet name="{aba}" sheetId="1" r:id="rId1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            f'relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
            "xl/worksheets/sheet1.xml": f"<worksheet {ns}><sheetData>{corpo}</sheetData></worksheet>",
            "xl/sharedStrings.xml": f"<sst {ns}>"
            + "".join(f"<si><t>{escape(t)}</t></si>" for t in textos)
            + "</sst>",
        }
    )


class Nacional:
    def __init__(self, projeto, portal):
        self.projeto, self.portal = projeto, portal

    def baixar(self, linhas=None, *, bruto: bytes | None = None, planilha: bytes | None = None):
        self.portal.arquivos = {
            EXTRATO: bruto if bruto is not None else extrato(linhas if linhas is not None else [linha()]),
            LISTA: planilha if planilha is not None else lista(),
        }
        r = self.projeto.rodar("nfse", "baixar")
        assert r.returncode == 0, r.stderr

    def carregar(self, linhas=None, **kw):
        self.baixar(linhas, **kw)
        return self.projeto.rodar("nfse", "carregar")

    def aliquotas(self, ibge=OSASCO, cod="01.01.01") -> list[tuple]:
        with self.projeto.sql() as con:
            return con.execute(
                "SELECT aliquota, vigencia_inicio, vigencia_fim FROM nfse_aliquota "
                "WHERE codigo_ibge = ? AND codigo_nacional = ? ORDER BY vigencia_inicio",
                (ibge, cod),
            ).fetchall()

    def tudo(self) -> list[tuple]:
        with self.projeto.sql() as con:
            return con.execute("SELECT * FROM nfse_aliquota ORDER BY 1, 2, 4").fetchall() + con.execute(
                "SELECT * FROM codigo_nacional ORDER BY 1"
            ).fetchall()


@pytest.fixture
def nacional(com_banco, portal) -> Nacional:
    return Nacional(com_banco, portal)


def ok(r):
    assert r.returncode == 0, r.stderr
    return r


def falha(nacional, r, *trechos):
    assert r.returncode == 1, r.stdout
    assert "Traceback" not in r.stderr, r.stderr
    for trecho in trechos:
        assert trecho in r.stderr, r.stderr
    assert nacional.tudo() == []


# ---------- leiaute e perfil ----------


@pytest.mark.parametrize(
    "cabecalho",
    [
        CABECALHO.replace("aliquota", "aliq"),
        CABECALHO + ";observacao",
        CABECALHO.removesuffix(";dt_fim"),
        CABECALHO.replace("dt_ini;dt_fim", "dt_fim;dt_ini"),
    ],
)
def test_P01_cabecalho_mudou(nacional, cabecalho):
    r = nacional.carregar(bruto=extrato([linha()], cabecalho=cabecalho))
    falha(nacional, r, "leiaute", CABECALHO, cabecalho)


def test_P02_linha_com_campos_errados(nacional):
    r = nacional.carregar([linha(), linha(servico="01.02.01.000") + ";sobra"])
    falha(nacional, r, "linha 3", "9 campos")


@pytest.mark.parametrize(
    "coluna, errada",
    [
        ("codigo_ibge", linha(ibge=123)),
        ("uf", linha(uf="sp")),
        ("codigo_servico", linha(servico="1.01")),
        ("aliquota", linha(aliquota="2.5")),
        ("aliquota", linha(aliquota="101")),
        ("aliquota", linha(aliquota="isento")),
        ("dt_ini", linha(ini="2026-13-01")),
        ("dt_ini", linha(ini="01/01/2026")),
        ("dt_fim", linha(fim="nunca")),
    ],
)
def test_P03_valor_fora_do_tipo(nacional, coluna, errada):
    r = nacional.carregar([linha(), errada])
    falha(nacional, r, "linha 3", coluna)


@pytest.mark.parametrize(
    "arquivos",
    [
        {"SP.csv": CABECALHO},
        {MEMBRO: CABECALHO, "aliquotas-municipios-20260101.txt": CABECALHO},
        {"outro-nome.txt": CABECALHO},
    ],
)
def test_P04_sem_o_texto_esperado(nacional, arquivos):
    r = nacional.carregar(bruto=zipado(**arquivos))
    falha(nacional, r, "leiaute", "aliquotas-municipios-AAAAMMDD.txt")


def test_P05_nao_utf8(nacional):
    texto = f"{CABECALHO}\r\n{linha(nome='São Paulo')}\r\n".encode("latin-1")
    r = nacional.carregar(bruto=zipado(**{MEMBRO: texto}))
    falha(nacional, r, "UTF-8")


@pytest.mark.parametrize("bom", ["﻿", ""])
def test_P06_P07_relatorio_de_perfil(nacional, bom):
    linhas = [
        linha(),
        linha(servico="01.02.01.000", aliquota=""),
        linha(ibge=RIO_BRANCO, uf="AC", nome="Rio Branco", aliquota="2,5", fim="2026-02-01"),
    ]
    nacional.baixar(bruto=extrato(linhas, bom=bom))
    r = ok(nacional.projeto.rodar("nfse", "perfilar"))
    relatorio = nacional.projeto.pasta / "dados" / "relatorios" / "perfil-extrato-20260903.md"
    assert "perfil-extrato-20260903.md" in r.stdout
    texto = relatorio.read_text(encoding="utf-8")
    assert "2026-09-03" in texto
    for coluna in CABECALHO.split(";"):
        assert f"| {coluna} |" in texto
    assert "| aliquota | percentual com vírgula decimal, ou vazio | 2 | 1 |" in texto
    assert "| AC | 1 | 1 |" in texto and "| SP | 2 | 1 |" in texto
    assert "Sem nenhuma linha: AL, AM," in texto and "DF" in texto
    assert nacional.tudo() == []  # perfilar não carrega


# ---------- carga ----------


def test_C01_recarregar_nao_duplica_e_indicador_fecha(nacional):
    ok(nacional.carregar([linha(), linha(ibge=RIO_BRANCO)]))
    antes = nacional.tudo()
    ok(nacional.projeto.rodar("nfse", "carregar"))
    assert nacional.tudo() == antes
    assert len(antes) == 30 * NO_REGISTRO + NO_REGISTRO
    r = ok(nacional.projeto.rodar("status"))
    assert "Pares com alíquota nacional carregada ou ausência registrada: 0 -> 600" in r.stdout


def test_C02_extrato_novo_substitui(nacional):
    ok(nacional.carregar([linha(aliquota="5"), linha(servico="01.02.01.000", aliquota="3")]))
    ok(nacional.carregar(bruto=extrato([linha(aliquota="2")], membro="aliquotas-municipios-20261001.txt")))
    assert nacional.aliquotas() == [(2.0, "2026-01-01", "")]
    assert nacional.aliquotas(cod="01.02.01") == [(None, "", "")]
    with nacional.projeto.sql() as con:
        assert con.execute("SELECT DISTINCT extraido_em FROM nfse_aliquota").fetchall() == [("2026-10-01",)]


def test_C03_C04_ausencias_registradas(nacional):
    r = ok(nacional.carregar([linha()]))
    assert nacional.aliquotas(ibge=RIO_BRANCO) == [(None, "", "")]
    assert nacional.aliquotas(cod="01.02.01") == [(None, "", "")]
    with nacional.projeto.sql() as con:
        assert con.execute(
            "SELECT COUNT(*) FROM nfse_aliquota WHERE codigo_ibge = ? AND aliquota IS NULL", (RIO_BRANCO,)
        ).fetchone()[0] == NO_REGISTRO
    ausentes = next(l for l in r.stdout.splitlines() if "Fora do extrato" in l)
    assert "(29)" in ausentes and "Rio Branco/AC" in ausentes and "Osasco" not in ausentes


def test_C05_so_o_periodo_que_cobre_a_data(nacional):
    r = ok(
        nacional.carregar(
            [
                linha(aliquota="5", ini="2025-01-01", fim="2025-12-31"),
                linha(aliquota="3", ini="2026-01-01", fim="2026-09-03"),  # termina no dia do extrato: vale
                linha(servico="01.02.01.000", ini="2025-01-01", fim="2026-09-02"),
                linha(ibge=RIO_BRANCO, uf="AC", nome="Rio Branco", fim="2026-09-02"),
            ]
        )
    )
    assert nacional.aliquotas() == [(3.0, "2026-01-01", "2026-09-03")]
    assert nacional.aliquotas(cod="01.02.01") == [(None, "", "")]
    encerrados = next(l for l in r.stdout.splitlines() if "Sem alíquota vigente" in l)
    assert "Rio Branco/AC" in encerrados and "Osasco" not in encerrados


def test_C06_periodo_futuro_nao_conta(nacional):
    ok(
        nacional.carregar(
            [linha(ini="2026-09-04"), linha(servico="01.02.01.000", ini="2026-09-03", aliquota="4")]
        )
    )
    assert nacional.aliquotas() == [(None, "", "")]
    assert nacional.aliquotas(cod="01.02.01") == [(4.0, "2026-09-03", "")]


def test_C07_vigente_sem_aliquota_fica_vazia(nacional):
    ok(nacional.carregar([linha(aliquota="")]))
    assert nacional.aliquotas() == [(None, "2026-01-01", "")]


def test_C08_vigencias_conflitantes(nacional):
    r = nacional.carregar([linha(aliquota="5"), linha(aliquota="2")])
    falha(nacional, r, str(OSASCO), "01.01.01", "2026-01-01")


def test_C08_repetidas_e_sobrepostas(nacional):
    r = ok(
        nacional.carregar(
            [
                linha(),
                linha(),
                linha(servico="01.02.01.000", ini="2026-01-01", aliquota="5"),
                linha(servico="01.02.01.000", ini="2026-02-01", aliquota="3"),
            ]
        )
    )
    assert nacional.aliquotas() == [(5.0, "2026-01-01", "")]
    assert nacional.aliquotas(cod="01.02.01") == [(5.0, "2026-01-01", ""), (3.0, "2026-02-01", "")]
    assert "01.02.01" in r.stderr and "vigentes" in r.stderr


@pytest.mark.parametrize("texto, numero", [("2,5", 2.5), ("4,99", 4.99), ("5", 5.0), ("0", 0.0)])
def test_C09_virgula_decimal(nacional, texto, numero):
    ok(nacional.carregar([linha(aliquota=texto)]))
    assert nacional.aliquotas()[0][0] == numero


def test_C10_municipio_fora_do_registro(nacional):
    ok(nacional.carregar([linha(), linha(ibge=FORA, uf="AC", nome="Acrelândia")]))
    with nacional.projeto.sql() as con:
        assert con.execute("SELECT COUNT(DISTINCT codigo_ibge) FROM nfse_aliquota").fetchone()[0] == 30
        assert con.execute("SELECT COUNT(*) FROM nfse_aliquota WHERE codigo_ibge = ?", (FORA,)).fetchone()[0] == 0


def test_C11_cada_codigo_no_seu_subitem(nacional):
    ok(nacional.carregar([linha()]))
    with nacional.projeto.sql() as con:
        mapa = dict(con.execute("SELECT codigo, subitem_lc116 FROM codigo_nacional"))
    assert len(mapa) == NO_REGISTRO
    assert mapa["01.01.01"] == "1.01" and mapa["10.05.01"] == "10.05" and mapa["11.02.01"] == "11.02"
    assert mapa["01.09.02"] == "1.09"
    assert "02.01.01" not in mapa


@pytest.mark.parametrize(
    "planilha, trecho",
    [
        (lista([c for c in CODIGOS if c[0] != "17.19"]), "17.19"),
        (lista(cabecalho=["CÓDIGO", "ITEM", "SUBITEM", "DESDOBRO", "DESCRIÇÃO"]), "leiaute"),
        (lista(aba="OUTRA"), "LISTA.SERV.NAC."),
        (zipado(**{"qualquer.txt": "x"}), "leiaute"),
    ],
)
def test_C12_lista_oficial_inadequada(nacional, planilha, trecho):
    r = nacional.carregar([linha()], planilha=planilha)
    falha(nacional, r, trecho)


def test_C13_codigo_fora_da_lista(nacional):
    r = ok(nacional.carregar([linha(servico="01.01.07.000")]))
    assert "01.01.07" in r.stderr
    assert nacional.aliquotas(cod="01.01.07") == []
    assert nacional.aliquotas() == [(None, "", "")]


def test_C14_complemento_municipal(nacional):
    r = ok(nacional.carregar([linha(servico="01.01.01.001", aliquota="2")]))
    assert "01.01.01.001" in r.stderr
    assert nacional.aliquotas() == [(None, "", "")]


def test_C15_sem_banco(projeto, portal):
    n = Nacional(projeto, portal)
    r = n.carregar([linha()])
    assert r.returncode == 1 and "banco criar" in r.stderr
    assert not projeto.banco.exists()


def test_C16_extrato_alterado_depois_do_download(nacional):
    nacional.baixar([linha()])
    arquivo = nacional.projeto.pasta / "dados" / "extratos" / EXTRATO
    arquivo.write_bytes(extrato([linha(aliquota="2")]))
    falha(nacional, nacional.projeto.rodar("nfse", "carregar"), "SHA-256")


def test_C17_nada_baixado(com_banco):
    r = com_banco.rodar("nfse", "carregar")
    assert r.returncode == 1 and "nfse baixar" in r.stderr and "Traceback" not in r.stderr


ESQUEMA_F0 = """
CREATE TABLE municipio (codigo_ibge INTEGER PRIMARY KEY, nome TEXT NOT NULL, uf TEXT NOT NULL,
  grupo TEXT NOT NULL, situacao TEXT NOT NULL DEFAULT 'A mapear');
CREATE TABLE servico (subitem_lc116 TEXT PRIMARY KEY, codigo_nacional TEXT, descricao TEXT NOT NULL);
CREATE TABLE fonte (id INTEGER PRIMARY KEY, codigo_ibge INTEGER NOT NULL REFERENCES municipio, tipo TEXT NOT NULL,
  url TEXT NOT NULL, ativa INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)), UNIQUE (codigo_ibge, url));
CREATE TABLE nfse_aliquota (codigo_ibge INTEGER NOT NULL, codigo_nacional TEXT NOT NULL, aliquota REAL,
  vigencia_inicio TEXT NOT NULL DEFAULT '', extraido_em TEXT NOT NULL, origem TEXT NOT NULL,
  PRIMARY KEY (codigo_ibge, codigo_nacional, vigencia_inicio));
INSERT INTO municipio VALUES (3534401, 'Osasco', 'SP', 'Polo de serviços', 'Fontes mapeadas');
INSERT INTO servico VALUES ('1.01', NULL, 'Análise');
INSERT INTO fonte (codigo_ibge, tipo, url) VALUES (3534401, 'html', 'https://a.test/lei');
"""


def test_C19_banco_da_f0_e_atualizado(projeto, portal):
    projeto.banco.parent.mkdir()
    con = sqlite3.connect(projeto.banco)
    con.executescript(ESQUEMA_F0)
    con.close()
    n = Nacional(projeto, portal)
    r = n.carregar([linha()])
    assert r.returncode == 1 and "banco criar" in r.stderr and "Traceback" not in r.stderr
    ok(projeto.rodar("banco", "criar"))
    with projeto.sql() as con:
        assert [c[1] for c in con.execute("PRAGMA table_info(servico)")] == ["subitem_lc116", "descricao"]
        assert con.execute("SELECT url FROM fonte").fetchall() == [("https://a.test/lei",)]
    ok(projeto.rodar("nfse", "carregar"))
    assert n.aliquotas() == [(5.0, "2026-01-01", "")]


def test_C20_servico_retirado_leva_os_codigos(nacional):
    ok(nacional.carregar([linha()]))
    projeto = nacional.projeto
    dados = projeto.ler_yaml("servicos.yaml")
    dados["servicos"] = [s for s in dados["servicos"] if s["subitem_lc116"] != "17.19"]
    projeto.gravar("servicos.yaml", yaml.safe_dump(dados, allow_unicode=True))
    r = ok(projeto.rodar("banco", "criar"))
    assert "17.19" not in r.stderr
    with projeto.sql() as con:
        assert con.execute("SELECT COUNT(*) FROM codigo_nacional WHERE subitem_lc116 = '17.19'").fetchone()[0] == 0
