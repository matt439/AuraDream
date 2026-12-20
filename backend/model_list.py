"""Bounded, atomic, revisioned model list in a database-scoped sidecar.

One set of canonical checkpoint ids per gallery database (the Models panel's
curated list), shared by every browser and address that reaches this server.
If no model-list sidecar exists yet, reads carry over any existing legacy
`auradream.model-favourites-<db>.json` without touching it. It has its own
reservation and never enters gallery maintenance, model admission or the GPU
gate.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from . import gallery_lock, model_info, sidecar_io
from .schemas.model_list import MAX_MODEL_LIST, checked_model_id

MAX_FILE_BYTES = 256 * 1024
_VERSION = 1


class ModelListError(RuntimeError):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


def path_for(database: Path) -> Path:
    return database.with_name(f"auradream.model-list-{database.name}.json")


def legacy_favourites_path_for(database: Path) -> Path:
    return database.with_name(f"auradream.model-favourites-{database.name}.json")


def canonical(model_id: str) -> str:
    """The id an entry is kept under: a catalogue entry's own repo for any of
    its builds (the page's `favourite_id`), otherwise the id as given."""
    entry = model_info._catalogue_entry(model_id)
    return entry.repo if entry is not None else model_id


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate object key")
        result[key] = value
    return result


def _read_file(path: Path, *, label: str) -> tuple[list[str], int]:
    try:
        with sidecar_io.open_read(path) as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("file is too large")
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(payload, dict) or set(payload) != {"version", "revision", "items"}:
            raise ValueError("unknown file schema")
        if type(payload["version"]) is not int or payload["version"] != _VERSION:
            raise ValueError("unknown version")
        revision = payload["revision"]
        if type(revision) is not int or revision < 0:
            raise ValueError("invalid revision")
        raw_items = payload["items"]
        if not isinstance(raw_items, list) or len(raw_items) > MAX_MODEL_LIST:
            raise ValueError("invalid collection size")
        items = [checked_model_id(item) for item in raw_items]
        if len(set(items)) != len(items) or items != raw_items:
            raise ValueError("duplicate or untrimmed ids")
        return items, revision
    except FileNotFoundError:
        raise
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        raise ModelListError(
            f"The {label} could not be read. Its file has been left unchanged; "
            f"check the {label} sidecar beside the gallery database."
        ) from None


def _read_with_legacy(path: Path, database: Path) -> tuple[list[str], int, bool]:
    try:
        items, revision = _read_file(path, label="model list")
        return items, revision, True
    except FileNotFoundError:
        pass
    try:
        legacy_items, _ = _read_file(
            legacy_favourites_path_for(database), label="earlier model favourites",
        )
        canonical_items = list(dict.fromkeys(canonical(item) for item in legacy_items))
        return canonical_items, 0, False
    except FileNotFoundError:
        return [], 0, False


def _write(path: Path, items: list[str], revision: int) -> None:
    data = (json.dumps(
        {"version": _VERSION, "revision": revision, "items": items}, ensure_ascii=False, indent=2,
    ) + "\n").encode("utf-8")
    if len(data) > MAX_FILE_BYTES:
        raise ModelListError("The model list file would exceed 256 KiB.", 422)
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=".auradream.model-list.",
            suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        sidecar_io.replace(temporary, path)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def read(database: Path) -> tuple[list[str], int, bool]:
    # Atomic replacement keeps a read complete; the reservation keeps it off a
    # save's replace (GAL#28) and creates no lock or file.
    try:
        return sidecar_io.reserved_read(path_for(database), lambda p: _read_with_legacy(p, database))
    except gallery_lock.GalleryBusy:
        raise ModelListError("Another AuraDream process is saving the model list; try again.", 409) from None


def _update(
    database: Path, adds: list[str], removes: list[str], *, seed: list[str] | None = None,
) -> tuple[list[str], int, bool, int]:
    """Apply set changes under the sidecar's reservation; the answer's
    revision moves only when the set did (or when first initializing the file),
    so a repeated press writes nothing."""
    path = path_for(database)
    try:
        with gallery_lock.hold(path, wait=gallery_lock.SESSION_WAIT):
            items, revision, initialized = _read_with_legacy(path, database)
            base = list(items)
            if not initialized and seed:
                for item in dict.fromkeys(canonical(m) for m in seed):
                    if item not in base:
                        base.append(item)
            gone = set(removes)
            kept = [item for item in base if item not in gone]
            added = [item for item in dict.fromkeys(adds) if item not in kept]
            result = kept + added
            if initialized and result == items:
                return items, revision, True, 0
            if not initialized and not adds and not removes and not seed and result == items:
                return items, revision, False, 0
            if len(result) > MAX_MODEL_LIST:
                raise ModelListError(
                    f"The model list holds at most {MAX_MODEL_LIST} models. Remove some first.", 422,
                )
            _write(path, result, revision + 1)
            return result, revision + 1, True, len(added)
    except gallery_lock.GalleryBusy:
        raise ModelListError("Another AuraDream process is saving the model list; try again.", 409) from None
    except OSError:
        raise ModelListError("The model list could not be saved. The previous list has been kept.") from None


def change(
    database: Path, model_id: str, listed: bool, *, seed: list[str] | None = None,
) -> tuple[list[str], int, bool]:
    model_id = canonical(model_id)
    items, revision, initialized, _ = _update(
        database, [model_id] if listed else [], [] if listed else [model_id], seed=seed,
    )
    return items, revision, initialized


def merge(
    database: Path, model_ids: list[str], *, seed: list[str] | None = None,
) -> tuple[list[str], int, bool, int]:
    """Add a browser's earlier favourites set; never removes a model already here."""
    return _update(database, [canonical(model_id) for model_id in model_ids], [], seed=seed)
