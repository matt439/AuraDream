"""Targeted mutation-killing tests for `backend.grid`."""
from __future__ import annotations

import hashlib
import json

import pytest

from backend import grid, storage
from backend.detailer import DetailerPlan, DetectorFacts, Region, StoredDetailer, region_mask
from backend.execution import ExecutionSpec
from backend.instruction_edit import (
    KONTEXT_V1,
    UNRESOLVED_SOURCE,
    InstructionEditSource,
    StoredInstructionEdit,
)
from backend.model_defaults import defaults_for
from backend.refine_rules import start_index_for_profile
from backend.schemas import (
    GenerateRequest,
    ImageRecord,
    MaskCropSpec,
    OutpaintSpec,
)
from backend.spatial_conditioning import PromptRegion, RegionalPrompts
from backend.tiled_refine_contract import (
    PREPARATION,
    RECIPE_NAME,
    STRENGTH as TILED_REFINE_STRENGTH,
    StoredTiledRefine,
    TiledRefineSpec,
)

_MODEL_ID = "cagliostrolab/animagine-xl-4.0"
_MASK_A = "a" * 64
_MASK_B = "b" * 64
_OUTPAINT = OutpaintSpec(fill="edge", left=16, top=0, right=0, bottom=0, band=8)
_CROP = MaskCropSpec(rule="bbox16", pad=48, tier=1)


def _record(**overrides) -> ImageRecord:
    base = {
        "id": 10,
        "filename": "img.png",
        "url": "/outputs/img.png",
        "prompt": "a quiet forest",
        "negative_prompt": "blurry",
        "width": 512,
        "height": 512,
        "steps": 28,
        "guidance_scale": 5.0,
        "seed": 42,
        "model_id": _MODEL_ID,
        "duration_ms": 100,
        "created_at": "2026-01-01T00:00:00Z",
    }
    base.update(overrides)
    return ImageRecord(**base)


def _detailer(*, source_id: int = 5) -> tuple[StoredDetailer, str]:
    region = Region(
        id="region-0",
        kind="face",
        box=(16, 24, 56, 80),
        confidence=0.9,
        detector="test-face-v1",
    )
    with region_mask(512, 512, region, 8, 4) as picture:
        mask = storage.mask_hash(picture)
    plan = DetailerPlan(
        source_id=source_id,
        source=InstructionEditSource(filename="src.png", hash="c" * 64, width=512, height=512),
        detectors=[
            DetectorFacts(
                id="test-face-v1",
                runtime="fixture",
                version="1",
                asset_revision="1",
                asset_sha256="d" * 64,
                preprocessing="RGB unchanged",
            )
        ],
        candidates=[region],
        accepted=[region.id],
        masks=[mask],
        padding=8,
        feather=4,
        threshold=0.5,
        nms_iou=0.5,
        base_seed=42,
        recipe={
            "prompt": "a quiet forest",
            "steps": 28,
            "guidance_scale": 5.0,
            "strength": 0.6,
            "model_id": _MODEL_ID,
            "quantization": "fp8",
        },
    )
    return StoredDetailer(plan=plan, pass_index=0), mask


def _stored_tiled_refine(source: int = 1) -> StoredTiledRefine:
    return StoredTiledRefine(
        source=source,
        recipe=RECIPE_NAME,
        root_source=InstructionEditSource(filename="root.png", hash="1" * 64, width=1024, height=1024),
        preparation=PREPARATION,
        prepared_rgb_sha256="2" * 64,
    )


def _regional(prompt: str = "dog") -> RegionalPrompts:
    return RegionalPrompts(
        kind="regional_prompts",
        method="sdxl-attention-v1",
        regions=(PromptRegion(prompt=prompt, left=0, top=0, right=50, bottom=100),),
    )


# L233: mask_key with outpaint set vs mask only vs neither
def test_mask_key_precedence_and_empty_inputs():
    outpaint = "edge:16,0,0,0,8"
    assert grid.mask_key(None, None) is None
    assert grid.mask_key("", "") is None
    assert grid.mask_key("", "", crop="bbox16:32@1") is None
    assert grid.mask_key(_MASK_A, None) == _MASK_A
    assert grid.mask_key(_MASK_A, None, crop="bbox16:32@1") == f"{_MASK_A}+bbox16:32@1"
    assert grid.mask_key(_MASK_A, outpaint) == f"outpaint:{outpaint}"
    assert grid.mask_key(None, outpaint, crop="bbox16:32@1") == f"outpaint:{outpaint}+bbox16:32@1"


