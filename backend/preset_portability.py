"""Cold raw-setup portability; no store, UUID, model or execution access.

Plans preserve local identities and row positions. Additions remain identity-free;
only `presets.import_collection` assigns ids and persists a plan, under the
preset-path reservation.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from . import portability_common as common
from .portability_common import MergePlan, PortabilityError
from .schemas.preset_portability import (
    MAX_JSON_DEPTH,
    MAX_PORTABLE_BYTES,
    PORTABLE_FORMAT,
    ImportDecision,
    MergeRowResponse,
    PortablePreset,
    PortablePresets,
    PresetImportPreview,
)
from .schemas.presets import MAX_PRESETS, Preset, setup_file_version

__all__ = [
    "MAX_JSON_DEPTH",
    "MAX_PORTABLE_BYTES",
    "MergePlan",
    "MergeRow",
    "PORTABLE_FORMAT",
    "PortabilityError",
    "collection_revision",
    "export_portable",
    "parse_json",
    "parse_portable",
    "payload_digest",
    "plan_merge",
    "preview",
    "validate_payload",
]


def parse_json(raw: bytes, *, max_bytes: int | None = None) -> object:
    return common.parse_json(
        raw,
        max_bytes=MAX_PORTABLE_BYTES if max_bytes is None else max_bytes,
        max_depth=MAX_JSON_DEPTH,
        noun="setup",
    )


def validate_payload(value: object) -> PortablePresets:
    return common.validate_document(
        value,
        document_cls=PortablePresets,
        max_bytes=MAX_PORTABLE_BYTES,
        noun="setup",
    )


def parse_portable(raw: bytes) -> PortablePresets:
    return validate_payload(parse_json(raw))


def _snapshot(items: list[Preset]) -> list[Preset]:
    return common.validate_snapshot(items, item_cls=Preset, max_items=MAX_PRESETS, noun="setup")


def export_portable(items: list[Preset]) -> bytes:
    snapshot = _snapshot(items)
    payload = validate_payload({
        "format": PORTABLE_FORMAT, "version": setup_file_version(snapshot),
        "items": [item.model_dump(include={"name", "model_id", "payload"}) for item in snapshot],
    })
    return common.encode_json(payload.model_dump(), noun="setup", pretty=True)


def payload_digest(payload: PortablePresets) -> str:
    return common.sha256_json(validate_payload(payload).model_dump(), noun="setup")


def collection_revision(items: list[Preset]) -> str:
    return common.sha256_json([item.model_dump() for item in _snapshot(items)], noun="setup")


def _name_key(item: PortablePreset | Preset) -> tuple[str, str]:
    return unicodedata.normalize("NFC", item.name).casefold(), item.model_id


def _exact(item: PortablePreset | Preset) -> bytes:
    return common.encode_json(item.model_dump(include={"name", "model_id", "payload"}), noun="setup")


@dataclass(frozen=True)
class MergeRow:
    index: int
    action: str
    preset: PortablePreset
    matches: list[Preset]
    exact_ids: list[str]
    incoming_collisions: list[int]
    item_id: str | None = None
    revision: int | None = None


def _make_row(
    *, index: int, action: str, item: PortablePreset, matches: list[Preset],
    exact_ids: list[str], incoming_collisions: list[int],
    item_id: str | None, revision: int | None,
) -> MergeRow:
    return MergeRow(
        index=index, action=action, preset=item, matches=matches,
        exact_ids=exact_ids, incoming_collisions=incoming_collisions,
        item_id=item_id, revision=revision,
    )


def plan_merge(
    items: list[Preset], payload: PortablePresets,
    decisions: list[ImportDecision] | None = None, *, require_complete: bool = False,
) -> MergePlan[Preset, PortablePreset, MergeRow]:
    """Preview defaults are safe; a later commit requires every explicit choice."""
    return common.plan_merge(
        items,
        payload,
        decisions,
        require_complete=require_complete,
        item_cls=Preset,
        portable_cls=PortablePreset,
        decision_cls=ImportDecision,
        max_items=MAX_PRESETS,
        max_bytes=MAX_PORTABLE_BYTES,
        noun="setup",
        plural="setups",
        validate_doc=validate_payload,
        name_key=_name_key,
        exact_key=_exact,
        file_version=lambda merged, additions: max(setup_file_version(merged), setup_file_version(additions)),
        make_row=_make_row,
    )


def preview(
    items: list[Preset], payload: PortablePresets, decisions: list[ImportDecision] | None = None,
) -> PresetImportPreview:
    return common.build_preview(
        items,
        payload,
        decisions,
        plan_fn=plan_merge,
        revision_fn=collection_revision,
        digest_fn=payload_digest,
        row_response_cls=MergeRowResponse,
        preview_cls=PresetImportPreview,
    )
