from __future__ import annotations

from pydantic import BaseModel

from .detectors import scan
from .findings import Finding


class RedactResult(BaseModel):
    text: str
    findings: list[Finding]


def detect(text: str) -> list[Finding]:
    """Detecta secretos/PII sin redactar. Alimenta reportes y lints."""
    return scan(text)


def redact(text: str) -> RedactResult:
    """Enmascara de forma unidireccional y determinista: el secreto crudo no queda en el texto."""
    findings = scan(text)
    # Los hallazgos que se solapan son un solo tramo: tratarlos por separado dejaba
    # salir lo que quedaba después del más corto.
    spans: list[tuple[int, int, str]] = []
    for f in sorted(findings, key=lambda f: (f.offset, -f.length, f.type)):
        end = f.offset + f.length
        if spans and f.offset < spans[-1][1]:
            start, previous_end, kind = spans[-1]
            spans[-1] = (start, max(previous_end, end), kind)
        else:
            spans.append((f.offset, end, f.type))
    counters: dict[str, int] = {}
    pieces: list[str] = []
    cursor = 0
    for start, end, kind in spans:
        pieces.append(text[cursor:start])
        counters[kind] = counters.get(kind, 0) + 1
        pieces.append(f"[REDACTED:{kind}:{counters[kind]}]")
        cursor = end
    pieces.append(text[cursor:])
    return RedactResult(text="".join(pieces), findings=findings)


def sanitize_for_prompt(text: str) -> RedactResult:
    """Alias semántico para el renderer: nada sensible entra al prompt."""
    return redact(text)