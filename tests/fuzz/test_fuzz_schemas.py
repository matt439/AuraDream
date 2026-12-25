"""Deterministic fuzz tests for backend.schemas.{generate,outpaint,rerun}.

No GPU, network, Hub, or user gallery access; fixed seeds only.
"""
from __future__ import annotations

import dataclasses
import math
import random
from typing import Any

import pytest
from pydantic import ValidationError

from backend import outpaint as outpaint_rules
from backend import refine as refine_rules
from backend import sizes
from backend import tiled_refine_contract as tiled
from backend.execution import ExecutionSpec
from backend.instruction_edit import InstructionEditSource, StoredInstructionEdit
from backend.schemas import generate as gen_mod
from backend.schemas.generate import (
    PROMPT_AXIS_LIMIT,
    GenerateRequest,
    GenerateSubmission,
    GridRequest,
    InstructionEditSubmission,
    PngPanelSampling,
    PngSettingsRequest,
    ThenRefine,
    default_strength,
    effective_true_cfg,
    error_detail,
    format_error_items,
)
from backend.schemas.mask_crop import MaskCropSpec
from backend.schemas.outpaint import Outpaint, OutpaintSpec
from backend.schemas.rerun import (
    FinishRunRequest,
    MoreSeedsRequest,
    RefineBatchRequest,
    RerenderRequest,
    SwapTagsRequest,
    TagSwap,
)
from backend.seeds import MAX_BATCH, MAX_GRID_SEEDS, MAX_RUNS, MAX_SEED
from backend.spatial_conditioning import PromptRegion, RegionalPrompts

_MODELS = (
    "black-forest-labs/FLUX.1-Krea-dev",
    "cagliostrolab/animagine-xl-4.0",
    "krea/Krea-2-Turbo",
    "Tongyi-MAI/Z-Image-Turbo",
    "WAI-NSFW-illustrious-SDXL-v17",
    "unknown/custom-model",
)
_ANCHORS = (
    "center", "top", "bottom", "left", "right",
    "top-left", "top-right", "bottom-left", "bottom-right",
)
_ALL_SCHEMAS = (
    GenerateRequest,
    GenerateSubmission,
    GridRequest,
    InstructionEditSubmission,
    PngPanelSampling,
    PngSettingsRequest,
    ThenRefine,
    OutpaintSpec,
    Outpaint,
    RerenderRequest,
    TagSwap,
    SwapTagsRequest,
    RefineBatchRequest,
    MoreSeedsRequest,
    FinishRunRequest,
)


def _rand_hex(rng: random.Random, length: int) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(length))


def _rand_fill(rng: random.Random) -> str:
    first = rng.choice("abcdefghijklmnopqrstuvwxyz0123456789")
    rest_len = rng.randint(0, 31)
    rest = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789-") for _ in range(rest_len))
    return first + rest


def _rand_prompt(rng: random.Random) -> str:
    choices = (
        "a cat",
        " ",
        "x" * 4000,
        "tag1, tag2, tag3",
        "bad\x00prompt",
        "line1\nline2\r\n",
        "漢字テスト",
        "🎨🌈✨",
        "(masterpiece:1.2), [blurry]",
        "a\u202eb",
        "\t\x01\x1f\x7f",
        "\u0085\u200b\ufeff",
    )
    return rng.choice(choices)


def _assert_clean_validation_error(exc: Exception) -> None:
    assert isinstance(exc, (ValidationError, ValueError)), f"Unexpected exception: {type(exc).__name__}: {exc}"
    msg = error_detail(exc)
    assert isinstance(msg, str)


