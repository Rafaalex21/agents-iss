"""Normalizador (T-12, RF-05 e RF-06) e relatório de cobertura. Cada teste cobre um item de MODOS_DE_FALHA.md."""

import hashlib
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from documentos import docx, pdf

OSASCO, BARUERI = 3534401, 3505708
PDF, HTML = "application/pdf", "text/html"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXTENSAO = {PDF: "pdf", HTML: "html", DOCX: "docx"}
ENCHIMENTO = "Esta lei estabelece as regras do imposto sobre serviços no município."


class Acervo:
    """Fotografias gravadas à mão, como o Coletor as deixaria."""

    def __init__(self, projeto):
        self.projeto = projeto
        self.numero = 0

    def registro(self, texto: str):
        self.projeto.gravar("municipios.yaml", texto)
        r = self.projeto.rodar("banco", "criar")
        assert r.returncode == 0, r.stderr

    def fonte(self, url="https://a.test/lei", codigo=OSASCO) -> int:
        with self.projeto.sql() as con:
            linha = con.execute("SELECT id FROM fonte WHERE codigo_ibge = ? AND url = ?", (codigo, url)).fetchone()
            if linha:
                return linha[0]
            return con.execute(
                "INSERT INTO fonte (codigo_ibge, tipo, url) VALUES (?, 'lei', ?)", (codigo, url)
            ).lastrowid

    def foto(self, conteudo: bytes, mime=HTML, url="https://a.test/lei", codigo=OSASCO) -> int:
        fonte = self.fonte(url, codigo)
        self.numero += 1
        relativo = f"dados/fotografias/{codigo}/{self.numero}.{EXTENSAO[mime]}"
        arquivo = self.projeto.pasta / relativo
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_bytes(conteudo)
        with self.projeto.sql() as con:
            return con.execute(
                "INSERT INTO documento (fonte_id, url, coletado_em, sha256, tipo_mime, caminho_local) "
                "VALUES (?, ?, '2026-11-30T10:00:00-03:00', ?, ?, ?)",
                (fonte, url, hashlib.sha256(conteudo).hexdigest(), mime, relativo),
            ).lastrowid

    def normalizar(self, *args):
        return self.projeto.rodar("normalizar", *args)

    def trechos(self, documento: int) -> list[tuple[str, str]]:
        with self.projeto.sql() as con:
            return con.execute(
                "SELECT rotulo, texto FROM trecho WHERE documento_id = ? ORDER BY ordem", (documento,)
            ).fetchall()

    def pendencia(self, documento: int) -> str | None:
        with self.projeto.sql() as con:
            return con.execute("SELECT pendencia FROM documento WHERE id = ?", (documento,)).fetchone()[0]

    def relatorio(self) -> str:
        return (self.projeto.pasta / "dados" / "relatorios" / "cobertura.md").read_text(encoding="utf-8")

    def lido(self, conteudo: bytes, mime=HTML) -> list[tuple[str, str]]:
        """Normaliza um documento e devolve os trechos."""
        documento = self.foto(conteudo, mime)
        r = self.normalizar()
        assert r.returncode == 0, r.stderr
        assert self.pendencia(documento) is None, self.pendencia(documento)
        return self.trechos(documento)


@pytest.fixture
def acervo(com_banco):
    return Acervo(com_banco)


def pagina(*paragrafos: str, cabeca: str = '<meta charset="utf-8">') -> bytes:
    corpo = "".join(p if p.startswith("<") else f"<p>{p}</p>" for p in paragrafos)
    return f"<!DOCTYPE html><html><head>{cabeca}<title>Lei</title></head><body>{corpo}</body></html>".encode()


def rotulos(trechos) -> list[str]:
    return [r for r, _ in trechos]


def tudo(trechos) -> str:
    return "\n".join(t for _, t in trechos)


def texto_de(trechos, rotulo: str) -> str:
    return "\n".join(t for r, t in trechos if r == rotulo)


# ---------- rótulos (RF-05) ----------


@pytest.mark.parametrize(
    "inicio, rotulo",
    [
        ("Art. 1º O imposto", "art. 1"),
        ("Art. 14. O imposto", "art. 14"),
        ("Art. 5-A. O imposto", "art. 5-A"),
        ("Art. 12 - A tarifa", "art. 12"),
        ("Artigo 2 O imposto", "art. 2"),
        ("Art. 1.234. O imposto", "art. 1234"),
        ("ART. 7º O imposto", "art. 7"),
        ("Art 8° O imposto", "art. 8"),
        ("Art.9º O imposto", "art. 9"),
        ("Art. 127 -O imposto", "art. 127"),
        ("Art. 65 A- O imposto", "art. 65-A"),
        ("o Art. 3º O imposto", "art. 3"),
    ],
)
def test_t01_formas_de_artigo(acervo, inicio, rotulo):
    trechos = acervo.lido(pagina("O Prefeito sanciona a lei.", f"{inicio} incide sobre serviços."))
    assert rotulos(trechos) == ["preâmbulo", rotulo]


