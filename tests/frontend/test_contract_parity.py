"""Cross-layer Python/JS contract parity and single-source capability prose."""
from __future__ import annotations

import re
from pathlib import Path

from backend import controlnet_contract, mask_crop, model_defaults, outpaint
from backend.bundles import crypto as bundle_crypto
from backend.schemas import (
    assistant as schemas_assistant,
    preset_portability,
    prompt as schemas_prompt,
    rerun as schemas_rerun,
    snippet_portability,
)
from backend.spatial_conditioning import PromptRegion, RegionalPrompts

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "web" / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8")


def _js_const(source: str, name: str) -> str:
    match = re.search(rf"\bconst {re.escape(name)} = ([^;]+);", source)
    assert match is not None, f"missing JS constant {name}"
    return match.group(1).strip()


def _field_meta(model, field_name: str, attr: str):
    for meta in model.model_fields[field_name].metadata:
        if hasattr(meta, attr):
            return getattr(meta, attr)
    raise AssertionError(f"{model.__name__}.{field_name} missing metadata {attr}")


def test_bundle_header_contract_parity():
    src = _read("bundles.js")
    assert _js_const(src, "BUNDLE_MAGIC") == repr(bundle_crypto.MAGIC.decode("ascii"))
    assert int(_js_const(src, "BUNDLE_HEADER_BYTES")) == bundle_crypto.HEADER_SIZE == 56


def test_controlnet_and_regional_prompts_contract_parity():
    cn = _read("controlnet.js")
    rp = _read("regional-prompts.js")
    w, h = controlnet_contract.SIZE
    assert f"=== {w}" in cn and f"=== {h}" in cn
    assert f"steps !== {controlnet_contract.STEPS}" in cn
    assert f"cfg !== {int(controlnet_contract.CFG)}" in cn
    assert "els.steps.value.trim() === '' ? lastDefaults?.steps" in cn
    assert "els.cfg.value.trim() === '' ? lastDefaults?.guidance_scale" in cn
    strength_ge = _field_meta(_strength_holder(), "strength", "ge")
    strength_le = _field_meta(_strength_holder(), "strength", "le")
    assert f"from {strength_ge} to {int(strength_le)}" in cn

    assert f"!== {w}" in rp and f"!== {h}" in rp
    assert f"steps !== {controlnet_contract.STEPS}" in rp
    assert f"cfg !== {int(controlnet_contract.CFG)}" in rp
    max_regions = _field_meta(RegionalPrompts, "regions", "max_length")
    assert max_regions == 3
    prompt_max = _field_meta(PromptRegion, "prompt", "max_length")
    assert f"length > {prompt_max}" in rp
    assert "right - left >= 5 && bottom - top >= 5" in rp


def _strength_holder():
    from pydantic import BaseModel

    class _Holder(BaseModel):
        strength: controlnet_contract.ControlStrength

    return _Holder


def test_mask_crop_and_outpaint_contract_parity():
    rules = _read("refine-rules.js")
    assert _js_const(rules, "MASK_CROP_RULE") == repr(mask_crop.RULE)
    assert int(_js_const(rules, "MASK_CROP_PAD")) == mask_crop.PAD
    assert int(_js_const(rules, "MASK_CROP_TIER")) == mask_crop.TIER

    op = _read("outpaint.js")
    assert int(_js_const(op, "OUTPAINT_GRID")) == outpaint.GRID
    assert int(_js_const(op, "OUTPAINT_BAND_GRID")) == outpaint.BAND_GRID


def test_prompt_and_swap_limits_contract_parity():
    tags = _read("tags.js")
    assert int(_js_const(tags, "TAG_LOOKUP_CAP")) == _field_meta(
        schemas_prompt.TagValidationRequest, "tags", "max_length"
    )

    swap = _read("tag-swap.js")
    assert int(_js_const(swap, "SWAP_MAX_ROWS")) == _field_meta(
        schemas_rerun.SwapTagsRequest, "swaps", "max_length"
    )
    assert int(_js_const(swap, "SWAP_MAX_TEXT")) == _field_meta(
        schemas_rerun.TagSwap, "find", "max_length"
    )
    assert int(_js_const(swap, "SWAP_MAX_TEXT")) == _field_meta(
        schemas_rerun.TagSwap, "replace", "max_length"
    )

    pa = _read("prompt-assistant.js")
    assert int(_js_const(pa, "ASSISTANT_INPUT_LIMIT")) == schemas_assistant.INPUT_MAX_CHARS
    assert int(_js_const(pa, "ASSISTANT_HISTORY_LIMIT")) == _field_meta(
        schemas_assistant.PromptAssistantRequest, "history", "max_length"
    )
    instr_max = _field_meta(schemas_assistant.PromptAssistantRequest, "instruction", "max_length")
    prompt_max = _field_meta(schemas_assistant.PromptAssistantRequest, "prompt", "max_length")
    assert f"> {instr_max}" in pa
    assert f"> {prompt_max}" in pa


def test_portability_limits_contract_parity():
    setups = _read("setup-import.js")
    assert _js_const(setups, "SETUP_FILE_LIMIT") == "8 * 1024 * 1024"
    assert preset_portability.MAX_PORTABLE_BYTES == 8 * 1024 * 1024
    assert _js_const(setups, "SETUP_EXPORT_NAME") == repr(preset_portability.PORTABLE_FILENAME)

    snippets = _read("snippet-import.js")
    assert _js_const(snippets, "SNIPPET_FILE_LIMIT") == "8 * 1024 * 1024"
    assert snippet_portability.MAX_PORTABLE_BYTES == 8 * 1024 * 1024


def test_capability_prose_is_served_from_model_defaults():
    defaults = model_defaults.defaults_for("cagliostrolab/animagine-xl-4.0")
    assert defaults["inpaint_families"] == model_defaults.INPAINT_FAMILIES_SENTENCE
    assert defaults["refine_unavailable"] == model_defaults.REFINE_UNAVAILABLE_SENTENCE
    assert defaults["reference_unavailable"] == model_defaults.REFERENCES_UNAVAILABLE_SENTENCE

    refine_rules = _read("refine-rules.js")
    gallery = _read("gallery.js")
    assert "FLUX.1, SDXL" not in refine_rules
    assert "FLUX.1, SDXL" not in gallery
    assert "FLUX.2 [klein]" not in gallery
    assert "lastDefaults?.inpaint_families" in refine_rules
    assert "lastDefaults?.refine_unavailable" in gallery
    assert "lastDefaults?.reference_unavailable" in gallery
