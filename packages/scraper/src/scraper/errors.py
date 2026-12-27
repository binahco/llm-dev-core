from __future__ import annotations


class ScrapeError(RuntimeError):
    """No se pudo leer la página."""


class Blocked(ScrapeError):
    """La dirección no se permite: no es pública o `robots.txt` la excluye."""


class Unreadable(ScrapeError):
    """Se descargó, pero sin texto suficiente. No significa que la página esté vacía."""
