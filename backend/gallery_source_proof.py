"""Shared single-handle PNG proof helper for live gallery source images."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from PIL import Image

from . import storage
from .instruction_edit import InstructionEditSource, descriptor_from_image
from .refusal_codes import IMAGE_BINNED, IMAGE_UNKNOWN, CodedError
from .schemas.gallery import ImageRecord


@dataclass(frozen=True)
class ProvenGallerySource:
    """Verified gallery row, full RGB pixel descriptor, and optional owned copy."""

    record: ImageRecord
    proof: InstructionEditSource
    rgb: Image.Image | None


def prove_gallery_source(
    source_id: int,
    *,
    noun: str,
    store: Any = storage,
    missing_message: str | None = None,
    missing_live_message: str | None = None,
    linked_message: str,
    decode_message: str,
    dimensions_error: Exception,
    validate_handle: Callable[[ImageRecord, Image.Image], None] | None = None,
    check_provenance: Literal["none", "handle", "rgb"] = "none",
    provenance_message: str = "",
    recorded: InstructionEditSource | None = None,
    recorded_error: Exception | None = None,
    keep_rgb: bool = False,
) -> ProvenGallerySource:
    """Verify a live gallery PNG once through a single open file handle.

    Callers supply their own error messages/exceptions and optional
    ``validate_handle`` check (which runs before mode conversion). When
    ``keep_rgb`` is true the returned RGB image is owned by the caller and
    must be closed; on every failure path any decoded copy is closed first.
    """
    record = store.get_image(source_id)
    if record is None:
        if missing_message is not None:
            binned = store.get_image(source_id, True) is not None
            raise CodedError(
                missing_message, IMAGE_BINNED if binned else IMAGE_UNKNOWN, [source_id],
            )
        store.reference_paths([source_id], noun)
        raise ValueError(missing_live_message or f"the {noun} is no longer in the live gallery")
    InstructionEditSource._bare_png(record.filename)
    (path,) = store.reference_paths([source_id], noun)
    if path.name != record.filename or path.is_symlink() or path.is_junction():
        raise ValueError(linked_message)
    try:
        handle = Image.open(path, formats=["PNG"])
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(decode_message) from exc
    rgb: Image.Image | None = None
    try:
        with handle:
            if validate_handle is not None:
                validate_handle(record, handle)
            if handle.size != (record.width, record.height):
                raise dimensions_error
            if check_provenance == "handle":
                try:
                    actual_hash = store.content_hash(handle)
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    raise ValueError(decode_message) from exc
                if not record.content_hash or actual_hash != record.content_hash:
                    raise (
                        ValueError(provenance_message) if provenance_message
                        else recorded_error if recorded is not None and recorded_error is not None
                        else ValueError(provenance_message)
                    )
            try:
                rgb = handle.convert("RGB")
                proof = descriptor_from_image(record.filename, rgb)
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise ValueError(decode_message) from exc
        if check_provenance == "rgb":
            if not record.content_hash or proof.hash[:16] != record.content_hash:
                raise (
                    ValueError(provenance_message) if provenance_message
                    else recorded_error if recorded is not None and recorded_error is not None
                    else ValueError(provenance_message)
                )
        if recorded is not None and proof != recorded:
            raise recorded_error if recorded_error is not None else ValueError(provenance_message)
        if not keep_rgb:
            rgb.close()
            rgb = None
        return ProvenGallerySource(record=record, proof=proof, rgb=rgb)
    except BaseException:
        if rgb is not None:
            rgb.close()
        raise
