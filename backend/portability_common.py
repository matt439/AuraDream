"""Shared cold portable codec, merge planner and locked import commit helper."""
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, Protocol, Self, TypeVar

from pydantic import BaseModel

from . import gallery_lock
from .strict_json import JsonSizeError, JsonSyntaxError, read_utf8_json


class _Identifiable(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def revision(self) -> int: ...

    def model_dump(self) -> dict[str, Any]: ...

    @classmethod
    def model_validate(cls, obj: Any) -> Self: ...


class _DecisionLike(Protocol):
    @property
    def index(self) -> int: ...

    @property
    def action(self) -> str: ...

    @property
    def name(self) -> str | None: ...

    @property
    def item_id(self) -> str | None: ...

    @property
    def revision(self) -> int | None: ...

    @classmethod
    def model_validate(cls, obj: Any) -> Self: ...


class _RowLike(Protocol):
    @property
    def action(self) -> str: ...


ItemT = TypeVar("ItemT", bound=_Identifiable)
PortableT = TypeVar("PortableT", bound=BaseModel)
DocT = TypeVar("DocT", bound=BaseModel)
DecisionT = TypeVar("DecisionT", bound=_DecisionLike)
RowT = TypeVar("RowT", bound=_RowLike)
PreviewT = TypeVar("PreviewT", bound=BaseModel)


class PortabilityError(ValueError):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def parse_json(raw: bytes, *, max_bytes: int, max_depth: int, noun: str) -> object:
    """Delegate bounded UTF-8 JSON parsing to `strict_json` with domain words."""
    try:
        return read_utf8_json(raw, max_bytes=max_bytes, max_depth=max_depth)
    except JsonSizeError as exc:
        raise PortabilityError(f"The {noun} file or request is too large.") from exc
    except JsonSyntaxError as exc:
        raise PortabilityError(
            f"Choose a valid UTF-8 {noun} JSON file with no duplicate keys or deep nesting."
        ) from exc


def encode_json(value: object, *, noun: str, pretty: bool = False) -> bytes:
    """Serialize finite UTF-8 JSON in canonical compact or pretty format."""
    try:
        if pretty:
            return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
        return json.dumps(
            value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
    except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise PortabilityError(f"The {noun} data is invalid.") from exc


def raw_model_data(value: object) -> object:
    """Extract raw fields recursively so copied/constructed models revalidate fully."""
    if isinstance(value, BaseModel):
        return raw_model_data({**vars(value), **(value.model_extra or {})})
    if isinstance(value, dict):
        return {key: raw_model_data(item) for key, item in value.items()}
    if isinstance(value, list):
        return [raw_model_data(item) for item in value]
    return value


def validate_document(
    value: object,
    *,
    document_cls: type[DocT],
    max_bytes: int,
    noun: str,
) -> DocT:
    try:
        payload = document_cls.model_validate(raw_model_data(value))
    except (ValueError, TypeError, RecursionError) as exc:
        raise PortabilityError(f"The portable {noun} format, version or items are invalid.") from exc
    if len(encode_json(payload.model_dump(), noun=noun, pretty=True)) > max_bytes:
        raise PortabilityError(f"The portable {noun} file would exceed 8 MiB.")
    return payload


def validate_snapshot(
    items: list[ItemT],
    *,
    item_cls: type[ItemT],
    max_items: int,
    noun: str,
) -> list[ItemT]:
    try:
        if len(items) > max_items or any(not isinstance(item, item_cls) for item in items):
            raise ValueError("invalid local collection")
        result = [item_cls.model_validate(raw_model_data(item)) for item in items]
        if len({item.id for item in result}) != len(result):
            raise ValueError("duplicate local ids")
        return result
    except (ValueError, TypeError, RecursionError) as exc:
        raise PortabilityError(f"The saved {noun} snapshot is invalid.") from exc


def sha256_json(value: object, *, noun: str) -> str:
    return hashlib.sha256(encode_json(value, noun=noun)).hexdigest()


@dataclass(frozen=True)
class MergePlan(Generic[ItemT, PortableT, RowT]):
    items: list[ItemT]
    additions: list[PortableT]
    rows: list[RowT]
    changed: bool

    @property
    def add_count(self) -> int:
        return len(self.additions)

    @property
    def replace_count(self) -> int:
        return sum(row.action == "replace" for row in self.rows)

    @property
    def skip_count(self) -> int:
        return sum(row.action == "skip" for row in self.rows)


def plan_merge(
    items: list[ItemT],
    incoming_doc: DocT,
    decisions: Sequence[DecisionT] | None = None,
    *,
    require_complete: bool = False,
    item_cls: type[ItemT],
    portable_cls: type[PortableT],
    decision_cls: type[DecisionT],
    max_items: int,
    max_bytes: int,
    noun: str,
    plural: str,
    validate_doc: Callable[[DocT], Any],
    name_key: Callable[[Any], tuple[str, str]],
    exact_key: Callable[[Any], object],
    file_version: Callable[[list[ItemT], list[PortableT]], int],
    make_row: Callable[..., RowT],
) -> MergePlan[ItemT, PortableT, RowT]:
    """Plan a merge against one snapshot without allocating ids or touching storage."""
    current = validate_snapshot(items, item_cls=item_cls, max_items=max_items, noun=noun)
    incoming: list[PortableT] = validate_doc(incoming_doc).items
    choices: dict[int, DecisionT] = {}
    try:
        if decisions is not None and len(decisions) > max_items:
            raise ValueError("too many choices")
        for value in decisions or []:
            if not isinstance(value, decision_cls):
                raise ValueError("invalid choice type")
            decision = decision_cls.model_validate(raw_model_data(value))
            if decision.index >= len(incoming) or decision.index in choices:
                raise ValueError("invalid file index")
            choices[decision.index] = decision
        if require_complete and len(choices) != len(incoming):
            raise ValueError("every file index needs an explicit choice")
        effective = [portable_cls.model_validate({
            **item.model_dump(),
            **({"name": choices[index].name} if index in choices and choices[index].name is not None else {}),
        }) for index, item in enumerate(incoming)]
    except (ValueError, TypeError, RecursionError) as exc:
        raise PortabilityError(f"The {noun} merge choices are invalid. Preview them again.") from exc

    merged = list(current)
    positions = {item.id: index for index, item in enumerate(current)}
    additions: list[PortableT] = []
    rows: list[RowT] = []
    replaced: set[str] = set()
    changed = False
    for index, item in enumerate(effective):
        matches = [local for local in current if name_key(local) == name_key(item)]
        exact_ids = [local.id for local in matches if exact_key(local) == exact_key(item)]
        decision = choices.get(index)
        action = decision.action if decision else ("skip" if matches else "add")
        item_id = decision.item_id if decision else None
        revision = decision.revision if decision else None
        if action == "add" and matches:
            raise PortabilityError(
                f"A colliding {noun} needs Skip, Add as copy or an explicit replacement."
            )
        if action == "replace":
            local = next((candidate for candidate in matches if candidate.id == item_id), None)
            if local is None:
                raise PortabilityError(f"Choose an existing matching {noun} to replace.")
            if local.revision != revision:
                raise PortabilityError(f"That {noun} changed. Reload the list and preview again.", 409)
            if local.id in replaced:
                raise PortabilityError(f"Two incoming {plural} cannot replace the same saved {noun}.")
            replaced.add(local.id)
            merged[positions[local.id]] = item_cls.model_validate({
                **item.model_dump(), "id": local.id, "revision": local.revision + 1,
            })
            changed = True
        elif action in {"add", "copy"}:
            additions.append(item)
            changed = True
        rows.append(make_row(
            index=index, action=action, item=item, matches=matches, exact_ids=exact_ids,
            incoming_collisions=[
                other for other, candidate in enumerate(effective)
                if other != index and name_key(candidate) == name_key(item)
            ],
            item_id=item_id, revision=revision,
        ))
    if len(merged) + len(additions) > max_items:
        raise PortabilityError(f"The merged list would exceed {max_items} {plural}.")
    # Match each store's exact insertion order and encoding using same-width
    # placeholders; never import the store or allocate UUIDs during planning.
    bounded = [item.model_dump() for item in merged] + [
        {**item.model_dump(), "id": "0" * 32, "revision": 1} for item in additions
    ]
    version = file_version(merged, additions)
    if len(encode_json({"version": version, "items": bounded}, noun=noun, pretty=True)) > max_bytes:
        raise PortabilityError(f"The merged {plural} file would exceed 8 MiB.")
    if require_complete and not changed:
        raise PortabilityError("The selected import changes nothing.")
    return MergePlan(items=merged, additions=additions, rows=rows, changed=changed)


def build_preview(
    items: list[ItemT],
    payload: DocT,
    decisions: list[DecisionT] | None = None,
    *,
    plan_fn: Callable[..., MergePlan[ItemT, PortableT, RowT]],
    revision_fn: Callable[[list[ItemT]], str],
    digest_fn: Callable[[DocT], str],
    row_response_cls: type[BaseModel],
    preview_cls: type[PreviewT],
) -> PreviewT:
    plan = plan_fn(items, payload, decisions)
    return preview_cls(
        collection_revision=revision_fn(items),
        payload_digest=digest_fn(payload),
        rows=[row_response_cls.model_validate(vars(row)) for row in plan.rows],
        add_count=plan.add_count,
        replace_count=plan.replace_count,
        skip_count=plan.skip_count,
        changed=plan.changed,
        can_import=plan.changed,
        reason="" if plan.changed else "The selected import changes nothing.",
    )


def commit_import(
    path: Path,
    body: Any,
    *,
    commit_cls: type[Any],
    item_cls: type[ItemT],
    read_items: Callable[[Path], list[ItemT]],
    write_items: Callable[[Path, list[ItemT]], None],
    revision_fn: Callable[[list[ItemT]], str],
    digest_fn: Callable[[Any], str],
    plan_fn: Callable[..., MergePlan[ItemT, PortableT, RowT]],
    store_error: Callable[[str, int], Exception],
    noun: str,
    plural: str,
) -> list[ItemT]:
    """Re-prove a complete preview and publish atomically under the sidecar lock."""
    try:
        with gallery_lock.hold(path, wait=gallery_lock.SESSION_WAIT):
            try:
                body = commit_cls.model_validate(body.model_dump())
            except (ValueError, TypeError, RecursionError) as exc:
                raise PortabilityError(f"The {noun} import request is invalid.") from exc
            items = read_items(path)
            if revision_fn(items) != body.collection_revision:
                raise store_error(f"The saved {plural} changed. Reload the list and preview again.", 409)
            if digest_fn(body.payload) != body.payload_digest:
                raise PortabilityError("The selected file changed. Preview it again.")
            if len(body.decisions) != len(body.payload.items) or {
                choice.index for choice in body.decisions
            } != set(range(len(body.payload.items))):
                raise PortabilityError(f"Preview a complete choice for every incoming {noun}.")
            plan = plan_fn(items, body.payload, body.decisions, require_complete=True)
            result = plan.items + [
                item_cls.model_validate({**item.model_dump(), "id": uuid.uuid4().hex, "revision": 1})
                for item in plan.additions
            ]
            write_items(path, result)
            return result
    except gallery_lock.GalleryBusy as exc:
        raise store_error(f"Another AuraDream process is saving {plural}; try again.", 409) from exc
    except OSError as exc:
        raise store_error(f"The {plural} could not be saved. The previous saved list has been kept.", 503) from exc
