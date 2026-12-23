"""Shared mask-crop, outpaint, detailer-chain, and PNG-chunk rewrite helpers."""
from __future__ import annotations

import json

from PIL import Image, PngImagePlugin

from backend import grid, storage
from backend.detailer import (
    CorrectedRegion,
    DetailerPlan,
    DetectorFacts,
    DrawnRegion,
    Region,
    StoredDetailer,
    region_mask,
)
from backend.instruction_edit import descriptor_from_image
from backend.metadata import PNG_MASK_KEY, PNG_METADATA_KEY
from backend.schemas import GenerateRequest, Outpaint
from tests.helpers.bundle_helpers import png_metadata, save_source

PAINTED = (48, 64, 112, 96)
BOX, WORKING = (16, 32, 144, 128), (1200, 896)
SPEC = {"left": 32, "right": 16, "band": 16}


def _mask(box=PAINTED) -> Image.Image:
    image = Image.new("L", (256, 256), 0)
    image.paste(255, box)
    return image


def _cropped(source, *, pad=32, seed=2, box=PAINTED, region=None, crop=True, duration_ms=10,
             model_id="test/model", steps=28, strength=0.6):
    digest, _ = storage.store_mask(_mask(box))
    request = GenerateRequest(
        prompt="a red scarf", width=256, height=256, steps=steps, refine=source.id, strength=strength,
        mask=digest, mask_crop={"pad": pad} if crop else None,
    )
    return storage.save_image(
        Image.new("RGB", (256, 256), (200, 10, 10)), request, seed=seed, duration_ms=duration_ms,
        model_id=model_id, job_id="job-one", run_id="run-one", mask_region=region,
    )


def _rewrite_png(store, record, *, drop=(), meta=None, parameters=None) -> None:
    """`record`'s PNG with some text chunks dropped or replaced, its pixels as they were."""
    path = store.settings.outputs_dir / record.filename
    with Image.open(path) as image:
        image.load()
        info = PngImagePlugin.PngInfo()
        for key, value in image.info.items():
            if not isinstance(value, str) or key in drop:
                continue
            if key == PNG_METADATA_KEY and meta is not None:
                value = json.dumps(meta)
            if key == "parameters" and parameters is not None:
                value = parameters
            info.add_itxt(key, value)
        image.save(path, format="PNG", pnginfo=info)


def _as_an_older_build_left_it(store, record) -> None:
    """What an older build's import leaves: no columns, no chunk key - and
    the A1111 line, which its rewrite never touches."""
    with store._session() as conn:
        conn.execute("UPDATE images SET mask_crop = NULL, mask_crop_box = NULL WHERE id = ?", (record.id,))
    meta = png_metadata(store.settings.outputs_dir / record.filename)
    meta.pop("mask_crop")
    _rewrite_png(store, record, meta=meta)


def _outpainted(source, spec=SPEC, *, seed=2):
    shape = Outpaint(**spec)
    width, height = source.width + shape.left + shape.right, source.height + shape.top + shape.bottom
    request = GenerateRequest(
        prompt="a wider view", width=width, height=height, steps=28, refine=source.id, strength=0.9,
        outpaint=spec,
    )
    (cell,) = storage.stamp_outpaints([grid.Cell(request=request, seed=seed)])
    return storage.save_image(
        Image.new("RGB", (width, height), (10, 200, 10)), cell.request, seed=seed, duration_ms=10,
        model_id="test/model", job_id="job-one", run_id="run-one",
    )


def _strip_mask(store, record) -> None:
    store.mask_path(record.mask).unlink()
    _rewrite_png(store, record, drop=(PNG_MASK_KEY,))


def chain(store, *, edited=False):
    source = save_source("original", seed=42)
    with Image.open(store.settings.outputs_dir / source.filename) as picture:
        proof = descriptor_from_image(source.filename, picture)
    detector = DetectorFacts(
        id="owned-fixture", runtime="fixture", version="1", asset_revision="1", asset_sha256="1" * 64,
        preprocessing="fixture RGB pixels",
    )
    regions = [
        Region(id="face", kind="face", box=(24, 24, 72, 72), confidence=0.9, detector=detector.id),
        Region(id="hand", kind="hand", box=(120, 120, 180, 180), confidence=0.8, detector=detector.id),
    ]
    if edited:
        regions = [
            CorrectedRegion(**regions[0].model_dump(), detected_box=(10, 24, 72, 72), origin="corrected"),
            DrawnRegion(id="hand", kind="hand", box=regions[1].box, origin="drawn"),
        ]
    masks = []
    for region in regions:
        with region_mask(256, 256, region, 8, 4) as mask:
            masks.append(store.store_mask(mask)[0])
    plan = DetailerPlan(
        version="detailer-v2" if edited else "detailer-v1",
        source_id=source.id, source=proof, detectors=[detector], candidates=regions,
        accepted=[region.id for region in regions], masks=masks, padding=8, feather=4,
        threshold=0.5, nms_iou=0.5, base_seed=100,
        recipe={"prompt": "original", "steps": 20, "strength": 0.5, "model_id": "test/model"},
    )
    previous = source
    children = []
    for index, digest in enumerate(masks):
        child = store.save_image(
            Image.new("RGB", (256, 256), (100 + index, 40, 80)),
            GenerateRequest(
                prompt="original", width=256, height=256, steps=20, refine=previous.id,
                mask=digest, strength=0.5, detailer=StoredDetailer(plan=plan, pass_index=index),
            ),
            seed=100 + index, duration_ms=123, model_id="test/model", run_id=plan.group_id,
        )
        children.append(child)
        previous = child
    return source, children
