"""Cliente mínimo de la API REST de GitHub. El transporte se inyecta (D4)."""

from __future__ import annotations

from urllib.parse import quote

import httpx

from .errors import GitHubError, IncompleteReview
from .models import ChangedFile, PullFiles, PullRequestRef

API = "https://api.github.com"
MAX_FILES = 3000  # tope del listado de archivos de un PR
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

    def _request(self, method: str, url: str, *, missing_ok: bool = False, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise GitHubError(f"{method} {url}: {type(exc).__name__}") from exc
        if response.status_code >= 300 and not (missing_ok and response.status_code == 404):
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

    def pull_files(self, ref: PullRequestRef) -> PullFiles:
        repo = f"/repos/{ref.owner}/{ref.repo}"
        pull = self._request("GET", f"{repo}/pulls/{ref.number}").json()
        if pull["changed_files"] > MAX_FILES:
            raise IncompleteReview(f"{ref}: {pull['changed_files']} archivos, más de los {MAX_FILES} que se pueden listar")
        head = pull["head"]["sha"]
        compare = self._request("GET", f"{repo}/compare/{pull['base']['sha']}...{head}").json()
        files = [
            ChangedFile(path=f["filename"], status=f["status"], previous_path=f.get("previous_filename"))
            for f in self._pages(f"{repo}/pulls/{ref.number}/files")
        ]
        return PullFiles(base_sha=compare["merge_base_commit"]["sha"], head_sha=head, files=files)

    def file_text(self, ref: PullRequestRef, path: str, sha: str) -> str | None:
        """El contenido en ese commit, o `None` si no existe."""
        # La ruta puede salir de un archivo del PR: ".." cambiaría la URL que recibe el token.
        if path.startswith("/") or {"", ".", ".."} & set(path.split("/")):
            return None
        url = f"/repos/{ref.owner}/{ref.repo}/contents/{quote(path)}"
        response = self._request(
            "GET", url, params={"ref": sha}, headers={"Accept": "application/vnd.github.raw+json"}, missing_ok=True
        )
        return None if response.status_code == 404 else response.text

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
