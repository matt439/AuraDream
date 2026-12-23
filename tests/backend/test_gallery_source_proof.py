"""Regression tests for shared PNG-only, bomb, and link guards (H-030)."""
from __future__ import annotations

import pytest
from PIL import Image

from backend import jobs, refine_admission, refine_qualification
from backend.detailer import admission as detailer_admission
from backend.instruction_edit import descriptor_from_image
from backend.schemas import GenerateRequest


def _save_rgb(store, size=(256, 256)):
    with Image.new("RGB", size, (40, 80, 120)) as image:
        record = store.save_image(
            image, GenerateRequest(prompt="source", width=size[0], height=size[1]),
            seed=1, duration_ms=1, model_id="black-forest-labs/FLUX.1-Krea-dev",
        )
        proof = descriptor_from_image(record.filename, image)
    return record, proof


def _overwrite_as_jpeg(path, size=(256, 256)):
    with Image.new("RGB", size, (40, 80, 120)) as image:
        image.save(path, format="JPEG")


@pytest.mark.parametrize("kind", ["detailer", "refine", "job_detailer"])
def test_source_proof_refuses_non_png_file(store, kind):
    size = (1024, 1024) if kind == "refine" else (256, 256)
    record, proof = _save_rgb(store, size=size)
    path = store.settings.outputs_dir / record.filename
    _overwrite_as_jpeg(path, size=size)

    if kind == "detailer":
        with pytest.raises(ValueError, match="cannot be decoded"):
            detailer_admission.load_source(record.id)
    elif kind == "refine":
        req = GenerateRequest(prompt="p", width=1024, height=1024, refine=record.id)
        with pytest.raises(ValueError, match="could not be read"):
            refine_admission.check_source(req, refine_qualification.ANIMA_TURBO.model_id)
    else:
        with pytest.raises(ValueError, match="cannot be decoded"):
            jobs.JobManager._prove_detailer_source(record.id, proof)


@pytest.mark.parametrize("kind", ["detailer", "refine", "job_detailer"])
def test_source_proof_turns_decompression_bomb_into_value_error(store, monkeypatch, kind):
    size = (1024, 1024) if kind == "refine" else (256, 256)
    record, proof = _save_rgb(store, size=size)

    def boom(*args, **kwargs):
        raise Image.DecompressionBombError("synthetic oversized source")

    monkeypatch.setattr(Image, "open", boom)
    if kind == "detailer":
        with pytest.raises(ValueError, match="cannot be decoded"):
            detailer_admission.load_source(record.id)
    elif kind == "refine":
        req = GenerateRequest(prompt="p", width=1024, height=1024, refine=record.id)
        with pytest.raises(ValueError, match="could not be read"):
            refine_admission.check_source(req, refine_qualification.ANIMA_TURBO.model_id)
    else:
        with pytest.raises(ValueError, match="cannot be decoded"):
            jobs.JobManager._prove_detailer_source(record.id, proof)


@pytest.mark.parametrize("method", ["is_symlink", "is_junction"])
@pytest.mark.parametrize("kind", ["detailer", "refine", "job_detailer"])
def test_source_proof_refuses_linked_file(store, monkeypatch, method, kind):
    size = (1024, 1024) if kind == "refine" else (256, 256)
    record, proof = _save_rgb(store, size=size)
    path = store.settings.outputs_dir / record.filename
    monkeypatch.setattr(type(path), method, lambda self: self == path)

    if kind == "detailer":
        with pytest.raises(ValueError, match="linked file"):
            detailer_admission.load_source(record.id)
    elif kind == "refine":
        req = GenerateRequest(prompt="p", width=1024, height=1024, refine=record.id)
        with pytest.raises(ValueError, match="linked file"):
            refine_admission.check_source(req, refine_qualification.ANIMA_TURBO.model_id)
    else:
        with pytest.raises(ValueError, match="linked file"):
            jobs.JobManager._prove_detailer_source(record.id, proof)
