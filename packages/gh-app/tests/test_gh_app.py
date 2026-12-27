"""Tests de gh-app: diff, referencias y cliente contra una API falsa (D4, sin red)."""

from __future__ import annotations

import json

import httpx
import pytest

from gh_app import GitHubClient, GitHubError, IncompleteReview, PullRequestRef, added_blocks

DIFF = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,3 +1,4 @@
 uno
-dos
+DOS
+++ tres
 cuatro
@@ -10,0 +12,2 @@
+doce
+trece
\\ No newline at end of file
diff --git a/viejo.py b/viejo.py
--- a/viejo.py
+++ /dev/null
@@ -1 +0,0 @@
-adiós
diff --git a/logo.png b/logo.png
Binary files /dev/null and b/logo.png differ
"""
MARK = "<!-- bot -->"


class TestDiff:
    def test_bloques_con_su_linea(self) -> None:
        assert [(b.path, b.start_line, b.text) for b in added_blocks(DIFF)] == [
            ("app.py", 2, "DOS\n++ tres"),
            ("app.py", 12, "doce\ntrece"),
        ]

    def test_diff_vacio(self) -> None:
        assert added_blocks("") == []


class TestRef:
    @pytest.mark.parametrize("value", ["o/r.x#7", "https://github.com/o/r.x/pull/7"])
    def test_formas_aceptadas(self, value) -> None:
        assert str(PullRequestRef.parse(value)) == "o/r.x#7"

    @pytest.mark.parametrize("value", ["o/r", "o/..#1", "o/r#0", "https://example.com/o/r/pull/1"])
    def test_formas_rechazadas(self, value) -> None:
        with pytest.raises(ValueError):
            PullRequestRef.parse(value)


class FakeGitHub:
    def __init__(self, *, comments=(), commits=None, pull=None) -> None:
        self.comments = list(comments)
        self.commits = commits if commits is not None else [{"sha": "a1", "parents": [1]}]
        self.pull = pull or {"commits": 1, "changed_files": 3}
        self.sent: list[tuple[str, str, dict]] = []
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        wants_diff = request.headers["accept"].endswith(".diff")
        if request.method != "GET":
            self.sent.append((request.method, path, json.loads(request.content)))
            return httpx.Response(201, json={"html_url": "https://github.com/c"})
        if path == "/user":
            return httpx.Response(200, json={"login": "yo"})
        if path.endswith("/comments"):
            return httpx.Response(200, json=self.comments)
        if path.endswith("/pulls/7/commits"):
            return httpx.Response(200, json=self.commits)
        if wants_diff:
            return httpx.Response(200, text=DIFF)
        return httpx.Response(200, json=self.pull)


def client(fake) -> GitHubClient:
    return GitHubClient("t0ken", transport=httpx.MockTransport(fake))


REF = PullRequestRef(owner="o", repo="r", number=7)


class TestCliente:
    def test_lee_resultado_e_historial_sin_los_merges(self) -> None:
        fake = FakeGitHub(commits=[{"sha": "a1", "parents": [1]}, {"sha": "m2", "parents": [1, 2]}])
        changes = client(fake).pull_changes(REF)
        assert list(changes.history) == ["a1"]
        assert len(changes.final) == 2
        assert changes.unreadable == ["logo.png"]
        assert "/repos/o/r/commits/m2" not in fake.paths

    @pytest.mark.parametrize("pull", [{"commits": 251, "changed_files": 1}, {"commits": 1, "changed_files": 301}])
    def test_un_pr_que_no_cabe_no_se_da_por_leido(self, pull) -> None:
        with pytest.raises(IncompleteReview):
            client(FakeGitHub(pull=pull)).pull_changes(REF)

    def test_un_error_no_filtra_el_token(self) -> None:
        with pytest.raises(GitHubError) as error:
            client(lambda request: httpx.Response(401)).pull_changes(REF)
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
