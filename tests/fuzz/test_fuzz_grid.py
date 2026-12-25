"""Deterministic fuzz tests for `backend.grid` and `backend.seeds`.

Zero third-party dependencies beyond pytest/pydantic (stdlib `random.Random`),
fast (<2s), fully isolated from user caches/databases.
"""
from __future__ import annotations

import itertools
import json
import math
import random
import time

import pytest
from pydantic import ValidationError

from backend import grid, seeds
from backend.execution import ExecutionSpec
from backend.schemas import (
    GenerateRequest,
    ImageRecord,
    MaskCropSpec,
    OutpaintSpec,
    PromptVariant,
)
from backend.spatial_conditioning import PromptRegion, RegionalPrompts

BASE_SEED = 20261225
MAX_SAFE_INT = 2**53 - 1
CROP_ANCHORS = (
    "center", "top", "bottom", "left", "right",
    "top-left", "top-right", "bottom-left", "bottom-right",
)
NONE_TOKEN_LIST = tuple(sorted(grid.NONE_TOKENS))
VALID_SIZES = (256, 320, 384, 512)
UNICODE_FRAGMENTS = (
    "café",
    "cafe\u0301",
    "東京",
    "霧の灯台",
    "لوحة فنية",
    "ציור",
    "🎨✨",
    "a\u200db",
    "naïve, résumé",
    "x = y",
    "<tag>inner</tag>",
    '"quoted"',
    "foo\\bar",
    "100% done",
)


def _req(**overrides) -> GenerateRequest:
    defaults = dict(
        prompt="a lighthouse in fog",
        width=256,
        height=256,
        steps=8,
        guidance_scale=2.0,
        mu=1.15,
        seed=42,
    )
    defaults.update(overrides)
    return GenerateRequest(**defaults)


def _make_record(rng: random.Random, idx: int, **overrides) -> ImageRecord:
    defaults = dict(
        id=idx,
        filename=f"{idx}.png",
        url=f"/images/{idx}.png",
        prompt=f"prompt {idx}",
        negative_prompt=None,
        width=rng.choice(VALID_SIZES),
        height=rng.choice(VALID_SIZES),
        steps=rng.randint(4, 30),
        guidance_scale=round(rng.uniform(0.0, 10.0), 4),
        true_cfg=None,
        mu=None,
        seed=rng.randint(0, seeds.MAX_SEED),
        model_id="cagliostrolab/animagine-xl-4.0",
        quantization="fp8",
        duration_ms=123,
        created_at="2026-01-01T00:00:00Z",
    )
    defaults.update(overrides)
    return ImageRecord(**defaults)


def _rand_mask_hash(rng: random.Random) -> str:
    return f"{rng.getrandbits(256):064x}"


def _rand_outpaint(rng: random.Random) -> OutpaintSpec:
    sides = [rng.choice((0, 16, 32, 64, 128)) for _ in range(4)]
    if not any(sides):
        sides[rng.randrange(4)] = 64
    return OutpaintSpec(
        fill="edge-box3-r16",
        left=sides[0],
        top=sides[1],
        right=sides[2],
        bottom=sides[3],
        band=rng.choice((0, 16, 32, 64)),
    )


def _rand_mask_crop(rng: random.Random) -> MaskCropSpec:
    return MaskCropSpec(rule="bbox16", pad=rng.choice((0, 16, 32, 64)), tier=1)


def _rand_regional(rng: random.Random) -> RegionalPrompts:
    count = rng.randint(1, 3)
    regions = []
    for i in range(count):
        left = rng.randint(0, 90)
        top = rng.randint(0, 90)
        right = rng.randint(left + 5, 100)
        bottom = rng.randint(top + 5, 100)
        regions.append(
            PromptRegion(
                prompt=rng.choice((f"region {i}", "red ball", "東京の空", "café table")),
                left=left,
                top=top,
                right=right,
                bottom=bottom,
            )
        )
    return RegionalPrompts(
        kind="regional_prompts",
        method="sdxl-attention-v1",
        regions=tuple(regions),
    )


# ------------------------------------------------------- seeds & wrap_seed


