"""El transporte opencode contra un binario falso: aislamiento y fallos visibles."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from llm_client import CompletionRequest, LlmClient
from llm_client.provider import ProviderRequest
from llm_client.providers.opencode_cli import OpenCodeCLI, OpenCodeError, OpenCodeQuotaError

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


# Como la escribe `opencode --print-logs` (tomada de un rechazo real).
def log_line(agent: str) -> str:
    return (
        'timestamp=2026-12-27T21:23:51Z level=ERROR run=x message="stream error" providerID=opencode '
        f'modelID=big-pickle small=false agent={agent} mode=primary error.error="AI_APICallError: '
        'Free usage limit reached. Free models work in OpenCode"'
    )


def logs(line: str) -> str:
    return f"print({line!r}, file=sys.stderr, flush=True)\n"


def test_sin_cupo_falla_enseguida(tmp_path: Path) -> None:
    binary = fake(tmp_path, logs(log_line("llm-client")) + "time.sleep(60)")
    start = time.monotonic()
    with pytest.raises(OpenCodeQuotaError, match="cupo"):
        OpenCodeCLI("m", binary=binary, timeout=30).complete(REQUEST)
    assert time.monotonic() - start < 10


@pytest.mark.parametrize(
    "line",
    [log_line("title"), "level=ERROR agent=llm-client message=otro", "Free usage limit reached"],
)
def test_otras_lineas_del_log_no_cortan_la_respuesta(tmp_path: Path, line: str) -> None:
    assert OpenCodeCLI("m", binary=fake(tmp_path, logs(line) + emits(TEXT))).complete(REQUEST).text == "respuesta"


def test_un_log_enorme_no_bloquea(tmp_path: Path) -> None:
    body = "sys.stderr.write('x' * 200 + '\\n') if False else sys.stderr.write(('y' * 200 + '\\n') * 5000)\n"
    assert OpenCodeCLI("m", binary=fake(tmp_path, body + emits(TEXT)), timeout=20).complete(REQUEST).text == "respuesta"


@pytest.mark.parametrize("method", ["complete", "stream"])
def test_el_cliente_no_reintenta_sin_cupo_y_dice_por_que(tmp_path: Path, method: str) -> None:
    calls = tmp_path / "calls"
    body = f"open({str(calls)!r}, 'a').write('x')\n" + logs(log_line("llm-client")) + "time.sleep(60)"
    client = LlmClient(OpenCodeCLI("m", binary=fake(tmp_path, body), timeout=30), consumer_repo="t", retry_base_ms=0)
    request = CompletionRequest(prompt_id="p", model_alias="m", variables={})

    result = getattr(client, method)(request)

    assert calls.read_text() == "x"
    assert not result.validation.ok and "cupo" in result.validation.errors[0]


def test_un_fallo_pasajero_se_sigue_reintentando(tmp_path: Path) -> None:
    calls = tmp_path / "calls"
    body = f"open({str(calls)!r}, 'a').write('x')\nsys.exit(1)"
    client = LlmClient(OpenCodeCLI("m", binary=fake(tmp_path, body)), consumer_repo="t", retry_base_ms=0, retry_jitter_ms=0)
    result = client.complete(CompletionRequest(prompt_id="p", model_alias="m", variables={}))
    assert len(calls.read_text()) > 1 and result.validation.errors == ["sin respuesta"]
