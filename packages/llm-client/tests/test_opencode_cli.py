"""El transporte opencode contra un binario falso: aislamiento y fallos visibles."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from llm_client.provider import ProviderRequest
from llm_client.providers.opencode_cli import OpenCodeCLI, OpenCodeError

REQUEST = ProviderRequest(model="m", messages=[{"role": "user", "content": "hola"}])
TEXT = {"type": "text", "part": {"type": "text", "text": "respuesta"}}
USAGE = {"type": "step_finish", "part": {"tokens": {"input": 3, "output": 2}}}


def fake(tmp_path: Path, body: str) -> str:
    script = tmp_path / "opencode"
    script.write_text(f"#!{sys.executable}\nimport json, os, sys, time\n{body}\n")
    script.chmod(0o755)
    return str(script)


def emits(*events: dict) -> str:
    return "".join(f"print({json.dumps(json.dumps(e))})\n" for e in events)


def test_respuesta_y_uso(tmp_path: Path) -> None:
    response = OpenCodeCLI("m", binary=fake(tmp_path, emits(TEXT, USAGE))).complete(REQUEST)
    assert (response.text, response.usage.input_tokens) == ("respuesta", 3)


def test_corre_aislado_y_sin_auto_aprobar(tmp_path: Path) -> None:
    seen = tmp_path / "seen.json"
    body = (
        f"json.dump({{'argv': sys.argv, 'cwd': os.getcwd(), 'files': os.listdir('.'), "
        f"'stdin': sys.stdin.read(), 'env': dict(os.environ)}}, open({str(seen)!r}, 'w'))\n" + emits(TEXT)
    )
    OpenCodeCLI("m", cwd=str(tmp_path), binary=fake(tmp_path, body)).complete(REQUEST)
    got = json.loads(seen.read_text())

    assert os.path.realpath(got["cwd"]) != os.path.realpath(tmp_path) and got["files"] == []
    assert got["stdin"] == ""
    assert "--auto" not in got["argv"] and "--pure" in got["argv"]
    agent = json.loads(got["env"]["OPENCODE_CONFIG_CONTENT"])["agent"][got["argv"][got["argv"].index("--agent") + 1]]
    assert agent["permission"] == {"*": "ask"}
    assert got["env"]["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"


@pytest.mark.parametrize(
    ("body", "motivo"),
    [
        (emits(TEXT) + "sys.exit(1)", "código 1"),
        ("", "no devolvió texto"),
        (emits({"type": "error", "error": {"message": "cuota"}}), "cuota"),
        (emits({"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {"status": "completed"}}}, TEXT), "herramienta"),
        ("time.sleep(30)", "no respondió"),
    ],
)
def test_los_fallos_no_pasan_por_respuesta(tmp_path: Path, body: str, motivo: str) -> None:
    with pytest.raises(OpenCodeError, match=motivo):
        OpenCodeCLI("m", binary=fake(tmp_path, body), timeout=2).complete(REQUEST)


def test_una_herramienta_rechazada_no_invalida_el_texto(tmp_path: Path) -> None:
    rechazada = {"type": "tool_use", "part": {"type": "tool", "tool": "read", "state": {"status": "error"}}}
    assert OpenCodeCLI("m", binary=fake(tmp_path, emits(rechazada, TEXT))).complete(REQUEST).text == "respuesta"


def test_stream_entrega_el_texto(tmp_path: Path) -> None:
    assert list(OpenCodeCLI("m", binary=fake(tmp_path, emits(TEXT, USAGE))).stream(REQUEST)) == ["respuesta"]


def test_binario_inexistente(tmp_path: Path) -> None:
    with pytest.raises(OpenCodeError):
        OpenCodeCLI("m", binary=str(tmp_path / "no-existe")).complete(REQUEST)
