from __future__ import annotations


class GitHubError(RuntimeError):
    """La API respondió con error o no respondió. Nunca incluye el token."""


class IncompleteReview(GitHubError):
    """No se pudo leer todo el cambio: quien revisa no debe declararlo limpio."""