def test_fuzz_wrap_seed_boundaries_and_invariants():
    rng = random.Random(BASE_SEED + 1)
    boundaries = [
        0,
        1,
        -1,
        -2,
        -seeds.MAX_SEED,
        -(seeds.MAX_SEED + 1),
        -(seeds.MAX_SEED + 2),
        -(2**64),
        MAX_SAFE_INT - 1,
        MAX_SAFE_INT,
        MAX_SAFE_INT + 1,
        seeds.RANDOM_SEED_MAX,
        seeds.RANDOM_SEED_MAX + 1,
        seeds.MAX_SEED - 1,
        seeds.MAX_SEED,
        seeds.MAX_SEED + 1,
        seeds.MAX_SEED + 2,
        2**64 - 1,
        2**64,
        2**128 + 1337,
        -(2**128 + 1337),
    ]
    samples = list(boundaries)
    for _ in range(500):
        bits = rng.choice((8, 32, 53, 63, 64, 128))
        value = rng.randint(-(2**bits), 2**bits)
        samples.append(value)

    modulus = seeds.MAX_SEED + 1
    for value in samples:
        wrapped = seeds.wrap_seed(value)
        assert isinstance(wrapped, int)
        assert 0 <= wrapped <= seeds.MAX_SEED
        assert wrapped == value % modulus
        # Idempotent once in range.
        assert seeds.wrap_seed(wrapped) == wrapped
        # Adding modulus or subtracting modulus preserves wrapped seed.
        assert seeds.wrap_seed(value + modulus) == wrapped
        assert seeds.wrap_seed(value - modulus) == wrapped

    assert seeds.wrap_seed(0) == 0
    assert seeds.wrap_seed(seeds.MAX_SEED) == seeds.MAX_SEED
    assert seeds.wrap_seed(seeds.MAX_SEED + 1) == 0
    assert seeds.wrap_seed(-1) == seeds.MAX_SEED
    assert seeds.wrap_seed(-(seeds.MAX_SEED + 1)) == 0


def test_fuzz_random_seed_bounds_and_json_safety():
    state = random.getstate()
    try:
        random.seed(BASE_SEED + 2)
        seen = set()
        for _ in range(500):
            drawn = seeds.random_seed()
            assert isinstance(drawn, int)
            assert 0 <= drawn <= seeds.RANDOM_SEED_MAX
            # Must stay inside IEEE-754 MAX_SAFE_INTEGER even after full sweep span.
            high = drawn + seeds._MAX_SWEEP_SPAN
            assert high <= MAX_SAFE_INT
            assert int(float(drawn)) == drawn
            assert int(float(high)) == high
            # Every wrapped offset in the maximum sweep span is contiguous and uncorrupted.
            assert seeds.wrap_seed(high) == high
            seen.add(drawn)
        assert len(seen) > 490
    finally:
        random.setstate(state)


def test_fuzz_parse_seeds_valid_and_refused():
    rng = random.Random(BASE_SEED + 3)
    for _ in range(80):
        count = rng.randint(1, 8)
        raw = [rng.randint(0, seeds.MAX_SEED) for _ in range(count)]
        # Inject repeats and mixed separators.
        if rng.random() < 0.5:
            raw.append(rng.choice(raw))
        sep = rng.choice((",", ", ", ";", " "))
        parsed = grid.parse_seeds(sep.join(str(x) for x in raw))
        assert parsed == list(dict.fromkeys(raw))
        assert all(0 <= x <= seeds.MAX_SEED for x in parsed)

    # Boundary singles accepted.
    assert grid.parse_seeds("0") == [0]
    assert grid.parse_seeds(str(MAX_SAFE_INT)) == [MAX_SAFE_INT]
    assert grid.parse_seeds(str(seeds.MAX_SEED)) == [seeds.MAX_SEED]
    assert grid.parse_seeds("-0") == [0]
    assert grid.parse_seeds("") == []
    assert grid.parse_seeds("   , ;  ") == []

    # Out-of-range and malformed seeds refused with ValueError.
    for bad in (
        "-1",
        str(-seeds.MAX_SEED),
        str(seeds.MAX_SEED + 1),
        str(2**64),
        "1..5",
        "1 to 5",
        "abc",
        "10-5",
        "1-5x0",
        "1-100",  # > MAX_AXIS_VALUES (64)
        "1-5x0.5",
        "none",
        "-5--1",
    ):
        with pytest.raises(ValueError, match="Seed list"):
            grid.parse_seeds(bad)


def test_fuzz_parse_seeds_range_never_exceeds_stop():
    stop = 9223372036854775805
    step = 4611686018427387903
    parsed = grid.parse_seeds(f"0-{stop}x{step}")
    assert all(value <= stop for value in parsed), f"emitted values past stop {stop}: {parsed}"


def test_fuzz_parse_axis_huge_int_range_raises_value_error():
    with pytest.raises(ValueError):
        grid.parse_axis(f"0-{10**350}x1", int, label="Seed list")


# ----------------------------------------------------------- axis & sizes