def test_t02_paragrafos_incisos_e_alineas_ficam_no_artigo(acervo):
    trechos = acervo.lido(
        pagina("Art. 1º As alíquotas são:", "I - 2% para saúde;", "a) hospitais;", "§ 1º Vale o piso.", "Art. 2º Fim.")
    )
    assert rotulos(trechos) == ["art. 1", "art. 2"]
    assert all(parte in trechos[0][1] for parte in ("I - 2% para saúde;", "a) hospitais;", "§ 1º Vale o piso."))


def test_t03_itens_da_lista_de_servicos(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 52. São tributados os serviços:",
            "1 – Serviços de informática e congêneres.",
            "1.01 – Análise e desenvolvimento de sistemas.",
            "1.02 - Programação, inclusive",
            "a de jogos.",
            "17.05 Fornecimento de mão de obra.",
            "01.01.01 - Análise de sistemas, código desdobrado.",
            "§ 1º A lista é taxativa.",
            "Art. 53. Fim.",
        )
    )
    assert rotulos(trechos) == [
        "art. 52",
        "item 1",
        "item 1.01",
        "item 1.02",
        "item 17.05",
        "item 01.01.01",
        "art. 52",
        "art. 53",
    ]
    assert texto_de(trechos, "item 1.02") == "1.02 - Programação, inclusive\na de jogos."


def test_t03_numeros_que_nao_sao_item(acervo):
    trechos = acervo.lido(pagina("Art. 1º Os valores são:", "2.500,00 reais por ano.", "1.5% de multa.", "10.30 horas."))
    assert rotulos(trechos) == ["art. 1", "item 10.30"]


def test_t04_linhas_de_tabela_com_cabecalho(acervo):
    tabela = (
        "<table><tr><th>Item</th><th>Serviço</th><th>Alíquota</th></tr>"
        "<tr><td>1.01</td><td>Sistemas</td><td>2%</td></tr><tr><td>1.02</td><td>Programação</td><td>3%</td></tr></table>"
        "<table><tr><td>Faixa</td><td>Valor</td></tr><tr><td>A</td><td>5%</td></tr></table>"
    )
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", tabela, "Art. 2º Fim."))
    assert rotulos(trechos) == ["art. 1", "tabela 1, linha 1", "tabela 1, linha 2", "tabela 2, linha 1", "art. 2"]
    assert trechos[1][1] == "Item | Serviço | Alíquota\n1.01 | Sistemas | 2%"
    assert trechos[3][1] == "Faixa | Valor\nA | 5%"


def test_t04_tabela_de_diagramacao_nao_esconde_artigos(acervo):
    tabela = "<table><tr><td><p>Art. 1º Primeiro.</p><p>Art. 2º Segundo.</p></td></tr></table>"
    assert rotulos(acervo.lido(pagina(tabela))) == ["art. 1", "art. 2"]


def test_t04_tabela_de_documento_word(acervo):
    linhas = [["Item", "Alíquota"], ["1.01", "2%"], ["1.02", "3%"]]
    trechos = acervo.lido(docx("Art. 1º Vale a tabela.", tabela=linhas), DOCX)
    assert rotulos(trechos) == ["art. 1", "tabela 1, linha 1", "tabela 1, linha 2"]
    assert trechos[2][1] == "Item | Alíquota\n1.02 | 3%"


NOTA_LONGA = "Nota: " + "Não se beneficiam da alíquota especial os prestadores inscritos fora do município. " * 9


def test_t33_nota_longa_nao_desfaz_a_tabela(acervo):
    linhas = [["Código", "Serviço", "Alíquota"], ["1.0", "Transporte coletivo", "2"], ["2.0", "Saúde, item 4", "3"],
              ["3.0", "Cooperativas", "2"], ["28.0", "Demais serviços", "5"], ["", NOTA_LONGA, ""]]  # fmt: skip
    html = "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas) + "</table>"
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", html))
    assert rotulos(trechos)[:5] == ["art. 1", *(f"tabela 1, linha {n}" for n in range(1, 5))]
    assert texto_de(trechos, "tabela 1, linha 4") == "Código | Serviço | Alíquota\n28.0 | Demais serviços | 5"
    trechos = acervo.lido(docx("Art. 1º Vale a tabela.", tabela=linhas), DOCX)
    assert texto_de(trechos, "tabela 1, linha 2") == "Código | Serviço | Alíquota\n2.0 | Saúde, item 4 | 3"


def test_t33_texto_longo_em_metade_das_linhas_e_diagramacao(acervo):
    linhas = [["Primeiro", NOTA_LONGA], ["Segundo", "Curto."], ["Terceiro", NOTA_LONGA]]
    html = "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas) + "</table>"
    assert not any(r.startswith("tabela") for r in rotulos(acervo.lido(pagina("Art. 1º Vale o anexo.", html))))


def tabela_html(*linhas) -> str:
    return "<table>" + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in l) + "</tr>" for l in linhas) + "</table>"


