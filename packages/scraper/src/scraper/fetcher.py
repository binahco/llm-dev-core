"""Descarga con límites. Transporte, DNS y reloj se inyectan (D4)."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from typing import Protocol

import httpx
from pydantic import BaseModel

from .errors import Blocked, ScrapeError, Unreadable
from .robots import allowed

# Genérico a propósito: no identifica a quien ejecuta. El consumidor puede declarar el suyo.
USER_AGENT = "page-reader/0.1 (bot)"
MAX_REDIRECTS = 5
_TYPES = ("text/html", "application/xhtml+xml", "text/plain")


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Page(BaseModel):
    url: str
    final_url: str
    title: str
    text: str


class _Reply(BaseModel):
    status: int
    location: str | None
    content_type: str
    charset: str | None
    body: bytes


def _resolve(host: str) -> list[str]:
    try:
        return [info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except OSError as exc:
        raise ScrapeError(f"no se pudo resolver {host}") from exc


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def _extract(body: bytes, url: str) -> tuple[str, str]:
    try:
        import trafilatura
    except ImportError as exc:
        raise ScrapeError("falta el extra: instala llm-dev-core[scraper]") from exc
    text = trafilatura.extract(body, url=url, include_comments=False, include_tables=True) or ""
    metadata = trafilatura.extract_metadata(body)
    return (metadata.title or "") if metadata else "", text


class Fetcher:
    def __init__(
        self,
        *,
        user_agent: str = USER_AGENT,
        min_interval: float = 1.0,
        max_bytes: int = 2_000_000,
        timeout: float = 20.0,
        min_chars: int = 200,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] = _resolve,
        clock: Clock = time,
    ) -> None:
        self.user_agent = user_agent
        self.min_interval, self.max_bytes, self.timeout, self.min_chars = min_interval, max_bytes, timeout, min_chars
        self._resolver, self._clock = resolver, clock
        self._last: dict[str, float] = {}
        self._robots: dict[str, str] = {}
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,  # un proxy del entorno resolvería el nombre por su cuenta
            # Sin reutilizar conexiones: se abren contra la IP y dos sitios pueden compartirla.
            limits=httpx.Limits(max_keepalive_connections=0),
            headers={"User-Agent": user_agent, "Accept": ", ".join(_TYPES)},
        )

    def _target(self, url: str) -> tuple[httpx.URL, list[str]]:
        """La URL y las IP ya comprobadas a las que se puede conectar."""
        try:
            target = httpx.URL(url)
        except httpx.InvalidURL as exc:
            raise Blocked(f"dirección inválida: {url!r}") from exc
        if target.scheme not in ("http", "https") or not target.host or target.userinfo or target.port is not None:
            raise Blocked(f"solo http/https, sin usuario ni puerto propio: {url}")
        try:
            addresses = [str(ipaddress.ip_address(target.host))]
        except ValueError:
            addresses = self._resolver(target.host)
        if not addresses or not all(_is_public(a) for a in addresses):
            raise Blocked(f"{target.host} no es una dirección pública")
        return target, addresses

    def _wait(self, host: str) -> None:
        if host in self._last:
            pause = self.min_interval - (self._clock.monotonic() - self._last[host])
            if pause > 0:
                self._clock.sleep(pause)
        self._last[host] = self._clock.monotonic()

    def _connect(self, target: httpx.URL, addresses: list[str]) -> httpx.Response:
        """Prueba las IP en orden: la primera puede ser IPv6 y la red no tenerlo."""
        for position, ip in enumerate(addresses, start=1):
            request = self._http.build_request(
                "GET",
                target.copy_with(host=ip),
                headers={"Host": target.netloc.decode("ascii")},
                extensions={"sni_hostname": target.host},
            )
            try:
                return self._http.send(request, stream=True)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if position == len(addresses):
                    raise
        raise AssertionError("sin direcciones")  # _target no devuelve una lista vacía

    def _hop(self, target: httpx.URL, addresses: list[str]) -> _Reply:
        """Una petición, contra una IP comprobada y sin seguir redirecciones."""
        self._wait(target.host)
        self._http.cookies.clear()
        deadline = self._clock.monotonic() + self.timeout
        try:
            response = self._connect(target, addresses)
            try:
                body = bytearray()
                if response.status_code == 200:
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > self.max_bytes:
                            raise ScrapeError(f"{target}: más de {self.max_bytes} bytes")
                        if self._clock.monotonic() > deadline:
                            raise ScrapeError(f"{target}: tardó más de {self.timeout:.0f} s")
            finally:
                response.close()
        except httpx.HTTPError as exc:
            raise ScrapeError(f"{target}: {type(exc).__name__}") from exc
        return _Reply(
            status=response.status_code,
            location=response.headers.get("location") if response.is_redirect else None,
            content_type=response.headers.get("content-type", "").split(";")[0].strip().lower(),
            charset=response.charset_encoding,
            body=bytes(body),
        )

    def _follow(self, url: str, *, check_robots: bool) -> tuple[str, _Reply]:
        for _ in range(MAX_REDIRECTS + 1):
            target, addresses = self._target(url)
            if check_robots:
                self._check_robots(target)
            reply = self._hop(target, addresses)
            if reply.location is None:
                return str(target), reply
            url = str(target.join(reply.location))
        raise ScrapeError(f"{url}: demasiadas redirecciones")

    def _check_robots(self, target: httpx.URL) -> None:
        origin = f"{target.scheme}://{target.netloc.decode('ascii')}"
        if origin not in self._robots:
            _, reply = self._follow(f"{origin}/robots.txt", check_robots=False)
            if reply.status == 200:
                self._robots[origin] = reply.body.decode("utf-8", errors="replace")
            elif reply.status in (401, 403):
                self._robots[origin] = "User-agent: *\nDisallow: /"
            elif 400 <= reply.status < 500:
                self._robots[origin] = ""
            else:
                raise ScrapeError(f"{origin}/robots.txt: HTTP {reply.status}; no se lee sin saber si se permite")
        product = self.user_agent.split("/")[0]
        if not allowed(self._robots[origin], product, target.raw_path.decode("ascii")):
            raise Blocked(f"robots.txt excluye {target}")

    def read(self, url: str) -> Page:
        final_url, reply = self._follow(url, check_robots=True)
        if reply.status != 200:
            raise ScrapeError(f"{final_url}: HTTP {reply.status}")
        if reply.content_type not in _TYPES:
            raise ScrapeError(f"{final_url}: tipo no soportado ({reply.content_type or 'sin declarar'})")
        if reply.content_type == "text/plain":
            title, text = "", reply.body.decode(reply.charset or "utf-8", errors="replace")
        else:
            title, text = _extract(reply.body, final_url)
        text = text.strip()
        if len(text) < self.min_chars:
            raise Unreadable(f"{final_url}: solo {len(text)} caracteres de texto (¿se arma con JavaScript?)")
        return Page(url=url, final_url=final_url, title=title, text=text)