def test_fuzz_generate_request_applied_idempotency(monkeypatch: pytest.MonkeyPatch) -> None:
    """applied(applied(x)) == applied(x) across 300 randomized valid requests and capability matrices."""
    rng = random.Random(20261225)
    base_settings = gen_mod.settings
    # Avoid a cold `import diffusers` inside default_inpaint_strength() for non-FLUX profiles.
    monkeypatch.setattr(gen_mod, "default_inpaint_strength", lambda: 0.75)

    for case_idx in range(300):
        model_id = rng.choice(_MODELS)
        monkeypatch.setattr(gen_mod, "settings", dataclasses.replace(base_settings, model_id=model_id))

        is_refine = rng.random() < 0.55
        refine_id = rng.randint(1, 10_000) if is_refine else None
        mask: str | None = None
        stamped_mask: str | None = None
        outpaint: Outpaint | None = None
        mask_crop: MaskCropSpec | None = None
        upscaler: str | None = None
        crop_anchor = "center"

        if is_refine:
            mode = rng.choice(("plain", "plain", "mask", "outpaint", "stamped_outpaint"))
            if mode == "mask":
                mask = _rand_hex(rng, 64)
            elif mode in ("outpaint", "stamped_outpaint"):
                pads = [rng.choice((0, 16, 32, 64, 128)) for _ in range(4)]
                if not any(pads):
                    pads[rng.randint(0, 3)] = 16
                outpaint = Outpaint(
                    fill=_rand_fill(rng) if rng.random() < 0.3 else outpaint_rules.FILL,
                    left=pads[0],
                    top=pads[1],
                    right=pads[2],
                    bottom=pads[3],
                    band=rng.choice((0, 8, 16, 32, 64, 256)),
                )
                if mode == "stamped_outpaint":
                    stamped_mask = _rand_hex(rng, 64)
            else:
                crop_anchor = rng.choice(_ANCHORS)
                if rng.random() < 0.35:
                    upscaler = refine_rules.ANIME6B

            if (mask is not None or outpaint is not None) and rng.random() < 0.5:
                mask_crop = MaskCropSpec(pad=rng.choice((0, 16, 32, 64, 256)))

        max_side = base_settings.refine_max_side if is_refine else base_settings.max_side
        w = rng.randrange(256, max_side + 1, 16)
        h = rng.randrange(256, max_side + 1, 16)

        kwargs: dict[str, Any] = {
            "prompt": _rand_prompt(rng),
            "negative_prompt": rng.choice((None, "", "bad", "ugly, blurry", "neg\x00term")),
            "width": w,
            "height": h,
            "steps": rng.choice((None, 1, 8, 28, 100)),
            "guidance_scale": rng.choice((None, -0.0, 0.0, 0.5, 1.0, 3.5, 5.0, 20.0)),
            "true_cfg": rng.choice((None, 1.0, 1.5, 4.0, 20.0)),
            "reference": [rng.randint(1, 50) for _ in range(rng.randint(0, 4))],
            "lora": rng.choice((None, "", "   ", "style.safetensors", "foo_bar.pt", "a.b-c.safetensors")),
            "lora_scale": rng.choice((-0.0, 0.0, 0.5, 1.0, 1.5, 2.0)),
            "refine": refine_id,
            "strength": rng.choice((None, 1e-6, 0.01, 0.1, 0.35, 0.5, 0.95, 1.0)),
            "crop_anchor": crop_anchor,
            "upscaler": upscaler,
            "mask": mask,
            "outpaint": outpaint,
            "mask_crop": mask_crop,
            "execution": rng.choice((None, ExecutionSpec())),
            "seed": rng.choice((None, 0, 1, 42, 2**53 - 1, MAX_SEED)),
            "num_images": rng.randint(1, MAX_BATCH),
            "runs": rng.randint(1, MAX_RUNS),
        }
        if rng.random() < 0.8:
            kwargs["mu"] = rng.choice((None, -0.0, 0.0, 1.15, 10.0))

        req = GenerateRequest.model_validate(kwargs)
        if stamped_mask is not None:
            req = req.model_copy(update={"mask": stamped_mask})

        caps = {
            "negative_prompt_supported": rng.choice((True, False)),
            "cfg_threshold": rng.choice((0.0, 1.0, 1.5, 5.0, 20.0)),
            "mu_supported": rng.choice((True, False)),
            "true_cfg_supported": rng.choice((True, False)),
            "reference_supported": rng.choice((True, False)),
            "lora_supported": rng.choice((True, False)),
            "refine_supported": rng.choice((True, False)),
            "inpaint_supported": rng.choice((True, False)),
            "instruction_edit_supported": rng.choice((True, False)),
        }

        a1 = req.applied(**caps)
        a2 = a1.applied(**caps)
        assert a1 == a2, f"case {case_idx} ({model_id}) non-idempotent: {a1!r} != {a2!r}"
        assert a1.model_dump() == a2.model_dump(), f"case {case_idx} dump mismatch"

        # Normalized invariants on the output of applied().
        assert a1.negative_prompt != ""
        assert (a1.true_cfg is None) == (a1.negative_prompt is None)
        assert a1.execution is None
        if not caps["mu_supported"]:
            assert a1.mu is None
        if a1.lora is None:
            assert a1.lora_scale == 1.0
        if a1.refine is None:
            assert a1.mask is None
            assert a1.outpaint is None
            assert a1.mask_crop is None
            assert a1.upscaler is None
            assert a1.crop_anchor == "center"
            assert a1.strength == default_strength()
        else:
            if caps["reference_supported"]:
                assert a1.reference == []
            if a1.mask is None and a1.outpaint is None:
                assert a1.mask_crop is None
            if a1.mask is not None or a1.outpaint is not None:
                assert a1.upscaler is None
                assert a1.crop_anchor == "center"


