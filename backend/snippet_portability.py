"""Cold portable snippet codec and merge planning; no storage or model access.

Plans retain local identities and leave additions without IDs. Only the existing
snippet writer may assign identities and persist a plan under its reservation.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from . import portability_common as common
from .portability_common import MergePlan, PortabilityError
from .schemas.snippet_portability import (
    MAX_JSON_DEPTH,
    MAX_PORTABLE_BYTES,
    PORTABLE_FORMAT,
    ImportDecision,
    MergeRowResponse,
    PortableSnippet,
    PortableSnippets,
    SnippetImportPreview,
)
from .schemas.snippets import MAX_SNIPPETS, Snippet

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
    """Bound bytes and nesting before JSON parsing, preserving duplicate keys."""
    return common.parse_json(
        raw,
        max_bytes=MAX_PORTABLE_BYTES if max_bytes is None else max_bytes,
        max_depth=MAX_JSON_DEPTH,
        noun="snippet",
    )


def validate_payload(value: object) -> PortableSnippets:
    return common.validate_document(
        value,
        document_cls=PortableSnippets,
        max_bytes=MAX_PORTABLE_BYTES,
        noun="snippet",
    )


def parse_portable(raw: bytes) -> PortableSnippets:
    return validate_payload(parse_json(raw))


def _snapshot(items: list[Snippet]) -> list[Snippet]:
    return common.validate_snapshot(items, item_cls=Snippet, max_items=MAX_SNIPPETS, noun="snippet")


def export_portable(items: list[Snippet]) -> bytes:
    payload = validate_payload({
        "format": PORTABLE_FORMAT, "version": 1,
        "items": [item.model_dump(include={"name", "text", "target"}) for item in _snapshot(items)],
    })
    return common.encode_json(payload.model_dump(), noun="snippet", pretty=True)


def payload_digest(payload: PortableSnippets) -> str:
    return common.sha256_json(validate_payload(payload).model_dump(), noun="snippet")


def collection_revision(items: list[Snippet]) -> str:
    return common.sha256_json([item.model_dump() for item in _snapshot(items)], noun="snippet")


def _name_key(item: PortableSnippet | Snippet) -> tuple[str, str]:
    return unicodedata.normalize("NFC", item.name).casefold(), item.target


def _exact(item: PortableSnippet | Snippet) -> tuple[str, str, str]:
    return item.name, item.text, item.target


@dataclass(frozen=True)
class MergeRow:
    index: int
    action: str
    snippet: PortableSnippet
    matches: list[Snippet]
    exact_ids: list[str]
    incoming_collisions: list[int]
    item_id: str | None = None
    revision: int | None = None


def _make_row(
    *, index: int, action: str, item: PortableSnippet, matches: list[Snippet],
    exact_ids: list[str], incoming_collisions: list[int],
    item_id: str | None, revision: int | None,
) -> MergeRow:
    return MergeRow(
        index=index, action=action, snippet=item, matches=matches,
        exact_ids=exact_ids, incoming_collisions=incoming_collisions,
        item_id=item_id, revision=revision,
    )


def plan_merge(
    items: list[Snippet], payload: PortableSnippets,
    decisions: list[ImportDecision] | None = None, *, require_complete: bool = False,
) -> MergePlan[Snippet, PortableSnippet, MergeRow]:
    """Plan against one snapshot; missing preview choices take safe defaults."""
    return common.plan_merge(
        items,
        payload,
        decisions,
        require_complete=require_complete,
        item_cls=Snippet,
        portable_cls=PortableSnippet,
        decision_cls=ImportDecision,
        max_items=MAX_SNIPPETS,
        max_bytes=MAX_PORTABLE_BYTES,
        noun="snippet",
        plural="snippets",
        validate_doc=validate_payload,
        name_key=_name_key,
        exact_key=_exact,
        file_version=lambda _merged, _additions: 1,
        make_row=_make_row,
    )


def preview(
    items: list[Snippet], payload: PortableSnippets, decisions: list[ImportDecision] | None = None,
) -> SnippetImportPreview:
    return common.build_preview(
        items,
        payload,
        decisions,
        plan_fn=plan_merge,
        revision_fn=collection_revision,
        digest_fn=payload_digest,
        row_response_cls=MergeRowResponse,
        preview_cls=SnippetImportPreview,
    )
