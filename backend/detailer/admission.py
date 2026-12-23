"""Bounded gallery-only RGB source proof for detailer previews and admission."""
from __future__ import annotations

from PIL import Image

from .. import storage
from ..gallery_source_proof import prove_gallery_source
from ..instruction_edit import InstructionEditSource
from ..refusal_codes import DETAILER_STALE, CodedError
from ..schemas.gallery import ImageRecord

# CPU detection is bounded separately from the diffusion model's size guards.
MAX_SOURCE_PIXELS = 4_194_304


def load_source(
    source_id: int, recorded: InstructionEditSource | None = None,
) -> tuple[ImageRecord, InstructionEditSource, Image.Image]:
    """Return an owned RGB copy and proof from the same open file handle.

    Never interpret a descriptor's filename as an input path. A binned source
    is refused even when its PNG remains on disk.
    """
    def _check_pixels(_record: ImageRecord, handle: Image.Image) -> None:
        if handle.width * handle.height > min(MAX_SOURCE_PIXELS, storage.settings.refine_max_pixels):
            raise ValueError(f"The detailer accepts sources up to {MAX_SOURCE_PIXELS:,} pixels.")

    proven = prove_gallery_source(
        source_id,
        noun="detailer source",
        missing_message=f"Detailer source #{source_id} is missing or in the recycle bin.",
        linked_message="A detailer source cannot be a linked file.",
        decode_message=f"Detailer source #{source_id} cannot be decoded.",
        validate_handle=_check_pixels,
        dimensions_error=CodedError(
            "The detailer source no longer matches its gallery dimensions; detect regions again.", DETAILER_STALE,
        ),
        check_provenance="none",
        recorded=recorded,
        recorded_error=CodedError("The detailer source changed; detect its regions again.", DETAILER_STALE),
        keep_rgb=True,
    )
    assert proven.rgb is not None
    return proven.record, proven.proof, proven.rgb