def test_fuzz_applied_special_workflows_idempotency() -> None:
    """applied() stays idempotent for instruction edits, tiled refine, spatial conditioning, and submissions."""
    rng = random.Random(20261226)

    # Instruction edit (bound)
    edit_src = InstructionEditSource(filename="source.png", hash="a" * 64, width=512, height=512)
    stored_edit = StoredInstructionEdit(source=1, recipe="kontext-v1", edit_source=edit_src)
    for neg in (None, ""):
        req = GenerateRequest(prompt="make it blue", width=512, height=512, edit=stored_edit, negative_prompt=neg)
        a1 = req.applied(negative_prompt_supported=False, cfg_threshold=1.0, instruction_edit_supported=True)
        a2 = a1.applied(negative_prompt_supported=False, cfg_threshold=1.0, instruction_edit_supported=True)
        assert a1 == a2
        assert a1.negative_prompt is None
        with pytest.raises(ValueError):
            req.applied(negative_prompt_supported=False, cfg_threshold=1.0, instruction_edit_supported=False)

    # Unbound instruction edit cannot pass applied()
    unbound = GenerateRequest(prompt="make it blue", width=512, height=512, edit={"source": 1, "recipe": "kontext-v1"})
    with pytest.raises(ValueError):
        unbound.applied(negative_prompt_supported=False, cfg_threshold=1.0, instruction_edit_supported=True)

    # Tiled refine (bound)
    tiled_src = InstructionEditSource(filename="root.png", hash="b" * 64, width=1024, height=1024)
    stored_tiled = tiled.StoredTiledRefine(
        source=1,
        recipe=tiled.RECIPE_NAME,
        root_source=tiled_src,
        preparation=tiled.PREPARATION,
        prepared_rgb_sha256="c" * 64,
    )
    for neg in (None, "", "blurry"):
        req = GenerateRequest(
            prompt="sharpen",
            negative_prompt=neg,
            width=2048,
            height=2048,
            steps=28,
            guidance_scale=5.0,
            strength=0.35,
            tiled_refine=stored_tiled,
        )
        a1 = req.applied(negative_prompt_supported=rng.choice((True, False)), cfg_threshold=rng.choice((0.0, 10.0)))
        a2 = a1.applied(negative_prompt_supported=True, cfg_threshold=1.0)
        assert a1 == a2
        assert a1.negative_prompt == (neg or None)
        assert a1.true_cfg == (tiled.GUIDANCE_SCALE if neg else None)

    # Spatial conditioning (regional prompts)
    rp = RegionalPrompts(
        kind="regional_prompts",
        method="sdxl-attention-v1",
        regions=(PromptRegion(prompt="red cat", left=0, top=0, right=50, bottom=100),),
    )
    for neg in (None, "", "bad"):
        for true_cfg in (None, 5.0) if neg == "bad" else (None,):
            req = GenerateRequest(
                prompt="scene",
                negative_prompt=neg,
                width=1024,
                height=1024,
                steps=28,
                guidance_scale=5.0,
                true_cfg=true_cfg,
                mu=None,
                spatial_conditioning=rp,
            )
            caps = {
                "negative_prompt_supported": rng.choice((True, False)),
                "cfg_threshold": rng.choice((0.0, 1.0, 6.0)),
                "true_cfg_supported": rng.choice((True, False)),
            }
            a1 = req.applied(**caps)
            a2 = a1.applied(**caps)
            assert a1 == a2

    # GenerateSubmission with step_cache in model_fields_set refuses direct applied()
    sub = GenerateSubmission(prompt="a", step_cache=None)
    with pytest.raises(ValueError, match="step cache"):
        sub.applied(negative_prompt_supported=True, cfg_threshold=1.0)
    # Consuming via base() produces a normalizable GenerateRequest
    base = sub.base()
    assert base.applied(negative_prompt_supported=True, cfg_threshold=1.0).prompt == "a"


