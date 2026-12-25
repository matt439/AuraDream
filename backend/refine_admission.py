"""Gallery source checks for the deliberately bounded Anima Refine release."""
from __future__ import annotations

from typing import TYPE_CHECKING

from . import refine_qualification

if TYPE_CHECKING:
    from PIL.Image import Image
    from .schemas.generate import GenerateRequest


def _source(request: GenerateRequest, model_id: str) -> Image:
    """Prove the gallery's RGB provenance and decode through one open handle."""
    from .gallery_source_proof import prove_gallery_source

    assert request.refine is not None

    def _check_size(_record: object, handle: Image) -> None:
        reason = refine_qualification.source_refusal(model_id, handle.size)
        if reason is not None:
            raise ValueError(reason)

    proven = prove_gallery_source(
        request.refine,
        noun="source image",
        missing_live_message="the Refine source is no longer in the live gallery",
        linked_message="the Refine source image cannot be a linked file",
        decode_message="the Refine source image could not be read; restore its PNG before refining it",
        validate_handle=_check_size,
        dimensions_error=ValueError("the Refine source dimensions no longer match its gallery record"),
        check_provenance="rgb",
        provenance_message=(
            "the Refine source pixels no longer match its gallery provenance; restore the original PNG"
        ),
        keep_rgb=True,
    )
    assert proven.rgb is not None
    return proven.rgb


def check_source(request: GenerateRequest, model_id: str) -> None:
    """Check real gallery pixels, never a caller path or a Then-refine id."""
    if refine_qualification.applies(model_id) and request.refine is not None:
        _source(request, model_id).close()


def load_source(request: GenerateRequest, model_id: str) -> Image:
    """Validate and decode the original through one handle before fitting it."""
    from . import refine

    source = _source(request, model_id)
    try:
        prepared = refine.fitted(source, request.width, request.height, request.crop_anchor)
    except BaseException:
        source.close()
        raise
    if prepared is not source:
        source.close()
    return prepared
