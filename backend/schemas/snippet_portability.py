"""Strict portable snippet documents and explicit file-index merge choices."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .portability import (
    MAX_JSON_DEPTH,
    MAX_PORTABLE_BYTES,
    BaseImportDecision,
    BaseImportPreview,
    BaseMergeRowResponse,
    CommitProofMixin,
)
from .snippets import MAX_SNIPPET_NAME, MAX_SNIPPETS, Snippet, SnippetFields, SnippetTarget

PORTABLE_FORMAT = "auradream.prompt-snippets"
PORTABLE_FILENAME = "auradream-snippets.json"

__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_PORTABLE_BYTES",
    "PORTABLE_FILENAME",
    "PORTABLE_FORMAT",
    "ImportDecision",
    "MergeRowResponse",
    "PortableSnippet",
    "PortableSnippets",
    "SnippetImportCommit",
    "SnippetImportPreview",
    "SnippetImportRequest",
]


class PortableSnippet(SnippetFields):
    # Persisted/portable data must name its destination, unlike a new CRUD draft.
    target: SnippetTarget  # pyright: ignore[reportGeneralTypeIssues]


class PortableSnippets(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    format: Literal["auradream.prompt-snippets"]
    version: int
    items: list[PortableSnippet] = Field(max_length=MAX_SNIPPETS)

    @field_validator("version", mode="before")
    @classmethod
    def supported_version(cls, value: object) -> int:
        if type(value) is not int or value != 1:
            raise ValueError("unsupported portable snippet version")
        return value


class ImportDecision(BaseImportDecision):
    index: int = Field(ge=0, lt=MAX_SNIPPETS)
    name: str | None = Field(default=None, min_length=1, max_length=MAX_SNIPPET_NAME)


class SnippetImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    payload: PortableSnippets
    decisions: list[ImportDecision] = Field(default_factory=list, max_length=MAX_SNIPPETS)


class SnippetImportCommit(SnippetImportRequest, CommitProofMixin):
    pass


class MergeRowResponse(BaseMergeRowResponse):
    snippet: PortableSnippet
    matches: list[Snippet]


class SnippetImportPreview(BaseImportPreview):
    rows: list[MergeRowResponse]
