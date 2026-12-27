"""`robots.txt` según RFC 9309: grupo por agente, comodines `*` y `$`, gana la regla más larga.

`urllib.robotparser` ignora los comodines, y dejaría pasar lo que el sitio excluye.
La comparación es por tramos, sin expresiones regulares: el patrón lo escribe el sitio.
"""

from __future__ import annotations


def _matches(pattern: str, path: str) -> bool:
    anchored = pattern.endswith("$")
    first, *rest = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(first):
        return False
    if anchored and not rest:
        return path == first
    last = rest.pop() if anchored else None
    position = len(first)
    for piece in rest:
        found = path.find(piece, position)
        if found < 0:
            return False
        position = found + len(piece)
    return last is None or (path.endswith(last) and len(path) - len(last) >= position)


def _rules(text: str, agent: str) -> list[tuple[bool, str]]:
    mine: list[tuple[bool, str]] = []
    everyone: list[tuple[bool, str]] = []
    names: list[str] = []
    named = False
    in_rules = False
    for line in text.splitlines():
        key, sep, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if in_rules:
                names, in_rules = [], False
            names.append(value.lower())
        elif key in ("allow", "disallow"):
            in_rules = True
            specific = any(n != "*" and n and n in agent for n in names)
            named = named or specific
            if value:
                rule = (key == "allow", value)
                if specific:
                    mine.append(rule)
                elif "*" in names:
                    everyone.append(rule)
    return mine if named else everyone


def allowed(text: str, agent: str, path: str) -> bool:
    best = max(
        ((len(pattern), allow) for allow, pattern in _rules(text, agent.lower()) if _matches(pattern, path)),
        default=(0, True),
    )
    return best[1]
