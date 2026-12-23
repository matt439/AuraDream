"""Shared search-exclusion fixture helpers."""
from __future__ import annotations

from PIL import Image

from backend.schemas import GenerateRequest


def keep(store, prompt="a fox in the snow", *, seed=1, model_id="krea/Krea-2-Turbo", run_id=None, **fields):
    request = {"prompt": prompt, "width": 256, "height": 256, "steps": 8, "guidance_scale": 0.0, **fields}
    return store.save_image(
        Image.new("RGB", (request["width"], request["height"])), GenerateRequest(**request),
        seed=seed, duration_ms=1, model_id=model_id, job_id=run_id, run_id=run_id,
    )


def ids(store, query, **options):
    return sorted(r.id for r in store.list_images(search=query, limit=500, **options)[0])