def test_fuzz_parse_axis_and_sizes():
    rng = random.Random(BASE_SEED + 4)

    for _ in range(100):
        start = rng.randint(0, 50)
        step = rng.randint(1, 5)
        steps_count = rng.randint(0, 10)
        stop = start + step * steps_count
        op = rng.choice(("x", "*", "/"))
        ws = rng.choice(("", " "))
        spec = f"{start}{ws}-{ws}{stop}{ws}{op}{ws}{step}"
        expected = [start + i * step for i in range(steps_count + 1)]
        assert grid.parse_axis(spec, int, label="Steps") == expected

    for _ in range(60):
        tok = rng.choice(NONE_TOKEN_LIST)
        if rng.random() < 0.5:
            tok = tok.upper()
        assert grid.parse_axis(f"{tok}, 1.5, {tok}", float, allow_none=True, label="Mu") == [None, 1.5]
        with pytest.raises(ValueError, match="Mu|Steps"):
            grid.parse_axis(tok, int, allow_none=False, label="Steps")

    for bad_float in ("nan", "inf", "-inf", "1-2xnan", "1-2xinf", "0-1x0.0", "0-1x1e-400", "0-1e308x1e307"):
        with pytest.raises(ValueError, match="CFG"):
            grid.parse_axis(bad_float, float, label="CFG")

    # parse_sizes preserves order and repeats, rejects malformed pairs and > MAX_AXIS_VALUES.
    for _ in range(50):
        pairs = [(rng.choice(VALID_SIZES), rng.choice(VALID_SIZES)) for _ in range(rng.randint(1, 6))]
        if rng.random() < 0.5:
            pairs.append(pairs[0])
        spec = ", ".join(f"{w}{rng.choice(('x', 'X'))}{h}" for w, h in pairs)
        assert grid.parse_sizes(spec) == pairs

    with pytest.raises(ValueError, match="Size:"):
        grid.parse_sizes(",".join(["256x256"] * (grid.MAX_AXIS_VALUES + 1)))
    for bad in ("256", "256x", "x256", "-256x256", "256x256x1", "axb"):
        with pytest.raises(ValueError, match="Size:"):
            grid.parse_sizes(bad)


# ------------------------------------------- CellKey & run_id invariants


