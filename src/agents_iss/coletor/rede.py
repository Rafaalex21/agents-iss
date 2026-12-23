"""Pedidos educados (RF-04): robots.txt, intervalo mínimo por domínio e identificação do coletor.

O certificado é conferido pelo sistema operacional (truststore), que completa a cadeia quando o site
não envia o certificado intermediário. A verificação nunca é desligada.
"""

import re
import ssl
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
import truststore
from protego import Protego

from ..registro.ibge import AGENTE
from .config import ArquivoColeta

LIMITE_DE_REDIRECIONAMENTOS = 5
_LIMITE_DO_ROBOTS = 500_000  # bytes; o RFC 9309 pede que ao menos 500 KiB sejam lidos
# Content-Signal (contentsignals.org) e variantes: o site recusa o uso do conteúdo em treino de IA
_SEM_TREINO = re.compile(r"ai[-_]?train\s*=\s*no", re.IGNORECASE)


class Pendencia(Exception):
    """Por que uma fonte não pôde ser fotografada."""


@dataclass(frozen=True)
class _Regras:
    robos: Protego | None = None  # sem arquivo de regras, tudo é permitido
    bloqueio: str | None = None  # robots.txt indisponível: nada é pedido
    atraso: float = 0
    sem_treino: bool = False  # o robots.txt declara ai-train=no


def _motivo(e: Exception) -> str:
    texto = str(e)
    if isinstance(e, httpx.TimeoutException):
        return "o servidor não respondeu dentro do tempo limite"
    if isinstance(e.__context__, ssl.SSLCertVerificationError) or "certificate" in texto.lower():
        return "o certificado do site não passou na verificação"
    if "complete message body" in texto:
        return "download incompleto: a conexão fechou antes do fim"
    return f"falha de rede ({texto or type(e).__name__})"


class ClienteEducado:
    def __init__(self, config: ArquivoColeta, permitido: Callable[[str], bool] | None = None):
        self._permitido = permitido  # RF-25: vale para cada salto e para o robots.txt
        self._intervalo = config.intervalo_segundos
        self._cliente = httpx.Client(
            headers={"User-Agent": AGENTE},
            timeout=config.tempo_limite_segundos,
            verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT),
            follow_redirects=False,  # cada salto passa pelo robots e pelo intervalo
            # sem reaproveitar conexões: o servidor fecha a ociosa durante o intervalo
            limits=httpx.Limits(max_keepalive_connections=0),
        )
        self._ultimo: dict[str, float] = {}
        self._regras: dict[str, _Regras] = {}

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        self._cliente.close()

    @contextmanager
    def _pedir(self, url: str, atraso: float = 0) -> Iterator[httpx.Response]:
        """Um pedido, respeitando o intervalo contado do fim do pedido anterior ao mesmo domínio."""
        host = urlsplit(url).netloc.lower()
        if self._permitido and not self._permitido(url):
            raise Pendencia(f"{host} não é site de órgão público")
        if host in self._ultimo:
            falta = self._ultimo[host] + max(self._intervalo, atraso) - time.monotonic()
            if falta > 0:
                time.sleep(falta)
        try:
            with self._cliente.stream("GET", url) as resposta:
                yield resposta
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise Pendencia(_motivo(e)) from None
        finally:
            self._ultimo[host] = time.monotonic()

    def _ler_regras(self, origem: str) -> _Regras:
        url = f"{origem}/robots.txt"
        try:
            for _ in range(LIMITE_DE_REDIRECIONAMENTOS + 1):
                with self._pedir(url) as resposta:
                    if resposta.has_redirect_location:
                        url = urljoin(url, resposta.headers["location"])
                        continue
                    if resposta.status_code >= 500:
                        return _Regras(bloqueio=f"robots.txt indisponível (erro {resposta.status_code})")
                    if resposta.status_code >= 400:
                        return _Regras()
                    corpo = bytearray()
                    for bloco in resposta.iter_bytes():
                        corpo += bloco
                        if len(corpo) >= _LIMITE_DO_ROBOTS:
                            break
                texto = corpo.decode("utf-8", errors="replace")
                if texto.lstrip("﻿ \t\r\n").startswith("<"):
                    return _Regras()  # uma página no lugar do arquivo: não há regras
                robos = Protego.parse(texto)
                return _Regras(
                    robos, atraso=float(robos.crawl_delay(AGENTE) or 0), sem_treino=bool(_SEM_TREINO.search(texto))
                )
        except Pendencia as e:
            return _Regras(bloqueio=f"robots.txt indisponível: {e}")
        return _Regras()  # redirecionamentos demais contam como arquivo ausente (RFC 9309)

    def _regras_de(self, url: str) -> _Regras:
        partes = urlsplit(url)
        if partes.scheme not in ("http", "https") or not partes.netloc:
            raise Pendencia(f"redirecionamento para um endereço que não é da web: {url}")
        origem = f"{partes.scheme}://{partes.netloc}".lower()
        if origem not in self._regras:
            self._regras[origem] = self._ler_regras(origem)
        return self._regras[origem]

    def esquecer_bloqueios(self) -> None:
        """O robots.txt que não pôde ser lido é pedido de novo na próxima vez; até lá, o domínio segue bloqueado."""
        self._regras = {origem: r for origem, r in self._regras.items() if not r.bloqueio}

    def treino_proibido(self, url: str) -> str | None:
        """Por que o conteúdo da URL não pode virar exemplo de treino; None se pode (RF-19, L05)."""
        try:
            self._autorizar(url)
        except Pendencia as e:
            return str(e)
        if self._regras_de(url).sem_treino:
            return "o robots.txt do site declara ai-train=no"
        return None

    def _autorizar(self, url: str) -> float:
        """Confere o robots.txt da origem. Devolve o intervalo que ela pede."""
        regras = self._regras_de(url)
        if regras.bloqueio:
            raise Pendencia(regras.bloqueio)
        if regras.robos and not regras.robos.can_fetch(url, AGENTE):
            raise Pendencia(f"o robots.txt do site não permite {url}")
        return regras.atraso

    @contextmanager
    def abrir(self, url: str) -> Iterator[httpx.Response]:
        """A resposta final de uma URL, com o corpo ainda por ler."""
        for _ in range(LIMITE_DE_REDIRECIONAMENTOS + 1):
            atraso = self._autorizar(url)
            with self._pedir(url, atraso) as resposta:
                if resposta.has_redirect_location:
                    url = urljoin(url, resposta.headers["location"])
                    continue
                if resposta.status_code != 200:
                    raise Pendencia(f"o servidor respondeu com o erro {resposta.status_code}")
                yield resposta
                return
        raise Pendencia(f"mais de {LIMITE_DE_REDIRECIONAMENTOS} redirecionamentos seguidos")