def test_t34_tabela_partida_na_pagina_continua_a_anterior(acervo):
    primeira = tabela_html(["Código", "Serviço", "Alíquota"], ["1.0", "Transporte", "2"], ["2.0", "Saúde", "3"])
    continuacao = tabela_html(["27.0", "Cooperativas", "2"], ["28.0", "Demais serviços", "5"])
    outra = tabela_html(["Faixa", "Valor"], ["A", "5%"])
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", primeira, continuacao, outra, "Art. 2º Fim.", continuacao))
    assert rotulos(trechos) == [
        "art. 1",
        *(f"tabela 1, linha {n}" for n in range(1, 5)),
        "tabela 2, linha 1",
        "art. 2",
        "tabela 3, linha 1",
        "tabela 3, linha 2",
    ]
    assert texto_de(trechos, "tabela 1, linha 4") == "Código | Serviço | Alíquota\n28.0 | Demais serviços | 5"
    assert texto_de(trechos, "tabela 3, linha 2") == "28.0 | Demais serviços | 5"  # com texto no meio, é outra


def test_t35_cabecalho_em_duas_linhas(acervo):
    html = tabela_html(
        ["Código", "Serviço", "Base 2026"], ["", "", "% sobre o preço"], ["1.0", "Transporte", "2"], ["2.0", "Saúde", "3"]
    )
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", html))
    assert rotulos(trechos) == ["art. 1", "tabela 1, linha 1", "tabela 1, linha 2"]
    assert texto_de(trechos, "tabela 1, linha 2") == "Código | Serviço | Base 2026\n |  | % sobre o preço\n2.0 | Saúde | 3"


def test_t36_linha_longa_de_tabela_leva_o_cabecalho_em_cada_pedaco(acervo):
    notas = "Nota: os prestadores inscritos fora do município não se beneficiam da alíquota especial. " * 60
    html = tabela_html(["Código", "Serviço", "Alíquota"], ["", "", "% sobre o preço"], ["1.0", "Transporte", "2"],
                       ["28.0", "Demais serviços", f"5 {notas}"])  # fmt: skip
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", html))
    pedacos = [t for r, t in trechos if r == "tabela 1, linha 2"]
    assert len(pedacos) > 1 and all(len(t) <= 3000 for t in pedacos)
    cabecalho = "Código | Serviço | Alíquota\n |  | % sobre o preço\n"
    assert all(t.startswith(cabecalho) for t in pedacos)
    assert pedacos[0].startswith(cabecalho + "28.0 | Demais serviços | 5 Nota")


TROCADO = ["ALÍQUOTA", "ESPECIFICAÇÕES", "CÓDIGO"]
CODIGOS = [["1.0", "Transporte", "2"], ["2.0", "Saúde", "3"], ["21.01", "Programação", "2"], ["28.0", "Demais", "5"]]


def test_t37_titulos_de_coluna_trocados(acervo):
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", tabela_html(TROCADO, ["", "", "% sobre o preço"], *CODIGOS)))
    assert texto_de(trechos, "tabela 1, linha 4") == (
        "CÓDIGO | ESPECIFICAÇÕES | ALÍQUOTA\n |  | % sobre o preço\n28.0 | Demais | 5"
    )


@pytest.mark.parametrize(
    ("cabecalho", "linhas"),
    [
        ([TROCADO], CODIGOS),  # sem o %, não dá para saber
        ([TROCADO, ["% sobre o preço", "", ""]], CODIGOS),  # o % está na alíquota
        ([["CÓDIGO", "ESPECIFICAÇÕES", "ALÍQUOTA"], ["", "", "% sobre o preço"]], CODIGOS),  # já está certo
        ([TROCADO, ["", "", "% do total"]], [[a, "Serviço", "10"] for a in ("2.0", "2.0", "5.0", "5.0", "2.0")]),
        ([TROCADO, ["", "", "% do total"]], [[a, "Serviço", "10"] for a in ("2", "3", "4", "5")]),
    ],
)
def test_t37_sem_prova_o_cabecalho_fica_como_veio(acervo, cabecalho, linhas):
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", tabela_html(*cabecalho, *linhas)))
    assert texto_de(trechos, "tabela 1, linha 1").startswith(" | ".join(cabecalho[0]))


def test_t38_linha_do_grupo_acompanha_as_do_grupo(acervo):
    grupo = "21.0 | Serviços de informática, no âmbito do programa RENOVA CENTRO | 2"
    tabela = tabela_html(
        ["Código", "Serviço", "Alíquota"],
        grupo.split(" | "),
        ["21.01", "Programação", "2"],
        ["21.02", "Jogos", "2"],
        ["22.01", "Arquitetura", "3"],
        ["21.03", "Páginas", "2"],
    )
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", tabela, "Art. 2º Fim.", tabela_html(["Código", "Serviço"], ["21.01", "Outra"], ["21.02", "Mais"])))
    cabecalho = "Código | Serviço | Alíquota\n"
    assert texto_de(trechos, "tabela 1, linha 1") == cabecalho + grupo
    assert texto_de(trechos, "tabela 1, linha 2") == f"{cabecalho}{grupo}\n21.01 | Programação | 2"
    assert texto_de(trechos, "tabela 1, linha 3") == f"{cabecalho}{grupo}\n21.02 | Jogos | 2"
    assert texto_de(trechos, "tabela 1, linha 4") == cabecalho + "22.01 | Arquitetura | 3"
    assert texto_de(trechos, "tabela 1, linha 5") == cabecalho + "21.03 | Páginas | 2"  # o grupo já tinha acabado
    assert texto_de(trechos, "tabela 2, linha 1") == "Código | Serviço\n21.01 | Outra"