def test_fuzz_cell_key_and_run_id_stability_and_collisions():
    rng = random.Random(BASE_SEED + 5)

    # Legacy golden anchor must stay stable.
    golden = grid.expand(
        GenerateRequest(
            prompt="a {size} fox",
            negative_prompt="blurry",
            width=256,
            height=256,
            steps=8,
            guidance_scale=2.0,
            mu=1.15,
            seed=42,
        ),
        prompt="size = big | small",
        steps="6,8",
        seeds=2,
    )
    assert grid.run_id(golden, "krea/Krea-2-Turbo", "fp8") == "0ebe5101c492"

    # Build diverse distinct cells and verify pairwise distinct cell_keys and run_ids.
    seen_keys: dict[grid.CellKey, int] = {}
    seen_run_ids: dict[str, int] = {}
    base_mask = _rand_mask_hash(rng)
    other_mask = _rand_mask_hash(rng)
    assert base_mask != other_mask

    variants: list[grid.Cell] = [
        grid.Cell(_req(prompt="cat"), 1),
        grid.Cell(_req(prompt="dog"), 1),
        grid.Cell(_req(prompt="cat", negative_prompt="blur"), 1),
        grid.Cell(_req(prompt="cat", steps=10), 1),
        grid.Cell(_req(prompt="cat", guidance_scale=3.0), 1),
        grid.Cell(_req(prompt="cat", mu=None), 1),
        grid.Cell(_req(prompt="cat", mu=0.5), 1),
        grid.Cell(_req(prompt="cat", true_cfg=1.5), 1),
        grid.Cell(_req(prompt="cat", reference=[1, 2]), 1),
        grid.Cell(_req(prompt="cat", reference=[2, 1]), 1),
        grid.Cell(_req(prompt="cat", lora="a.safetensors", lora_scale=0.5), 1),
        grid.Cell(_req(prompt="cat", lora="a.safetensors", lora_scale=1.0), 1),
        grid.Cell(_req(prompt="cat", lora="b.safetensors", lora_scale=1.0), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.5), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, upscaler="realesrgan-x4plus-anime6b"), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, crop_anchor="top"), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, crop_anchor="bottom-right"), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, mask=base_mask), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, mask=other_mask), 1),
        grid.Cell(_req(prompt="cat", refine=3, strength=0.4, mask=base_mask, mask_crop=_rand_mask_crop(rng)), 1),
        grid.Cell(
            _req(prompt="cat", refine=3, strength=0.4, outpaint=OutpaintSpec(fill="edge-box3-r16", left=32, top=0, right=0, bottom=0, band=16).model_dump()),
            1,
        ),
        grid.Cell(
            _req(prompt="cat", refine=3, strength=0.4, outpaint=OutpaintSpec(fill="edge-box3-r16", left=0, top=32, right=0, bottom=0, band=16).model_dump()),
            1,
        ),
        grid.Cell(_req(prompt="cat", width=512, height=256), 1),
        grid.Cell(_req(prompt="cat", width=256, height=512), 1),
        grid.Cell(_req(prompt="cat"), 2),
        grid.Cell(
            GenerateRequest(
                prompt="cat",
                width=1024,
                height=1024,
                steps=28,
                guidance_scale=5.0,
                mu=None,
                seed=1,
                spatial_conditioning=_rand_regional(rng),
            ),
            1,
        ),
        grid.Cell(
            GenerateRequest(
                prompt="cat",
                width=1024,
                height=1024,
                steps=28,
                guidance_scale=5.0,
                mu=None,
                seed=1,
            ),
            1,
        ),
    ]

    for idx, cell in enumerate(variants):
        key = grid.cell_key(cell)
        assert key == grid.cell_key(cell)
        assert key[-1] == cell.seed
        assert key[-2] == grid.shape_key(cell.request.width, cell.request.height, cell.request.crop_anchor)
        if cell.request.spatial_conditioning is not None:
            assert len(key) == 16
        else:
            assert len(key) == 15
        assert key not in seen_keys, f"cell_key collision between {seen_keys[key]} and {idx}: {key}"
        seen_keys[key] = idx

        rid = grid.run_id([cell], "m", "fp8")
        assert len(rid) == 12
        assert all(c in "0123456789abcdef" for c in rid)
        assert rid == grid.run_id([cell], "m", "fp8")
        assert rid not in seen_run_ids, f"run_id collision between {seen_run_ids[rid]} and {idx}: {rid}"
        seen_run_ids[rid] = idx

    # Empty vs None normalization produces identical key and run_id.
    c_empty = grid.Cell(_req(negative_prompt="", reference=[]), 7)
    c_none = grid.Cell(_req(negative_prompt=None, reference=[]), 7)
    assert grid.cell_key(c_empty) == grid.cell_key(c_none)
    assert grid.run_id([c_empty], "m", "fp8") == grid.run_id([c_none], "m", "fp8")

    # run_id is order-independent across arbitrary shuffles (including mixed sizes and crop anchors).
    mixed = [
        grid.Cell(_req(prompt="a", width=256, height=256), 1),
        grid.Cell(_req(prompt="b", width=512, height=256), 2),
        grid.Cell(_req(prompt="c", width=256, height=256, refine=1, strength=0.4, crop_anchor="top"), 3),
        grid.Cell(_req(prompt="d", width=256, height=256, lora="x.safetensors", lora_scale=0.7), 4),
    ]
    baseline = grid.run_id(mixed, "m", "fp8")
    for _ in range(30):
        shuffled = list(mixed)
        rng.shuffle(shuffled)
        assert grid.run_id(shuffled, "m", "fp8") == baseline

    # Batch key wrapping at MAX_SEED boundary.
    near_top = grid.Cell(_req(seed=seeds.MAX_SEED - 1, num_images=4), seeds.MAX_SEED - 1)
    keys = grid.cell_keys(near_top)
    assert [k[-1] for k in keys] == [seeds.MAX_SEED - 1, seeds.MAX_SEED, 0, 1]
    assert grid.prune_done([near_top], set(keys[:-1])) == [near_top]
    assert grid.prune_done([near_top], set(keys)) == []

    # mask_key invariants.
    assert grid.mask_key(None) is None
    assert grid.mask_key(None, None, "bbox16:32@1") is None
    assert grid.mask_key(base_mask) == base_mask
    assert grid.mask_key(base_mask, None, "bbox16:32@1") == f"{base_mask}+bbox16:32@1"
    assert grid.mask_key(base_mask, "edge-box3-r16:64,0,0,0@32") == "outpaint:edge-box3-r16:64,0,0,0@32"
    assert (
        grid.mask_key(base_mask, "edge-box3-r16:64,0,0,0@32", "bbox16:32@1")
        == "outpaint:edge-box3-r16:64,0,0,0@32+bbox16:32@1"
    )


def test_fuzz_negative_zero_lora_and_refine_key_invariance():
    assert grid.lora_key("adapter.safetensors", -0.0) == grid.lora_key("adapter.safetensors", 0.0)
    assert grid.refine_key(1, -0.0) == grid.refine_key(1, 0.0)


def test_fuzz_negative_zero_run_id_matches_cell_key():
    pos = grid.Cell(_req(guidance_scale=0.0, mu=0.0), 1)
    neg = grid.Cell(_req(guidance_scale=-0.0, mu=-0.0), 1)
    assert grid.cell_key(pos) == grid.cell_key(neg)
    assert grid.run_id([pos], "m", "fp8") == grid.run_id([neg], "m", "fp8")


# ----------------------------------------- prompt variables & {a|b|c} fuzz


def test_fuzz_inline_brace_expressions_are_literal_and_fast():
    expressions = [
        "{a|b|c}",
        "{{a|b}|c}",
        "{}",
        "{|}",
        "{a|}",
        "{|b}",
        r"\{a|b\}",
        "{a|b",
        "a|b}",
        "{café|東京}",
        "{🎨|🚀|✨}",
        "{1|2|3}",
        "{ a | b }",
        "{a-b}",
        "{a.b}",
        "{" * 500 + "1" + "}" * 500,
        "{a|" * 200 + "b",
        "{{}}" * 200,
    ]
    start = time.monotonic()
    for expr in expressions:
        # Inline {a|b|c} is not placeholder syntax; treated verbatim with 1 cell.
        cells = grid.expand(_req(prompt=f"subject {expr}"), seeds=1)
        assert len(cells) == 1
        assert cells[0].request.prompt == f"subject {expr}"
    # Deeply nested braces around a valid identifier match `{x}` and are refused fast.
    with pytest.raises(ValueError, match=r"\{x\} has no values"):
        grid.expand(_req(prompt="{" * 500 + "x" + "}" * 500), seeds=1)
    assert time.monotonic() - start < 1.0


