"""compat_check (D8, §6.1): a quién se prueba y cuándo se declara rojo.

Sin red ni `uv`: la ejecución de comandos se inyecta.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compat_check as cc  # noqa: E402


def consumer(name: str, week: int, pin: str, **extra) -> cc.Consumer:
    return cc.Consumer(name=name, week=week, core_version=pin, **extra)


FLOTA = [
    consumer("a", 2, "0.3.0"),
    consumer("b", 3, "0.3.0"),
    consumer("c", 4, "1.5.0"),
    consumer("d", 9, "0.9.0"),
    consumer("e", 10, "0.10.0"),
    consumer("f", 23, "1.4.0"),
    consumer("g", 24, "1.4.0"),
    consumer("h", 25, "1.5.0"),
]


def test_elige_tres_recientes_y_dos_pins_antiguos() -> None:
    elegidos = [(c.name, why) for c, why in cc.select(FLOTA)]
    assert elegidos == [
        ("h", "reciente"),
        ("g", "reciente"),
        ("f", "reciente"),
        ("a", "pin antiguo"),
        ("b", "pin antiguo"),
    ]


def test_el_pin_se_ordena_como_version_no_como_texto() -> None:
    assert cc.version_key("0.9.0") < cc.version_key("0.10.0")


def test_deprecados_y_smoke_de_pypi_quedan_fuera() -> None:
    flota = [c for c in FLOTA if c.name != "h"] + [
        consumer("h", 25, "1.5.0", deprecated=True),
        consumer("core-smoke", 30, "0.1.0"),
    ]
    nombres = {c.name for c, _ in cc.select(flota)}
    assert not nombres & {"h", "core-smoke"}


def test_menos_de_cinco_consumidores_no_es_verde() -> None:
    with pytest.raises(cc.CompatError):
        cc.select(FLOTA[:4])


def test_un_manifiesto_ilegible_no_saca_al_repo_en_silencio() -> None:
    with pytest.raises(cc.CompatError, match="roto"):
        cc.parse_manifest("roto", "week: [")


def test_descubre_solo_repos_con_manifiesto_y_no_archivados() -> None:
    repos = [{"name": "con"}, {"name": "sin"}, {"name": "viejo", "archived": True}]

    def get(url: str) -> str | None:
        if "api.github.com" in url:
            return json.dumps(repos)
        return "week: 2\ncore_version: 0.3.0\n" if "/con/" in url else None

    assert cc.discover_remote("alguien", get) == [consumer("con", 2, "0.3.0")]


def test_las_suites_corren_sin_credenciales() -> None:
    env = {"PATH": "/bin", "GITHUB_TOKEN": "x", "OPENAI_API_KEY": "y", "VIRTUAL_ENV": "/v"}
    assert cc.clean_env(env) == {"PATH": "/bin"}


def fake_run(tmp_path: Path, *, fail: str | None = None, origin: Path | None = None, summary: str = "3 passed in 0.1s"):
    origin = origin or tmp_path / cc.CORE_DIR / "llm_client" / "__init__.py"

    def run(cmd: list[str], cwd: Path) -> tuple[int, str]:
        # Se mira el comando, no sus rutas: las temporales de pytest contienen "pytest".
        if fail and fail in (" ".join(cmd[:2]), *cmd[-4:]):
            return 1, "boom"
        if cc.ORIGIN_PROBE in cmd:
            return 0, f"{origin}\n"
        if "pytest" in cmd:
            return 0, f"{summary}\n"
        return 0, ""

    return run


def test_consumidor_en_verde(tmp_path: Path) -> None:
    tmp_path = tmp_path.resolve()
    result = cc.check_consumer("demo", "url", tmp_path, run=fake_run(tmp_path))
    assert (result.ok, result.detail) == (True, "3 passed in 0.1s")


@pytest.mark.parametrize(("fail", "stage"), [("git clone", "clone"), ("uv sync", "sync"), ("pytest", "tests")])
def test_un_paso_que_falla_es_rojo(tmp_path: Path, fail: str, stage: str) -> None:
    result = cc.check_consumer("demo", "url", tmp_path.resolve(), run=fake_run(tmp_path.resolve(), fail=fail))
    assert (result.ok, result.stage) == (False, stage)


def test_importar_la_dist_publicada_es_rojo(tmp_path: Path) -> None:
    run = fake_run(tmp_path.resolve(), origin=Path("/site-packages/llm_client/__init__.py"))
    result = cc.check_consumer("demo", "url", tmp_path.resolve(), run=run)
    assert (result.ok, result.stage) == (False, "origen del import")


@pytest.mark.parametrize("summary", ["3 skipped in 0.1s", "no tests ran in 0.1s"])
def test_una_suite_sin_tests_que_pasen_es_rojo(tmp_path: Path, summary: str) -> None:
    result = cc.check_consumer("demo", "url", tmp_path.resolve(), run=fake_run(tmp_path.resolve(), summary=summary))
    assert not result.ok


@pytest.mark.parametrize(("ok", "code"), [(True, 0), (False, 1)])
def test_codigo_de_salida(monkeypatch: pytest.MonkeyPatch, ok: bool, code: int) -> None:
    monkeypatch.setattr(cc, "prepare_core", lambda ref, workspace: "abc1234")
    monkeypatch.setattr(cc, "check_consumer", lambda name, source, workspace: cc.Result(name, ok, "tests", "x"))
    assert cc.main(["HEAD", "demo"]) == code


def test_no_poder_comprobar_sale_con_2() -> None:
    done = subprocess.run(
        ["bash", str(ROOT / "scripts" / "compat_check.sh"), "ref-que-no-existe", "demo"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 2, done.stderr