def test_t38_linha_do_grupo_longa_demais_nao_acompanha(acervo):
    tabela = tabela_html(["Código", "Serviço"], ["21.0", "Informática " * 60], ["21.01", "Programação"], ["21.02", "Jogos"])
    trechos = acervo.lido(pagina("Art. 1º Vale o anexo.", tabela))
    assert texto_de(trechos, "tabela 1, linha 2") == "Código | Serviço\n21.01 | Programação"


def test_t05_referencia_e_citacao_nao_abrem_artigo(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º Aplica-se o disposto no art. 5º e também o Art. 6º desta Lei.",
            "Art. 2º A Lei 10 passa a vigorar assim:",
            "“Art. 9º Texto citado.”",
            '"Art. 10. Outro texto citado."',
        )
    )
    assert rotulos(trechos) == ["art. 1", "art. 2"]
    assert "Texto citado" in trechos[1][1]


def test_t23_artigo_colado_em_titulo_ou_frase_cortada(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 52. Regra geral. CAPÍTULO I DA INSCRIÇÃO NO CADASTRO FISCAL Art. 53 -Toda pessoa se inscreve.",
            "Art. 54. Os efeitos não alcançam o sujeito Art. 55. Salvo disposição em contrário.",
            "Art. 56. Aplica-se o Art. 2º - Parte geral, ver Art. 3º. Parte especial, a regra do Art. 4º A seguir,",
            "incluída pelo Art. 13 da Lei 7 e pelo art. 8º Desta forma vale.",
        )
    )
    assert rotulos(trechos) == ["art. 52", "art. 53", "art. 54", "art. 55", "art. 56"]
    assert texto_de(trechos, "art. 53") == "Art. 53 -Toda pessoa se inscreve."


def test_t25_fim_de_frase_marcado_como_titulo_nao_muda_de_trecho(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º A lista:",
            "1 – Serviços de coleta de bens ou",
            "<h4>valores, inclusive pelos correios.</h4>",
            "1.01 – Serviços de coleta.",
        )
    )
    assert rotulos(trechos) == ["art. 1", "item 1", "item 1.01"]
    assert texto_de(trechos, "item 1").endswith("valores, inclusive pelos correios.")
    assert texto_de(trechos, "item 1.01") == "1.01 – Serviços de coleta."


def test_t26_item_no_meio_da_linha(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º A lista:",
            "1.07 - Suporte técnico. 2 - Serviços de pesquisas.",
            "2.01 - Pesquisa. 3 – Serviços de lazer. 3.01 – Teatro. 3.02 - (VETADO)",
            "Art. 2º São 2 itens. 10.30 horas é o prazo, ver o subitem 1.07 - Suporte.",
        )
    )
    assert rotulos(trechos) == [
        "art. 1",
        "item 1.07",
        "item 2",
        "item 2.01",
        "item 3",
        "item 3.01",
        "item 3.02",
        "art. 2",
    ]


def test_t27_texto_solto_depois_de_tabela_nao_e_do_artigo(acervo):
    tabela = "<table><tr><td>Faixa</td><td>Valor</td></tr><tr><td>A</td><td>5%</td></tr></table>"
    trechos = acervo.lido(
        pagina(
            "Art. 1º Vale a tabela.",
            tabela,
            "Edificados Comerciais e glebas não parceladas, sem loteamento aprovado pelo município até a data.",
            "TABELA IV - IDADE DA SALA",
            "Os fatores são os que seguem, conforme a idade da sala, o uso e a localização dela na cidade.",
            "Art. 2º Fim.",
            tabela,
            "§ 1º Continua o artigo.",
        )
    )
    assert rotulos(trechos) == [
        "art. 1",
        "tabela 1, linha 1",
        "após tabela 1",
        "anexo",
        "art. 2",
        "tabela 2, linha 1",
        "art. 2",
    ]


def test_t27_anexo_com_marcador_do_pdf(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º Um.",
            "o ANEXO I - Alíquotas do imposto",
            "As alíquotas deste anexo valem para todos os contribuintes do município, sem exceção alguma.",
        )
    )
    assert rotulos(trechos) == ["art. 1", "anexo"]


def test_t28_dispositivo_marcado_como_titulo_fica_no_artigo(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º As taxas classificam-se:",
            "I - pelo exercício do poder de polícia;",
            "<h4>II-pela utilização de serviços públicos.</h4>",
            "<h4>§ 1º Vale para todos.</h4>",
            "<h4>a) sem exceção.</h4>",
            "Art. 2º Fim.",
        )
    )
    assert rotulos(trechos) == ["art. 1", "art. 2"]
    assert texto_de(trechos, "art. 1").endswith("a) sem exceção.")