def test_fuzz_variables_unicode_escaped_empty_and_malformed():
    rng = random.Random(BASE_SEED + 6)

    for i in range(60):
        n_vars = rng.randint(1, 3)
        names = [f"v{j}" for j in range(n_vars)]
        lines = []
        expected_counts = []
        for name in names:
            k = rng.randint(1, 4)
            chosen = [rng.choice(UNICODE_FRAGMENTS) for _ in range(k)]
            if rng.random() < 0.4:
                chosen.append(rng.choice(NONE_TOKEN_LIST))
            if rng.random() < 0.3:
                chosen.append("")  # stray empty pipe
            if rng.random() < 0.3:
                chosen.append(chosen[0])  # duplicate
            # Compute expected unique normalized values.
            norm: list[str] = []
            for tok in chosen:
                v = " ".join(tok.split())
                if v.lower() in grid.NONE_TOKENS:
                    v = ""
                elif not v:
                    continue
                if v not in norm:
                    norm.append(v)
            if not norm:
                norm = ["fallback"]
                chosen = ["fallback"]
            lines.append(f"{name} = " + " | ".join(chosen))
            expected_counts.append(len(norm))

        block = "\n".join(lines)
        template = " ".join(f"{{{name}}}" for name in names) + " scene"
        cells = grid.expand(_req(prompt=template, seed=i), prompt=block, seeds=1)
        assert len(cells) == math.prod(expected_counts)
        for cell in cells:
            assert cell.label is not None
            cell.label.encode("ascii")  # must survive locale encoding

    # Nested/declared variable reference refused; undeclared brace value allowed.
    with pytest.raises(ValueError, match="names \\{b\\}"):
        grid.expand(_req(prompt="{a} {b}"), prompt="a = {b} hat | none\nb = red | blue")
    with pytest.raises(ValueError, match="names \\{a\\}"):
        grid.expand(_req(prompt="{a}"), prompt="a = {a} | plain")
    undeclared = grid.expand(_req(prompt="{a}"), prompt="a = {x|y|z} | {{json}}")
    assert [c.request.prompt for c in undeclared] == ["{x", "y", "z}", "{{json}}"]

    # Malformed variable blocks refused cleanly.
    for bad in (
        "no equals here",
        "= a | b",
        "1bad = a | b",
        "café = a | b",
        "a = | | ",
        "a =   ",
        "a = x\na = y",
        "a = " + " | ".join(f"v{i}" for i in range(grid.MAX_AXIS_VALUES + 1)),
    ):
        with pytest.raises(ValueError):
            grid.parse_variables(bad)

    # Exponential product refused before building assignments.
    names = [f"k{i}" for i in range(20)]
    big_prompt = " ".join(f"{{{n}}}" for n in names)
    big_block = "\n".join(f"{n} = a | b" for n in names)
    start = time.monotonic()
    with pytest.raises(ValueError, match="past the"):
        grid.prompt_assignments(_req(prompt=big_prompt), grid.parse_variables(big_block))
    assert time.monotonic() - start < 0.5

    # Variants keep {a|b|c}, |, XML and newlines verbatim.
    weird = [
        PromptVariant(label="braces", prompt="a {x|y|z} fox"),
        PromptVariant(label="xml", prompt="<c>\n  <a>red | blue</a>\n  <b>{not_var}</b>\n</c>"),
    ]
    vcells = grid.expand(_req(prompt="{unused_placeholder}"), variants=weird, seeds=1)
    assert [c.request.prompt for c in vcells] == [v.prompt for v in weird]


