"""Model list: canonical checkpoint ids, never loader state or images."""
from __future__ import annotations

import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_MODEL_LIST = 200
MAX_MODEL_ID = 512


def checked_model_id(value: object) -> str:
    """A model id as the page sends it: trimmed, bounded, readable."""
    if not isinstance(value, str):
        raise ValueError("a model id is text")
    value = value.strip()
    if not 1 <= len(value) <= MAX_MODEL_ID:
        raise ValueError("a model id is 1 to 512 characters")
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise ValueError("a model id has no control characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("a model id must be valid Unicode") from None
    return value


def _checked_id_list(value: object, *, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} is a list")
    return [checked_model_id(item) for item in value]


class ModelListChange(BaseModel):
    """Add or remove one checkpoint from the gallery's model list. A set
    operation: it never overwrites another tab's change to a different id,
    so it needs no expected revision."""
    model_config = ConfigDict(extra="forbid", strict=True)

    model_id: str
    listed: bool
    seed: list[str] | None = Field(default=None, max_length=MAX_MODEL_LIST)

    @field_validator("model_id", mode="before")
    @classmethod
    def valid_id(cls, value):
        return checked_model_id(value)

    @field_validator("seed", mode="before")
    @classmethod
    def valid_seed(cls, value):
        if value is None:
            return None
        return _checked_id_list(value, field_name="seed")


class ModelListImport(BaseModel):
    """A browser's earlier per-origin favourites set, merged in once at the user's press."""
    model_config = ConfigDict(extra="forbid", strict=True)

    model_ids: list[str] = Field(max_length=MAX_MODEL_LIST)
    seed: list[str] | None = Field(default=None, max_length=MAX_MODEL_LIST)

    @field_validator("model_ids", mode="before")
    @classmethod
    def valid_ids(cls, value):
        return _checked_id_list(value, field_name="model_ids")

    @field_validator("seed", mode="before")
    @classmethod
    def valid_seed(cls, value):
        if value is None:
            return None
        return _checked_id_list(value, field_name="seed")


class ModelList(BaseModel):
    items: list[str]
    revision: int = Field(ge=0)
    initialized: bool
    max_items: int = MAX_MODEL_LIST
    # Only an import's answer: how many of the sent ids were new here.
    imported: int | None = None