def test_t29_subitem_com_um_digito(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 1º A lista:",
            "18. Serviços de regulação de sinistros.",
            "18.1. Serviços de inspeção de riscos.",
            "Art. 2º A multa é de",
            "2.5 vezes o valor do imposto.",
        )
    )
    assert rotulos(trechos) == ["art. 1", "item 18", "item 18.1", "art. 2"]


def test_t30_documento_que_e_um_anexo_nao_tem_preambulo(acervo):
    tabela = "<table><tr><td>Faixa</td><td>Valor</td></tr><tr><td>A</td><td>5%</td></tr></table>"
    trechos = acervo.lido(
        pagina(
            "ANEXO III DA LEI Nº 7.186 TABELA DE RECEITA",
            "Diversões públicas, por apresentação ou por sessão realizada no município ........ 5,0",
            tabela,
        )
    )
    assert rotulos(trechos) == ["anexo", "tabela 1, linha 1"]


def test_t30_anexo_citado_na_abertura_continua_preambulo(acervo):
    trechos = acervo.lido(
        pagina("LEI Nº 1, DE 2003", "ANEXO a esta lei segue a lista de serviços tributados.", "Art. 1º Um.")
    )
    assert rotulos(trechos) == ["preâmbulo", "art. 1"]


def test_t31_lista_de_linhas_curtas_depois_de_titulo_nao_vira_cabecalho(acervo):
    tabela = "<table><tr><td>Faixa</td><td>Valor</td></tr><tr><td>A</td><td>5%</td></tr></table>"
    bairros = [f"Bairro {letra}" for letra in "ABCDEFGHIJ"]
    trechos = acervo.lido(pagina("Art. 1º Um.", "TABELA XIV-A", *bairros, tabela))
    assert rotulos(trechos) == ["art. 1", "anexo", "tabela 1, linha 1"]
    assert "Bairro J" in texto_de(trechos, "anexo")
    assert "Bairro" not in texto_de(trechos, "tabela 1, linha 1")


# ---------- o que não é texto vigente ----------


@pytest.mark.parametrize(
    "riscado",
    [
        "<p><strike>Art. 2º A alíquota é de 5%.</strike></p>",
        "<p><s>Art. 2º A alíquota é de 5%.</s></p>",
        "<p><del>Art. 2º A alíquota é de 5%.</del></p>",
        '<p><span style="TEXT-DECORATION: line-through">Art. 2º A alíquota é de 5%.</span></p>',
        '<p style="text-decoration:line-through;color:red">Art. 2º A alíquota é de 5%.</p>',
    ],
)
def test_t06_texto_riscado_em_pagina(acervo, riscado):
    trechos = acervo.lido(pagina("Art. 1º Início.", riscado, "Art. 2º A alíquota é de 2%."))
    assert rotulos(trechos) == ["art. 1", "art. 2"]
    assert "5%" not in tudo(trechos)


def test_t06_texto_riscado_em_documento_word(acervo):
    conteudo = docx(
        "Art. 1º Início.",
        [("Art. 2º Revogado.", "riscado")],
        [("Art. 3º A alíquota é de ", ""), ("5% ", "riscado"), ("2%.", "")],
    )
    trechos = acervo.lido(conteudo, DOCX)
    assert rotulos(trechos) == ["art. 1", "art. 3"]
    assert texto_de(trechos, "art. 3") == "Art. 3º A alíquota é de 2%."


def test_t07_redacao_anterior_fica_de_fora(acervo):
    trechos = acervo.lido(
        pagina(
            "Art. 6º A alíquota é de 2%.",
            "<h2>Redação Anterior:</h2>",
            "<p><b>Art. 6º</b> <i>A alíquota é de 5%.</i></p>",
            "<p><i>§ 1º Regra antiga de 4%.</i></p>",
            "Art. 7º Texto vigente.",
        )
    )
    assert rotulos(trechos) == ["art. 6", "art. 7"]
    assert "5%" not in tudo(trechos) and "4%" not in tudo(trechos)


def test_t24_notas_com_redacao_antiga(acervo):
    traco = "_" * 60
    conteudo = docx(
        "Art. 1º A alíquota é de 2%.",
        traco,
        "NOTA: Redação atual do art. 1º, dada pela Lei 9.",
        "Redação anterior do art. 1º:",
        "Art. 1º A alíquota é de 5%.",
        traco,
        "Art. 2º Vigente.",
        f"{traco} NOTA 2: Redação original: Art. 2º Antigo, de 4%. {traco}",
        "§ 1º Também vigente.",
        traco,
        "Quadro entre traços, sem nota.",
        traco,
        "Redação original:",
        [("Art. 3º Antigo, de 3%.", "italico")],
        "Art. 4º Fim.",
    )
    trechos = acervo.lido(conteudo, DOCX)
    assert rotulos(trechos) == ["art. 1", "art. 2", "art. 4"]
    assert all(antigo not in tudo(trechos) for antigo in ("5%", "4%", "3%", "NOTA"))
    assert "§ 1º Também vigente." in tudo(trechos) and "Quadro entre traços" in tudo(trechos)


