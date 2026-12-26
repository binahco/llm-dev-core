#!/usr/bin/env python3
"""compat_check.py — el core probado contra sus consumidores (D8, ARCHITECTURE.md §6.1).

Uso (vía el envoltorio): compat_check.sh <ref_del_core> [consumidores...]

Sin consumidores explícitos descubre la flota (todo repo del dueño con
`core-consumer.yml`) y elige 5: los 3 de semana más reciente y los 2 con el pin de
core más antiguo. Un consumidor se saca de la muestra declarando `deprecated:` en
su manifiesto.

Cada consumidor se clona junto al core candidato (`../llm-dev-core`, el layout de
sus CI), se le instala ESE core en editable y corre su suite completa sin
credenciales en el entorno (D4: replay y stubs, nunca API keys).

Salida: 0 = todos en verde · 1 = algún consumidor falla · 2 = no se pudo comprobar.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = "llm-dev-core"
DEFAULT_OWNER = "binahco"
RECENT = 3
OLD_PINS = 2
STEP_TIMEOUT = 600
# core-smoke verifica la dist publicada en PyPI (sus tests exigen versión y wheel):
# no puede medir un core candidato, así que no entra en la muestra.
NOT_SAMPLED = frozenset({"core-smoke"})
SECRET_VAR = re.compile(r"API_?KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)
# El import debe salir del core candidato y no de la dist publicada en PyPI.
ORIGIN_PROBE = "import pathlib, llm_client; print(pathlib.Path(llm_client.__file__).resolve())"


class CompatError(Exception):
    """No se pudo comprobar la compatibilidad (no es lo mismo que un consumidor roto)."""


@dataclass(frozen=True)
class Consumer:
    name: str
    week: int
    core_version: str
    deprecated: bool = False


@dataclass(frozen=True)
class Result:
    consumer: str
    ok: bool
    stage: str
    detail: str


def parse_manifest(repo: str, text: str) -> Consumer:
    try:
        data = yaml.safe_load(text)
        return Consumer(
            name=repo,
            week=int(data["week"]),
            core_version=str(data["core_version"]),
            deprecated=bool(data.get("deprecated")),
        )
    except (yaml.YAMLError, KeyError, TypeError, ValueError, AttributeError) as exc:
        # Un manifiesto ilegible sacaría al repo de la muestra sin que nadie lo vea.
        raise CompatError(f"{repo}: core-consumer.yml ilegible ({exc!r})") from exc


def version_key(version: str) -> tuple[int, ...]:
    numbers = re.findall(r"\d+", version)
    if not numbers:
        raise CompatError(f"core_version sin números: {version!r}")
    return tuple(int(n) for n in numbers[:3])


def select(consumers: Iterable[Consumer]) -> list[tuple[Consumer, str]]:
    """3 recientes + 2 con pins antiguos, sin repetidos ni deprecados (§6.1)."""
    live = [c for c in consumers if not c.deprecated and c.name not in NOT_SAMPLED]
    if len(live) < RECENT + OLD_PINS:
        raise CompatError(f"solo hay {len(live)} consumidores vivos; se necesitan {RECENT + OLD_PINS}")
    by_week = sorted(live, key=lambda c: (c.week, c.name), reverse=True)
    recent, rest = by_week[:RECENT], by_week[RECENT:]
    old = sorted(rest, key=lambda c: (version_key(c.core_version), c.week, c.name))[:OLD_PINS]
    return [(c, "reciente") for c in recent] + [(c, "pin antiguo") for c in old]


def _get(url: str) -> str | None:
    """GET de GitHub; `None` si no existe. El token solo sube el límite de la API."""
    headers = {"User-Agent": "compat-check"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise CompatError(f"GitHub respondió {exc.code} en {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CompatError(f"sin acceso a {url}: {exc}") from exc


def discover_remote(owner: str, get: Callable[[str], str | None] = _get) -> list[Consumer]:
    repos: list[str] = []
    page = 1
    while True:
        body = get(f"https://api.github.com/users/{owner}/repos?per_page=100&type=owner&page={page}")
        if body is None:
            raise CompatError(f"no existe el dueño {owner!r} en GitHub")
        batch = json.loads(body)
        repos += [r["name"] for r in batch if not r.get("archived")]
        if len(batch) < 100:
            break
        page += 1

    consumers = []
    for repo in sorted(repos):
        text = get(f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/core-consumer.yml")
        if text is not None:
            consumers.append(parse_manifest(repo, text))
    return consumers


def discover_local(fleet_dir: Path) -> list[Consumer]:
    return [
        parse_manifest(manifest.parent.name, manifest.read_text())
        for manifest in sorted(fleet_dir.glob("*/core-consumer.yml"))
    ]


def clean_env(env: dict[str, str]) -> dict[str, str]:
    """Entorno de las suites: sin credenciales ni el venv de quien invoca."""
    return {k: v for k, v in env.items() if k != "VIRTUAL_ENV" and not SECRET_VAR.search(k)}


def _run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    try:
        done = subprocess.run(
            cmd,
            cwd=cwd,
            env=clean_env(dict(os.environ)),
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return 124, f"excedió {STEP_TIMEOUT}s: {' '.join(cmd)}"
    return done.returncode, done.stdout + done.stderr


def _tail(output: str, lines: int = 25) -> str:
    return "\n".join(output.strip().splitlines()[-lines:])


def check_consumer(name: str, source: str, workspace: Path, run=_run) -> Result:
    repo = workspace / name
    code, output = run(["git", "clone", "--quiet", "--depth", "1", source, str(repo)], workspace)
    if code:
        return Result(name, False, "clone", _tail(output))

    core = workspace / CORE_DIR
    steps = [
        # Sin --frozen: el lock del consumidor es de una versión anterior del core.
        ("sync", ["uv", "sync", "--quiet"]),
        ("core candidato", ["uv", "pip", "install", "--quiet", "--editable", str(core)]),
        ("origen del import", ["uv", "run", "--no-sync", "python", "-c", ORIGIN_PROBE]),
        ("tests", ["uv", "run", "--no-sync", "pytest", "-q", "-p", "no:cacheprovider"]),
    ]
    for stage, cmd in steps:
        code, output = run(cmd, repo)
        if code:
            return Result(name, False, stage, _tail(output))
        if stage == "origen del import":
            origin = Path(output.strip().splitlines()[-1])
            if not origin.is_relative_to(core.resolve()):
                return Result(name, False, stage, f"importa {origin}, no el core candidato")

    summary = output.strip().splitlines()[-1]
    if not re.search(r"\b[1-9]\d* passed\b", summary):
        return Result(name, False, "tests", f"ningún test pasó: {summary}")
    return Result(name, True, "tests", summary)


def prepare_core(ref: str, workspace: Path, run=_run) -> str:
    """Clona el core en `ref` al lado de donde irán los consumidores."""
    code, output = run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], ROOT)
    if code:
        raise CompatError(f"no existe la ref del core {ref!r}: {_tail(output, 3)}")
    sha = output.strip().splitlines()[-1]
    core = workspace / CORE_DIR
    for cmd, cwd in (
        (["git", "clone", "--quiet", "--no-checkout", str(ROOT), str(core)], workspace),
        (["git", "checkout", "--quiet", "--detach", sha], core),
    ):
        code, output = run(cmd, cwd)
        if code:
            raise CompatError(f"no se pudo preparar el core: {_tail(output, 5)}")
    return sha


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="compat_check.sh", description="Core contra sus consumidores (D8).")
    parser.add_argument("ref", help="ref del core a probar (rama, tag o commit), p. ej. main o HEAD")
    parser.add_argument("consumidores", nargs="*", help="nombres explícitos; sin ellos se eligen 5")
    parser.add_argument("--owner", default=DEFAULT_OWNER, help="dueño de los repos en GitHub")
    parser.add_argument("--local", type=Path, metavar="DIR", help="descubrir y clonar desde DIR/<repo>, sin red de GitHub")
    args = parser.parse_args(argv)

    def source(name: str) -> str:
        if args.local:
            return (args.local.resolve() / name).as_uri()
        return f"https://github.com/{args.owner}/{name}.git"

    try:
        if args.consumidores:
            chosen = [(name, "explícito") for name in args.consumidores]
        else:
            fleet = discover_local(args.local) if args.local else discover_remote(args.owner)
            sample = select(fleet)
            print(f"compat_check: {len(fleet)} consumidores descubiertos, {len(sample)} elegidos")
            chosen = [(c.name, f"{why} · sem {c.week} · core {c.core_version}") for c, why in sample]

        with tempfile.TemporaryDirectory(prefix="compat-") as tmp:
            workspace = Path(tmp).resolve()
            sha = prepare_core(args.ref, workspace)
            print(f"compat_check: core {args.ref} ({sha[:7]}) contra {len(chosen)} consumidores", flush=True)
            results = []
            for name, why in chosen:
                result = check_consumer(name, source(name), workspace)
                results.append(result)
                estado = "OK  " if result.ok else "FAIL"
                extra = result.detail if result.ok else f"en {result.stage}"
                print(f"  {estado} {name} ({why}) — {extra}", flush=True)
    except CompatError as exc:
        print(f"compat_check: no se pudo comprobar: {exc}", file=sys.stderr)
        return 2

    failed = [r for r in results if not r.ok]
    for r in failed:
        print(f"\n--- {r.consumer} · {r.stage} ---\n{r.detail}", file=sys.stderr)
    if failed:
        print(f"compat_check: FAIL — {len(failed)}/{len(results)}; protocolo en ARCHITECTURE.md §6.1", file=sys.stderr)
        return 1
    print(f"compat_check: OK — {len(results)}/{len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
