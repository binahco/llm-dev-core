"""Tests de scraper sin red: transporte, DNS y reloj falsos (D4)."""

from __future__ import annotations

import httpx
import pytest

from scraper import Blocked, Fetcher, ScrapeError, Unreadable
from scraper.robots import allowed

BODY = "Precio del modelo: gratis por ahora. " * 10
HTML = f"<html><head><title>Precios</title></head><body><main><article><h1>Precios</h1><p>{BODY}</p></article></main></body></html>"


class Clock:
    def __init__(self) -> None:
        self.t, self.slept = 0.0, []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


class Site:
    def __init__(self, routes: dict[str, httpx.Response] | None = None, robots: httpx.Response | None = None) -> None:
        self.routes = routes or {}
        self.robots = robots or httpx.Response(404)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/robots.txt":
            return self.robots
        return self.routes.get(request.url.path, httpx.Response(200, html=HTML))


DNS = {"sitio.test": ["93.184.216.34"], "interno.test": ["10.0.0.5"], "doble.test": ["93.184.216.34", "127.0.0.1"]}


def fetcher(site: Site, **kwargs) -> Fetcher:
    return Fetcher(transport=httpx.MockTransport(site), resolver=DNS.__getitem__, clock=kwargs.pop("clock", Clock()), **kwargs)


class TestLectura:
    def test_texto_y_titulo_conectando_a_la_ip_comprobada(self) -> None:
        site = Site()
        page = fetcher(site).read("https://sitio.test/precios")
        assert page.title == "Precios" and "gratis por ahora" in page.text
        request = site.requests[-1]
        assert request.url.host == "93.184.216.34"
        assert request.headers["host"] == "sitio.test"
        assert request.extensions["sni_hostname"] == "sitio.test"

    def test_texto_plano_sin_extraer(self) -> None:
        site = Site({"/a.txt": httpx.Response(200, text=BODY)})
        assert fetcher(site).read("https://sitio.test/a.txt").text == BODY.strip()

    def test_una_pagina_casi_vacia_no_se_da_por_leida(self) -> None:
        site = Site({"/spa": httpx.Response(200, html="<html><body><div id=app></div></body></html>")})
        with pytest.raises(Unreadable):
            fetcher(site).read("https://sitio.test/spa")

    @pytest.mark.parametrize(
        "response",
        [
            httpx.Response(500),
            httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"}),
            httpx.Response(200, html=HTML + " " * 5000),
        ],
    )
    def test_errores_tipo_y_tamano(self, response) -> None:
        with pytest.raises(ScrapeError):
            fetcher(Site({"/x": response}), max_bytes=2000).read("https://sitio.test/x")

    def test_espera_entre_peticiones_al_mismo_sitio(self) -> None:
        clock = Clock()
        fetcher(Site(), clock=clock, min_interval=2.0).read("https://sitio.test/a")
        assert clock.slept == [2.0]  # entre robots.txt y la página


    def test_si_la_primera_ip_no_conecta_prueba_la_siguiente(self) -> None:
        def site(request: httpx.Request) -> httpx.Response:
            if request.url.host == "2606:2800:220:1:248:1893:25c8:1946":
                raise httpx.ConnectError("sin IPv6")
            return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, html=HTML)

        dual = {"dual.test": ["2606:2800:220:1:248:1893:25c8:1946", "93.184.216.34"]}
        reader = Fetcher(transport=httpx.MockTransport(site), resolver=dual.__getitem__, clock=Clock())
        assert "gratis" in reader.read("https://dual.test/a").text


class TestSoloDireccionesPublicas:
    @pytest.mark.parametrize(
        "url",
        [
            "file:///etc/passwd",
            "http://127.0.0.1/",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://169.254.169.254/latest/meta-data/",
            "http://192.168.1.1/",
            "http://interno.test/",
            "http://doble.test/",
            "https://user:pw@sitio.test/",
            "https://sitio.test:8443/",
        ],
    )
    def test_se_rechaza_sin_hacer_ninguna_peticion(self, url) -> None:
        site = Site()
        with pytest.raises(Blocked):
            fetcher(site).read(url)
        assert site.requests == []

    def test_una_redireccion_hacia_dentro_se_corta(self) -> None:
        site = Site({"/salta": httpx.Response(302, headers={"location": "http://interno.test/admin"})})
        with pytest.raises(Blocked):
            fetcher(site).read("https://sitio.test/salta")
        assert all(r.headers["host"] == "sitio.test" for r in site.requests)

    def test_redireccion_publica_y_bucle(self) -> None:
        site = Site({"/a": httpx.Response(301, headers={"location": "/b"})})
        assert fetcher(site).read("https://sitio.test/a").final_url == "https://sitio.test/b"
        loop = Site({"/c": httpx.Response(302, headers={"location": "/c"})})
        with pytest.raises(ScrapeError, match="redirecciones"):
            fetcher(loop).read("https://sitio.test/c")


class TestRobots:
    def test_lo_excluido_no_se_pide(self) -> None:
        site = Site(robots=httpx.Response(200, text="User-agent: *\nDisallow: /privado"))
        with pytest.raises(Blocked, match="robots"):
            fetcher(site).read("https://sitio.test/privado/x")
        assert [r.url.path for r in site.requests] == ["/robots.txt"]

    @pytest.mark.parametrize("status,passes", [(404, True), (403, False)])
    def test_sin_archivo_se_lee_y_prohibido_no(self, status, passes) -> None:
        site = Site(robots=httpx.Response(status))
        if passes:
            assert fetcher(site).read("https://sitio.test/a").text
        else:
            with pytest.raises(Blocked):
                fetcher(site).read("https://sitio.test/a")

    def test_si_robots_falla_no_se_lee(self) -> None:
        site = Site(robots=httpx.Response(503))
        with pytest.raises(ScrapeError):
            fetcher(site).read("https://sitio.test/a")

    RULES = """
    User-agent: *
    Disallow: /*.pdf$
    Disallow: /docs
    Allow: /docs/publico

    User-agent: page-reader
    Disallow: /solo-para-mi
    """

    @pytest.mark.parametrize(
        "agent,path,expected",
        [
            ("otro", "/a.pdf", False),
            ("otro", "/a.pdf?x=1", True),
            ("otro", "/docs/x", False),
            ("otro", "/docs/publico/x", True),
            ("page-reader", "/docs/x", True),
            ("page-reader", "/solo-para-mi", False),
        ],
    )
    def test_grupos_comodines_y_regla_mas_larga(self, agent, path, expected) -> None:
        assert allowed(self.RULES, agent, path) is expected

    def test_un_patron_hostil_no_se_eterniza(self) -> None:
        assert allowed("User-agent: *\nDisallow: /" + "*a" * 200 + "b$", "x", "/" + "a" * 4000) is True