def test_t24_nota_sem_traco_de_fecho_nao_leva_o_texto_vigente(acervo):
    traco = "_" * 60
    conteudo = docx(
        "Art. 7º Vigente.",
        traco,
        "NOTA: Redação original:",
        "Art. 7º Antigo de 5%.",
        "Art. 7º-A Vigente também.",
        "Art. 8º Segue.",
        traco,
        "NOTA: o parágrafo foi acrescentado pela Lei 9.",
        traco,
        "Art. 9º Fim.",
    )
    trechos = acervo.lido(conteudo, DOCX)
    assert rotulos(trechos) == ["art. 7", "art. 7-A", "art. 8", "art. 9"]
    assert "5%" not in tudo(trechos) and "acrescentado" not in tudo(trechos)


# ---------- texto fiel ----------


@pytest.mark.parametrize(
    "conteudo",
    [
        pytest.param(
            "<html><head><meta http-equiv=Content-Type content='text/html; charset=windows-1252'></head>"
            "<body><p>Art. 1º A alíquota de manutenção é “2%”.</p></body></html>".encode("cp1252"),
            id="windows-1252",
        ),
        pytest.param(
            b"<html><head><meta charset='utf-8'><title>Jur\xeddica</title></head><body>"
            + ("<p>Art. 1º A alíquota de manutenção é “2%”.</p>" * 1 + "<p>Ações e serviços.</p>" * 40).encode()
            + b"</body></html>",
            id="utf-8 com um byte invalido",
        ),
        pytest.param(
            "<html><body><p>Art. 1º A alíquota de manutenção é “2%”.</p></body></html>".encode("utf-16"),
            id="utf-16",
        ),
    ],
)
def test_t08_codificacoes(acervo, conteudo):
    trechos = acervo.lido(conteudo)
    assert "A alíquota de manutenção é “2%”." in tudo(trechos)


@pytest.mark.parametrize(
    "recipiente",
    ["<div>{}</div>", "<main>{}</main>", "<div id='div-conteudo-lei'>{}</div>", "<div class='bx-retornaLei'>{}</div>"],
)
def test_t09_so_o_conteudo_da_pagina(acervo, recipiente):
    corpo = "<p>Art. 1º " + ENCHIMENTO * 10 + "</p>"
    conteudo = pagina(
        "<nav><p>Menu Institucional</p></nav><header>Cabeçalho do site</header>",
        "<script>var segredo = 'Art. 99';</script><style>p{}</style><select><option>Opção</option></select>",
        recipiente.format(corpo),
        "<footer>Rodapé do site</footer>",
    )
    trechos = acervo.lido(conteudo)
    assert rotulos(trechos) == ["art. 1"]
    for fora in ("Menu", "Cabeçalho", "Art. 99", "Opção", "Rodapé"):
        assert fora not in tudo(trechos)


def test_t09_menu_fora_do_conteudo_principal(acervo):
    conteudo = pagina(
        "<div><p>Informações foram atualizadas hoje</p></div>",
        "<main><p>Art. 1º " + ENCHIMENTO * 10 + "</p></main>",
    )
    assert "Informações" not in tudo(acervo.lido(conteudo))


def test_t10_formatacao_sai_e_a_evidencia_confere(acervo):
    conteudo = docx(
        [("Art. 1º ", "negrito"), ("A alíquota é de ", ""), ("2% (dois por cento)", "italico"), (" * conforme [anexo]_1.", "")]
    )
    trechos = acervo.lido(conteudo, DOCX)
    assert trechos == [("art. 1", "Art. 1º A alíquota é de 2% (dois por cento) * conforme [anexo]_1.")]


def test_t10_espacos_invisiveis(acervo):
    trechos = acervo.lido(pagina("Art. 1º A\xa0alíquota é de 2­% ​ hoje.\n   Sempre."))
    assert trechos[0][1] == "Art. 1º A alíquota é de 2% hoje. Sempre."


def test_t11_linhas_do_pdf_sao_unidas_e_artigos_separados(acervo):
    conteudo = pdf(
        [
            "LEI 1 DE 2003",
            "Art. 1º O imposto sobre serviços tem fato gerador na",
            "prestação de serviços constantes da lista.",
            "Art. 2º A alíquota é de 2% para os serviços de saúde.",
            ENCHIMENTO,
        ]
    )
    trechos = acervo.lido(conteudo, PDF)
    assert rotulos(trechos) == ["preâmbulo", "art. 1", "art. 2"]
    assert "tem fato gerador na prestação de serviços" in texto_de(trechos, "art. 1")


def test_t12_cabecalho_repetido_sai_e_revogado_fica(acervo):
    paragrafos = []
    for n in range(1, 12):
        paragrafos += ["Prefeitura Municipal - Código Tributário 2020", f"Art. {n}º Regra número {n}.", "(Revogado)"]
    trechos = acervo.lido(pagina(*paragrafos))
    assert len(trechos) == 11
    assert "Prefeitura Municipal" not in tudo(trechos)
    assert tudo(trechos).count("(Revogado)") == 11


