"""Shared helpers for the bundle and gallery-lock tests: save, export, a destination gallery, snapshots."""
from __future__ import annotations

import dataclasses
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image, ImageDraw

from backend import bundles, storage, tiled_refine_admission
from backend import tiled_refine_contract as tiled
from backend.api.bundle_browse import VIEW_HEADER
from backend.bundles.manager import BROWSE_PREFIX, RESTORE_PATH
from backend.schemas import GenerateRequest


def save_source(prompt="source", seed=1, **kwargs):
    variables = kwargs.pop("variables", None)
    return storage.save_image(
        Image.new("RGB", (256, 256), (seed % 256, 24, 80)),
        GenerateRequest(prompt=prompt, width=256, height=256, steps=28, **kwargs),
        seed=seed, duration_ms=1234 + seed, model_id="test/model",
        job_id="job-one", run_id="run-one", quantization="fp8", variables=variables,
    )


def export_all():
    return bundles.export_bundle(expected=bundles.preview()["records"])


def use_destination(store, monkeypatch, tmp_path):
    settings = dataclasses.replace(
        store.settings, db_path=tmp_path / "destination.db", outputs_dir=tmp_path / "destination",
    )
    monkeypatch.setattr(storage, "settings", settings)
    storage.init_db()
    return settings


def bundle_snapshot(store):
    with closing(sqlite3.connect(store.settings.db_path)) as conn:
        rows = conn.execute("SELECT * FROM images ORDER BY id").fetchall()
    files = {
        path.relative_to(store.settings.outputs_dir).as_posix(): path.read_bytes()
        for path in store.settings.outputs_dir.rglob("*") if path.is_file()
    }
    return rows, files


def png_metadata(path):
    with Image.open(path) as image:
        return json.loads(image.info["auradream"])


def locked_database(staged):
    raise sqlite3.OperationalError("database is locked")


# The child reserves the gallery, says so, and keeps it until its stdin has a
# line (or closes) - so the test, not a sleep, decides when it lets go.
_HOLDING_CHILD = """
from pathlib import Path
import sys
from backend.gallery_lock import hold
with hold(Path(sys.argv[1])):
    print('held', flush=True)
    sys.stdin.readline()
"""


def holding_child(db_path):
    child = subprocess.Popen(
        [sys.executable, "-c", _HOLDING_CHILD, str(db_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    assert child.stdout.readline().strip() == "held"
    return child


def _finish(client, operation_id):
    until = time.monotonic() + 10
    while time.monotonic() < until:
        state = client.get("/api/gallery/bundles/status").json()
        if state["id"] == operation_id and state["state"] != "running":
            return state
        time.sleep(0.01)
    raise AssertionError("bundle operation did not finish")


def _open(client, path, password=None):
    response = client.post(BROWSE_PREFIX, json={"name": path.name, "password": password})
    assert response.status_code == 200, response.text
    return {VIEW_HEADER: response.json()["token"]}


def _selected(client, headers, image_id, include=()):
    response = client.post(RESTORE_PATH, headers=headers, json={"image_id": image_id, "include_ids": list(include)})
    assert response.status_code == 202, response.text
    assert response.json()["operation"] == "restore"
    return response.json()["id"]


def _mask(size=(256, 256), box=(0, 0, 128, 64)) -> Image.Image:
    image = Image.new("L", size, 0)
    image.paste(255, box)
    return image


def _inpainted(source, digest, *, seed=2, prompt="a red scarf"):
    return storage.save_image(
        Image.new("RGB", (source.width, source.height), (200, 10, 10)),
        GenerateRequest(prompt=prompt, width=source.width, height=source.height, steps=28,
                        refine=source.id, strength=0.6, mask=digest),
        seed=seed, duration_ms=10, model_id="test/model", job_id="job-one", run_id="run-one",
    )


def _inpaint_gallery():
    """A source, an inpaint of it under one mask, and a second mask nothing names."""
    source = save_source("source", 1)
    digest, _ = storage.store_mask(_mask())
    unused, _ = storage.store_mask(_mask(box=(0, 0, 16, 16)))
    return source, _inpainted(source, digest), digest, unused


def save_tiled_refine():
    with closing(Image.new("RGB", tiled.ROOT_SIZE, (15, 28, 61))) as root_image:
        ImageDraw.Draw(root_image).rectangle((33, 17, 400, 700), fill=(230, 75, 140))
        root = storage.save_image(root_image, GenerateRequest(prompt="root"), 1, 0, tiled.MODEL_ID)
    spec = tiled_refine_admission.bind_source(tiled.TiledRefineSpec(source=root.id, recipe=tiled.RECIPE_NAME))
    request = GenerateRequest(
        prompt="keep the building", negative_prompt="blur", width=tiled.CANVAS_SIZE[0], height=tiled.CANVAS_SIZE[1],
        steps=tiled.STEPS, guidance_scale=tiled.GUIDANCE_SCALE, strength=tiled.STRENGTH, tiled_refine=spec,
    ).applied(negative_prompt_supported=True, cfg_threshold=1.0)
    with closing(Image.new("RGB", tiled.CANVAS_SIZE, (26, 56, 122))) as result:
        child = storage.save_image(result, request, 2, 0, tiled.MODEL_ID, quantization=tiled.QUANTIZATION)
    return root, child, spec


def backup(**kwargs):
    return Path(bundles.export_bundle(keep_gallery=True, **kwargs)["path"])
