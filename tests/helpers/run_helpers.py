"""Shared run-finish, more-seeds, and run-persistence builders."""
from __future__ import annotations

import time
import uuid

from PIL import Image

from backend import grid, main
from backend.config import settings
from backend.schemas import GenerateRequest, ImageRecord
from tests.helpers.api_helpers import stream_job


def cell(seed, *, prompt="a retained fox", batch=1, **fields):
    return grid.Cell(
        request=GenerateRequest(**{"prompt": prompt, "width": 256, "height": 256, "steps": 1,
                                   "num_images": batch, **fields}),
        seed=seed, label=f"seed {seed}", variables={"take": str(seed)},
    )


def retain(store, cells, run="retained-night", *, model=None, quant=None, metadata=None, completed=(), origin="grid"):
    job_id = uuid.uuid4().hex[:12]
    first = cells[0]
    store.retain_run_job({
        "job_id": job_id, "run_id": run, "created_at": time.time(), "origin": origin,
        "model_id": model or settings.model_id, "quantization": quant or settings.quantization,
        "width": first.request.width, "height": first.request.height,
        "batch": first.request.num_images, "comparison": bool((metadata or {}).get("comparison")),
        "metadata": {"grid": True, **(metadata or {})},
    }, cells)
    if completed:
        store.finish_run_job(job_id, {"status": "done", "reached": len(cells),
                                     "completed_indices": list(completed), "failed_indices": [],
                                     "stopped_by": None, "finished_at": time.time()})
    return run


def finish_preview(client, run):
    response = client.post(f"/api/runs/{run}/finish/preview")
    assert response.status_code == 200, response.text
    return response.json()


def finish(client, run, answer=None):
    body = {"expected": answer["pin"]} if answer is not None else {}
    response = client.post(f"/api/runs/{run}/finish", json=body)
    assert response.status_code == 200, response.text
    done = stream_job(client, response.json()["job_id"])[-1]
    assert done["status"] == "done", done
    return response.json(), done


def more_seeds_preview(client, **body):
    response = client.post("/api/more-seeds/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def queue(client, **body):
    response = client.post("/api/more-seeds", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def plant(store, prompt, *, seed, width=256, height=256, model_id=None, run_id=None, batch=None,
          quantization=None, **settings_):
    fields = {"steps": 2, "guidance_scale": 1.5, **settings_}
    return store.save_image(
        Image.new("RGB", (width, height)),
        GenerateRequest(prompt=prompt, width=width, height=height, **fields),
        seed=seed, duration_ms=1, model_id=model_id or settings.model_id, run_id=run_id, batch=batch,
        quantization=quantization,
    )


def record(id_, seed, *, run_id="r", job_id="j", prompt="a fox", batch=None, **fields):
    fields = {"width": 256, "height": 256, "steps": 8, "guidance_scale": 1.5, **fields}
    return ImageRecord(
        id=id_, filename=f"{id_}.png", url=f"/outputs/{id_}.png", prompt=prompt, negative_prompt=None,
        seed=seed, model_id="m", run_id=run_id, job_id=job_id, batch=batch, duration_ms=1,
        created_at="2026-10-10T00:00:00", **fields,
    )


def cells(prompt="a lighthouse", *, seed=10):
    return [grid.Cell(GenerateRequest(prompt=prompt, width=256, height=256), seed)]


def definition(cells, *, job_id="saved-job", run_id="saved-run", created_at=1.0):
    request = cells[0].request
    return {
        "job_id": job_id, "run_id": run_id, "created_at": created_at,
        "origin": "comparison", "model_id": "test/model", "quantization": "fp8",
        "width": request.width, "height": request.height, "batch": request.num_images,
        "comparison": True,
        "metadata": {"grid": True, "prompt_template": "a {subject}", "budget_minutes": 17,
                     "swap": None, "refine_batch": None, "more_seeds": None},
    }