# L733: describe omits prompt count for len == 1 and prints it for len > 1
def test_describe_prompt_axis_count_boundary():
    common = {"steps": [8], "guidance_scale": [3.5], "mu": [None]}
    assert (
        grid.describe({"prompt": ["one"], **common}, seeds=1)
        == "1 steps x 1 CFG x 1 mu x 1 seed"
    )
    assert (
        grid.describe({"prompt": ["one", "two"], **common}, seeds=1)
        == "2 prompts x 1 steps x 1 CFG x 1 mu x 1 seed"
    )
    assert (
        grid.describe({"prompt": ["one", "two"], grid.VARIANT: ["a", "b"], **common}, seeds=1)
        == "2 variants x 1 steps x 1 CFG x 1 mu x 1 seed"
    )
    random_text = grid.describe({"prompt": ["one", "two"], **common}, seeds=1, prompt_mode="random")
    assert random_text.startswith("one choice per image x ")
    assert "2 prompts" not in random_text


# L839: duplicate_count collapses refine strengths sharing a schedule start index
def test_duplicate_count_refine_schedule_start_and_plain_cells():
    prof = defaults_for(_MODEL_ID)
    assert start_index_for_profile(28, 0.50, prof) == start_index_for_profile(28, 0.51, prof)
    assert start_index_for_profile(28, 0.50, prof) != start_index_for_profile(28, 0.80, prof)

    def identity(req: GenerateRequest) -> GenerateRequest:
        return req

    # Plain generation (refine is None, strength is None) must not enter the refine branch.
    plain_a = grid.Cell(request=GenerateRequest(prompt="cat", steps=28, guidance_scale=5.0, seed=1), seed=1)
    plain_b = grid.Cell(request=GenerateRequest(prompt="dog", steps=28, guidance_scale=5.0, seed=1), seed=1)
    assert grid.duplicate_count([plain_a, plain_b], identity, model_id=_MODEL_ID) == 0
    assert grid.duplicate_count([plain_a, plain_a], identity, model_id=_MODEL_ID) == 1

    # Same refine source & schedule start index -> duplicate.
    ref_50 = grid.Cell(
        request=GenerateRequest(prompt="cat", steps=28, guidance_scale=5.0, refine=3, strength=0.50, seed=1),
        seed=1,
    )
    ref_51 = grid.Cell(
        request=GenerateRequest(prompt="cat", steps=28, guidance_scale=5.0, refine=3, strength=0.51, seed=1),
        seed=1,
    )
    assert grid.duplicate_count([ref_50, ref_51], identity, model_id=_MODEL_ID) == 1

    # Different schedule start index -> distinct.
    ref_80 = grid.Cell(
        request=GenerateRequest(prompt="cat", steps=28, guidance_scale=5.0, refine=3, strength=0.80, seed=1),
        seed=1,
    )
    assert grid.duplicate_count([ref_50, ref_80], identity, model_id=_MODEL_ID) == 0

    # Same start index but different masks -> distinct.
    mask_a = grid.Cell(
        request=GenerateRequest(
            prompt="cat", steps=28, guidance_scale=5.0, refine=3, strength=0.50, mask=_MASK_A, seed=1
        ),
        seed=1,
    )
    mask_b = grid.Cell(
        request=GenerateRequest(
            prompt="cat", steps=28, guidance_scale=5.0, refine=3, strength=0.51, mask=_MASK_B, seed=1
        ),
        seed=1,
    )
    assert grid.duplicate_count([mask_a, mask_b], identity, model_id=_MODEL_ID) == 0


# L937: cell_from_record lora_scale fallback to 1.0 vs explicit values
def test_cell_from_record_lora_scale_fallback_and_explicit():
    assert grid.cell_from_record(_record(lora="style", lora_scale=None)).request.lora_scale == 1.0
    assert grid.cell_from_record(_record(lora="style", lora_scale=0.7)).request.lora_scale == 0.7
    assert grid.cell_from_record(_record(lora="style", lora_scale=0.0)).request.lora_scale == 0.0


# L945: cell_from_record keeps mask for painted inpaint and drops raw mask for outpaint
def test_cell_from_record_mask_inpaint_vs_outpaint():
    inpaint_rec = _record(refine=5, strength=0.6, mask=_MASK_A, outpaint=None)
    inpaint_cell = grid.cell_from_record(inpaint_rec)
    assert inpaint_cell.request.mask == _MASK_A
    assert inpaint_cell.request.outpaint is None

    outpaint_rec = _record(refine=5, strength=0.6, mask=_MASK_A, outpaint=_OUTPAINT)
    outpaint_cell = grid.cell_from_record(outpaint_rec)
    assert outpaint_cell.request.mask is None
    assert outpaint_cell.request.outpaint is not None
    assert outpaint_cell.request.outpaint.key() == _OUTPAINT.key()

    non_refine_rec = _record(refine=None, strength=None, mask=_MASK_A, outpaint=None)
    assert grid.cell_from_record(non_refine_rec).request.mask is None


