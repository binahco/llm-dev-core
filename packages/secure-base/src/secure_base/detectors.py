from __future__ import annotations

import re
from dataclasses import dataclass

from .findings import Finding


_KEY_BLOCK = r"(?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"
# Bloque completo; si viene truncado (sin END), la cabecera y las líneas de clave que sigan.
_PRIVATE_KEY = (
    rf"-----BEGIN {_KEY_BLOCK}(?:[\s\S]*?-----END {_KEY_BLOCK}"
    r"|(?:(?:\s|\\[rn])+(?:[A-Za-z-]+: [^\n]*|[A-Za-z0-9+/=]{16,}))*)"
)
_ASSIGNMENT = (
    r"(?i)(?<![A-Za-z])(?:password|passwd|pwd|secret|token|api[_-]?key|secret[_-]access[_-]key)"
    r"""(?![A-Za-z])["']?[ \t]*[:=][ \t]*"""
)
# Solo valores con letras y dígitos: `password = get_password()` o `token: str` son código.
_QUOTED_VALUE = r"""["'](?P<quoted>(?!\[REDACTED:)(?=[^"'\n]*\d)(?=[^"'\n]*[A-Za-z])[^"'\n]{8,})["']"""
_BARE_VALUE = (
    r"""(?P<bare>(?![^\s"',;]*[()\[\]{}<>$])(?=[^\s"',;]*\d)(?=[^\s"',;]*[A-Za-z])[^\s"',;]{8,})"""
)


def _preview(raw: str, limit: int = 24) -> str:
    match = raw[:limit]
    return match + "…" if len(raw) > limit else match


@dataclass(frozen=True)
class Detector:
    type: str
    pattern: re.Pattern[str]

    def scan(self, text: str) -> list[Finding]:
        findings: list[Finding] = []
        for m in self.pattern.finditer(text):
            # Con grupo `quoted`/`bare` solo se tapa el valor, no el nombre de la variable.
            group = next((name for name, value in m.groupdict().items() if value is not None), 0)
            raw, start = m.group(group), m.start(group)
            findings.append(
                Finding(
                    type=self.type,
                    # Un secreto asignado suele ser corto: 24 caracteres serían el secreto entero.
                    match=_preview(raw, 4 if self.type == "assigned_secret" else 24),
                    offset=start,
                    length=len(raw),
                    line=text.count("\n", 0, start) + 1,
                )
            )
        return findings


DETECTORS: tuple[Detector, ...] = (
    Detector("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    Detector(
        "phone",
        re.compile(
            r"(?<![\w.-])(?:"
            r"\+\d{1,4}[-.\s]?\d{3}[-.\s]?\d{3}[-.\s]?\d{4}"  # +57 300 123 4567
            r"|\(\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}"  # (300) 123 4567
            r"|\d{3}[-.\s]\d{3}[-.\s]\d{4}"  # 300 123 4567 / 300-123-4567
            r"|\d{3}[- ]\d{4,7}"  # 300 1234567 (sin punto: 100.1234567 es un decimal)
            r")(?![\w-])"
        ),
    ),
    Detector("ipv4", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    Detector(
        "credit_card",
        re.compile(r"(?<![\d.])\b(?:(?:\d{4}[ -]?){3}\d{4}|3[47]\d{2}[ -]?\d{6}[ -]?\d{5})\b"),
    ),
    Detector("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    Detector("github_token", re.compile(r"\b(?:ghp_|gho_|ghu_|ghs_|ghr_|github_pat_)[A-Za-z0-9_]{20,}\b")),
    Detector("private_key", re.compile(_PRIVATE_KEY)),
    Detector("bearer", re.compile(r"\bBearer (?=[A-Za-z0-9._~+/-]{8})([A-Za-z0-9._~+/-]{8,})=*\b")),
    Detector("url_userinfo", re.compile(r"(?i)\b\w+://[\w.%+-]*:[^@\s]+@")),
    Detector("llm_api_key", re.compile(r"\bsk-(?:ant-|proj-|svcacct-)?(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}")),
    Detector("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}")),
    Detector("slack_token", re.compile(r"\bxox[abopsr]-[0-9A-Za-z-]{10,}")),
    # Firma de 40+ caracteres (HS256 mide 43): un JWT de juguete no es un secreto.
    Detector("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{2,}\.[A-Za-z0-9_-]{40,}")),
    Detector("assigned_secret", re.compile(_ASSIGNMENT + "(?:" + _QUOTED_VALUE + "|" + _BARE_VALUE + ")")),
)


def scan(text: str) -> list[Finding]:
    findings: list[Finding] = []
    for detector in DETECTORS:
        findings.extend(detector.scan(text))
    return sorted(findings, key=lambda f: (f.offset, f.type))