def test_t13_artigo_longo_e_dividido_sem_perder_texto(acervo):
    incisos = [f"{n}) " + f"hipótese {n} " + "do imposto " * 20 for n in range(60)]
    trechos = acervo.lido(pagina("Art. 1º Hipóteses:", *incisos))
    assert len(trechos) > 1 and set(rotulos(trechos)) == {"art. 1"}
    assert all(len(t) <= 3000 for _, t in trechos)
    assert " ".join(tudo(trechos).split()) == " ".join(" ".join(["Art. 1º Hipóteses:", *incisos]).split())


def test_t13_paragrafo_unico_gigante(acervo):
    gigante = "Art. 1º " + "A regra vale para todos os serviços listados. " * 200
    trechos = acervo.lido(pagina(gigante))
    assert all(len(t) <= 3000 for _, t in trechos)
    assert " ".join(tudo(trechos).split()) == " ".join(gigante.split())


# ---------- pendências (RF-06) ----------


def test_t14_pdf_digitalizado_fica_pendente_de_ocr(acervo):
    escaneado = acervo.foto(pdf(None, None), PDF)
    r = acervo.normalizar()
    assert r.returncode == 0, r.stderr
    assert "OCR" in acervo.pendencia(escaneado) and acervo.trechos(escaneado) == []
    linha = next(linha for linha in acervo.relatorio().splitlines() if "Osasco" in linha)
    assert "OCR" in linha and "Pendente" in linha


@pytest.mark.parametrize(
    "conteudo",
    [pagina("Aguarde... ative o JavaScript."), pagina(*[f"Edição {n} do Diário Oficial." for n in range(30)])],
)
def test_t15_documento_sem_artigo_nem_item(acervo, conteudo):
    documento = acervo.foto(conteudo)
    r = acervo.normalizar()
    assert r.returncode == 0, r.stderr
    assert "nenhum artigo" in acervo.pendencia(documento)
    assert acervo.trechos(documento) == []


@pytest.mark.parametrize("conteudo, mime", [(b"%PDF-1.4 lixo", PDF), (b"PK\x03\x04 lixo", DOCX)])
def test_t16_documento_que_nao_abre_nao_para_os_outros(acervo, conteudo, mime):
    ruim = acervo.foto(conteudo, mime, url="https://a.test/ruim")
    bom = acervo.foto(pagina("Art. 1º Fim."), url="https://a.test/bom")
    r = acervo.normalizar()
    assert r.returncode == 0, r.stderr
    assert "Traceback" not in r.stderr
    assert "não foi possível converter" in acervo.pendencia(ruim)
    assert rotulos(acervo.trechos(bom)) == ["art. 1"]


def test_t17_rodar_de_novo_nao_duplica(acervo):
    documento = acervo.foto(pagina("Art. 1º Um.", "Art. 2º Dois."))
    assert acervo.normalizar().returncode == 0
    antes = acervo.trechos(documento)
    r = acervo.normalizar()
    assert r.returncode == 0 and "1 já normalizado" in r.stdout
    assert acervo.trechos(documento) == antes
    r = acervo.normalizar("--refazer")
    assert r.returncode == 0, r.stderr
    assert acervo.trechos(documento) == antes


def test_t17_trecho_citado_por_achado_nao_e_apagado(acervo):
    documento = acervo.foto(pagina("Art. 1º A alíquota é de 2%."))
    assert acervo.normalizar().returncode == 0
    with acervo.projeto.sql() as con:
        trecho = con.execute("SELECT id FROM trecho").fetchone()[0]
        execucao = con.execute(
            "INSERT INTO execucao (iniciado_em, modelo, quantizacao, tecnicas, versao_spec) "
            "VALUES ('2026-11-30', 'm', 'q', 't', '0.5.0')"
        ).lastrowid
        con.execute(
            "INSERT INTO achado (codigo_ibge, subitem_lc116, trecho_id, execucao_id, situacao) "
            "VALUES (?, '1.01', ?, ?, 'não encontrou')",
            (OSASCO, trecho, execucao),
        )
    r = acervo.normalizar("--refazer")
    assert r.returncode == 1 and "achado" in r.stderr and "Traceback" not in r.stderr
    with acervo.projeto.sql() as con:
        assert con.execute("SELECT id FROM trecho").fetchall() == [(trecho,)]
    assert len(acervo.trechos(documento)) == 1


@pytest.mark.parametrize("estrago", ["alterada", "apagada"])
def test_t18_fotografia_mexida_nao_e_normalizada(acervo, estrago):
    documento = acervo.foto(pagina("Art. 1º Um."))
    arquivo = next((acervo.projeto.pasta / "dados" / "fotografias").rglob("*.html"))
    arquivo.write_bytes(pagina("Art. 1º Adulterado.")) if estrago == "alterada" else arquivo.unlink()
    r = acervo.normalizar()
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert "fotografia" in acervo.pendencia(documento)
    assert acervo.trechos(documento) == []


def test_t19_ordem_segue_o_documento(acervo):
    documento = acervo.foto(pagina(*[f"Art. {n}º Regra." for n in range(1, 31)]))
    assert acervo.normalizar().returncode == 0
    with acervo.projeto.sql() as con:
        linhas = con.execute("SELECT ordem, rotulo FROM trecho WHERE documento_id = ? ORDER BY id", (documento,))
        assert linhas.fetchall() == [(n, f"art. {n}") for n in range(1, 31)]


