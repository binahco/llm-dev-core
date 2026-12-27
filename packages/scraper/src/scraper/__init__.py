"""scraper: el texto principal de una página pública, con límites (ADR-15).

    from scraper import Fetcher

    page = Fetcher().read("https://example.com/precios")
    page.title, page.text

No ejecuta JavaScript, no llama a un LLM y no decide qué hacer con el texto: es
contenido de terceros y quien lo use debe tratarlo como no confiable.
Necesita el extra: `llm-dev-core[scraper]`.
"""

from .errors import Blocked, ScrapeError, Unreadable
from .fetcher import USER_AGENT, Fetcher, Page

__all__ = ["USER_AGENT", "Blocked", "Fetcher", "Page", "ScrapeError", "Unreadable"]