def test_fuzz_substitute_close_hole_and_random_assignment():
    rng = random.Random(BASE_SEED + 7)
    openers = ("", "(", "[", "{", "<", '"', "“", "‘", "«")
    closers = ("", ")", "]", "}", ">", '"', ",", ".", " ")
    eol = ("\n", "\r\n", "")

    for _ in range(200):
        indent = " " * rng.randint(0, 4)
        opener = rng.choice(openers)
        closer = rng.choice(closers)
        sep_before = rng.choice(("", " ", "\t"))
        sep_after = rng.choice(("", " ", "\t"))
        ending = rng.choice(eol)
        line = f"{indent}{opener}{sep_before}{{slot}}{sep_after}{closer}{ending}"
        text = f"head\n{line}tail"
        out_empty = grid.substitute(text, {"slot": ""})
        out_full = grid.substitute(text, {"slot": "word"})
        assert out_empty is not None and "{slot}" not in out_empty
        assert out_full is not None and "word" in out_full
        # Line count preserved when placeholder is on its own line.
        if not opener and not closer:
            assert out_empty.count("\n") == text.count("\n")
        # Unknown placeholder untouched.
        assert grid.substitute("keep {unknown} here", {"slot": "x"}) == "keep {unknown} here"

    # Adversarial long brace input: no hang, no crash.
    start = time.monotonic()
    huge = ("{" + "a" * 5) * 400 + "{slot}"
    res = grid.substitute(huge, {"slot": "OK"})
    assert res is not None and res.endswith("OK")
    assert time.monotonic() - start < 0.5

    # random_assignment determinism, line-order independence, and bounds.
    values = {
        "size": ["tiny", "small", "big", ""],
        "color": ["red", "blue", "東京"],
        "mood": ["calm", "wild"],
    }
    rev_values = dict(reversed(list(values.items())))
    for seed in [0, 1, 42, MAX_SAFE_INT, seeds.MAX_SEED] + [rng.randint(0, seeds.MAX_SEED) for _ in range(40)]:
        a1 = grid.random_assignment(values, seed)
        a2 = grid.random_assignment(rev_values, seed)
        assert a1 == a2
        for k, v in a1.items():
            assert v in values[k]


# ---------------------------------------------- cell_from_record round-trips


def test_fuzz_cell_from_record_round_trips():
    rng = random.Random(BASE_SEED + 8)
    modes = ("plain", "refine", "inpaint", "outpaint", "regional")

    for i in range(120):
        mode = modes[i % len(modes)]
        neg = rng.choice((None, "", "blurry, dark", "醜い"))
        lora = rng.choice((None, "style.safetensors", "detail-v2.safetensors"))
        lora_scale = None if lora is None else rng.choice((None, 0.0, 0.65, 1.0, 1.75))
        refs = rng.choice((None, [], [1], [3, 1, 2]))
        vars_map = rng.choice((None, {"size": "big"}))

        if mode == "plain":
            rec = _make_record(
                rng,
                i + 1,
                negative_prompt=neg,
                true_cfg=round(rng.uniform(1.0, 5.0), 2) if neg else None,
                mu=rng.choice((None, 0.0, 1.15)),
                lora=lora,
                lora_scale=lora_scale,
                reference=refs,
                variables=vars_map,
            )
            cell = grid.cell_from_record(rec)
            assert cell.seed == rec.seed == cell.request.seed
            assert cell.request.prompt == rec.prompt
            assert cell.request.negative_prompt == rec.negative_prompt
            assert cell.request.steps == rec.steps
            assert cell.request.guidance_scale == rec.guidance_scale
            assert cell.request.true_cfg == rec.true_cfg
            assert cell.request.mu == rec.mu
            assert cell.request.reference == (rec.reference or [])
            assert cell.request.lora == rec.lora
            assert cell.request.lora_scale == (rec.lora_scale if rec.lora_scale is not None else 1.0)
            assert cell.variables == (vars_map or None)
            assert cell.request.refine is None
            assert cell.request.mask is None
            assert cell.request.outpaint is None

        elif mode == "refine":
            upscaler = rng.choice((None, "realesrgan-x4plus-anime6b"))
            anchor = rng.choice(CROP_ANCHORS)
            rec = _make_record(
                rng,
                i + 1,
                negative_prompt=neg,
                true_cfg=2.0 if neg else None,
                mu=rng.choice((None, 1.0)),
                lora=lora,
                lora_scale=lora_scale,
                reference=refs,
                refine=rng.randint(1, 50),
                strength=round(rng.uniform(0.1, 1.0), 3),
                upscaler=upscaler,
                crop_anchor=anchor,
                variables=vars_map,
            )
            cell = grid.cell_from_record(rec)
            assert cell.request.refine == rec.refine
            assert cell.request.strength == rec.strength
            assert cell.request.upscaler == upscaler
            assert cell.request.crop_anchor == anchor
            assert cell.request.mask is None
            assert cell.request.outpaint is None
            assert cell.request.mask_crop is None
            # Clearing negative prompt on refine also clears true_cfg.
            if neg:
                cleared = grid.cell_from_record(rec, negative_prompt=None)
                assert cleared.request.true_cfg is None

        elif mode == "inpaint":
            mask = _rand_mask_hash(rng)
            crop = _rand_mask_crop(rng) if rng.random() < 0.5 else None
            rec = _make_record(
                rng,
                i + 1,
                negative_prompt=neg,
                lora=lora,
                lora_scale=lora_scale,
                reference=refs,
                refine=rng.randint(1, 50),
                strength=round(rng.uniform(0.1, 1.0), 3),
                mask=mask,
                mask_crop=crop,
            )
            cell = grid.cell_from_record(rec)
            assert cell.request.refine == rec.refine
            assert cell.request.mask == mask
            assert cell.request.outpaint is None
            assert cell.request.mask_crop == crop
            assert grid.cell_key(cell)[9] == grid.mask_key(mask, None, crop.key() if crop else None)

        elif mode == "outpaint":
            mask = _rand_mask_hash(rng)
            op = _rand_outpaint(rng)
            crop = _rand_mask_crop(rng) if rng.random() < 0.5 else None
            rec = _make_record(
                rng,
                i + 1,
                negative_prompt=neg,
                refine=rng.randint(1, 50),
                strength=round(rng.uniform(0.2, 1.0), 3),
                mask=mask,
                outpaint=op,
                mask_crop=crop,
            )
            cell = grid.cell_from_record(rec)
            # Outpaint clears the stamped mask so the request validator accepts it.
            assert cell.request.mask is None
            assert cell.request.outpaint is not None
            assert cell.request.outpaint.key() == op.key()
            assert cell.request.mask_crop == crop
            assert grid.cell_key(cell)[9] == grid.mask_key(mask, op.key(), crop.key() if crop else None)

        else:  # regional
            reg = _rand_regional(rng)
            reg_neg = rng.choice((None, "lowres"))
            rec = _make_record(
                rng,
                i + 1,
                prompt="regional scene",
                negative_prompt=reg_neg,
                width=1024,
                height=1024,
                steps=28,
                guidance_scale=5.0,
                true_cfg=5.0 if reg_neg else None,
                mu=None,
                batch=1,
                spatial_conditioning=reg,
            )
            cell = grid.cell_from_record(rec)
            assert cell.request.spatial_conditioning == reg
            assert cell.request.width == 1024 and cell.request.height == 1024
            assert cell.request.steps == 28 and cell.request.guidance_scale == 5.0
            assert len(grid.cell_key(cell)) == 16
            swapped = grid.cell_from_record(rec, negative_prompt="new negative")
            assert swapped.request.true_cfg is None

    # Non-default ExecutionSpec is intentionally refused by GenerateRequest.
    for exec_spec in (
        ExecutionSpec(compilation="regional-v1"),
        ExecutionSpec(attention_backend="cudnn-v1"),
        ExecutionSpec(step_cache="fbc-005-v1"),
    ):
        rec_exec = _make_record(rng, 900, execution=exec_spec)
        with pytest.raises(ValidationError):
            grid.cell_from_record(rec_exec)

    # Empty/None execution round-trips cleanly.
    rec_eager = _make_record(rng, 901, execution=None)
    assert grid.cell_from_record(rec_eager).request.execution is None

    # Unknown override raises TypeError; cells_from_records preserves order.
    with pytest.raises(TypeError, match="no GenerateRequest field"):
        grid.cell_from_record(rec_eager, not_a_real_field=123)

    batch_recs = [_make_record(rng, 1000 + j, seed=j) for j in range(5)]
    assert [c.seed for c in grid.cells_from_records(batch_recs)] == [0, 1, 2, 3, 4]


