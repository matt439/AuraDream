"""Shared strict Pydantic bases for portable collection documents and merges."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_PORTABLE_BYTES = 8 * 1024 * 1024
MAX_JSON_DEPTH = 16
MergeAction = Literal["add", "copy", "replace", "skip"]


class BaseImportDecision(BaseModel):
    """Common action/identity/revision checks for an incoming merge choice."""

    model_config = ConfigDict(extra="forbid", strict=True)

    action: MergeAction
    item_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def explicit_replacement(self) -> BaseImportDecision:
        if self.action == "replace":
            if self.item_id is None or self.revision is None:
                raise ValueError("replacement needs a local id and revision")
        elif self.item_id is not None or self.revision is not None:
            raise ValueError("only replacement accepts a local id and revision")
        if getattr(self, "name", None) is not None and self.action != "copy":
            raise ValueError("only Add as copy accepts an edited name")
        return self


class CommitProofMixin(BaseModel):
    """Revision and payload digest fields shared by import commit bodies."""

    collection_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    payload_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class BaseMergeRowResponse(BaseModel):
    """Common merge-preview row fields for portable collections."""

    index: int
    action: MergeAction
    exact_ids: list[str]
    incoming_collisions: list[int]
    item_id: str | None = None
    revision: int | None = None


class BaseImportPreview(BaseModel):
    """Common merge-preview summary fields for portable collections."""

    collection_revision: str
    payload_digest: str
    add_count: int
    replace_count: int
    skip_count: int
    changed: bool
    can_import: bool
    reason: str
