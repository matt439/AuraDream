"""Prove the live gallery root and its frozen Tiled Refine preparation."""
from __future__ import annotations

from PIL import Image

from . import card_facts
from . import tiled_refine_contract as contract
from .backends.base import GenerationBackend
from .config import Settings
from .gallery_source_proof import ProvenGallerySource, prove_gallery_source


def require_loader(backend: GenerationBackend, selected: Settings, *, check_hardware: bool = True) -> None:
    """Check the exact loader; discover the card only for a matching selection."""
    reason = backend.tiled_refine_refusal(selected, check_hardware=False)
    if reason is not None:
        raise ValueError(reason)
    if not check_hardware:
        return
    card_facts.card(selected.device)
    reason = backend.tiled_refine_refusal(selected)
    if reason is not None:
        raise ValueError(reason)


def _prove_root(
    spec: contract.TiledRefineSpec, recorded: contract.StoredTiledRefine | None, *, keep_rgb: bool,
) -> ProvenGallerySource:
    """Prove the live gallery root pixels through one PNG handle."""
    return prove_gallery_source(
        spec.source,
        noun="Tiled Refine source",
        missing_message=f"Tiled Refine source #{spec.source} is missing or in the recycle bin.",
        linked_message=f"Tiled Refine source #{spec.source} changed or is a linked file.",
        decode_message=f"Tiled Refine source #{spec.source} cannot be decoded.",
        validate_handle=lambda _record, handle: contract._require_root(handle),
        dimensions_error=ValueError(
            f"Tiled Refine source #{spec.source} no longer matches its gallery dimensions."
        ),
        check_provenance="rgb",
        provenance_message=f"Tiled Refine source #{spec.source} no longer matches its gallery provenance.",
        recorded=None if recorded is None else recorded.root_source,
        recorded_error=ValueError(
            f"Tiled Refine source #{spec.source} no longer matches its recorded original RGB proof."
        ),
        keep_rgb=keep_rgb,
    )


def _prepared(
    spec: contract.TiledRefineSpec, recorded: contract.StoredTiledRefine | None,
) -> tuple[contract.StoredTiledRefine, Image.Image]:
    proven = _prove_root(spec, recorded, keep_rgb=True)
    assert proven.rgb is not None
    try:
        canvas = contract.prepare_canvas(proven.rgb)
    finally:
        proven.rgb.close()
    try:
        digest = contract.rgb_sha256(canvas)
        if recorded is not None:
            if digest != recorded.prepared_rgb_sha256:
                raise ValueError("Tiled Refine source no longer matches its recorded prepared RGB proof.")
            return recorded, canvas
        return contract.StoredTiledRefine(
            source=spec.source, recipe=spec.recipe, root_source=proven.proof,
            preparation=contract.PREPARATION, prepared_rgb_sha256=digest,
        ), canvas
    except BaseException:
        canvas.close()
        raise


def bind_source(value: object) -> contract.StoredTiledRefine:
    """Freeze both original and prepared RGB proofs before constructing a key."""
    is_bound = isinstance(value, contract.StoredTiledRefine) or (isinstance(value, dict) and "root_source" in value)
    recorded = contract.bound_spec(value) if is_bound else None
    spec = recorded.request() if recorded is not None else contract.TiledRefineSpec.model_validate(value)
    bound, canvas = _prepared(spec, recorded)
    canvas.close()
    return bound


def load_bound_source(value: contract.StoredTiledRefine) -> Image.Image:
    """Prove both stages before returning the owned working canvas."""
    bound = contract.bound_spec(value)
    return _prepared(bound.request(), bound)[1]


def prove_root(value: contract.StoredTiledRefine) -> None:
    """Reprove the original gallery pixels at every tile boundary."""
    bound = contract.bound_spec(value)
    _prove_root(bound.request(), bound, keep_rgb=False)
