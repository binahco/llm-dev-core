"""gh-app: la capa de GitHub de la flota (ADR-14).

Lee las líneas que añade un pull request (en el resultado y en cada commit) y
mantiene un único comentario. No llama a un LLM ni decide qué es un hallazgo:
eso lo compone el consumidor.

    from gh_app import GitHubClient, PullRequestRef

    client = GitHubClient(token)
    ref = PullRequestRef.parse("owner/repo#12")
    changes = client.pull_changes(ref)
    client.upsert_comment(ref, "…", marker="<!-- mi-bot -->")
"""

from .client import GitHubClient
from .diff import AddedBlock, added_blocks
from .errors import GitHubError, IncompleteReview
from .models import PullChanges, PullRequestRef

__all__ = [
    "AddedBlock",
    "GitHubClient",
    "GitHubError",
    "IncompleteReview",
    "PullChanges",
    "PullRequestRef",
    "added_blocks",
]
