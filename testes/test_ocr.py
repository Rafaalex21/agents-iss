"""OCR local híbrido (RF-06): o RapidOCR lê, o Tesseract confere. Cada teste cobre um item de MODOS_DE_FALHA.md.

As páginas digitalizadas são desenhadas na hora com a fonte Arial. Os testes que leem de verdade precisam do
Tesseract e do por.traineddata em dados/ocr/tessdata; sem eles, são pulados.
"""

import re
import shutil
from pathlib import Path

import pytest
import yaml

from conftest import RAIZ
from documentos import digitalizada, em_branco, misto
from test_normalizacao import OSASCO, PDF, Acervo, pagina

TESSERACT = Path(shutil.which("tesseract") or "C:/Program Files/Tesseract-OCR/tesseract.exe")
TESSDATA = RAIZ / "dados" / "ocr" / "tessdata"

LEI = (
    "Art. 1º O imposto sobre serviços incide sobre a lista anexa.",
    "Art. 2º A alíquota mínima é de dois por cento.",
)
TABELA = (
    "Art. 1º As alíquotas do imposto são as da tabela abaixo:",
    ((70, "7.02"), (220, "Execução de obras"), (900, "3,00%")),
    ((70, "7.05"), (220, "Reparação de edifícios"), (900, "5,00%")),
    ((70, "17.01"), (220, "Assessoria"), (900, "2,00%")),
)
LINHAS_DA_TABELA = (("7.02", "3"), ("7.05", "5"), ("17.01", "2"))


class Leitura(Acervo):
    def configurar(self, **campos):
        dados = {"tesseract": str(TESSERACT), "tessdata": str(TESSDATA), **campos}
        self.projeto.gravar("ocr.yaml", yaml.safe_dump(dados, allow_unicode=True))

    def lidos(self, documento: int) -> list[tuple[str, str, str | None]]:
        with self.projeto.sql() as con:
            return con.execute(
                "SELECT rotulo, texto, paginas_ocr FROM trecho WHERE documento_id = ? ORDER BY ordem", (documento,)
            ).fetchall()

    def paginas(self, documento: int) -> list[tuple[int, float, float, str]]:
        with self.projeto.sql() as con:
            return con.execute(
                "SELECT pagina, confianca, cobertura, situacao FROM ocr_pagina WHERE documento_id = ? ORDER BY pagina",
                (documento,),
            ).fetchall()


@pytest.fixture
def leitura(com_banco) -> Leitura:
    """Acervo com o OCR configurado; nenhum teste aqui depende do Tesseract."""
    acervo = Leitura(com_banco)
    acervo.configurar()
    return acervo


@pytest.fixture
def ocr(leitura) -> Leitura:
    """Acervo com o OCR configurado e funcionando."""
    if not TESSERACT.is_file():
        pytest.skip("Tesseract não instalado")
    if not (TESSDATA / "por.traineddata").is_file():
        pytest.skip("por.traineddata não está em dados/ocr/tessdata")
    return leitura


def plano(texto: str) -> str:
    return " ".join(texto.split())


def normalizado(acervo: Leitura, conteudo: bytes) -> int:
    documento = acervo.foto(conteudo, PDF)
    r = acervo.normalizar()
    assert r.returncode == 0, r.stderr
    return documento


def confere_tabela(texto: str) -> None:
    linhas = texto.splitlines()
    for codigo, aliquota in LINHAS_DA_TABELA:
        com_codigo = [linha for linha in linhas if re.search(rf"(?<![\d.]){re.escape(codigo)}(?!\d)", linha)]
        assert com_codigo, f"{codigo} sumiu:\n{texto}"
        # a alíquota fica na linha do item, e só a dele
        assert all(re.search(rf"\b{aliquota}[,.]00\s?%", linha) for linha in com_codigo), f"{codigo}:\n{texto}"
        outras = {a for _, a in LINHAS_DA_TABELA} - {aliquota}
        assert not any(re.search(rf"\b{a}[,.]00", linha) for a in outras for linha in com_codigo), texto


def test_o01_o10_pdf_so_de_imagem_vira_trechos_com_as_paginas(ocr):
    documento = normalizado(ocr, misto(digitalizada(*LEI)))
    assert ocr.pendencia(documento) is None
    lidos = ocr.lidos(documento)
    assert [r for r, _, _ in lidos] == ["art. 1", "art. 2"]
    assert "lista anexa" in lidos[0][1] and "dois por cento" in lidos[1][1]
    assert [p for _, _, p in lidos] == ["1", "1"]
    [(numero, confianca, cobertura, situacao)] = ocr.paginas(documento)
    assert (numero, situacao) == (1, "lida")
    assert 70 <= confianca <= 100 and cobertura >= 0.9


def test_o02_pdf_misto_na_ordem_das_paginas(ocr):
    documento = normalizado(
        ocr,
        misto(
            ["Art. 1º Texto da primeira página, que tem camada de texto."],
            digitalizada("Art. 2º Texto da segunda página, lido por OCR."),
            ["Art. 3º Texto da terceira página, que tem camada de texto."],
        ),
    )
    assert ocr.pendencia(documento) is None
    lidos = ocr.lidos(documento)
    assert [(r, p) for r, _, p in lidos] == [("art. 1", None), ("art. 2", "2"), ("art. 3", None)]
    assert "lido por OCR" in lidos[1][1]
    assert [n for n, *_ in ocr.paginas(documento)] == [2]