def test_fuzz_numeric_boundaries_and_nonfinite() -> None:
    """NaN, +/-Infinity, negative/zero/huge numbers are cleanly rejected with ValidationError/ValueError."""
    nonfinite = (float("nan"), float("inf"), float("-inf"))

    # GenerateRequest float/int fields with non-finite values
    for val in nonfinite:
        for field in ("width", "height", "steps", "guidance_scale", "true_cfg", "mu", "lora_scale", "strength", "refine", "seed", "num_images", "runs"):
            with pytest.raises((ValidationError, ValueError)) as exc_info:
                GenerateRequest.model_validate({"prompt": "a", field: val})
            _assert_clean_validation_error(exc_info.value)

    # Numeric boundary rejections on GenerateRequest
    bad_generate: list[dict[str, Any]] = [
        {"prompt": "a", "width": 0},
        {"prompt": "a", "width": -256},
        {"prompt": "a", "width": 255},
        {"prompt": "a", "width": 257},
        {"prompt": "a", "width": 3184},
        {"prompt": "a", "width": 10**50},
        {"prompt": "a", "height": 240},
        {"prompt": "a", "height": 258},
        {"prompt": "a", "refine": 1, "width": 4464},
        {"prompt": "a", "steps": 0},
        {"prompt": "a", "steps": -1},
        {"prompt": "a", "steps": 101},
        {"prompt": "a", "guidance_scale": -0.001},
        {"prompt": "a", "guidance_scale": 20.001},
        {"prompt": "a", "true_cfg": 0.0},
        {"prompt": "a", "true_cfg": 0.999},
        {"prompt": "a", "true_cfg": 20.001},
        {"prompt": "a", "mu": -0.001},
        {"prompt": "a", "mu": 10.001},
        {"prompt": "a", "lora_scale": -0.001},
        {"prompt": "a", "lora_scale": 2.001},
        {"prompt": "a", "strength": 0.0},
        {"prompt": "a", "strength": -0.0},
        {"prompt": "a", "strength": -0.5},
        {"prompt": "a", "strength": 1.0001},
        {"prompt": "a", "refine": 0},
        {"prompt": "a", "refine": -1},
        {"prompt": "a", "seed": -1},
        {"prompt": "a", "seed": MAX_SEED + 1},
        {"prompt": "a", "seed": 10**100},
        {"prompt": "a", "num_images": 0},
        {"prompt": "a", "num_images": MAX_BATCH + 1},
        {"prompt": "a", "runs": 0},
        {"prompt": "a", "runs": MAX_RUNS + 1},
        {"prompt": "a", "reference": [0]},
        {"prompt": "a", "reference": [-1]},
        {"prompt": "a", "reference": [1, 2, 3, 4, 5]},
    ]
    for payload in bad_generate:
        with pytest.raises((ValidationError, ValueError)) as exc_info:
            GenerateRequest.model_validate(payload)
        _assert_clean_validation_error(exc_info.value)

    # Subnormal positive strengths are valid fractions in (0, 1]
    assert GenerateRequest(prompt="a", strength=5e-324).strength == 5e-324
    assert GenerateRequest(prompt="a", seed=MAX_SEED).seed == MAX_SEED
    assert GenerateRequest(prompt="a", seed=0).seed == 0

    # GridRequest, ThenRefine, RefineBatchRequest, MoreSeedsRequest, RerenderRequest
    for val in (*nonfinite, -1, 0, 7 * 24 * 60 + 0.001):
        with pytest.raises((ValidationError, ValueError)) as exc_info:
            GridRequest.model_validate({"prompt": "a", "budget_minutes": val})
        _assert_clean_validation_error(exc_info.value)

    with pytest.raises(ValidationError):
        GridRequest(prompt="a", seeds=0)
    with pytest.raises(ValidationError):
        GridRequest(prompt="a", seeds=MAX_GRID_SEEDS + 1)
    with pytest.raises(ValidationError):
        GridRequest(prompt="a", prompt_axis="x" * (PROMPT_AXIS_LIMIT + 1))
    assert len(GridRequest(prompt="a", prompt_axis="x" * PROMPT_AXIS_LIMIT).prompt_axis) == PROMPT_AXIS_LIMIT
    for bad_expected in (-1, True, False, 1.0, "1"):
        with pytest.raises(ValidationError):
            GridRequest.model_validate({"prompt": "a", "expected_images": bad_expected})

    for val in (*nonfinite, 0.999, 2.001):
        with pytest.raises(ValidationError):
            ThenRefine.model_validate({"scale": val})
        with pytest.raises(ValidationError):
            RefineBatchRequest.model_validate({"scale": val})
    for val in (*nonfinite, -0.0, 0.0, -0.1, 1.01):
        with pytest.raises(ValidationError):
            ThenRefine.model_validate({"strength": val})
        with pytest.raises(ValidationError):
            RefineBatchRequest.model_validate({"strength": val})
    for bad_ver in (0, 3, 5, -1):
        with pytest.raises(ValidationError):
            RefineBatchRequest.model_validate({"versions": bad_ver})

    for val in (*nonfinite, -1, 0, 1.5000000000000002):
        with pytest.raises(ValidationError):
            RerenderRequest.model_validate({"ids": [1], "tier": val})
    for tier in sizes.TIERS:
        assert RerenderRequest(ids=[1], tier=tier).tier == tier
    with pytest.raises(ValidationError):
        RerenderRequest(ids=None, tier=1)
    with pytest.raises(ValidationError):
        RerenderRequest(ids=[1], width=1024)
    with pytest.raises(ValidationError):
        RerenderRequest(ids=[1], width=1024, height=1024, tier=1)

    with pytest.raises(ValidationError):
        MoreSeedsRequest(run="r1", ids=[1])
    with pytest.raises(ValidationError):
        MoreSeedsRequest(run="r1", search="cat")
    with pytest.raises(ValidationError):
        MoreSeedsRequest(expected=list(range(1, 1026)))
    assert MoreSeedsRequest(run="r1", search="   ").run == "r1"

    # Strict InstructionEditSubmission refuses bools, floats for ints, extras, blank prompt, nonfinite
    for payload in (
        {"source": True, "recipe": "kontext-v1", "prompt": "a", "width": 512, "height": 512},
        {"source": 1, "recipe": "kontext-v1", "prompt": "a", "width": 512.0, "height": 512},
        {"source": 1, "recipe": "kontext-v1", "prompt": "   ", "width": 512, "height": 512},
        {"source": 1, "recipe": "kontext-v1", "prompt": "a", "width": 512, "height": 512, "extra": 1},
        {"source": 1, "recipe": "kontext-v1", "prompt": "a", "width": 512, "height": 512, "guidance_scale": float("nan")},
        {"source": 1, "recipe": "kontext-v1", "prompt": "a", "width": 512, "height": 512, "guidance_scale": float("inf")},
        {"source": 2**63, "recipe": "kontext-v1", "prompt": "a", "width": 512, "height": 512},
    ):
        with pytest.raises(ValidationError) as exc_info:
            InstructionEditSubmission.model_validate(payload)
        _assert_clean_validation_error(exc_info.value)

    # Raw JSON non-finite tokens
    for raw in (
        '{"prompt":"a","guidance_scale":NaN}',
        '{"prompt":"a","guidance_scale":Infinity}',
        '{"prompt":"a","guidance_scale":-Infinity}',
        '{"prompt":"a","strength":NaN}',
        '{"prompt":"a","strength":Infinity}',
        '{"prompt":"a","mu":-Infinity}',
        '{"prompt":"a","true_cfg":Infinity}',
        '{"prompt":"a","lora_scale":NaN}',
        '{"prompt":"a","width":1e309}',
        '{"prompt":"a","seed":1e309}',
        '{"prompt":"a","outpaint":{"left":16,"band":1e309}}',
    ):
        with pytest.raises(ValidationError) as exc_info:
            GenerateRequest.model_validate_json(raw)
        _assert_clean_validation_error(exc_info.value)