# L953: cell_from_record preserves mask_crop only when refine and (mask or outpaint) are set
def test_cell_from_record_mask_crop_preservation():
    inpaint_cell = grid.cell_from_record(_record(refine=5, strength=0.6, mask=_MASK_A, mask_crop=_CROP))
    assert inpaint_cell.request.mask_crop == _CROP

    outpaint_cell = grid.cell_from_record(
        _record(refine=5, strength=0.6, mask=_MASK_A, outpaint=_OUTPAINT, mask_crop=_CROP)
    )
    assert outpaint_cell.request.mask_crop == _CROP

    outpaint_no_mask_rec = _record(
        refine=5, strength=0.6, mask=_MASK_A, outpaint=_OUTPAINT, mask_crop=_CROP
    ).model_copy(update={"mask": None})
    assert grid.cell_from_record(outpaint_no_mask_rec).request.mask_crop == _CROP

    plain_refine_rec = _record(refine=5, strength=0.6, mask=None, outpaint=None).model_copy(
        update={"mask_crop": _CROP}
    )
    assert grid.cell_from_record(plain_refine_rec).request.mask_crop is None

    non_refine_rec = _record(refine=None, strength=None, mask=_MASK_A).model_copy(
        update={"mask_crop": _CROP}
    )
    assert grid.cell_from_record(non_refine_rec).request.mask_crop is None


# L973: cell_from_record clears detailer when refine or mask changes and preserves when unchanged
def test_cell_from_record_detailer_reset_rules():
    detailer, mask = _detailer(source_id=5)
    other_detailer, other_mask = _detailer(source_id=6)
    rec = _record(refine=5, strength=0.6, mask=mask, detailer=detailer)

    assert grid.cell_from_record(rec).request.detailer == detailer
    assert grid.cell_from_record(rec, refine=6).request.detailer is None
    assert grid.cell_from_record(rec, mask=_MASK_B).request.detailer is None
    # Explicit detailer override bypasses the auto-reset even when refine changes.
    assert (
        grid.cell_from_record(rec, refine=6, mask=other_mask, detailer=other_detailer).request.detailer
        == other_detailer
    )


# L978: cell_from_record handles resolved edit, unresolved edit refusal, and non-edit records
def test_cell_from_record_edit_and_non_edit():
    non_edit = _record(edit=None)
    assert grid.cell_from_record(non_edit).request.edit is None

    proof = InstructionEditSource(filename="source.png", hash="e" * 64, width=1024, height=1024)
    resolved = StoredInstructionEdit(source=17, recipe="kontext-v1", edit_source=proof)
    resolved_rec = _record(
        width=512, height=512, negative_prompt="", model_id=KONTEXT_V1.model_id, edit=resolved
    )
    assert grid.cell_from_record(resolved_rec).request.edit == resolved

    unresolved = StoredInstructionEdit(source=None, recipe="kontext-v1", edit_source=proof)
    unresolved_rec = _record(
        width=512, height=512, negative_prompt="", model_id=KONTEXT_V1.model_id, edit=unresolved
    )
    with pytest.raises(ValueError, match=UNRESOLVED_SOURCE):
        grid.cell_from_record(unresolved_rec)


# L988: cell_from_record clears true_cfg on tiled_refine / spatial_conditioning when negative_prompt changes
def test_cell_from_record_clears_true_cfg_on_recipe_negative_change():
    tiled_rec = _record(
        width=2048,
        height=2048,
        steps=28,
        guidance_scale=5.0,
        quantization="fp8",
        negative_prompt="blurry",
        true_cfg=5.0,
        tiled_refine=_stored_tiled_refine(),
    )
    assert grid.cell_from_record(tiled_rec).request.true_cfg == 5.0
    assert grid.cell_from_record(tiled_rec, negative_prompt="").request.true_cfg is None
    assert grid.cell_from_record(tiled_rec, negative_prompt="noisy").request.true_cfg is None
    assert grid.cell_from_record(tiled_rec, negative_prompt="noisy", true_cfg=5.0).request.true_cfg == 5.0

    spatial_rec = _record(
        width=1024,
        height=1024,
        steps=28,
        guidance_scale=5.0,
        quantization="fp8",
        negative_prompt="blurry",
        true_cfg=5.0,
        spatial_conditioning=_regional(),
    )
    assert grid.cell_from_record(spatial_rec).request.true_cfg == 5.0
    assert grid.cell_from_record(spatial_rec, negative_prompt="").request.true_cfg is None
    assert grid.cell_from_record(spatial_rec, negative_prompt="noisy").request.true_cfg is None
    assert grid.cell_from_record(spatial_rec, negative_prompt="noisy", true_cfg=5.0).request.true_cfg == 5.0