# ------------------------------------ grid.expand Cartesian product fuzz


def test_fuzz_expand_cartesian_product_cross_mode():
    rng = random.Random(BASE_SEED + 9)

    for trial in range(60):
        use_variants = trial % 5 == 0
        has_lora = rng.random() < 0.5
        has_refine = (not use_variants) and rng.random() < 0.4
        num_images = 1 if has_refine else rng.choice((1, 2))

        steps_list = sorted(set(rng.sample((4, 6, 8, 10, 12), rng.randint(1, 2))))
        cfg_list = sorted(set(rng.sample((0.0, 1.5, 3.0, 5.0), rng.randint(1, 2))))
        mu_choices = [None, 0.5, 1.15]
        mu_list = rng.sample(mu_choices, rng.randint(1, 2))
        lora_list = sorted(set(rng.sample((0.3, 0.8, 1.2), rng.randint(1, 2))))
        strength_list = sorted(set(rng.sample((0.3, 0.6, 0.9), rng.randint(1, 2))))

        # parse_sizes preserves repeats.
        size_pairs = (
            [(rng.choice((256, 320)), rng.choice((256, 320))) for _ in range(rng.randint(1, 2))]
            if rng.random() < 0.5
            else []
        )
        size_spec = ",".join(f"{w}x{h}" for w, h in size_pairs)

        use_seed_list = rng.random() < 0.5
        if use_seed_list:
            seed_list = [rng.randint(0, seeds.MAX_SEED) for _ in range(rng.randint(1, 3))]
            n_seeds = 99  # ignored when seed_list is given
            expected_seeds = seed_list
        else:
            seed_list = None
            n_seeds = rng.randint(1, 3)
            base_seed = rng.choice((0, 42, seeds.MAX_SEED - 1))
            expected_seeds = [seeds.wrap_seed(base_seed + i * num_images) for i in range(n_seeds)]

        prompt_block = ""
        variants = None
        if use_variants:
            vcount = rng.randint(1, 2)
            variants = [PromptVariant(label=f"v{j}", prompt=f"fox take {j}") for j in range(vcount)]
            req_prompt = "ignored"
            expected_prompts = vcount
        else:
            n_vars = rng.randint(0, 2)
            if n_vars == 0:
                req_prompt = "a calm lake"
                expected_prompts = 1
            else:
                vlines = []
                expected_prompts = 1
                for j in range(n_vars):
                    vals = rng.sample(("big", "small", "tiny", "none"), rng.randint(1, 2))
                    vlines.append(f"p{j} = " + " | ".join(vals))
                    expected_prompts *= len(vals)
                prompt_block = "\n".join(vlines)
                req_prompt = " ".join(f"{{p{j}}}" for j in range(n_vars)) + " lake"

        base_req = _req(
            prompt=req_prompt,
            width=256,
            height=256,
            steps=8,
            guidance_scale=2.0,
            mu=1.15,
            lora="style.safetensors" if has_lora else None,
            lora_scale=1.0,
            refine=1 if has_refine else None,
            strength=0.5 if has_refine else None,
            num_images=num_images,
            seed=expected_seeds[0] if not use_seed_list else 42,
        )

        # Inject duplicate tokens into numeric axes to verify dedup does not change product.
        steps_spec = ",".join(str(x) for x in (steps_list + [steps_list[0]]))
        cfg_spec = ",".join(str(x) for x in (cfg_list + [cfg_list[0]]))
        mu_spec = ",".join("none" if x is None else str(x) for x in mu_list)
        lora_spec = ",".join(str(x) for x in lora_list)
        strength_spec = ",".join(str(x) for x in strength_list)

        cells = grid.expand(
            base_req,
            prompt=prompt_block,
            steps=steps_spec,
            cfg=cfg_spec,
            mu=mu_spec,
            lora_scale=lora_spec,
            strength=strength_spec,
            seeds=n_seeds,
            seed_list=seed_list,
            variants=variants,
            size=size_spec,
        )

        expected_lora = len(lora_list) if has_lora else 1
        expected_strength = len(strength_list) if has_refine else 1
        expected_sizes = len(size_pairs) if size_pairs else 1
        expected_total = (
            expected_prompts
            * len(steps_list)
            * len(cfg_list)
            * len(mu_list)
            * expected_lora
            * expected_strength
            * expected_sizes
            * len(expected_seeds)
        )
        assert len(cells) == expected_total

        # Seeds are the outermost loop.
        per_seed = expected_total // len(expected_seeds)
        for s_idx, expected_seed in enumerate(expected_seeds):
            chunk = cells[s_idx * per_seed : (s_idx + 1) * per_seed]
            assert all(c.seed == expected_seed for c in chunk)
            assert all(c.request.seed == expected_seed for c in chunk)

        for cell in cells:
            assert cell.request.num_images == num_images
            assert cell.request.runs == 1
            assert 1 <= len(cell.request.prompt) <= 4000
            if not has_lora:
                assert cell.request.lora_scale == base_req.lora_scale
            if not has_refine:
                assert cell.request.strength == base_req.strength