def test_fuzz_outpaint_spec_key_stability_and_invariants() -> None:
    """OutpaintSpec.key() round-trips cleanly across 250 randomized specs and refuses invalid inputs."""
    rng = random.Random(20261227)

    for _ in range(250):
        fill = _rand_fill(rng)
        left, top, right, bottom = (rng.randrange(0, 10_000, 16) for _ in range(4))
        band = rng.randrange(0, 1025, 8)
        spec = OutpaintSpec(fill=fill, left=left, top=top, right=right, bottom=bottom, band=band)
        key = spec.key()
        parsed = OutpaintSpec.parse_key(key)
        assert parsed == spec
        assert parsed.key() == key
        assert hash(parsed) == hash(spec)
        assert spec.sides() == f"+{left}/+{top}/+{right}/+{bottom}"
        expected_wellformed = bool(left or top or right or bottom) and band <= outpaint_rules.MAX_BAND
        assert spec.wellformed() is expected_wellformed

    # Invalid fill names
    for bad_fill in ("", "-edge", "Edge", "a_b", "a/b", "../x", "a" * 33, "edge-box3-r16\n", "edge\x00"):
        with pytest.raises(ValidationError):
            Outpaint(left=16, fill=bad_fill)

    # Invalid padding / band combinations
    with pytest.raises(ValidationError):
        Outpaint(left=0, top=0, right=0, bottom=0, band=32)
    with pytest.raises(ValidationError):
        Outpaint(left=16, band=outpaint_rules.MAX_BAND + 8)
    for bad_pad in (-16, 1, 8, 15, 17, 31):
        with pytest.raises(ValidationError):
            OutpaintSpec(fill=outpaint_rules.FILL, left=bad_pad, top=0, right=0, bottom=0, band=0)
    for bad_band in (-8, 1, 4, 7, 9, 12, 15):
        with pytest.raises(ValidationError):
            OutpaintSpec(fill=outpaint_rules.FILL, left=16, top=0, right=0, bottom=0, band=bad_band)

    # Invalid key strings
    for bad_key in (
        "",
        "edge-box3-r16:16,0,0@32",
        "edge-box3-r16:16,0,0,0",
        "edge-box3-r16:16,0,0,0@32\n",
        "edge-box3-r16:16,0,0,0@32 ",
        "edge-box3-r16:17,0,0,0@32",
        "edge-box3-r16:16,0,0,0@12",
        "edge-box3-r16:-16,0,0,0@32",
        None,
        b"edge-box3-r16:16,0,0,0@32",
    ):
        with pytest.raises(ValueError):
            OutpaintSpec.parse_key(bad_key)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "text",
    [
        "edge-box3-r16:\u0661\u0666,0,0,0@32",  # Arabic-Indic 16
        "edge-box3-r16:\u0967\u096c,0,0,0@32",  # Devanagari 16
        "edge-box3-r16:\uff11\uff16,0,0,0@32",  # Fullwidth 16
    ],
)
def test_xfail_outpaint_parse_key_accepts_noncanonical_unicode_digits(text: str) -> None:
    with pytest.raises(ValueError):
        OutpaintSpec.parse_key(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("edge-box3-r16:0016,0,0,0@32", "edge-box3-r16:16,0,0,0@32"),
        ("edge-box3-r16:16,00,0,0@32", "edge-box3-r16:16,0,0,0@32"),
        ("edge-box3-r16:16,0,0,0@032", "edge-box3-r16:16,0,0,0@32"),
    ],
)
def test_xfail_outpaint_parse_key_accepts_leading_zeros(text: str, expected: str) -> None:
    # Leading-zero ASCII keys are intentionally accepted for backwards compatibility
    # (see test_outpaint_storage.py) and canonicalize via .key().
    assert OutpaintSpec.parse_key(text).key() == expected


