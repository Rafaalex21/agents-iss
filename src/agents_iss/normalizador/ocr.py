"""OCR local híbrido (RF-06): o RapidOCR lê a página e o Tesseract confere.

Tudo roda na CPU desta máquina; nenhuma página sai dela. O RapidOCR acerta mais os números, mas não entende
colunas e, em cópia ruim, perde linhas sem baixar a confiança. Por isso:

- a página é endireitada antes da leitura;
- as caixas do RapidOCR são separadas em colunas e só depois juntadas em linhas;
- o Tesseract lê a mesma página. Se o RapidOCR deixou de ler palavras que o Tesseract leu com alguma
  confiança, ou se a confiança do RapidOCR no que leu é baixa (cópia desbotada), a página fica para conferir
  à mão em vez de virar trecho. A confiança do Tesseract não serve de alarme: cai em toda tabela.
"""

import csv
import io
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Annotated

import numpy as np
from PIL import Image
from pydantic import Field

from ..registro import carga
from ..registro.modelos import Base
from .blocos import limpar

TESSERACT_WINDOWS = Path("C:/Program Files/Tesseract-OCR/tesseract.exe")
Positivo = Annotated[float, Field(gt=0)]

# palavra do Tesseract que entra na cobertura: abaixo disto costuma ser sujeira da digitalização
CONFIANCA_DA_PALAVRA = 40
LETRAS_DA_PALAVRA = 2
# página em branco, ou só com o número: o RapidOCR viu menos letras que isto e o Tesseract também
LETRAS_DE_PAGINA_EM_BRANCO = (5, 20)
# a coluna precisa ocupar esta fração da largura; coluna estreita é de tabela e fica na mesma linha
COLUNA_MINIMA = 0.25
# fração das caixas que pode atravessar o vão entre colunas, como o cabeçalho do diário oficial
VAO_ATRAVESSADO = 0.03
# ou até esta fração da ocupação mediana, quando o vão é estreito e o RapidOCR emenda algumas linhas por cima
VAO_RELATIVO = 0.2
# cada coluna precisa chegar a esta fração da ocupação máxima, para um texto curto à direita não virar coluna
COLUNA_ALTA = 0.3


class ArquivoOcr(Base):
    tesseract: str = ""  # vazio: procura no PATH e na pasta padrão do Windows
    tessdata: str = "dados/ocr/tessdata"
    dpi: Annotated[int, Field(gt=0)] = 300
    confianca_minima: Positivo = 93
    cobertura_minima: Positivo = 0.9
    threads: Annotated[int, Field(gt=0)] = 4


def carregar(pasta: Path) -> ArquivoOcr:
    return carga.ler(pasta / "ocr.yaml", ArquivoOcr)[0]


class FalhaOcr(Exception):
    """O motor de OCR não rodou."""


@dataclass
class PaginaLida:
    numero: int
    linhas: list[str]
    confianca: float | None  # do RapidOCR no que leu, de 0 a 100, pesada pelas letras
    cobertura: float | None  # fração das letras das palavras do Tesseract onde o RapidOCR também leu algo
    situacao: str  # lida, revisar ou em branco


def _letras(texto: str) -> int:
    return sum(c.isalnum() for c in texto)


# ---------- endireitar ----------


def _inclinacao(cinza: Image.Image) -> float:
    """O giro, em graus, que deixa as linhas de texto na horizontal: o que mais contrasta linha e entrelinha."""
    pequena = cinza.copy()
    pequena.thumbnail((1000, 1000))
    tinta = np.asarray(pequena) < 160
    if tinta.sum() < 200:
        return 0.0
    marcada = Image.fromarray(tinta.astype(np.uint8) * 255)

    def nota(angulo: float) -> float:
        girada = np.asarray(marcada.rotate(angulo, resample=Image.Resampling.BILINEAR, fillcolor=0), dtype=float)
        return float(np.sum(np.diff(girada.sum(axis=1)) ** 2))

    melhor = max(np.arange(-5, 5.01, 0.5), key=nota)
    melhor = max(np.arange(melhor - 0.4, melhor + 0.41, 0.1), key=nota)
    return float(melhor)


