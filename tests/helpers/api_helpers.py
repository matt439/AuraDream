"""Driving the app through TestClient: submit, follow the stream, wait."""
from __future__ import annotations

import json
import time

from backend.config import settings

ORIGIN = f"http://127.0.0.1:{settings.port}"

# The analyser's comparison, in the order written - which is not alphabetical,
# so a sheet sorted by label would put `original` last.
VARIANTS = [
    {"label": "rewrite", "prompt": "A woman in a yellow raincoat holds a red umbrella."},
    {"label": "original", "prompt": "a red umbrella held by a woman in a yellow raincoat"},
    {"label": "reordered", "prompt": "a woman in a yellow raincoat holding a red umbrella"},
]
TEXTS = [variant["prompt"] for variant in VARIANTS]
LABELS = [variant["label"] for variant in VARIANTS]


def stream_job(client, job_id):
    events = []
    with client.stream("GET", f"/api/jobs/{job_id}/stream") as response:
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[len("data: "):])
            events.append(event)
            if event["type"] == "done":
                break
    return events


def run_one(client, **payload):
    body = {"prompt": "a lighthouse in fog", "width": 256, "height": 256, **payload}
    job_id = client.post("/api/generate", json=body).json()["job_id"]
    return job_id, stream_job(client, job_id)


def until(predicate, timeout=30.0, *, interval=0.01, message="timed out"):
    """Poll `predicate` until it answers something truthy, and return that.

    The timeout is in seconds, not milliseconds: CI's runners are slow, and a
    test racing a clock needs the margin (AGENTS.md, Tests).
    """
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(message)
        time.sleep(interval)


def wait_for(client, job_id, predicate, timeout=30.0):
    def matched():
        snapshot = client.get(f"/api/jobs/{job_id}").json()
        return snapshot if predicate(snapshot) else None

    return until(matched, timeout, message="timed out waiting for the job")


def wait_for_status(client, timeout=30.0, **expected):
    """Poll /api/status until every given field has its value; return the body."""
    def matched():
        body = client.get("/api/status").json()
        return body if all(body.get(key) == value for key, value in expected.items()) else None

    return until(matched, timeout, message=f"status never reached {expected}")


def run_grid(client, **payload):
    body = {"prompt": "a lighthouse in fog", "width": 256, "height": 256, **payload}
    response = client.post("/api/grid", json=body)
    assert response.status_code == 200, response.text
    job_id = response.json()["job_id"]
    return job_id, stream_job(client, job_id)


def _inpaint_source(client, size: int = 256) -> dict:
    """An image to inpaint: a new render of `size` square, its record."""
    run_one(client, width=size, height=size)
    return client.get("/api/gallery").json()["items"][0]


def _inpaint_mask_png(size=(256, 256), box=(0, 0, 128, 64), mode="L", level=255) -> bytes:
    """A mask's PNG: black, with `box` painted at `level`."""
    import io

    from PIL import Image

    image = Image.new(mode, size, 0)
    image.paste(level if mode == "L" else (level,) * len(mode), box)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _inpaint_upload(client, source: int, data: bytes):
    return client.post(
        "/api/masks", params={"source": source}, content=data, headers={"content-type": "image/png"}
    )


def _inpaint_stored(client, record: dict, **kwargs) -> str:
    response = _inpaint_upload(client, record["id"], _inpaint_mask_png((record["width"], record["height"]), **kwargs))
    assert response.status_code == 200, response.text
    return response.json()["hash"]


def _inpaint_body(record: dict, mask: str, **extra) -> dict:
    return {
        "prompt": "a red scarf", "width": record["width"], "height": record["height"], "steps": 10,
        "refine": record["id"], "strength": 0.6, "mask": mask, **extra,
    }


def _inpainted(client, fake, prompt="1girl, red hair, long hair") -> tuple[dict, dict, str]:
    record = _inpaint_source(client)
    digest = _inpaint_stored(client, record)
    _, events = run_one(client, **_inpaint_body(record, digest, prompt=prompt, seed=9))
    assert events[-1]["status"] == "done"
    return record, events[-1]["images"][0], digest
