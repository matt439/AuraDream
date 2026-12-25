"""ControlNet preview, queue and portable gallery source proof without weights."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from PIL import Image

from backend import bundles, controlnet_admission, gallery_delete, model_selection, reindex
from backend.backends import controlnet_runner
from backend.controlnet_contract import SIZE, WEIGHTS, ControlNetPreview, ControlNetSpec
from backend.schemas import GenerateRequest
from backend.tiled_refine_contract import MODEL_ID, OFFLOAD, QUANTIZATION
from tests.helpers.api_helpers import stream_job
from tests.helpers.bundle_helpers import png_metadata, save_source, use_destination


def save_guide(store, gray=False):
    with Image.new("L" if gray else "RGB", SIZE, 73 if gray else (32, 8, 128)) as guide:
        return store.save_image(guide, GenerateRequest(prompt="Guide", width=1024, height=1024),
                                3, 0, MODEL_ID, quantization=QUANTIZATION)


def generate_payload():
    return {
        "prompt": "the final image", "width": 1024, "height": 1024, "steps": 28,
        "guidance_scale": 5, "num_images": 1, "seed": 42,
    }


def save_conditioned(store, spec):
    request = GenerateRequest(**generate_payload(), spatial_conditioning=spec)
    with Image.new("RGB", SIZE, (12, 34, 56)) as image:
        return store.save_image(image, request, 42, 1, MODEL_ID, quantization=QUANTIZATION)


@pytest.mark.parametrize("guide_state", ["proved", "wrong_pixels", "unresolved"])
def test_starred_result_spares_only_a_proved_guide_and_bin_warns_when_it_is_used(store, guide_state):
    with Image.new("RGB", SIZE, "gold") as pixels:
        guide = store.save_imported_source(pixels, "pose-map.png")
    spec = controlnet_admission.preview(ControlNetPreview(source=guide.id, mode="pose"))
    result = save_conditioned(store, spec.model_copy(update={"source": None}) if guide_state == "unresolved" else spec)
    store.set_favorite(result.id, True)
    if guide_state == "wrong_pixels":
        with Image.new("RGB", SIZE, "navy") as pixels:
            pixels.save(store.settings.outputs_dir / guide.filename)

    proved = guide_state == "proved"
    kept = [guide.id] if proved else []
    options = {"model_id": MODEL_ID, "include_unscoped_sources": True}
    preview = gallery_delete.matching_preview(None, live_only=True, **options)
    assert preview["sources"] == kept
    assert preview["sources_kept"] == int(proved)
    moved = gallery_delete.delete_matching(None, keep_favorites=True, to_bin=True, **options)
    assert moved["ids"] == ([] if proved else [guide.id])
    if proved:
        assert gallery_delete.clear_history(keep_favorites=True)["records"] == 0
        gallery_delete.bin_images([guide.id])
    assert gallery_delete.bin_summary()["sources_in_use"] == kept


@pytest.mark.parametrize("mode", ["pose", "depth"])
def test_controlnet_preview_generate_and_refuse_a_changed_guide(client, fake, store, monkeypatch, mode):
    model_selection.select(MODEL_ID, quantization=QUANTIZATION, offload=OFFLOAD)
    guide = save_guide(store, gray=mode == "depth")
    draft = {"source": guide.id, "mode": mode, "strength": 0.8}
    route = "/api/controlnet/preview"
    assert client.post(route, json=draft).status_code == 422
    monkeypatch.setattr(fake, "controlnet_qualified", lambda candidate: candidate == mode)
    status = client.get("/api/status").json()
    assert status["controlnet"][mode]["repo_id"] == WEIGHTS[mode].repo_id
    assert status["controlnet"][mode]["reason"] is None
    with monkeypatch.context() as held:
        reason = "Reload the pinned Animagine XL 4.0 checkpoint before using ControlNet."
        held.setattr(fake, "controlnet_owner_refusal", lambda: reason)
        assert client.get("/api/status").json()["controlnet"][mode]["reason"] == reason
        assert client.post(route, json=draft).status_code == 422
    assert client.post(route, json=draft, headers={
        "X-AuraDream-Model-Revision": str(status["model_revision"] + 1),
    }).status_code == 409
    response = client.post(route, json=draft)
    assert response.status_code == 200, response.text
    proof = response.json()["spatial_conditioning"]
    assert (proof["guide"]["filename"], proof["weight_revision"]) == (guide.filename, WEIGHTS[mode].revision)

    payload = {**generate_payload(), "spatial_conditioning": proof}
    refused = client.post("/api/generate", json={**payload, "num_images": 2})
    assert refused.status_code == 422 and not fake.requests
    queued = client.post("/api/generate", json=payload)
    assert queued.status_code == 200, queued.text
    final = stream_job(client, queued.json()["job_id"])[-1]
    assert final["status"] == "done"
    assert final["images"][0]["spatial_conditioning"] == proof
    record = store.get_image(final["images"][0]["id"])
    assert record.spatial_conditioning == ControlNetSpec.model_validate(proof)
    assert png_metadata(store.settings.outputs_dir / record.filename)["spatial_conditioning"] == proof

    with Image.new("RGB", SIZE, "brown") as changed:
        changed.save(store.settings.outputs_dir / guide.filename)
    refused = client.post("/api/generate", json=payload)
    assert refused.status_code == 422 and "gallery pixels" in refused.text
    assert len(fake.requests) == 1


@pytest.mark.parametrize("include_guide", [False, True])
def test_controlnet_bundle_remaps_only_proven_guide_ids(store, tmp_path, monkeypatch, include_guide):
    guide = save_guide(store)
    proof = controlnet_admission.preview(ControlNetPreview(source=guide.id, mode="pose"))
    result = save_conditioned(store, proof)
    ids = [guide.id, result.id] if include_guide else [result.id]
    packed = bundles.export_bundle(keep_gallery=True, ids=ids)
    assert packed["links_outside"] == int(not include_guide)
    archive = Path(packed["path"])
    with ZipFile(archive) as file:
        assert json.loads(file.read("manifest.json"))["version"] == 4
    destination = use_destination(store, monkeypatch, tmp_path)
    assert save_source("unrelated local image").id == guide.id
    unpacked = bundles.import_bundle(archive)
    assert unpacked["unresolved_references"] == int(not include_guide)
    by_name = {row.filename: row for row in store.list_images()[0]}
    bound = by_name[result.filename].spatial_conditioning
    mapped = by_name[guide.filename].id if include_guide else None
    assert bound == proof.model_copy(update={"source": mapped})
    assert png_metadata(destination.outputs_dir / result.filename)["spatial_conditioning"] == bound.model_dump(mode="json")


@pytest.mark.parametrize("use_db", [False, True])
def test_controlnet_reindex_follows_full_rgb_proof(store, tmp_path, monkeypatch, use_db):
    source = store.settings
    guide = save_guide(store)
    proof = controlnet_admission.preview(ControlNetPreview(source=guide.id, mode="depth"))
    result = save_conditioned(store, proof)
    destination = replace(source, db_path=tmp_path / "new.sqlite3", outputs_dir=tmp_path / "recovered")
    monkeypatch.setattr(store, "settings", destination)
    monkeypatch.setattr(reindex, "settings", destination)
    store.init_db()
    assert save_source("unrelated local image").id == guide.id

    rebuilt = reindex.reindex(source.outputs_dir, database=source.db_path if use_db else None)
    assert rebuilt["unresolved_controlnet_guides"] == 0
    by_name = {row.filename: row for row in store.list_images()[0]}
    mapped = by_name[guide.filename].id
    bound = by_name[result.filename].spatial_conditioning
    assert mapped != guide.id and bound == proof.model_copy(update={"source": mapped})
    assert png_metadata(destination.outputs_dir / result.filename)["spatial_conditioning"] == bound.model_dump(mode="json")


def test_controlnet_cleanup_drops_auxiliary_weights_before_base_offload():
    events = []
    hook = SimpleNamespace(remove=lambda: events.append("remove"))
    controlnet = SimpleNamespace(to=lambda device: events.append(device))
    owner = SimpleNamespace(maybe_free_model_hooks=lambda: events.append("base offload"))
    controlnet_runner._cleanup(owner, controlnet, hook, None)
    assert events == ["remove", "meta", "base offload"]


def test_controlnet_admission_refuses_low_windows_commit_with_available_ram(monkeypatch):
    gib = 1024**3
    cuda = SimpleNamespace(empty_cache=lambda: None, mem_get_info=lambda _: (12 * gib, 16 * gib))
    torch = SimpleNamespace(cuda=cuda)
    monkeypatch.setattr(controlnet_runner, "windows_memory_status", lambda: (64 * gib, 24 * gib, 12 * gib))
    with pytest.raises(ValueError, match="13 GiB of available Windows commit"):
        controlnet_runner._require_headroom(torch)
    monkeypatch.setattr(controlnet_runner, "windows_memory_status", lambda: (64 * gib, 24 * gib, 13 * gib))
    controlnet_runner._require_headroom(torch)


def test_controlnet_verified_snapshot_checks_digests_parent_and_size(tmp_path, monkeypatch):
    import hashlib
    import huggingface_hub
    from backend.controlnet_contract import ControlWeights

    config_bytes = b'{"config": true}'
    weight_bytes = b"controlnet-weights"
    other_dir = tmp_path / "other"
    other_dir.mkdir()
    config_file = tmp_path / "config.json"
    weight_file = tmp_path / "model.safetensors"
    config_file.write_bytes(config_bytes)
    weight_file.write_bytes(weight_bytes)
    (other_dir / "model.safetensors").write_bytes(weight_bytes)

    weights = ControlWeights(
        repo_id="example/cn",
        revision="a" * 40,
        filename="model.safetensors",
        variant=None,
        size=len(weight_bytes),
        sha256=hashlib.sha256(weight_bytes).hexdigest(),
        config_sha256=hashlib.sha256(config_bytes).hexdigest(),
    )
    paths = {"config.json": config_file, "model.safetensors": weight_file}
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda repo, name, revision: str(paths[name]))
    assert controlnet_runner._verified_snapshot(weights) == tmp_path

    config_file.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="config does not match"):
        controlnet_runner._verified_snapshot(weights)
    config_file.write_bytes(config_bytes)

    paths["model.safetensors"] = other_dir / "model.safetensors"
    with pytest.raises(ValueError, match="unexpected location or size"):
        controlnet_runner._verified_snapshot(weights)

    paths["model.safetensors"] = weight_file
    weight_file.write_bytes(b"short")
    with pytest.raises(ValueError, match="unexpected location or size"):
        controlnet_runner._verified_snapshot(weights)

    weight_file.write_bytes(b"x" * len(weight_bytes))
    with pytest.raises(ValueError, match="weights do not match"):
        controlnet_runner._verified_snapshot(weights)


def test_controlnet_require_headroom_covers_gpu_none_and_ram(monkeypatch):
    gib = 1024**3
    cuda_low = SimpleNamespace(empty_cache=lambda: None, mem_get_info=lambda _: (9 * gib, 16 * gib))
    with pytest.raises(ValueError, match="10 GiB of free GPU memory"):
        controlnet_runner._require_headroom(SimpleNamespace(cuda=cuda_low))

    cuda_ok = SimpleNamespace(empty_cache=lambda: None, mem_get_info=lambda _: (12 * gib, 16 * gib))
    monkeypatch.setattr(controlnet_runner, "windows_memory_status", lambda: None)
    with pytest.raises(ValueError, match="12 GiB of available RAM"):
        controlnet_runner._require_headroom(SimpleNamespace(cuda=cuda_ok))

    monkeypatch.setattr(controlnet_runner, "windows_memory_status", lambda: (64 * gib, 11 * gib, 20 * gib))
    with pytest.raises(ValueError, match="12 GiB of available RAM"):
        controlnet_runner._require_headroom(SimpleNamespace(cuda=cuda_ok))


def test_controlnet_cleanup_reports_errors_and_still_runs_all_actions():
    events = []

    def boom_hook():
        events.append("remove")
        raise RuntimeError("hook failed")

    def boom_meta(_device):
        events.append("meta")
        raise RuntimeError("meta failed")

    owner = SimpleNamespace(maybe_free_model_hooks=lambda: events.append("base offload"))
    hook = SimpleNamespace(remove=boom_hook)
    controlnet = SimpleNamespace(to=boom_meta)

    with pytest.raises(ExceptionGroup) as grouped:
        controlnet_runner._cleanup(owner, controlnet, hook, None)
    assert events == ["remove", "meta", "base offload"]
    assert [str(e) for e in grouped.value.exceptions] == ["hook failed", "meta failed"]

    events.clear()
    original = RuntimeError("render failed")
    controlnet_runner._cleanup(owner, controlnet, hook, original)
    assert events == ["remove", "meta", "base offload"]
    assert len(original.__notes__) == 2
    assert "hook failed" in original.__notes__[0] and "meta failed" in original.__notes__[1]


def test_controlnet_prepared_covers_refusals_cancellations_offload_and_cleanup(store, monkeypatch, tmp_path):
    import sys
    from contextlib import contextmanager
    from backend import model_selection
    from backend.backends.base import Cancelled
    from backend.config import settings
    from dataclasses import replace

    selected = replace(settings, model_id=MODEL_ID, quantization=QUANTIZATION, offload=OFFLOAD, device="cuda:0")
    monkeypatch.setattr(controlnet_runner, "current_settings", lambda _s: selected)
    model_selection.select(MODEL_ID, quantization=QUANTIZATION, offload=OFFLOAD)
    guide = save_guide(store)
    spec = controlnet_admission.preview(ControlNetPreview(source=guide.id, mode="pose"))
    request = GenerateRequest(**generate_payload(), spatial_conditioning=spec)
    pipe = SimpleNamespace(_progress_bar_config={"disable": True}, maybe_free_model_hooks=lambda: events.append("base_offload"))
    events = []

    backend = SimpleNamespace(
        controlnet_qualified=lambda mode: mode == "pose",
        refine_host=lambda: ("win32", "0.42.1", "NVIDIA GeForce RTX 5080", True),
        controlnet_owner_refusal=lambda: None,
        _tiled_refine_owner_refusal=lambda _pipe: "reload required",
    )
    with pytest.raises(ValueError, match="Reload the pinned Animagine"):
        with controlnet_runner.prepared(backend, pipe, request, None):
            pass

    backend._tiled_refine_owner_refusal = lambda _pipe: None
    with pytest.raises(Cancelled):
        with controlnet_runner.prepared(backend, pipe, request, lambda: True):
            pass

    gib = 1024**3
    fake_torch = SimpleNamespace(
        bfloat16="bf16",
        cuda=SimpleNamespace(empty_cache=lambda: None, mem_get_info=lambda _: (12 * gib, 16 * gib)),
    )
    monkeypatch.setattr(controlnet_runner, "windows_memory_status", lambda: (64 * gib, 24 * gib, 20 * gib))
    monkeypatch.setattr(controlnet_runner, "_verified_snapshot", lambda _w: (events.append("snapshot") or tmp_path))
    fake_hook = SimpleNamespace(remove=lambda: events.append("hook_remove"))
    fake_cn = SimpleNamespace(to=lambda dev: events.append(f"cn_to_{dev}"))

    @contextmanager
    def fake_weights_loading():
        events.append("weights_loading_enter")
        yield
        events.append("weights_loading_exit")

    monkeypatch.setattr(controlnet_runner.loading, "weights_loading", fake_weights_loading)

    class FakeControlNetModel:
        @staticmethod
        def from_pretrained(snapshot, **kwargs):
            events.append("from_pretrained")
            assert snapshot == tmp_path and kwargs["local_files_only"] is True
            return fake_cn

    class FakeRunner:
        def set_progress_bar_config(self, **kwargs):
            events.append(("pbar", kwargs))

        def __call__(self, image, controlnet_conditioning_scale, generator, callback_on_step_end):
            return None

    class BadRunner:
        def set_progress_bar_config(self, **kwargs):
            pass

        def __call__(self, image):
            return None

    runner_cls = [BadRunner]
    monkeypatch.setattr(controlnet_runner.refine, "build", lambda _pipe, _cls, controlnet: runner_cls[0]())
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "accelerate", SimpleNamespace(
        cpu_offload_with_hook=lambda cn, execution_device: (events.append(("offload", execution_device)) or (cn, fake_hook)),
    ))
    monkeypatch.setitem(sys.modules, "diffusers.models.controlnets.controlnet", SimpleNamespace(ControlNetModel=FakeControlNetModel))
    monkeypatch.setitem(sys.modules, "diffusers.pipelines.controlnet.pipeline_controlnet_sd_xl", SimpleNamespace(StableDiffusionXLControlNetPipeline=object))

    # Checkpoint 2 (after snapshot verification)
    checks = iter([False, True])
    with pytest.raises(Cancelled):
        with controlnet_runner.prepared(backend, pipe, request, lambda: next(checks)):
            pass

    # Missing required __call__ parameter refusal
    with pytest.raises(ValueError, match="lacks required guide"):
        with controlnet_runner.prepared(backend, pipe, request, None):
            pass

    # Checkpoint 3 (right before yield)
    runner_cls[0] = FakeRunner
    events.clear()
    checks = iter([False, False, True])
    with pytest.raises(Cancelled):
        with controlnet_runner.prepared(backend, pipe, request, lambda: next(checks)):
            pass
    assert events[-3:] == ["hook_remove", "cn_to_meta", "base_offload"]

    # Exception inside yield triggers cleanup while preserving original exception
    events.clear()
    with pytest.raises(RuntimeError, match="inside yield"):
        with controlnet_runner.prepared(backend, pipe, request, None):
            assert "weights_loading_enter" in events and "weights_loading_exit" in events
            assert ("offload", "cuda:0") in events
            raise RuntimeError("inside yield")
    assert events[-3:] == ["hook_remove", "cn_to_meta", "base_offload"]
