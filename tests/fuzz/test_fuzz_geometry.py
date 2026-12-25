"""Deterministic fuzz tests for pure geometry modules:
`backend/outpaint.py`, `backend/mask_crop.py`, `backend/tiled_refine.py`,
and `backend/detailer/`.
"""
from __future__ import annotations

import math
import random
from contextlib import closing
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from backend import detailer, mask_crop, outpaint, refine_rules, seeds, tiled_refine
from backend.detailer import hands
from backend.schemas import OutpaintSpec
from backend.schemas.mask_crop import MaskCropSpec
from backend.sizes import SIZES


def _rand_rgb(rng: random.Random, width: int, height: int) -> Image.Image:
    """Fast deterministic RGB image filled with pseudo-random bytes."""
    np_rng = np.random.default_rng(rng.randrange(2**32))
    pixels = np_rng.integers(0, 256, size=(height, width, 3), dtype=np.uint8)
    return Image.fromarray(pixels, "RGB")


def _outpaint_spec(left: int, top: int, right: int, bottom: int, band: int) -> OutpaintSpec:
    return OutpaintSpec(fill=outpaint.FILL, left=left, top=top, right=right, bottom=bottom, band=band)


# ===================================================================== outpaint


def test_outpaint_padded_invariants() -> None:
    rng = random.Random(0x0A170001)
    dim_pool = [1, 2, 3, 7, 15, 16, 17, 32, 33, 48, 64, 96, 128]
    pad_pool = [0, 16, 32, 48, 64, 96]

    for _ in range(60):
        sw = rng.choice(dim_pool)
        sh = rng.choice(dim_pool)
        # Include occasional extreme aspect ratios.
        if rng.random() < 0.15:
            sw, sh = (1, 96) if rng.random() < 0.5 else (96, 1)
        left = rng.choice(pad_pool)
        top = rng.choice(pad_pool)
        right = rng.choice(pad_pool)
        bottom = rng.choice(pad_pool)
        band = rng.choice([0, 8, 16, 32, 64, 128, 256])
        spec = _outpaint_spec(left, top, right, bottom, band)

        src = _rand_rgb(rng, sw, sh)
        src_arr = np.asarray(src)
        out = outpaint.padded(src, spec)
        out2 = outpaint.padded(src, spec)

        expected_size = (sw + left + right, sh + top + bottom)
        assert out.mode == "RGB"
        assert out.size == expected_size
        assert out.tobytes() == out2.tobytes()

        out_arr = np.asarray(out)
        assert np.array_equal(out_arr[top : top + sh, left : left + sw], src_arr)
        assert int(out_arr.min()) >= int(src_arr.min())
        assert int(out_arr.max()) <= int(src_arr.max())


def test_outpaint_padded_zero_pad_and_uniform_color() -> None:
    rng = random.Random(0x0A170002)
    for _ in range(25):
        sw = rng.choice([1, 5, 16, 31, 48])
        sh = rng.choice([1, 7, 16, 29, 48])
        src = _rand_rgb(rng, sw, sh)
        zero = _outpaint_spec(0, 0, 0, 0, 0)
        assert outpaint.padded(src, zero).tobytes() == src.tobytes()

        color = (rng.randrange(256), rng.randrange(256), rng.randrange(256))
        flat = Image.new("RGB", (sw, sh), color)
        spec = _outpaint_spec(
            rng.choice([0, 16, 48]),
            rng.choice([0, 16, 48]),
            rng.choice([0, 16, 48]),
            rng.choice([0, 16, 48]),
            32,
        )
        arr = np.asarray(outpaint.padded(flat, spec))
        assert (arr == np.array(color, dtype=np.uint8)).all()