def test_t20_so_a_fotografia_mais_nova_de_cada_fonte(acervo):
    antiga = acervo.foto(pagina("Art. 1º Antiga."))
    nova = acervo.foto(pagina("Art. 1º Nova."))
    assert acervo.normalizar().returncode == 0
    assert acervo.trechos(antiga) == [] and "Nova" in tudo(acervo.trechos(nova))


def test_t21_nada_e_enviado_para_ocr_remoto(acervo, monkeypatch):
    pedidos = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            pedidos.append(self.path)
            self.send_response(500)
            self.end_headers()

        do_GET = do_POST

        def log_message(self, *args):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("FIRECRAWL_API_KEY", "chave-de-teste")
        monkeypatch.setenv("FIRECRAWL_API_URL", f"http://127.0.0.1:{servidor.server_address[1]}")
        documento = acervo.foto(pdf(None), PDF)
        assert acervo.normalizar().returncode == 0
        assert "OCR" in acervo.pendencia(documento) and pedidos == []
    finally:
        servidor.shutdown()
        servidor.server_close()


@pytest.mark.parametrize("veneno", ["![](" + "<>" * 40, "[](" + "<>" * 40, "[" + "\\Z" * 40 + "](x"])
def test_t32_texto_montado_nao_trava_a_conversao(veneno):
    """O Markdown vem de documentos baixados da internet; a expressão regular não pode retroceder sem fim."""
    codigo = "import sys; from agents_iss.normalizador.blocos import de_markdown; de_markdown(sys.stdin.read())"
    subprocess.run([sys.executable, "-c", codigo], input=veneno, encoding="utf-8", timeout=10, check=True)


def test_t22_sem_banco(projeto):
    r = projeto.rodar("normalizar")
    assert r.returncode == 1 and "banco criar" in r.stderr
    assert not projeto.banco.exists()


# ---------- relatório de cobertura ----------

DOIS = f"""municipios:
  - codigo_ibge: {OSASCO}
    nome: Osasco
    uf: SP
    grupo: Polo
    fontes:
      - tipo: lei
        url: https://a.test/lei
      - tipo: tabela
        url: https://a.test/tabela
  - codigo_ibge: {BARUERI}
    nome: Barueri
    uf: SP
    grupo: Polo
    fontes:
      - tipo: lei
        url: https://b.test/lei
        ativa: false
        motivo: o site saiu do ar
"""


def linha_de(relatorio: str, nome: str) -> str:
    return next(linha for linha in relatorio.splitlines() if linha.startswith(f"| {nome}"))


def test_v01_v02_v03_cobertura_com_motivos(acervo):
    acervo.registro(DOIS)
    acervo.foto(pagina("Art. 1º Um.", "Art. 2º Dois."))
    assert acervo.normalizar().returncode == 0
    relatorio = acervo.relatorio()
    osasco, barueri = linha_de(relatorio, "Osasco"), linha_de(relatorio, "Barueri")
    assert "Pendente" in osasco and "não coletada" in osasco and "| 2 |" in osasco
    assert "Pendente" in barueri and "o site saiu do ar" in barueri
    assert "0 de 2 municípios coletados" in relatorio

    with acervo.projeto.sql() as con:
        con.execute("UPDATE fonte SET pendencia = 'o servidor respondeu com o erro 503' WHERE url LIKE '%tabela'")
    assert acervo.normalizar().returncode == 0
    assert "erro 503" in linha_de(acervo.relatorio(), "Osasco")

    acervo.foto(pagina("Art. 1º Tabela."), url="https://a.test/tabela")
    with acervo.projeto.sql() as con:
        con.execute("UPDATE fonte SET pendencia = NULL WHERE url LIKE '%tabela'")
    assert acervo.normalizar().returncode == 0
    relatorio = acervo.relatorio()
    assert "| Coletado |" in linha_de(relatorio, "Osasco")
    assert "1 de 2 municípios coletados" in relatorio
    assert len(re.findall(r"(?m)^\| (Osasco|Barueri)", relatorio)) == 2


def test_v04_status_concorda_com_o_relatorio(acervo):
    acervo.registro(DOIS)
    acervo.foto(pagina("Art. 1º Um."))
    acervo.foto(pagina("Art. 1º Tabela."), url="https://a.test/tabela")
    assert acervo.normalizar().returncode == 0
    acervo.foto(pdf(None), PDF, url="https://a.test/tabela")  # a versão nova veio digitalizada
    assert acervo.normalizar().returncode == 0
    assert "Pendente" in linha_de(acervo.relatorio(), "Osasco")
    r = acervo.projeto.rodar("status")
    assert r.returncode == 0, r.stderr
    with acervo.projeto.sql() as con:
        assert con.execute("SELECT situacao FROM municipio WHERE codigo_ibge = ?", (OSASCO,)).fetchone()[0] == (
            "Fontes mapeadas"
        )
