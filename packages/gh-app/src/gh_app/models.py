from __future__ import annotations

import re

from pydantic import BaseModel, Field

_REF = re.compile(
    r"^(?:https://github\.com/)?(?P<owner>[A-Za-z0-9-]+)/(?P<repo>[A-Za-z0-9_.-]+?)"
    r"(?:#|/pull/)(?P<number>\d+)/?$"
)


class PullRequestRef(BaseModel):
    owner: str
    repo: str
    number: int = Field(gt=0)

    @classmethod
    def parse(cls, value: str) -> "PullRequestRef":
        match = _REF.match(value.strip())
        if match is None or match["repo"] in (".", ".."):
            raise ValueError(f"se esperaba owner/repo#N o la URL del PR, recibido {value!r}")
        return cls(**match.groupdict())

    def __str__(self) -> str:
        return f"{self.owner}/{self.repo}#{self.number}"


class ChangedFile(BaseModel):
    path: str
    status: str  # added, modified, removed, renamed…
    previous_path: str | None = None


class PullFiles(BaseModel):
    """Los archivos que cambia un PR, y entre qué dos commits."""

    base_sha: str  # el ancestro común: lo que entró en la base después no cuenta
    head_sha: str
    files: list[ChangedFile]