def test_fuzz_expand_cartesian_product_random_mode():
    rng = random.Random(BASE_SEED + 10)

    for _ in range(25):
        n_vars = rng.randint(1, 3)
        vlines = [f"w{j} = alpha | beta | none" for j in range(n_vars)]
        req_prompt = " ".join(f"{{w{j}}}" for j in range(n_vars)) + " scene"
        steps_list = rng.sample((4, 6, 8), rng.randint(1, 2))
        cfg_list = rng.sample((0.0, 2.0, 4.0), rng.randint(1, 2))
        num_images = rng.choice((1, 2, 3))
        n_seeds = rng.randint(1, 2)
        base_seed = rng.choice((0, 123, seeds.MAX_SEED))

        cells = grid.expand(
            _req(prompt=req_prompt, seed=base_seed, num_images=num_images),
            prompt="\n".join(vlines),
            prompt_mode="random",
            steps=",".join(str(x) for x in steps_list),
            cfg=",".join(str(x) for x in cfg_list),
            seeds=n_seeds,
        )

        expected_seeds = [
            seeds.wrap_seed(seeds.wrap_seed(base_seed + i * num_images) + off)
            for i in range(n_seeds)
            for off in range(num_images)
        ]
        per_image = len(steps_list) * len(cfg_list)
        assert len(cells) == len(expected_seeds) * per_image
        for idx, expected_seed in enumerate(expected_seeds):
            group = cells[idx * per_image : (idx + 1) * per_image]
            assert all(c.seed == expected_seed for c in group)
            assert all(c.request.num_images == 1 for c in group)
            assert len({c.request.prompt for c in group}) == 1
            assert len({json.dumps(c.variables, sort_keys=True) for c in group}) == 1
