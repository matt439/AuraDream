"""Check ControlNet's bounded loader and re-prove the guide through its gallery ID."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from . import card_facts, tiled_refine_contract
from .controlnet_contract import SIZE, UNRESOLVED, WEIGHTS, ControlMode, ControlNetPreview, ControlNetSpec, weight_info
from .gallery_source_proof import prove_gallery_source
from .instruction_edit import InstructionEditSource, descriptor_from_image

if TYPE_CHECKING:
    from .backends.base import GenerationBackend
    from .config import Settings


# Both modes reproduced on the guarded Animagine run of 2026-11-22.
QUALIFIED_MODES: frozenset[ControlMode] = frozenset({"pose", "depth"})
LOADER_REQUIRED = f"ControlNet requires {tiled_refine_contract.ENVELOPE_WORDS}"
HELD = "This ControlNet mode is awaiting its guarded GPU trial."


def loader_refusal(
    backend: GenerationBackend, selected: Settings, *, mode: ControlMode | None = None,
    check_hardware: bool = True,
) -> str | None:
    if not tiled_refine_contract.selection_matches(selected):
        return LOADER_REQUIRED
    if not any(backend.controlnet_qualified(candidate) is True for candidate in (WEIGHTS if mode is None else [mode])):
        return HELD
    if not tiled_refine_contract.host_matches(backend.refine_host(), check_card=check_hardware):
        return LOADER_REQUIRED
    return backend.controlnet_owner_refusal()


def require_loader(backend: GenerationBackend, selected: Settings, mode: ControlMode) -> None:
    reason = loader_refusal(backend, selected, mode=mode, check_hardware=False)
    if reason is None:
        card_facts.card(selected.device)
        reason = loader_refusal(backend, selected, mode=mode)
    if reason is not None:
        raise ValueError(reason)


def capabilities(backend: GenerationBackend, selected: Settings) -> dict[ControlMode, dict[str, Any]]:
    facts = weight_info()
    return {
        mode: {**facts[mode], "reason": loader_refusal(backend, selected, mode=mode)}
        for mode in WEIGHTS
    }


def guide_matches_path(path: Path, proof: InstructionEditSource) -> bool:
    """File-path access is only for trusted recovery paths built from gallery filenames."""
    if path.is_symlink() or path.is_junction():
        return False
    try:
        with Image.open(path, formats=["PNG"]) as handle:
            return handle.size == SIZE and descriptor_from_image(path.name, handle) == proof
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


@contextmanager
def _guide(source: int, expected: InstructionEditSource | None) -> Iterator[tuple[InstructionEditSource, Image.Image]]:
    def _require_size(record: Any, handle: Image.Image) -> None:
        if handle.size != SIZE or (record.width, record.height) != SIZE:
            raise ValueError(f"ControlNet guide #{source} must be 1024 × 1024 pixels.")

    proven = prove_gallery_source(
        source,
        noun="ControlNet guide",
        linked_message=f"ControlNet guide #{source} changed or is a linked file.",
        decode_message=f"ControlNet guide #{source} cannot be decoded.",
        validate_handle=_require_size,
        dimensions_error=ValueError(f"ControlNet guide #{source} must be 1024 × 1024 pixels."),
        check_provenance="handle",
        provenance_message=f"ControlNet guide #{source} no longer matches its gallery pixels.",
        recorded=expected,
        recorded_error=ValueError(f"ControlNet guide #{source} no longer matches its recorded RGB pixels."),
        keep_rgb=True,
    )
    assert proven.rgb is not None
    with closing(proven.rgb):
        yield proven.proof, proven.rgb


def preview(draft: ControlNetPreview) -> ControlNetSpec:
    with _guide(draft.source, None) as (proof, _):
        return ControlNetSpec(mode=draft.mode, source=draft.source, guide=proof, strength=draft.strength,
                              weight_revision=WEIGHTS[draft.mode].revision)


@contextmanager
def open_guide(spec: ControlNetSpec) -> Iterator[Image.Image]:
    validated = ControlNetSpec.model_validate(spec)
    if validated.source is None:
        raise ValueError(UNRESOLVED)
    with _guide(validated.source, validated.guide) as (_, rgb):
        yield rgb


def bind_source(spec: ControlNetSpec) -> ControlNetSpec:
    with open_guide(spec):
        return spec
