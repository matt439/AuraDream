"""Bounded atomic named setups, independent of gallery and generation locks."""
from __future__ import annotations

from pathlib import Path

from . import gallery_lock, portability_common, preset_portability, sidecar_io
from .schemas.preset_portability import PresetImportCommit
from .schemas.presets import MAX_PRESETS, SETUP_VERSIONS, Preset, PresetFields, PresetUpdate, setup_file_version

MAX_FILE_BYTES = 8 * 1024 * 1024


class PresetsError(RuntimeError):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


def path_for(database: Path) -> Path:
    # This is a new feature: there is no pre-rename saved-setup sidecar.
    return Path(database).expanduser().parent / "auradream.presets.json"


def _read(path: Path) -> list[Preset]:
    try:
        payload = sidecar_io.read_json(path, max_bytes=MAX_FILE_BYTES, decode_utf8=False)
        if not isinstance(payload, dict) or set(payload) != {"version", "items"}:
            raise ValueError("unknown file schema")
        if type(payload["version"]) is not int or payload["version"] not in SETUP_VERSIONS:
            raise ValueError("unknown version")
        items = payload["items"]
        if not isinstance(items, list) or len(items) > MAX_PRESETS:
            raise ValueError("invalid collection size")
        parsed = [Preset.model_validate(item) for item in items]
        if payload["version"] < setup_file_version(parsed):
            raise ValueError("Then refine recipes require saved setup version 2")
        if len({item.id for item in parsed}) != len(parsed):
            raise ValueError("duplicate ids")
        return parsed
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise PresetsError(
            "Saved setups could not be read. Their file has been left unchanged; "
            f"check {path.name} beside the gallery database."
        ) from exc


def _write(path: Path, items: list[Preset]) -> None:
    sidecar_io.write_json(
        path,
        {"version": setup_file_version(items), "items": [item.model_dump() for item in items]},
        max_bytes=MAX_FILE_BYTES,
        prefix=".auradream.presets.",
        too_large=lambda: PresetsError("The saved setups file would exceed 8 MiB.", 422),
    )


def _build_item(values: PresetFields | PresetUpdate, item_id: str, revision: int) -> Preset:
    fields = values.model_dump(exclude={"revision"}) if isinstance(values, PresetUpdate) else values.model_dump()
    return Preset(**fields, id=item_id, revision=revision)


def read(database: Path) -> list[Preset]:
    # Atomic replacement keeps reads complete and first reads cold; the
    # reservation keeps a read off a save's replace (GAL#28).
    try:
        return sidecar_io.reserved_read(path_for(database), _read)
    except gallery_lock.GalleryBusy as exc:
        raise PresetsError("Another AuraDream process is saving setups; try again.", 409) from exc


def change(
    database: Path, values: PresetFields | PresetUpdate | None,
    *, item_id: str | None = None, revision: int | None = None,
) -> list[Preset]:
    return sidecar_io.change_collection(
        path_for(database),
        values,
        item_id=item_id,
        revision=revision,
        read_items=_read,
        write_items=_write,
        build_item=_build_item,
        extract_revision=lambda body, rev: body.revision if isinstance(body, PresetUpdate) else rev,
        max_items=MAX_PRESETS,
        on_busy=lambda: PresetsError("Another AuraDream process is saving setups; try again.", 409),
        on_os_error=lambda: PresetsError("The setups could not be saved. The previous saved list has been kept."),
        on_missing=lambda: PresetsError("That setup is no longer in the saved list. Reload the list.", 404),
        on_stale=lambda: PresetsError(
            "That setup changed in another tab. Your editor is unchanged; reload the list to read it.", 409,
        ),
        on_full=lambda: PresetsError(f"The list holds at most {MAX_PRESETS} setups.", 422),
    )


def import_collection(database: Path, body: PresetImportCommit) -> list[Preset]:
    """Re-prove a complete preview under the existing preset-path reservation.

    Stores raw drafts only: no capture validation, model, queue or Hub access.
    Either every chosen row is published by one atomic write or nothing is.
    """
    return portability_common.commit_import(
        path_for(database),
        body,
        commit_cls=PresetImportCommit,
        item_cls=Preset,
        read_items=_read,
        write_items=_write,
        revision_fn=preset_portability.collection_revision,
        digest_fn=preset_portability.payload_digest,
        plan_fn=preset_portability.plan_merge,
        store_error=PresetsError,
        noun="setup",
        plural="setups",
    )
