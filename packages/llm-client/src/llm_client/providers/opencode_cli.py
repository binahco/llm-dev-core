"""Transporte `opencode run`: el modelo como texto, no como agente.

`opencode` es un agente con herramientas y lo que aquí se le manda lleva texto ajeno
(diffs, archivos, documentos). Cada llamada, por eso:

- corre con un agente propio cuyas herramientas piden permiso (`ask`); sin nadie
  delante, `opencode run` rechaza la petición. No sirve `deny`: retira las
  herramientas de la petición y el servicio gratuito la rechaza.
- ignora la configuración de proyecto y los plugins, y arranca en una carpeta
  temporal vacía;
- tiene la entrada cerrada y un límite de tiempo, y falla en vez de devolver vacío;
- descarta la respuesta si, pese a todo, alguna herramienta llegó a ejecutarse.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import threading
from typing import Iterator

from ..models import TokenUsage
from ..provider import ProviderRequest, ProviderResponse

AGENT = "llm-client"
DEFAULT_TIMEOUT_SECONDS = 300.0
_ASK_ALL = {"*": "ask"}
_ENV = {
    "OPENCODE_CONFIG_CONTENT": json.dumps({"agent": {AGENT: {"mode": "primary", "permission": _ASK_ALL}}}),
    "OPENCODE_PERMISSION": json.dumps(_ASK_ALL),
    "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
    "OPENCODE_PURE": "1",
}


class OpenCodeError(ConnectionError):
    """`opencode` no entregó una respuesta utilizable."""


class OpenCodeCLI:
    name = "opencode"

    def __init__(
        self,
        model: str,
        *,
        cwd: str | None = None,
        binary: str = "opencode",
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """`cwd` se acepta por compatibilidad y no se usa: el modelo no necesita
        ver el directorio de quien llama."""
        self.model = model
        self.cwd = cwd
        self.binary = binary
        self.timeout = timeout

    @staticmethod
    def _render_prompt(request: ProviderRequest) -> str:
        return "\n\n".join(f"{m['role']}:\n{m['content']}" for m in request.messages)

    def _command(self, prompt: str) -> list[str]:
        return [self.binary, "run", "--format", "json", "--pure", "--agent", AGENT, "--model", self.model, prompt]

    def _events(self, request: ProviderRequest) -> Iterator[dict]:
        with tempfile.TemporaryDirectory(prefix="llm-client-") as workdir:
            try:
                proc = subprocess.Popen(
                    self._command(self._render_prompt(request)),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    cwd=workdir,
                    env={**os.environ, **_ENV},
                    start_new_session=True,
                )
            except OSError as exc:
                raise OpenCodeError(f"no se pudo ejecutar {self.binary!r}: {exc}") from exc

            expired = threading.Event()

            def _kill() -> None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass

            def _expire() -> None:
                expired.set()
                _kill()

            watchdog = threading.Timer(self.timeout, _expire)
            watchdog.start()
            try:
                for line in proc.stdout:
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(event, dict):
                        yield event
                code = proc.wait()
                if expired.is_set():
                    raise OpenCodeError(f"opencode no respondió en {self.timeout:g}s")
                if code != 0:
                    raise OpenCodeError(f"opencode terminó con código {code}")
            finally:
                watchdog.cancel()
                if proc.poll() is None:
                    _kill()
                    proc.wait()
                proc.stdout.close()

    def _parts(self, request: ProviderRequest) -> Iterator[tuple[str, TokenUsage | None]]:
        """(texto, uso) por evento; falla si hubo error, herramientas o nada que decir."""
        said_something = False
        for event in self._events(request):
            if event.get("type") == "error":
                raise OpenCodeError(f"opencode informó un error: {json.dumps(event.get('error'))[:300]}")
            part = event.get("part") or {}
            if part.get("type") == "tool" and (part.get("state") or {}).get("status") == "completed":
                raise OpenCodeError(f"el modelo ejecutó la herramienta {part.get('tool')!r}; respuesta descartada")
            if part.get("type") == "text":
                text = part.get("text", "")
                said_something = said_something or bool(text.strip())
                yield text, None
            elif event.get("type") in ("step-finish", "step_finish"):
                tokens = part.get("tokens") or {}
                if tokens.get("input") is not None and tokens.get("output") is not None:
                    yield "", TokenUsage(input_tokens=tokens["input"], output_tokens=tokens["output"])
        if not said_something:
            raise OpenCodeError("opencode no devolvió texto")

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        text_parts: list[str] = []
        usage: TokenUsage | None = None
        for text, step_usage in self._parts(request):
            text_parts.append(text)
            usage = step_usage or usage
        return ProviderResponse(text="".join(text_parts), model=self.model, usage=usage)

    def stream(self, request: ProviderRequest) -> Iterator[str]:
        for text, _ in self._parts(request):
            if text:
                yield text