def test_xfail_outpaint_spec_7digit_key_fails_parse_key() -> None:
    spec = OutpaintSpec(fill=outpaint_rules.FILL, left=1_000_000, top=0, right=0, bottom=0, band=32)
    assert OutpaintSpec.parse_key(spec.key()) == spec


def test_fuzz_outpaint_and_mask_combinations_on_generate_request() -> None:
    """Mutually exclusive refine/mask/outpaint/upscaler/anchor/mask_crop combos are cleanly refused."""
    bad_combos: list[dict[str, Any]] = [
        {"prompt": "a", "mask": "0" * 64},
        {"prompt": "a", "outpaint": {"left": 16}},
        {"prompt": "a", "refine": 1, "outpaint": {"left": 16}, "mask": "0" * 64},
        {"prompt": "a", "refine": 1, "outpaint": {"left": 16}, "upscaler": refine_rules.ANIME6B},
        {"prompt": "a", "refine": 1, "mask": "0" * 64, "upscaler": refine_rules.ANIME6B},
        {"prompt": "a", "upscaler": refine_rules.ANIME6B},
        {"prompt": "a", "refine": 1, "outpaint": {"left": 16}, "crop_anchor": "top"},
        {"prompt": "a", "refine": 1, "mask": "0" * 64, "crop_anchor": "left"},
        {"prompt": "a", "crop_anchor": "bottom"},
        {"prompt": "a", "mask_crop": {"pad": 32}},
        {"prompt": "a", "refine": 1, "mask_crop": {"pad": 32}},
        {"prompt": "a", "refine": 1, "mask": "0" * 64 + "\n"},
        {"prompt": "a", "refine": 1, "mask": "G" * 64},
        {"prompt": "a", "refine": 1, "mask": "0" * 63},
    ]
    for payload in bad_combos:
        with pytest.raises(ValidationError) as exc_info:
            GenerateRequest.model_validate(payload)
        _assert_clean_validation_error(exc_info.value)


