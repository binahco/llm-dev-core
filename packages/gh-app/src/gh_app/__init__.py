"""gh-app: la capa de GitHub de la flota (ADR-14).

Dice qué archivos cambia un pull request, entrega su contenido antes y después, y
mantiene un único comentario. No llama a un LLM ni decide qué está mal: eso lo
compone el consumidor.

    from gh_app import GitHubClient, PullRequestRef

    client = GitHubClient(token)
    ref = PullRequestRef.parse("owner/repo#12")
    pull = client.pull_files(ref)
    text = client.file_text(ref, pull.files[0].path, pull.head_sha)
    client.upsert_comment(ref, "…", marker="<!-- mi-bot -->")
"""

from .client import GitHubClient
from .errors import GitHubError, IncompleteReview
from .models import ChangedFile, PullFiles, PullRequestRef

__all__ = [
    "ChangedFile",
    "GitHubClient",
    "GitHubError",
    "IncompleteReview",
    "PullFiles",
    "PullRequestRef",
]