def test_outpaint_mask_invariants() -> None:
    rng = random.Random(0x0A170003)
    src_pool = [16, 32, 48, 64, 96, 128, 256, 320]
    pad_pool = [0, 16, 32, 48, 64, 128]
    band_pool = [0, 8, 16, 24, 32, 64, 128, 256]

    for _ in range(80):
        sw = rng.choice(src_pool)
        sh = rng.choice(src_pool)
        left = rng.choice(pad_pool)
        top = rng.choice(pad_pool)
        right = rng.choice(pad_pool)
        bottom = rng.choice(pad_pool)
        band = rng.choice(band_pool)
        spec = _outpaint_spec(left, top, right, bottom, band)
        cw, ch = sw + left + right, sh + top + bottom

        assert outpaint.source_size(cw, ch, spec) == (sw, sh)
        assert outpaint.sides(spec) == f"+{left}/+{top}/+{right}/+{bottom}"

        mask = outpaint.mask(cw, ch, spec)
        mask2 = outpaint.mask(cw, ch, spec)
        assert mask.mode == "L"
        assert mask.size == (cw, ch)
        assert mask.tobytes() == mask2.tobytes()

        arr = np.asarray(mask)
        # Padding outside the source rectangle is strictly 255.
        if top > 0:
            assert (arr[:top, :] == 255).all()
        if bottom > 0:
            assert (arr[top + sh :, :] == 255).all()
        if left > 0:
            assert (arr[:, :left] == 255).all()
        if right > 0:
            assert (arr[:, left + sw :] == 255).all()

        # The kept inner rectangle is strictly 0.
        kw, kh = outpaint.kept_size(sw, sh, spec)
        ix1 = left + (band if left > 0 else 0)
        ix2 = left + sw - (band if right > 0 else 0)
        iy1 = top + (band if top > 0 else 0)
        iy2 = top + sh - (band if bottom > 0 else 0)
        assert ix2 - ix1 == kw and iy2 - iy1 == kh
        if kw > 0 and kh > 0:
            assert (arr[iy1:iy2, ix1:ix2] == 0).all()

        # Inside the source, band=0 is strictly 0 everywhere; otherwise verify exact ramp max.
        inside = arr[top : top + sh, left : left + sw]
        if band == 0:
            assert (inside == 0).all()
        else:
            expected = np.zeros((sh, sw), dtype=np.int64)
            cols = np.arange(sw, dtype=np.int64)
            rows = np.arange(sh, dtype=np.int64)
            for padded_side, dist, axis in (
                (left, cols, 1),
                (right, sw - 1 - cols, 1),
                (top, rows, 0),
                (bottom, sh - 1 - rows, 0),
            ):
                if padded_side > 0:
                    ramp = np.where(dist < band, (255 * (band - dist) + band // 2) // band, 0)
                    expected = np.maximum(expected, ramp[None, :] if axis == 1 else ramp[:, None])
            assert np.array_equal(inside, expected.astype(np.uint8))


def test_outpaint_presets_invariants() -> None:
    rng = random.Random(0x0A170004)
    sizes_pool = [
        (16, 16),
        (17, 19),
        (33, 64),
        (64, 16),
        (16, 2048),
        (2048, 16),
        (640, 1536),
        (1024, 1024),
        (1024, 1008),
        (1344, 768),
        (1536, 640),
        (2048, 2048),
        (4448, 1024),
    ]
    for _ in range(30):
        sizes_pool.append((rng.randint(16, 4096), rng.randint(16, 4096)))

    expected_names = ["+25%", *SIZES.keys()]
    for w, h in sizes_pool:
        max_side = rng.choice([2048, 4448])
        max_pixels = rng.choice([2_000_000, 4 * 1776 * 1184])
        answers = outpaint.presets(w, h, max_side=max_side, max_pixels=max_pixels)
        assert [p["name"] for p in answers] == expected_names
        off_grid = outpaint.source_off_grid(w, h)

        for p in answers:
            left, top, right, bottom = p["left"], p["top"], p["right"], p["bottom"]
            assert left >= 0 and top >= 0 and right >= 0 and bottom >= 0
            assert p["width"] == w + left + right
            assert p["height"] == h + top + bottom
            assert outpaint.preset(w, h, p["name"], max_side=max_side, max_pixels=max_pixels) == p

            if off_grid is not None:
                assert p["held"] == off_grid
                continue

            assert p["width"] % outpaint.GRID == 0 and p["height"] % outpaint.GRID == 0
            if max(p["width"], p["height"]) > max_side or p["width"] * p["height"] > max_pixels:
                assert p["held"] is not None

            if p["name"] != "+25%":
                # "to a:b" extends at most one axis.
                assert not ((left or right) and (top or bottom))
                a, b = (int(part) for part in p["name"].split(":"))
                # After padding, canvas reaches or crosses the target ratio toward square.
                if w * b < h * a:
                    assert p["width"] * b >= p["height"] * a
                else:
                    assert p["height"] * a >= p["width"] * b


def test_outpaint_invalid_geometry_refusals() -> None:
    src = Image.new("RGB", (32, 32), (10, 20, 30))
    bad_fill = SimpleNamespace(fill="missing-fill", left=16, top=0, right=0, bottom=0, band=0)
    with pytest.raises(ValueError, match="missing-fill"):
        outpaint.padded(src, bad_fill)

    spec = _outpaint_spec(16, 0, 16, 0, 0)
    for bad_w, bad_h in ((32, 16), (16, 16), (32, 0), (0, 32)):
        with pytest.raises(ValueError, match="holds no source"):
            outpaint.mask(bad_w, bad_h, spec)

    with pytest.raises(ValueError, match="no outpaint preset"):
        outpaint.preset(1024, 1024, "99:1", max_side=4448, max_pixels=10_000_000)

    too_wide = _outpaint_spec(16, 0, 16, 0, 32)
    msg = outpaint.band_too_wide(64, 64, too_wide)
    assert msg is not None and "width" in msg and "left and right" in msg

    fits = _outpaint_spec(16, 0, 16, 0, 16)
    assert outpaint.band_too_wide(64, 64, fits) is None


# ==================================================================== mask_crop


def _random_mask(rng: random.Random, width: int, height: int, shape: int) -> Image.Image:
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    if shape == 0:
        # Single pixel (possibly faint level 1).
        mask.putpixel((rng.randrange(width), rng.randrange(height)), rng.choice([1, 2, 127, 255]))
    elif shape == 1:
        # Corner pixel(s).
        corners = [(0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)]
        for cx, cy in rng.sample(corners, k=rng.randint(1, 2)):
            mask.putpixel((cx, cy), rng.randrange(1, 256))
    elif shape == 2:
        # Full canvas.
        draw.rectangle((0, 0, width - 1, height - 1), fill=rng.choice([1, 255]))
    elif shape == 3:
        # Diagonal line.
        x0, y0 = rng.choice([(0, 0), (width - 1, 0)])
        x1, y1 = (width - 1 - x0, height - 1)
        draw.line((x0, y0, x1, y1), fill=rng.randrange(1, 256), width=rng.choice([1, 3]))
    elif shape == 4:
        # Multi-island rectangles.
        for _ in range(rng.randint(2, 6)):
            ax = rng.randrange(width)
            ay = rng.randrange(height)
            bx = rng.randint(ax, width - 1)
            by = rng.randint(ay, height - 1)
            draw.rectangle((ax, ay, bx, by), fill=rng.randrange(1, 256))
    else:
        # Border-touching strip.
        side = rng.randrange(4)
        lvl = rng.randrange(1, 256)
        if side == 0:
            draw.line((0, 0, width - 1, 0), fill=lvl, width=1)
        elif side == 1:
            draw.line((0, height - 1, width - 1, height - 1), fill=lvl, width=1)
        elif side == 2:
            draw.line((0, 0, 0, height - 1), fill=lvl, width=1)
        else:
            draw.line((width - 1, 0, width - 1, height - 1), fill=lvl, width=1)
    return mask


def test_mask_crop_region_shapes_and_invariants() -> None:
    rng = random.Random(0xC8090001)
    sides = [16, 32, 48, 64, 128, 256, 320, 512, 768, 1024, 1536, 2048]
    pads = [0, 8, 16, 32, 64, 128, 256]

    for idx in range(180):
        w = rng.choice(sides)
        h = rng.choice(sides)
        mask = _random_mask(rng, w, h, idx % 6)
        pad = rng.choice(pads)
        spec = MaskCropSpec(pad=pad)

        crop = mask_crop.region(mask, spec)
        crop2 = mask_crop.region(mask, spec)
        assert crop == crop2

        x1, y1, x2, y2 = crop.box
        bbox = mask.getbbox()
        assert bbox is not None
        assert 0 <= x1 <= bbox[0] and 0 <= y1 <= bbox[1]
        assert bbox[2] <= x2 <= w and bbox[3] <= y2 <= h
        assert x1 < x2 and y1 < y2
        assert all(v % mask_crop.GRID == 0 for v in crop.box)

        rw, rh = crop.box_size
        if rw * mask_crop.ASPECT_SHORT > rh * mask_crop.ASPECT_LONG:
            assert rh == h
        if rh * mask_crop.ASPECT_SHORT > rw * mask_crop.ASPECT_LONG:
            assert rw == w

        ww, wh = crop.working
        assert ww >= mask_crop.MIN_SIDE and wh >= mask_crop.MIN_SIDE
        assert ww % mask_crop.GRID == 0 and wh % mask_crop.GRID == 0
        assert crop.scale() > 0


def test_mask_crop_region_accepts_non_l_modes_and_pad_monotonicity() -> None:
    rng = random.Random(0xC8090002)
    for idx in range(40):
        w = rng.choice([64, 128, 256, 512])
        h = rng.choice([64, 128, 256, 512])
        mask = _random_mask(rng, w, h, idx % 6)

        assert mask_crop.region(mask.convert("RGB"), MaskCropSpec(pad=16)) == mask_crop.region(
            mask, MaskCropSpec(pad=16)
        )

        prev = mask_crop.region(mask, MaskCropSpec(pad=0)).box
        for pad in (8, 32, 64, 128, 256):
            cur = mask_crop.region(mask, MaskCropSpec(pad=pad)).box
            assert cur[0] <= prev[0] and cur[1] <= prev[1]
            assert cur[2] >= prev[2] and cur[3] >= prev[3]
            prev = cur


def test_mask_crop_working_size_invariants() -> None:
    rng = random.Random(0xC8090003)
    for _ in range(80):
        bw = rng.choice([16, 32, 64, 128, 512, 1024, 2048, 4096, 8192])
        bh = rng.choice([16, 32, 64, 128, 512, 1024, 2048, 4096, 8192])
        ww, wh = mask_crop.working_size(bw, bh)
        assert ww >= mask_crop.MIN_SIDE and wh >= mask_crop.MIN_SIDE
        assert ww % mask_crop.GRID == 0 and wh % mask_crop.GRID == 0
        # Swapping box axes swaps working axes.
        assert mask_crop.working_size(bh, bw) == (wh, ww)


def test_mask_crop_radius_widened_inputs_and_paste_back() -> None:
    rng = random.Random(0xC8090004)
    for _ in range(8):
        w = rng.choice([64, 128, 256])
        h = rng.choice([64, 128, 256])
        src = _rand_rgb(rng, w, h)
        mask = _random_mask(rng, w, h, 4)
        crop = mask_crop.region(mask, MaskCropSpec(pad=16))

        rad = mask_crop.radius(crop)
        assert rad >= refine_rules.LATENT_BLOCK
        assert rad >= 3

        empty = Image.new("L", (w, h), 0)
        assert mask_crop.widened(empty, rad).getbbox() is None

        inputs = mask_crop.crop_inputs(src, mask, crop)
        assert inputs.image.mode == "RGB" and inputs.image.size == crop.working
        assert inputs.mask.mode == "L" and inputs.mask.size == crop.working
        assert inputs.pipeline_mask.mode == "L" and inputs.pipeline_mask.size == crop.working
        assert set(np.unique(np.asarray(inputs.mask))) <= {0, 255}
        assert set(np.unique(np.asarray(inputs.pipeline_mask))) <= {0, 255}

        replacement = _rand_rgb(rng, *crop.working)
        pasted = mask_crop.paste_back(src, replacement, crop.box)
        assert pasted.size == src.size and pasted.mode == "RGB"
        x1, y1, x2, y2 = crop.box
        src_arr = np.asarray(src)
        out_arr = np.asarray(pasted)
        keep = np.ones((h, w), dtype=bool)
        keep[y1:y2, x1:x2] = False
        assert np.array_equal(out_arr[keep], src_arr[keep])


def test_mask_crop_invalid_inputs_refusals() -> None:
    empty = Image.new("L", (64, 64), 0)
    with pytest.raises(ValueError, match="paints nothing"):
        mask_crop.region(empty, MaskCropSpec())

    off_grid = Image.new("L", (65, 64), 255)
    with pytest.raises(ValueError, match="off the 16-pixel grid"):
        mask_crop.region(off_grid, MaskCropSpec())

    painted = Image.new("L", (64, 64), 255)
    with pytest.raises(ValueError, match="no masked-area rule"):
        mask_crop.region(painted, SimpleNamespace(rule="bbox8", pad=0, tier=1))
    for bad_pad in (-8, 264, 12):
        with pytest.raises(ValueError, match="masked-area padding"):
            mask_crop.region(painted, SimpleNamespace(rule="bbox16", pad=bad_pad, tier=1))
    with pytest.raises(ValueError, match="not a working tier"):
        mask_crop.working_size(64, 64, tier=2)

    crop = mask_crop.region(painted, MaskCropSpec())
    with pytest.raises(ValueError, match="cannot crop"):
        mask_crop.crop_inputs(Image.new("RGB", (64, 64)), Image.new("L", (32, 32), 255), crop)


# ================================================================ tiled_refine


def test_tiled_refine_tile_mask_coverage_and_weights() -> None:
    canvas_w, canvas_h = tiled_refine.RECIPE.size
    covered_any = np.zeros((canvas_h, canvas_w), dtype=bool)
    weight_sum = np.zeros((canvas_h, canvas_w), dtype=np.int64)

    for ordinal, (_, (x1, y1, x2, y2)) in enumerate(tiled_refine._LAYOUT):
        with closing(tiled_refine.tile_mask(ordinal)) as mask:
            assert mask.mode == "L"
            assert mask.size == (canvas_w, canvas_h)
            arr = np.asarray(mask)
            assert arr.min() >= 0 and arr.max() <= 255

            # Strictly zero outside the tile's paint box.
            outside = np.ones((canvas_h, canvas_w), dtype=bool)
            outside[y1:y2, x1:x2] = False
            assert (arr[outside] == 0).all()

            # Strictly positive everywhere inside the tile's paint box.
            inside = arr[y1:y2, x1:x2]
            assert (inside > 0).all()

            # Canvas borders on this tile stay at 255 outside interior ramps.
            feather = tiled_refine.RECIPE.feather
            if x1 == 0:
                edge = inside[:-feather, 0] if y1 == 0 else inside[feather:, 0]
                assert (edge == 255).all()
            if x2 == canvas_w:
                edge = inside[:-feather, -1] if y1 == 0 else inside[feather:, -1]
                assert (edge == 255).all()
            if y1 == 0:
                edge = inside[0, :-feather] if x1 == 0 else inside[0, feather:]
                assert (edge == 255).all()
            if y2 == canvas_h:
                edge = inside[-1, :-feather] if x1 == 0 else inside[-1, feather:]
                assert (edge == 255).all()

            # Verify exact feather formula on a deterministic sample of interior edges.
            expected_x = np.full(x2 - x1, 255, dtype=np.int32)
            expected_y = np.full(y2 - y1, 255, dtype=np.int32)
            xs = np.arange(x1, x2)
            ys = np.arange(y1, y2)
            if x1 > 0:
                expected_x = np.minimum(expected_x, np.maximum(1, (xs - x1 + 1) * 255 // tiled_refine.RECIPE.feather))
            if x2 < canvas_w:
                expected_x = np.minimum(expected_x, np.maximum(1, (x2 - xs) * 255 // tiled_refine.RECIPE.feather))
            if y1 > 0:
                expected_y = np.minimum(expected_y, np.maximum(1, (ys - y1 + 1) * 255 // tiled_refine.RECIPE.feather))
            if y2 < canvas_h:
                expected_y = np.minimum(expected_y, np.maximum(1, (y2 - ys) * 255 // tiled_refine.RECIPE.feather))
            assert np.array_equal(inside, np.minimum(expected_y[:, None], expected_x[None, :]).astype(np.uint8))

            covered_any |= arr > 0
            weight_sum += arr

    # 100% pixel coverage and non-zero total feather weight across the entire 2048x2048 canvas.
    assert covered_any.all()
    assert (weight_sum > 0).all()


def test_tiled_refine_build_plan_randomized_seeds_and_sources() -> None:
    rng = random.Random(0x711E0001)
    canvas_w, canvas_h = tiled_refine.RECIPE.size
    test_seeds = [0, 12346, seeds.MAX_SEED, rng.randint(0, seeds.MAX_SEED)]

    seen_hashes: set[str] = set()
    for idx, seed in enumerate(test_seeds):
        color = (idx * 29 % 256, idx * 53 % 256, idx * 97 % 256)
        with closing(Image.new("RGB", (canvas_w, canvas_h), color)) as source:
            plan = tiled_refine.build_plan(source, seed)
            plan2 = tiled_refine.build_plan(source, seed)
            assert plan == plan2
            assert plan.source_rgb_sha256 not in seen_hashes
            seen_hashes.add(plan.source_rgb_sha256)

            assert len(plan.tiles) == tiled_refine.TILE_COUNT
            covered = np.zeros((canvas_h, canvas_w), dtype=bool)
            for ordinal, tile in enumerate(plan.tiles):
                assert tile.ordinal == ordinal
                assert tile.seed == seeds.wrap_seed(seed + ordinal)
                assert 0 <= tile.seed <= seeds.MAX_SEED

                px1, py1, px2, py2 = tile.paint_box
                cx1, cy1, cx2, cy2 = tile.crop_box
                assert 0 <= px1 < px2 <= canvas_w and 0 <= py1 < py2 <= canvas_h
                assert 0 <= cx1 < cx2 <= canvas_w and 0 <= cy1 < cy2 <= canvas_h
                assert cx1 <= px1 and cy1 <= py1 and px2 <= cx2 and py2 <= cy2
                assert all(v % 16 == 0 for v in (*tile.paint_box, *tile.crop_box, *tile.working))
                covered[py1:py2, px1:px2] = True
            assert covered.all()


def test_tiled_refine_invalid_refusals() -> None:
    for bad_ordinal in (-1, 4, True, 1.0, "0"):
        with pytest.raises(ValueError):
            tiled_refine.tile_mask(bad_ordinal)  # type: ignore[arg-type]

    with closing(Image.new("RGB", (2048, 2048), (0, 0, 0))) as good:
        for bad_seed in (-1, seeds.MAX_SEED + 1, True, 1.5, "12"):
            with pytest.raises(ValueError):
                tiled_refine.build_plan(good, bad_seed)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            tiled_refine.build_plan(good, 1, recipe=replace(tiled_refine.RECIPE, feather=32))

    for bad_mode, bad_size in (("RGBA", (2048, 2048)), ("L", (2048, 2048)), ("RGB", (1024, 1024))):
        with closing(Image.new(bad_mode, bad_size)) as bad_img:
            with pytest.raises(ValueError):
                tiled_refine.build_plan(bad_img, 1)


# ==================================================================== detailer


def test_detailer_in_source_and_mask_box_invariants() -> None:
    rng = random.Random(0xDE7A0001)
    for _ in range(150):
        w = rng.randint(1, 512)
        h = rng.randint(1, 512)
        x1 = rng.randint(-64, w + 32)
        y1 = rng.randint(-64, h + 32)
        x2 = rng.randint(-32, w + 64)
        y2 = rng.randint(-32, h + 64)
        expected = 0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h
        assert detailer.in_source((x1, y1, x2, y2), w, h) is expected

        if expected:
            region = detailer.Region(id="r", kind="face", box=(x1, y1, x2, y2), confidence=0.5, detector="d")
            prev = detailer.mask_box(w, h, region, 0)
            assert prev == (x1, y1, x2, y2)
            for pad in (1, 8, 32, 256, 1024):
                mb = detailer.mask_box(w, h, region, pad)
                assert detailer.in_source(mb, w, h)
                assert mb[0] <= prev[0] and mb[1] <= prev[1]
                assert mb[2] >= prev[2] and mb[3] >= prev[3]
                prev = mb


def test_detailer_overlap_invariants() -> None:
    rng = random.Random(0xDE7A0002)
    for _ in range(150):
        ax1, ay1 = rng.randint(0, 100), rng.randint(0, 100)
        ax2, ay2 = rng.randint(ax1, 150), rng.randint(ay1, 150)
        bx1, by1 = rng.randint(0, 100), rng.randint(0, 100)
        bx2, by2 = rng.randint(bx1, 150), rng.randint(by1, 150)
        a, b = (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2)
        iou = detailer.overlap(a, b)
        assert iou == detailer.overlap(b, a)
        assert 0.0 <= iou <= 1.0
        if ax1 < ax2 and ay1 < ay2:
            assert detailer.overlap(a, a) == 1.0
        else:
            assert detailer.overlap(a, a) == 0.0

    # Nested exact ratio and touching edges.
    assert math.isclose(detailer.overlap((0, 0, 10, 10), (2, 2, 7, 7)), 25.0 / 100.0)
    assert detailer.overlap((0, 0, 10, 10), (10, 0, 20, 10)) == 0.0


def test_detailer_region_order_is_total_and_deterministic() -> None:
    rng = random.Random(0xDE7A0003)
    items: list[detailer.ReviewRegion] = []
    for i in range(60):
        x1 = rng.randint(0, 200)
        y1 = rng.randint(0, 200)
        box = (x1, y1, x1 + rng.randint(1, 50), y1 + rng.randint(1, 50))
        kind = rng.choice(("face", "hand"))
        variant = i % 3
        if variant == 0:
            items.append(
                detailer.Region(id=f"r{i}", kind=kind, box=box, confidence=rng.random(), detector=rng.choice(("a", "b")))
            )
        elif variant == 1:
            items.append(detailer.DrawnRegion(id=f"r{i}", kind=kind, box=box, origin="drawn"))
        else:
            dbox = (max(0, x1 - 2), max(0, y1 - 2), box[2] + 2, box[3] + 2)
            items.append(
                detailer.CorrectedRegion(
                    id=f"r{i}", kind=kind, box=box, confidence=rng.random(),
                    detector=rng.choice(("a", "b")), origin="corrected", detected_box=dbox,
                )
            )
    baseline = sorted(items, key=detailer.region_order)
    for _ in range(5):
        shuffled = list(items)
        rng.shuffle(shuffled)
        assert sorted(shuffled, key=detailer.region_order) == baseline


def test_detailer_region_mask_invariants() -> None:
    rng = random.Random(0xDE7A0004)
    for _ in range(80):
        w = rng.randint(1, 256)
        h = rng.randint(1, 256)
        x1 = rng.randrange(w)
        y1 = rng.randrange(h)
        x2 = rng.randint(x1 + 1, w)
        y2 = rng.randint(y1 + 1, h)
        pad = rng.choice([0, 1, 8, 32, 200])
        feather = rng.choice([0, 1, 2, 5, 16, 64, 509])
        region = detailer.Region(id="r", kind="face", box=(x1, y1, x2, y2), confidence=0.8, detector="d")
        mb = detailer.mask_box(w, h, region, pad)

        with closing(detailer.region_mask(w, h, region, pad, feather)) as pic:
            with closing(detailer.region_mask(w, h, region, pad, feather)) as pic2:
                assert pic.mode == "L"
                assert pic.size == (w, h)
                assert pic.tobytes() == pic2.tobytes()
            arr = np.asarray(pic)
            assert arr.min() >= 0 and arr.max() <= 255
            # For feather <= 509, level >= 1 holds everywhere inside mask_box.
            assert pic.getbbox() == mb
            if feather == 0:
                a, b, c, d = mb
                assert (arr[b:d, a:c] == 255).all()


def test_detailer_region_mask_feather_510_breaks_mask_box_contract() -> None:
    # Both feather=510 and source 1200x1200 are well within DetailerPlan bounds.
    region = detailer.Region(id="r1", kind="face", box=(10, 10, 1040, 1040), confidence=0.9, detector="d")
    mb = detailer.mask_box(1200, 1200, region, padding=0)
    with closing(detailer.region_mask(1200, 1200, region, padding=0, feather=510)) as pic:
        # mask_box's docstring promises the exact clipped nonzero extent of box-feather-v1.
        assert pic.getbbox() == mb


def test_detailer_normalize_regions_invariants() -> None:
    rng = random.Random(0xDE7A0005)
    for _ in range(80):
        w = rng.randint(16, 512)
        h = rng.randint(16, 512)
        threshold = rng.uniform(0.0, 1.0)
        nms_iou = rng.uniform(0.0, 0.99)
        count = rng.randint(0, 40)
        raw = []
        for _ in range(count):
            # Include fractional boxes extending slightly outside the image.
            ax = rng.uniform(-10.0, w - 0.1)
            ay = rng.uniform(-10.0, h - 0.1)
            bx = rng.uniform(max(0.1, ax + 0.01), w + 10.0)
            by = rng.uniform(max(0.1, ay + 0.01), h + 10.0)
            raw.append({
                "kind": rng.choice(("face", "hand")),
                "box": [ax, ay, bx, by],
                "confidence": rng.uniform(0.0, 1.0),
                "detector": rng.choice(("det-a", "det-b")),
            })

        result = detailer.normalize_regions(raw, w, h, threshold=threshold, nms_iou=nms_iou)
        shuffled = list(raw)
        rng.shuffle(shuffled)
        assert detailer.normalize_regions(shuffled, w, h, threshold=threshold, nms_iou=nms_iou) == result
        assert result == sorted(result, key=detailer.region_order)
        assert len({r.id for r in result}) == len(result)

        for i, r in enumerate(result):
            assert detailer.in_source(r.box, w, h)
            assert r.confidence >= threshold
            for other in result[i + 1 :]:
                if r.kind == other.kind:
                    assert detailer.overlap(r.box, other.box) <= nms_iou


def test_detailer_normalize_regions_duplicate_ids_at_nms_iou_one() -> None:
    raw = [
        {"kind": "face", "box": [10, 10, 50, 50], "confidence": 0.9, "detector": "d"},
        {"kind": "face", "box": [10, 10, 50, 50], "confidence": 0.8, "detector": "d"},
    ]
    result = detailer.normalize_regions(raw, 200, 200, threshold=0.5, nms_iou=1.0)
    assert len({r.id for r in result}) == len(result)


def test_detailer_normalize_regions_refusals() -> None:
    valid = {"kind": "face", "box": [10, 10, 20, 20], "confidence": 0.8, "detector": "d"}
    for bad_box in (
        [math.nan, 0, 10, 10],
        [0, math.inf, 10, 10],
        [True, 0, 10, 10],
        [10, 10, 10, 20],
        [10, 20, 20, 10],
        [-20, -20, 0, 0],
        [100, 0, 120, 20],
        [0, 0, 10],
    ):
        with pytest.raises(ValueError):
            detailer.normalize_regions([{**valid, "box": bad_box}], 100, 100)

    with pytest.raises(ValueError, match="too many candidate"):
        detailer.normalize_regions([valid] * (detailer.MAX_CANDIDATES + 1), 100, 100)
    for bad_dim in (0, -1, True, 100.0):
        with pytest.raises(ValueError, match="positive integers"):
            detailer.normalize_regions([], bad_dim, 100)  # type: ignore[arg-type]
    for bad_thresh in (-0.1, 1.1, math.nan, math.inf):
        with pytest.raises(ValueError, match="finite fractions"):
            detailer.normalize_regions([], 100, 100, threshold=bad_thresh)


def test_detailer_hands_overlap_invariants() -> None:
    rng = random.Random(0xDE7A0006)
    for _ in range(100):
        ax1, ay1 = rng.uniform(-50.0, 50.0), rng.uniform(-50.0, 50.0)
        ax2, ay2 = ax1 + rng.uniform(0.1, 50.0), ay1 + rng.uniform(0.1, 50.0)
        bx1, by1 = rng.uniform(-50.0, 50.0), rng.uniform(-50.0, 50.0)
        bx2, by2 = bx1 + rng.uniform(0.1, 50.0), by1 + rng.uniform(0.1, 50.0)
        a, b = (ax1, ay1, ax2, ay2), (bx1, by1, bx2, by2)
        val = hands._overlap(a, b)
        assert math.isclose(val, hands._overlap(b, a), rel_tol=1e-12, abs_tol=1e-12)
        assert 0.0 <= val <= 1.0
        assert math.isclose(hands._overlap(a, a), 1.0, rel_tol=1e-12)
        assert math.isclose(val, detailer.overlap(a, b), rel_tol=1e-12, abs_tol=1e-12)


def test_detailer_hands_decode_palms_zero_area_collapse() -> None:
    boxes = np.zeros((1, 2016, 18), dtype=np.float32)
    scores = np.full((1, 2016, 1), -10.0, dtype=np.float32)
    for idx in (0, 1):
        boxes[0, idx, 0] = 10000.0
        boxes[0, idx, 1] = 10000.0
        boxes[0, idx, 2] = 1e-12
        boxes[0, idx, 3] = 1e-12
        scores[0, idx, 0] = 10.0
    # A clean ValueError refusal or empty/valid return is acceptable; ZeroDivisionError is the bug.
    try:
        hands.decode_palms(np, boxes, scores, 1024.0, np.array([0.0, 0.0]))
    except ValueError:
        pass