# L997: cell_from_record preserves truthy variables and normalizes {} to None
def test_cell_from_record_variables_normalization():
    assert grid.cell_from_record(_record(variables={"size": "big"})).variables == {"size": "big"}
    assert grid.cell_from_record(_record(variables={})).variables is None
    assert grid.cell_from_record(_record(variables={"size": "big"}), variables={}).variables is None
    assert (
        grid.cell_from_record(_record(variables={"size": "big"}), variables={"size": "small"}).variables
        == {"size": "small"}
    )


# L1032: progress_steps for plain generation vs batched refine and batched tiled_refine
def test_progress_steps_batched_refine_and_tiled_refine():
    plain = GenerateRequest(prompt="cat", width=512, height=512, steps=20, guidance_scale=5.0, num_images=3)
    assert grid.progress_steps(plain) == grid.denoised_steps(plain)

    refine = GenerateRequest(
        prompt="cat", width=512, height=512, steps=20, guidance_scale=5.0, refine=1, strength=0.5, num_images=3
    )
    assert grid.progress_steps(refine) == grid.denoised_steps(refine) * 3

    tiled = GenerateRequest(
        prompt="cat",
        width=2048,
        height=2048,
        steps=28,
        guidance_scale=5.0,
        strength=TILED_REFINE_STRENGTH,
        tiled_refine=TiledRefineSpec(source=1, recipe=RECIPE_NAME),
        seed=1,
    ).model_copy(update={"num_images": 3})
    assert grid.progress_steps(tiled) == grid.denoised_steps(tiled) * 3


# L1069: run_id distinguishes non-None execution recipes and strips recipe on 16-element keys
def test_run_id_execution_and_16_element_recipe_stripping():
    base_req = GenerateRequest(
        prompt="cat", width=1024, height=1024, steps=28, guidance_scale=5.0, seed=1
    )
    exec_req = base_req.model_copy(update={"execution": ExecutionSpec(step_cache="fbc-005-v1")})
    base_id = grid.run_id([grid.Cell(request=base_req, seed=1)], _MODEL_ID, "fp8")
    exec_id = grid.run_id([grid.Cell(request=exec_req, seed=1)], _MODEL_ID, "fp8")
    assert base_id != exec_id

    spatial_a = grid.Cell(
        request=GenerateRequest(
            prompt="cat",
            width=1024,
            height=1024,
            steps=28,
            guidance_scale=5.0,
            spatial_conditioning=_regional("dog"),
            seed=1,
        ),
        seed=1,
    )
    spatial_b = grid.Cell(
        request=GenerateRequest(
            prompt="cat",
            width=1024,
            height=1024,
            steps=28,
            guidance_scale=5.0,
            spatial_conditioning=_regional("bird"),
            seed=1,
        ),
        seed=1,
    )
    key_a = grid.cell_key(spatial_a)
    assert len(key_a) == 16
    spatial_id_a = grid.run_id([spatial_a], _MODEL_ID, "fp8")
    spatial_id_b = grid.run_id([spatial_b], _MODEL_ID, "fp8")
    assert spatial_id_a != base_id
    assert spatial_id_a != spatial_id_b

    expected_definition = {
        "model": _MODEL_ID,
        "quant": "fp8",
        "size": [1024, 1024],
        "batch": 1,
        "cells": [
            json.dumps(
                {
                    "cell": ["cat", None, 28, 5.0, None, 1],
                    "spatial_conditioning": key_a[-3],
                }
            )
        ],
    }
    expected_id = hashlib.sha1(json.dumps(expected_definition, sort_keys=True).encode()).hexdigest()[:12]
    assert spatial_id_a == expected_id

    tiled_cell = grid.Cell(
        request=GenerateRequest(
            prompt="cat",
            width=2048,
            height=2048,
            steps=28,
            guidance_scale=5.0,
            strength=TILED_REFINE_STRENGTH,
            tiled_refine=_stored_tiled_refine(source=1),
            seed=1,
        ),
        seed=1,
    )
    tiled_key = grid.cell_key(tiled_cell)
    assert len(tiled_key) == 16
    tiled_expected = {
        "model": _MODEL_ID,
        "quant": "fp8",
        "size": [2048, 2048],
        "batch": 1,
        "cells": [
            json.dumps(
                {
                    "cell": ["cat", None, 28, 5.0, None, 1],
                    "tiled_refine": tiled_key[-3],
                }
            )
        ],
    }
    tiled_expected_id = hashlib.sha1(json.dumps(tiled_expected, sort_keys=True).encode()).hexdigest()[:12]
    assert grid.run_id([tiled_cell], _MODEL_ID, "fp8") == tiled_expected_id
