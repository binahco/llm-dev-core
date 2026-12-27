"""Cliente mínimo de la API REST de GitHub. El transporte se inyecta (D4)."""

from __future__ import annotations

import httpx

from .diff import added_blocks
from .errors import GitHubError, IncompleteReview
from .models import PullChanges, PullRequestRef

API = "https://api.github.com"
MAX_COMMITS = 250  # tope del listado de commits de un PR
MAX_FILES = 300  # tope del diff de un PR
_PER_PAGE = 100


class GitHubClient:
    def __init__(self, token: str, *, transport: httpx.BaseTransport | None = None, timeout: float = 30.0) -> None:
        if not token:
            raise ValueError("falta el token de GitHub")
        self._http = httpx.Client(
            base_url=API,
            transport=transport,
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "llm-dev-gh-app",
            },
        )

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise GitHubError(f"{method} {url}: {type(exc).__name__}") from exc
        if response.status_code >= 300:
            raise GitHubError(f"{method} {url}: HTTP {response.status_code}")
        return response

    def _pages(self, url: str) -> list[dict]:
        items: list[dict] = []
        page = 1
        while True:
            batch = self._request("GET", url, params={"per_page": _PER_PAGE, "page": page}).json()
            items.extend(batch)
            if len(batch) < _PER_PAGE:
                return items
            page += 1

    def _diff(self, url: str) -> str:
        return self._request("GET", url, headers={"Accept": "application/vnd.github.diff"}).text

    def pull_changes(self, ref: PullRequestRef) -> PullChanges:
        repo = f"/repos/{ref.owner}/{ref.repo}"
        pull = self._request("GET", f"{repo}/pulls/{ref.number}").json()
        if pull["commits"] > MAX_COMMITS:
            raise IncompleteReview(f"{ref}: {pull['commits']} commits, más de los {MAX_COMMITS} que se pueden listar")
        if pull["changed_files"] > MAX_FILES:
            raise IncompleteReview(f"{ref}: {pull['changed_files']} archivos, más de los {MAX_FILES} de un diff")
        diff = self._diff(f"{repo}/pulls/{ref.number}")
        history = {}
        for commit in self._pages(f"{repo}/pulls/{ref.number}/commits"):
            # Un merge trae los cambios de la otra rama; lo que resuelva ya está en el resultado.
            if len(commit["parents"]) > 1:
                continue
            history[commit["sha"]] = added_blocks(self._diff(f"{repo}/commits/{commit['sha']}"))
        unreadable = [
            line.removeprefix("Binary files ").removesuffix(" differ").split(" and ")[-1].removeprefix("b/")
            for line in diff.split("\n")
            if line.startswith("Binary files ") and not line.endswith("/dev/null differ")
        ]
        return PullChanges(final=added_blocks(diff), history=history, unreadable=unreadable)

    def find_comment(self, ref: PullRequestRef, marker: str) -> int | None:
        """El comentario propio que empieza por `marker`; el de otra persona no cuenta."""
        me = self._request("GET", "/user").json()["login"]
        for comment in self._pages(f"/repos/{ref.owner}/{ref.repo}/issues/{ref.number}/comments"):
            if comment["user"]["login"] == me and comment["body"].startswith(marker):
                return comment["id"]
        return None

    def upsert_comment(self, ref: PullRequestRef, body: str, *, marker: str) -> str:
        """Crea o actualiza el comentario marcado; devuelve su URL."""
        if not body.startswith(marker):
            body = f"{marker}\n{body}"
        repo = f"/repos/{ref.owner}/{ref.repo}"
        existing = self.find_comment(ref, marker)
        if existing is None:
            response = self._request("POST", f"{repo}/issues/{ref.number}/comments", json={"body": body})
        else:
            response = self._request("PATCH", f"{repo}/issues/comments/{existing}", json={"body": body})
        return response.json()["html_url"]
