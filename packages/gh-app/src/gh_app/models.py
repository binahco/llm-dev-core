from __future__ import annotations

import re

from pydantic import BaseModel, Field

from .diff import AddedBlock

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


class PullChanges(BaseModel):
    """Lo que un PR añade: en su resultado (`final`) y en cada commit (`history`)."""

    final: list[AddedBlock]
    history: dict[str, list[AddedBlock]]
    unreadable: list[str] = []