def test_fuzz_strict_json_control_chars_and_huge_strings() -> None:
    """Malformed JSON, huge strings, control chars, traversal LoRAs, and PNG chunk bounds fail cleanly."""
    bad_jsons = (
        "",
        " ",
        "{",
        "}",
        "null",
        "[]",
        "123",
        '{"prompt": "a"',
        '{"prompt": "a",}',
        '{"prompt": null}',
        '{"prompt": 123}',
        '{"prompt": ""}',
        '{"prompt": "' + "a" * 20_000 + '"}',
        '{"prompt": "a", "reference": ' + "[" * 150 + "]" * 150 + "}",
    )
    for raw in bad_jsons:
        for cls in (GenerateRequest, GenerateSubmission, GridRequest):
            with pytest.raises(ValidationError) as exc_info:
                cls.model_validate_json(raw)
            _assert_clean_validation_error(exc_info.value)

    # Control characters round-trip without crashing Pydantic/JSON serialization
    for text in ("a\x00b", "\x01\x1f\x7f\x80\x9f", "\u202eabc\u202c", "\u200b\ufeff"):
        req = GenerateRequest(prompt=text, negative_prompt=text)
        assert isinstance(req.model_dump_json(), str)

    # Unpaired UTF-16 surrogates are cleanly rejected by Pydantic
    for text in ("\ud800", "a\udfffb"):
        with pytest.raises(ValidationError) as exc_info:
            GenerateRequest(prompt=text, negative_prompt=text)
        _assert_clean_validation_error(exc_info.value)

    # Path traversal and invalid LoRA names
    for bad_lora in ("../etc/passwd", "sub/a.safetensors", "sub\\a.safetensors", "C:key.safetensors", ".", "..", "  ..  "):
        with pytest.raises(ValidationError):
            GenerateRequest(prompt="a", lora=bad_lora)

    # PngSettingsRequest keyword and count boundaries
    assert len(PngSettingsRequest(chunks={f"k{i}": "v" for i in range(64)}).chunks) == 64
    assert PngSettingsRequest(chunks={"k" * 79: "v"}).chunks
    for bad_png in (
        {"chunks": {"": "v"}},
        {"chunks": {"k" * 80: "v"}},
        {"chunks": {f"k{i}": "v" for i in range(65)}},
        {"name": "", "chunks": {}},
        {"name": "x" * 256, "chunks": {}},
    ):
        with pytest.raises(ValidationError):
            PngSettingsRequest.model_validate(bad_png)

    # FinishRunRequest hex pattern
    assert FinishRunRequest(expected="0123456789abcdef").expected == "0123456789abcdef"
    for bad_pin in ("", "0" * 15, "0" * 17, "0" * 16 + "\n", "ABCDEF0123456789", "g" * 16):
        with pytest.raises(ValidationError):
            FinishRunRequest(expected=bad_pin)


