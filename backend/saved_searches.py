"""Bounded, atomic gallery-search definitions in a database-scoped sidecar."""
from __future__ import annotations

from pathlib import Path

from . import gallery_lock, sidecar_io
from .schemas.saved_searches import MAX_SAVED_SEARCHES, SavedSearch, SavedSearchFields, SavedSearchUpdate, name_key

MAX_FILE_BYTES = 1024 * 1024
_VERSION = 1


class SavedSearchesError(RuntimeError):
    def __init__(self, message: str, status: int = 503, *, conflict_id: str | None = None):
        super().__init__(message)
        self.status = status
        self.conflict_id = conflict_id


def path_for(database: Path) -> Path:
    return database.with_name(f"auradream.saved-searches-{database.name}.json")


def _read(path: Path) -> list[SavedSearch]:
    try:
        payload = sidecar_io.read_json(path, max_bytes=MAX_FILE_BYTES)
        if not isinstance(payload, dict) or set(payload) != {"version", "items"}:
            raise ValueError("unknown file schema")
        if type(payload["version"]) is not int or payload["version"] != _VERSION:
            raise ValueError("unknown version")
        raw_items = payload["items"]
        if not isinstance(raw_items, list) or len(raw_items) > MAX_SAVED_SEARCHES:
            raise ValueError("invalid collection size")
        items = [SavedSearch.model_validate(item, context={"stored": True}) for item in raw_items]
        if len({item.id for item in items}) != len(items):
            raise ValueError("duplicate ids")
        if len({name_key(item.name) for item in items}) != len(items):
            raise ValueError("duplicate names")
        return items
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError):
        raise SavedSearchesError(
            "Saved searches could not be read. Their file has been left unchanged; "
            "check the saved searches sidecar beside the gallery database."
        ) from None


def _write(path: Path, items: list[SavedSearch]) -> None:
    sidecar_io.write_json(
        path,
        {"version": _VERSION, "items": [item.model_dump() for item in items]},
        max_bytes=MAX_FILE_BYTES,
        prefix=".auradream.saved-searches.",
        too_large=lambda: SavedSearchesError("The saved searches file would exceed 1 MiB.", 422),
    )


def _build_item(values: SavedSearchFields | SavedSearchUpdate, item_id: str, revision: int) -> SavedSearch:
    fields = values.model_dump(exclude={"revision"}) if isinstance(values, SavedSearchUpdate) else values.model_dump()
    return SavedSearch(**fields, id=item_id, revision=revision)


def _check_unique_name(items: list[SavedSearch], candidate: SavedSearch, _at: int | None) -> None:
    duplicate = next(
        (item for item in items if item.id != candidate.id and name_key(item.name) == name_key(candidate.name)),
        None,
    )
    if duplicate is not None:
        raise SavedSearchesError(
            "A saved search already has that name. Explicitly update it, or use another name.",
            409, conflict_id=duplicate.id,
        )


def read(database: Path) -> list[SavedSearch]:
    # Atomic replacement keeps a read complete; the reservation keeps it off a
    # save's replace (GAL#28) and creates no lock or file.
    try:
        return sidecar_io.reserved_read(path_for(database), _read)
    except gallery_lock.GalleryBusy:
        raise SavedSearchesError("Another AuraDream process is saving searches; try again.", 409) from None


def change(
    database: Path, values: SavedSearchFields | SavedSearchUpdate | None = None,
    *, item_id: str | None = None, revision: int | None = None,
) -> list[SavedSearch]:
    # This sidecar has its own reservation; no gallery maintenance or GPU
    # admission is acquired, even when both files share a directory.
    return sidecar_io.change_collection(
        path_for(database),
        values,
        item_id=item_id,
        revision=revision,
        read_items=_read,
        write_items=_write,
        build_item=_build_item,
        extract_revision=lambda body, rev: body.revision if isinstance(body, SavedSearchUpdate) else rev,
        max_items=MAX_SAVED_SEARCHES,
        on_busy=lambda: SavedSearchesError("Another AuraDream process is saving searches; try again.", 409),
        on_os_error=lambda: SavedSearchesError("The searches could not be saved. The previous saved list has been kept."),
        on_missing=lambda: SavedSearchesError("That search is no longer in the saved list. Reload the list.", 404),
        on_stale=lambda: SavedSearchesError(
            "That saved search changed in another tab. Your editor is unchanged; "
            "reload the list to read it.", 409,
        ),
        on_full=lambda: SavedSearchesError(f"The list holds at most {MAX_SAVED_SEARCHES} saved searches.", 422),
        before_save=_check_unique_name,
        redact_cause=True,
    )
