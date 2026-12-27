"""Diff unificado → bloques contiguos de líneas añadidas, con archivo y número de línea."""

from __future__ import annotations

import re

from pydantic import BaseModel

_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class AddedBlock(BaseModel):
    path: str
    start_line: int
    text: str


def _path(header: str) -> str | None:
    target = header[4:].rstrip("\t").strip('"')
    if target == "/dev/null":
        return None
    return target[2:] if target.startswith("b/") else target


def added_blocks(diff: str) -> list[AddedBlock]:
    blocks: list[AddedBlock] = []
    path: str | None = None
    old_left = new_left = line = 0
    pending: list[str] = []
    start = 0

    def flush() -> None:
        if pending and path is not None:
            blocks.append(AddedBlock(path=path, start_line=start, text="\n".join(pending)))
        pending.clear()

    for raw in diff.split("\n"):
        # Los contadores del hunk dicen qué es contenido: una línea añadida que
        # empieza por "++" se ve igual que la cabecera "+++".
        if old_left > 0 or new_left > 0:
            if raw.startswith("+"):
                if not pending:
                    start = line
                pending.append(raw[1:].rstrip("\r"))
                line += 1
                new_left -= 1
            elif raw.startswith("-"):
                flush()
                old_left -= 1
            elif not raw.startswith("\\"):
                flush()
                line += 1
                old_left -= 1
                new_left -= 1
            continue
        flush()
        if raw.startswith("+++ "):
            path = _path(raw)
        elif match := _HUNK.match(raw):
            old_left = int(match.group(1) or 1)
            line = int(match.group(2))
            new_left = int(match.group(3) or 1)
    flush()
    return blocks