def endireitar(cinza: Image.Image) -> Image.Image:
    angulo = _inclinacao(cinza)
    if abs(angulo) < 0.2:
        return cinza
    return cinza.rotate(angulo, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)


# ---------- diagramação ----------


@dataclass
class _Caixa:
    x0: float
    y0: float
    x1: float
    y1: float
    texto: str
    confianca: float = 1.0

    @property
    def meio(self) -> float:
        return (self.y0 + self.y1) / 2


def _largura(caixas: list[_Caixa]) -> float:
    return max(c.x1 for c in caixas) - min(c.x0 for c in caixas)


def _regioes(caixas: list[_Caixa], altura: float) -> list[list[_Caixa]]:
    """Corta a página em blocos na ordem de leitura: de cima para baixo nos espaços grandes,
    da esquerda para a direita entre colunas largas."""
    if len(caixas) < 2:
        return [caixas]
    faixas: list[list[_Caixa]] = []
    fundo = 0.0
    for caixa in sorted(caixas, key=lambda c: c.y0):
        if faixas and caixa.y0 - fundo <= 1.5 * altura:
            faixas[-1].append(caixa)
        else:
            faixas.append([caixa])
            fundo = caixa.y1
        fundo = max(fundo, caixa.y1)
    if len(faixas) > 1:
        return [r for faixa in faixas for r in _regioes(faixa, altura)]

    corte = _corte_vertical(caixas)
    if corte is None:
        return [caixas]
    cruzam = sorted((c for c in caixas if c.x0 < corte < c.x1), key=lambda c: c.meio)
    if not cruzam:
        return [
            *_regioes([c for c in caixas if c.x1 <= corte], altura),
            *_regioes([c for c in caixas if c.x0 >= corte], altura),
        ]
    # o que atravessa o vão (o cabeçalho do diário, um título) separa faixas, cada uma com suas colunas
    regioes: list[list[_Caixa]] = []
    resto = [c for c in caixas if not c.x0 < corte < c.x1]
    for caixa in cruzam:
        acima = [c for c in resto if c.meio < caixa.meio]
        resto = [c for c in resto if c.meio >= caixa.meio]
        if acima:
            regioes += _regioes(acima, altura)
        regioes.append([caixa])
    return regioes + (_regioes(resto, altura) if resto else [])


