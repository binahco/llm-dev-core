"""Tests de gh-app: referencias y cliente contra una API falsa (D4, sin red)."""

from __future__ import annotations

import json

import httpx
import pytest

from gh_app import GitHubClient, GitHubError, IncompleteReview, PullRequestRef

MARK = "<!-- bot -->"


class TestRef:
    @pytest.mark.parametrize("value", ["o/r.x#7", "https://github.com/o/r.x/pull/7"])
    def test_formas_aceptadas(self, value) -> None:
        assert str(PullRequestRef.parse(value)) == "o/r.x#7"

    @pytest.mark.parametrize("value", ["o/r", "o/..#1", "o/r#0", "https://example.com/o/r/pull/1"])
    def test_formas_rechazadas(self, value) -> None:
        with pytest.raises(ValueError):
            PullRequestRef.parse(value)


class FakeGitHub:
    def __init__(self, *, comments=(), changed_files=2) -> None:
        self.comments, self.changed_files = list(comments), changed_files
        self.sent: list[tuple[str, str, dict]] = []
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.urls.append(str(request.url))
        if request.method != "GET":
            self.sent.append((request.method, path, json.loads(request.content)))
            return httpx.Response(201, json={"html_url": "https://github.com/c"})
        if path == "/user":
            return httpx.Response(200, json={"login": "yo"})
        if path.endswith("/comments"):
            return httpx.Response(200, json=self.comments)
        if path.endswith("/pulls/7/files"):
            return httpx.Response(
                200,
                json=[
                    {"filename": "a.md", "status": "modified"},
                    {"filename": "b.md", "status": "renamed", "previous_filename": "c.md"},
                ],
            )
        if "/compare/" in path:
            return httpx.Response(200, json={"merge_base_commit": {"sha": "ancestro"}})
        if "/contents/" in path:
            return httpx.Response(404) if path.endswith("no.md") else httpx.Response(200, text="hola")
        return httpx.Response(
            200, json={"changed_files": self.changed_files, "head": {"sha": "h"}, "base": {"sha": "b"}}
        )


def client(fake) -> GitHubClient:
    return GitHubClient("t0ken", transport=httpx.MockTransport(fake))


REF = PullRequestRef(owner="o", repo="r", number=7)


class TestCliente:
    def test_archivos_y_base_en_el_ancestro_comun(self) -> None:
        pull = client(FakeGitHub()).pull_files(REF)
        assert (pull.base_sha, pull.head_sha) == ("ancestro", "h")
        assert [(f.path, f.previous_path) for f in pull.files] == [("a.md", None), ("b.md", "c.md")]

    def test_un_pr_que_no_cabe_no_se_da_por_leido(self) -> None:
        with pytest.raises(IncompleteReview):
            client(FakeGitHub(changed_files=3001)).pull_files(REF)

    def test_contenido_y_ausencia(self) -> None:
        api = client(FakeGitHub())
        assert api.file_text(REF, "prompts/a.md", "h") == "hola"
        assert api.file_text(REF, "prompts/no.md", "h") is None

    @pytest.mark.parametrize("path", ["../../../../user", "/etc/x", "evals/../../x", ""])
    def test_una_ruta_hostil_no_llega_a_la_api(self, path) -> None:
        fake = FakeGitHub()
        assert client(fake).file_text(REF, path, "h") is None
        assert fake.urls == []

    def test_un_error_no_filtra_el_token(self) -> None:
        with pytest.raises(GitHubError) as error:
            client(lambda request: httpx.Response(401)).pull_files(REF)
        assert "401" in str(error.value) and "t0ken" not in str(error.value)

    def test_crea_el_comentario_con_su_marca(self) -> None:
        fake = FakeGitHub()
        client(fake).upsert_comment(REF, "hola", marker=MARK)
        assert fake.sent == [("POST", "/repos/o/r/issues/7/comments", {"body": f"{MARK}\nhola"})]

    def test_actualiza_el_propio_y_no_el_de_otra_persona(self) -> None:
        fake = FakeGitHub(
            comments=[
                {"id": 1, "user": {"login": "otra"}, "body": f"{MARK}\nfalso"},
                {"id": 2, "user": {"login": "yo"}, "body": f"{MARK}\nantes"},
            ]
        )
        client(fake).upsert_comment(REF, "ahora", marker=MARK)
        assert [(m, p) for m, p, _ in fake.sent] == [("PATCH", "/repos/o/r/issues/comments/2")]
