"""Portable raw generation setups and explicit file-index merge choices."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .portability import (
    MAX_JSON_DEPTH,
    MAX_PORTABLE_BYTES,
    BaseImportDecision,
    BaseImportPreview,
    BaseMergeRowResponse,
    CommitProofMixin,
)
from .presets import MAX_PRESET_NAME, MAX_PRESETS, SETUP_VERSIONS, Preset, PresetFields, setup_file_version

PORTABLE_FORMAT = "auradream.generation-presets"
PORTABLE_FILENAME = "auradream-generation-setups.json"

__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_PORTABLE_BYTES",
    "PORTABLE_FILENAME",
    "PORTABLE_FORMAT",
    "ImportDecision",
    "MergeRowResponse",
    "PortablePreset",
    "PortablePresets",
    "PresetImportCommit",
    "PresetImportPreview",
    "PresetImportRequest",
]


class PortablePreset(PresetFields):
    """Only name, exact model id and typed raw payload; no capture/local fields."""


class PortablePresets(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    format: Literal["auradream.generation-presets"]
    version: int
    items: list[PortablePreset] = Field(max_length=MAX_PRESETS)

    @field_validator("version", mode="before")
    @classmethod
    def supported_version(cls, value: object) -> int:
        if type(value) is not int or value not in SETUP_VERSIONS:
            raise ValueError("unsupported portable setup version")
        return value

    @model_validator(mode="after")
    def _version_represents_recipes(self) -> PortablePresets:
        if self.version < setup_file_version(self.items):
            raise ValueError("Then refine recipes require portable setup version 2")
        return self


class ImportDecision(BaseImportDecision):
    index: int = Field(ge=0, lt=MAX_PRESETS)
    name: str | None = Field(default=None, min_length=1, max_length=MAX_PRESET_NAME)


class PresetImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    payload: PortablePresets
    decisions: list[ImportDecision] = Field(default_factory=list, max_length=MAX_PRESETS)


class PresetImportCommit(PresetImportRequest, CommitProofMixin):
    pass


class MergeRowResponse(BaseMergeRowResponse):
    preset: PortablePreset
    matches: list[Preset]


class PresetImportPreview(BaseImportPreview):
    rows: list[MergeRowResponse]