@pytest.mark.parametrize(
    "cabecalho",
    [
        ("LEI MUNICIPAL DE TESTE", ""),
        # cabeçalho de diário oficial centrado, colado no texto, atravessando o vão entre as colunas
        (((300, "DIÁRIO OFICIAL DO MUNICÍPIO"),),),
    ],
)
def test_o03_duas_colunas_leem_a_esquerda_primeiro(ocr, cabecalho):
    esquerda, direita = 70, 660
    documento = normalizado(
        ocr,
        misto(
            digitalizada(
                *cabecalho,
                ((esquerda, "Art. 1º A coluna da esquerda"), (direita, "Art. 2º A coluna da direita")),
                ((esquerda, "continua aqui embaixo e"), (direita, "segue também embaixo e")),
                ((esquerda, "termina na esquerda."), (direita, "termina na direita.")),
            )
        ),
    )
    lidos = ocr.lidos(documento)
    assert [r for r, _, _ in lidos if r.startswith("art.")] == ["art. 1", "art. 2"]
    artigo1, artigo2 = (plano(t) for r, t, _ in lidos if r.startswith("art."))
    assert "continua aqui embaixo e termina na esquerda" in artigo1 and "direita" not in artigo1
    assert "segue também embaixo e termina na direita" in artigo2 and "esquerda" not in artigo2


def test_o04_linha_de_tabela_fica_inteira(ocr):
    documento = normalizado(ocr, misto(digitalizada(*TABELA)))
    assert ocr.pendencia(documento) is None
    confere_tabela("\n".join(t for _, t, _ in ocr.lidos(documento)))


def test_o09_pagina_torta_e_endireitada(ocr):
    documento = normalizado(ocr, misto(digitalizada(*TABELA, angulo=2)))
    assert ocr.pendencia(documento) is None
    confere_tabela("\n".join(t for _, t, _ in ocr.lidos(documento)))


def test_o05_o10_pagina_mal_lida_vira_pendencia_de_revisao(ocr):
    # cobertura mínima impossível: toda página lida por OCR fica para conferir
    ocr.configurar(cobertura_minima=5)
    documento = normalizado(
        ocr,
        misto(["Art. 1º Texto da página com camada de texto."], digitalizada("Art. 2º Texto digitalizado.")),
    )
    assert [r for r, _, _ in ocr.lidos(documento)] == ["art. 1"]
    pendencia = ocr.pendencia(documento)
    assert "OCR" in pendencia and "página 2" in pendencia and "conferir" in pendencia
    assert [(n, s) for n, _, _, s in ocr.paginas(documento)] == [(2, "revisar")]

    linha = next(linha for linha in ocr.relatorio().splitlines() if "Osasco" in linha)
    assert "Pendente" in linha and "página 2" in linha
    r = ocr.projeto.rodar("status")
    assert r.returncode == 0, r.stderr
    with ocr.projeto.sql() as con:
        situacao = con.execute("SELECT situacao FROM municipio WHERE codigo_ibge = ?", (OSASCO,)).fetchone()[0]
    assert situacao == "Fontes mapeadas"


def test_o06_pagina_em_branco(ocr):
    documento = normalizado(ocr, misto(digitalizada(*LEI), em_branco()))
    assert ocr.pendencia(documento) is None
    assert [r for r, _, _ in ocr.lidos(documento)] == ["art. 1", "art. 2"]
    assert [(n, s) for n, _, _, s in ocr.paginas(documento)] == [(1, "lida"), (2, "em branco")]

    vazio = normalizado(ocr, misto(em_branco()))
    assert "OCR" in ocr.pendencia(vazio) and ocr.lidos(vazio) == []


@pytest.mark.parametrize(
    "campos, motivo",
    [
        ({"tesseract": "C:/nao/existe/tesseract.exe"}, "tesseract"),
        ({"tessdata": "C:/nao/existe/tessdata"}, "por.traineddata"),
    ],
)
def test_o07_ocr_indisponivel_vira_pendencia(leitura, campos, motivo):
    leitura.configurar(**campos)
    escaneado = leitura.foto(misto(digitalizada(*LEI)), PDF)
    html = leitura.foto(pagina("Art. 1º Texto em HTML."), url="https://a.test/outra")
    r = leitura.normalizar()
    assert r.returncode == 0, r.stderr
    pendencia = leitura.pendencia(escaneado)
    assert "OCR local indisponível" in pendencia and motivo in pendencia.lower()
    assert leitura.lidos(escaneado) == []
    assert leitura.pendencia(html) is None and leitura.trechos(html)


def test_o08_pendencia_de_ocr_e_tentada_de_novo(ocr):
    ocr.configurar(tesseract="C:/nao/existe/tesseract.exe")
    documento = normalizado(ocr, misto(digitalizada(*LEI)))
    assert "OCR local indisponível" in ocr.pendencia(documento)
    ocr.configurar()
    r = ocr.normalizar()
    assert r.returncode == 0, r.stderr
    assert ocr.pendencia(documento) is None
    assert [r for r, _, _ in ocr.lidos(documento)] == ["art. 1", "art. 2"]


def test_o12_o_mesmo_arquivo_nao_passa_de_novo_pelo_ocr(ocr):
    conteudo = misto(digitalizada(*LEI))
    primeiro = normalizado(ocr, conteudo)
    ocr.configurar(tesseract="C:/nao/existe/tesseract.exe")  # se tentasse ler, viraria pendência
    segundo = normalizado(ocr, conteudo)
    assert segundo != primeiro and ocr.pendencia(segundo) is None
    assert ocr.lidos(segundo) == ocr.lidos(primeiro) != []
    assert ocr.paginas(segundo) == ocr.paginas(primeiro) != []


def test_o11_configuracao_errada(leitura):
    leitura.configurar(dpi=0)
    leitura.foto(misto(digitalizada(*LEI)), PDF)
    r = leitura.normalizar()
    assert r.returncode == 1 and "ocr.yaml" in r.stderr and "dpi" in r.stderr