def _corte_vertical(caixas: list[_Caixa]) -> float | None:
    """O meio do vão mais largo entre duas colunas largas. O vão pode ser atravessado por poucas caixas."""
    inicio, largura = min(c.x0 for c in caixas), _largura(caixas)
    passo = 10.0
    ocupacao = np.zeros(int(largura // passo) + 2, dtype=int)
    for caixa in caixas:
        ocupacao[int((caixa.x0 - inicio) // passo) : int((caixa.x1 - inicio) // passo) + 1] += 1
    ocupadas = ocupacao[ocupacao > 0]
    # o vão é uma queda funda na ocupação; as colunas, por estreito que seja o vão, ficam altas dos dois lados
    limite = max(1, int(VAO_ATRAVESSADO * len(caixas)), int(VAO_RELATIVO * float(np.median(ocupadas))))
    alta = COLUNA_ALTA * int(ocupacao.max())
    melhor: tuple[float, float] | None = None
    i = 0
    while i < len(ocupacao):
        if ocupacao[i] > limite:
            i += 1
            continue
        j = i
        while j + 1 < len(ocupacao) and ocupacao[j + 1] <= limite:
            j += 1
        vao, corte = (j - i + 1) * passo, inicio + (i + j + 1) / 2 * passo
        esquerda = [c for c in caixas if c.x1 <= corte]
        direita = [c for c in caixas if c.x0 >= corte]
        if (
            esquerda
            and ocupacao[:i].max(initial=0) >= alta
            and ocupacao[j + 1 :].max(initial=0) >= alta
            and direita
            and min(_largura(esquerda), _largura(direita)) >= COLUNA_MINIMA * largura
            and (melhor is None or vao > melhor[0])
        ):
            melhor = (vao, corte)
        i = j + 1
    return melhor[1] if melhor else None


def _em_linhas(caixas: list[_Caixa], altura: float) -> list[str]:
    linhas: list[list[_Caixa]] = []
    for caixa in sorted(caixas, key=lambda c: c.meio):
        if linhas and abs(caixa.meio - sum(c.meio for c in linhas[-1]) / len(linhas[-1])) <= 0.5 * altura:
            linhas[-1].append(caixa)
        else:
            linhas.append([caixa])
    return [" ".join(c.texto for c in sorted(linha, key=lambda c: c.x0)) for linha in linhas]


_NUMERO_DE_PAGINA = re.compile(r"^[-–—\s]*\d{1,4}[-–—\s]*$")
_ALINEA = re.compile(r"^[a-z]\)")


def _juntar(linhas: list[str]) -> list[str]:
    """Tira o número da página e une a frase que a diagramação quebrou."""
    linhas = [t for t in (limpar(linha) for linha in linhas) if t]
    if linhas and _NUMERO_DE_PAGINA.match(linhas[-1]):
        linhas.pop()
    if linhas and _NUMERO_DE_PAGINA.match(linhas[0]):
        linhas.pop(0)
    saida: list[str] = []
    for texto in linhas:
        if saida and saida[-1][-1] not in ".;:!?" and texto[0].islower() and not _ALINEA.match(texto):
            if saida[-1].endswith("-") and saida[-1][-2:-1].isalpha():
                saida[-1] = saida[-1][:-1] + texto  # palavra hifenizada no fim da linha
            else:
                saida[-1] = f"{saida[-1]} {texto}"
        else:
            saida.append(texto)
    return saida


def montar(caixas: list[_Caixa]) -> list[str]:
    if not caixas:
        return []
    altura = median(c.y1 - c.y0 for c in caixas)
    return _juntar([linha for regiao in _regioes(caixas, altura) for linha in _em_linhas(regiao, altura)])


# ---------- motores ----------


class Leitor:
    """Os dois motores, prontos para ler páginas. `indisponivel` diz por que não dá para usar o OCR."""

    def __init__(self, config: ArquivoOcr):
        self.config = config
        self._motor = None
        self._tesseract, self.indisponivel = self._verificar()

    def _verificar(self) -> tuple[str | None, str | None]:
        if self.config.tesseract:
            executavel = Path(self.config.tesseract)
            if not executavel.is_file():
                return None, f"Tesseract não encontrado em {executavel.as_posix()}"
        else:
            achado = shutil.which("tesseract") or (str(TESSERACT_WINDOWS) if TESSERACT_WINDOWS.is_file() else None)
            if achado is None:
                return None, "Tesseract não encontrado; instale-o ou indique o caminho em config/ocr.yaml"
            executavel = Path(achado)
        dados = Path(self.config.tessdata)
        if not (dados / "por.traineddata").is_file():
            return None, f"por.traineddata não está em {dados.as_posix()}"
        try:
            import rapidocr  # noqa: F401
        except ImportError:
            return None, "RapidOCR não instalado"
        return str(executavel), None

    def _rapidocr(self, cinza: Image.Image) -> list[_Caixa]:
        if self._motor is None:
            from rapidocr import RapidOCR

            self._motor = RapidOCR(
                params={
                    "Global.log_level": "error",
                    "EngineConfig.onnxruntime.intra_op_num_threads": self.config.threads,
                    # limiares mais baixos que o padrão: em cópia desbotada o detector perde menos linhas
                    "Det.box_thresh": 0.3,
                    "Det.thresh": 0.2,
                }
            )
        try:
            resultado = self._motor(np.asarray(cinza.convert("RGB")))
        except Exception as e:
            raise FalhaOcr(f"o RapidOCR falhou: {e}") from None
        if resultado.boxes is None or not resultado.txts:
            return []
        caixas = []
        for pontos, texto, nota in zip(resultado.boxes, resultado.txts, resultado.scores):
            texto = limpar(texto)
            if texto:
                xs, ys = pontos[:, 0], pontos[:, 1]
                caixas.append(
                    _Caixa(float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()), texto, float(nota))
                )
        return caixas

    def _conferir(self, cinza: Image.Image) -> list[_Caixa]:
        """As palavras que o Tesseract lê com alguma confiança, com a posição de cada uma."""
        png = io.BytesIO()
        cinza.save(png, format="PNG")
        try:
            feito = subprocess.run(
                [self._tesseract, "stdin", "stdout", "-l", "por",
                 "--tessdata-dir", str(Path(self.config.tessdata).resolve()), "-c", "tessedit_create_tsv=1"],
                input=png.getvalue(),
                capture_output=True,
                env={**os.environ, "OMP_THREAD_LIMIT": str(self.config.threads)},
                timeout=600,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as e:
            raise FalhaOcr(f"o Tesseract não rodou: {e}") from None
        if feito.returncode != 0:
            erro = feito.stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise FalhaOcr(f"o Tesseract falhou: {erro[-1] if erro else feito.returncode}")
        tsv = feito.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        palavras = []
        for registro in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
            texto = registro.get("text") or ""
            if registro.get("level") != "5" or _letras(texto) < LETRAS_DA_PALAVRA:
                continue
            if float(registro["conf"]) < CONFIANCA_DA_PALAVRA:
                continue
            x0, y0 = float(registro["left"]), float(registro["top"])
            palavras.append(_Caixa(x0, y0, x0 + float(registro["width"]), y0 + float(registro["height"]), texto))
        return palavras

    def ler(self, imagem: Image.Image, numero: int) -> PaginaLida:
        cinza = endireitar(imagem.convert("L"))
        caixas = self._rapidocr(cinza)
        palavras = self._conferir(cinza)
        linhas = montar(caixas)
        lidas = sum(_letras(t) for t in linhas)
        achadas = sum(_letras(c.texto) for c in palavras)
        if lidas < LETRAS_DE_PAGINA_EM_BRANCO[0] and achadas < LETRAS_DE_PAGINA_EM_BRANCO[1]:
            return PaginaLida(numero, [], None, None, "em branco")
        pesos = [(_letras(c.texto), c.confianca) for c in caixas]
        confianca = 100 * sum(p * n for p, n in pesos) / max(sum(p for p, _ in pesos), 1)
        cobertura = _cobertura(caixas, palavras)
        boa = confianca >= self.config.confianca_minima and cobertura >= self.config.cobertura_minima
        return PaginaLida(numero, linhas, round(confianca, 1), round(cobertura, 3), "lida" if boa else "revisar")


def _cobertura(caixas: list[_Caixa], palavras: list[_Caixa]) -> float:
    """Fração das letras das palavras do Tesseract que caem numa caixa do RapidOCR.

    Em cópia ruim, o detector do RapidOCR deixa de ver linhas inteiras; o Tesseract quase sempre as acha.
    """
    total = cobertas = 0
    for palavra in palavras:
        letras = _letras(palavra.texto)
        total += letras
        if any(
            min(c.x1, palavra.x1) - max(c.x0, palavra.x0) >= 0.5 * (palavra.x1 - palavra.x0)
            and min(c.y1, palavra.y1) - max(c.y0, palavra.y0) >= 0.5 * min(c.y1 - c.y0, palavra.y1 - palavra.y0)
            for c in caixas
        ):
            cobertas += letras
    return cobertas / total if total else 1.0
