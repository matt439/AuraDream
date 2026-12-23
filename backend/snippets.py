"""Bounded atomic personal snippets beside the saved startup preferences.

Each edit has an optimistic item revision; the read/modify/write also holds
a separate cross-process reservation. Snippets never reserve the gallery or
generation gate. Bad or newer files are reported, never overwritten empty.
"""
from __future__ import annotations

from pathlib import Path

from . import gallery_lock, portability_common, sidecar_io, snippet_portability
from .legacy_names import sidecar
from .schemas.snippet_portability import SnippetImportCommit
from .schemas.snippets import MAX_SNIPPETS, Snippet, SnippetFields, SnippetUpdate

MAX_FILE_BYTES = 8 * 1024 * 1024
_VERSION = 1


class SnippetsError(RuntimeError):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


def path_for(database: Path) -> Path:
    # An existing local-diffusion.snippets.json is kept and rewritten in place.
    return sidecar(database, "snippets.json")


def _read(path: Path) -> list[Snippet]:
    try:
        payload = sidecar_io.read_json(
            path,
            max_bytes=MAX_FILE_BYTES,
            parse=lambda raw: snippet_portability.parse_json(raw, max_bytes=MAX_FILE_BYTES),
        )
        if not isinstance(payload, dict) or set(payload) != {"version", "items"}:
            raise ValueError("unknown file schema")
        if type(payload["version"]) is not int or payload["version"] != _VERSION:
            raise ValueError("unknown version")
        items = payload["items"]
        if not isinstance(items, list) or len(items) > MAX_SNIPPETS:
            raise ValueError("invalid collection size")
        parsed = [Snippet.model_validate(item) for item in items]
        if len({item.id for item in parsed}) != len(parsed):
            raise ValueError("duplicate ids")
        return parsed
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise SnippetsError(
            "Saved snippets could not be read. Their file has been left unchanged; "
            f"check {path.name} beside the gallery database."
        ) from exc


def _write(path: Path, items: list[Snippet]) -> None:
    sidecar_io.write_json(
        path,
        {"version": _VERSION, "items": [item.model_dump() for item in items]},
        max_bytes=MAX_FILE_BYTES,
        prefix=".auradream.snippets.",
        too_large=lambda: SnippetsError("The saved snippets file would exceed 8 MiB.", 422),
    )


def _build_item(values: SnippetFields | SnippetUpdate, item_id: str, revision: int) -> Snippet:
    fields = values.model_dump(exclude={"revision"}) if isinstance(values, SnippetUpdate) else values.model_dump()
    return Snippet(**fields, id=item_id, revision=revision)


def read(database: Path) -> list[Snippet]:
    # Atomic replacement publishes only a complete file; the reservation keeps
    # a GET off a save's replace (GAL#28), creating neither a preference file,
    # a lock file nor a directory on first use.
    try:
        return sidecar_io.reserved_read(path_for(database), _read)
    except gallery_lock.GalleryBusy as exc:
        raise SnippetsError("Another AuraDream process is saving snippets; try again.", 409) from exc


def change(
    database: Path, values: SnippetFields | SnippetUpdate | None,
    *, item_id: str | None = None, revision: int | None = None,
) -> list[Snippet]:
    return sidecar_io.change_collection(
        path_for(database),
        values,
        item_id=item_id,
        revision=revision,
        read_items=_read,
        write_items=_write,
        build_item=_build_item,
        extract_revision=lambda body, rev: body.revision if isinstance(body, SnippetUpdate) else rev,
        max_items=MAX_SNIPPETS,
        on_busy=lambda: SnippetsError("Another AuraDream process is saving snippets; try again.", 409),
        on_os_error=lambda: SnippetsError("The snippets could not be saved. The previous saved list has been kept."),
        on_missing=lambda: SnippetsError("That snippet is no longer in the saved list. Reload the list.", 404),
        on_stale=lambda: SnippetsError(
            "That snippet changed in another tab. Your editor is unchanged; reload the list to read it.", 409,
        ),
        on_full=lambda: SnippetsError(f"The list holds at most {MAX_SNIPPETS} snippets.", 422),
    )


def import_collection(database: Path, body: SnippetImportCommit) -> list[Snippet]:
    """Re-prove the complete preview under the existing snippet reservation."""
    return portability_common.commit_import(
        path_for(database),
        body,
        commit_cls=SnippetImportCommit,
        item_cls=Snippet,
        read_items=_read,
        write_items=_write,
        revision_fn=snippet_portability.collection_revision,
        digest_fn=snippet_portability.payload_digest,
        plan_fn=snippet_portability.plan_merge,
        store_error=SnippetsError,
        noun="snippet",
        plural="snippets",
    )