def test_fuzz_wild_inputs_never_leak_unexpected_exceptions() -> None:
    """Randomized wild dicts across all 15 schemas and 250 SwapTagsRequest payloads only raise ValidationError/ValueError."""
    rng = random.Random(20261228)
    wild_values: tuple[Any, ...] = (
        None, True, False, 0, 1, -1, 16, 255, 256, 257, 1024, 3168, 4448, 4464,
        2**53, 2**63 - 1, 2**63, -2**63, 10**40,
        -0.0, 0.0, 5e-324, 1e-300, 0.5, 1.0, 1.0001, 20.0, 1e308,
        float("nan"), float("inf"), float("-inf"),
        "", " ", "\x00", "abc", "123", "NaN", "Infinity", "-Infinity",
        "0" * 64, "f" * 64, "g" * 64, "a" * 5000,
        "../x", "C:\\x", "a:b", "a/b", "a\\b", ".", "..",
        [], [0], [-1], [1], [1, 2, 3, 4], [1, 2, 3, 4, 5], [True], ["1"], [float("nan")],
        {}, {"a": 1}, {"left": 16}, {"source": 1, "recipe": "kontext-v1"}, {"edit_source": 1}, {"root_source": 1},
    )

    for cls in _ALL_SCHEMAS:
        fields = list(cls.model_fields.keys())
        for _ in range(120):
            sample_fields = rng.sample(fields, rng.randint(0, len(fields)))
            data = {field: rng.choice(wild_values) for field in sample_fields}
            try:
                cls.model_validate(data)
            except (ValidationError, ValueError) as exc:
                _assert_clean_validation_error(exc)

    alphabet = "abcdeABCDE0123456789,_()[]{}:\\ \t\n\r\x00\x01\x1f\x7f\u00a0\u200b\u202e\ufeff漢字かな🎨"
    for _ in range(250):
        swaps = []
        for _ in range(rng.randint(1, 5)):
            add = rng.choice((None, None, "start", "end"))
            if add is not None:
                find = "" if rng.random() < 0.8 else "".join(rng.choice(" \t\n\r\x00") for _ in range(rng.randint(0, 4)))
            else:
                find = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            replace = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            swaps.append({"find": find, "replace": replace, "add": add})
        try:
            SwapTagsRequest.model_validate({"ids": [1], "swaps": swaps})
        except (ValidationError, ValueError) as exc:
            _assert_clean_validation_error(exc)


def test_fuzz_check_budget_refine_steps_and_helpers() -> None:
    """check_budget(), check_refine_steps(), denoise_size(), effective_true_cfg(), and format_error_items()."""
    # Direct render exceeding pixel budget
    with pytest.raises(ValueError, match="pixel budget"):
        GenerateRequest(prompt="a", width=2048, height=2064).check_budget()

    # Batch exceeding batch pixel budget
    with pytest.raises(ValueError, match="pixel budget"):
        GenerateRequest(prompt="a", width=2048, height=2048, num_images=4).check_budget()

    # Refine pass exceeding refine pixel budget
    with pytest.raises(ValueError, match="pixel budget"):
        GenerateRequest(prompt="a", refine=1, width=3008, height=3008).check_budget()

    # Refine pass leaving less than one step
    with pytest.raises(ValueError, match="less than one step"):
        GenerateRequest(prompt="a", refine=1, steps=1, strength=1e-300).check_refine_steps()
    with pytest.raises(ValueError, match="less than one step"):
        GenerateRequest(prompt="a", refine=1, steps=1, strength=5e-324).check_refine_steps()

    # denoise_size guards
    plain = GenerateRequest(prompt="a", width=1024, height=1024)
    assert plain.denoise_size() == (1024, 1024)
    with pytest.raises(ValueError):
        plain.denoise_size((512, 512))
    cropped = GenerateRequest(prompt="a", refine=1, mask="0" * 64, mask_crop=MaskCropSpec())
    with pytest.raises(ValueError):
        cropped.denoise_size()
    assert cropped.denoise_size((512, 512)) == (512, 512)

    # effective_true_cfg
    assert effective_true_cfg(None, None, 3.5) is None
    assert effective_true_cfg(None, "", 3.5) is None
    assert effective_true_cfg(None, "bad", 3.5) == 3.5
    assert effective_true_cfg(0.0, None, 3.5) == 0.0
    assert effective_true_cfg(1.5, "bad", 3.5) == 1.5

    # format_error_items handles malformed entries safely
    assert format_error_items(["not-a-mapping"]) == ""  # type: ignore[list-item]
    assert format_error_items([{"loc": (), "msg": "bad"}]) == "request: bad"
    assert format_error_items([{"loc": "field", "msg": "bad"}]) == "field: bad"
    assert format_error_items([{"loc": ("a", "b"), "msg": "bad"}], drop_first_loc=True) == "b: bad"
    assert not math.isnan(effective_true_cfg(2.0, "bad", 3.5) or 0.0)
