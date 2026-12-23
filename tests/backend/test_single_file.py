"""Pinned conversion, atomic cache publication and the normal quantized load."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import diffusers
import huggingface_hub
import pytest
import torch

from backend.backends import diffusers_backend as module
from backend.backends import loading, single_file
from backend.schemas import GenerateRequest
from tests.helpers.backend_helpers import patch_conversion_cache


RECIPES = {
    single_file.ILLUSTRIOUS_ID: single_file.RECIPE,
    single_file.WAI_ID: single_file.WAI_RECIPE,
    single_file.ROUWEI_ID: single_file.ROUWEI_RECIPE,
}


@pytest.fixture(params=list(RECIPES))
def model_id(request):
    return request.param


@pytest.fixture
def conversion(monkeypatch, tmp_path):
    return patch_conversion_cache(single_file, monkeypatch, tmp_path)


def test_conversion_is_published_once_and_reused_across_quantizers(conversion, model_id):
    first = single_file.resolve_model(model_id, "fp8")
    assert Path(first, "model_index.json").is_file()
    assert json.loads(Path(first, "local-diffusion-conversion.json").read_text()) == RECIPES[model_id]
    for quant in ("int8", "none", "fp8"):
        assert single_file.resolve_model(model_id, quant) == first
    assert single_file.converted_tree(model_id) == first
    assert len(conversion) == 1


def test_single_file_sweep_spares_files_undotted_names_and_other_checkpoints(conversion, tmp_path, model_id):
    target, _, _ = single_file._target(model_id)
    note = tmp_path / f"{target.name}-notes123"
    note.write_text("mine")
    undotted = tmp_path / f"{single_file._target(single_file.ILLUSTRIOUS_ID)[0].name.replace('.', 'x')}-k3j9_0q1"
    (undotted / "tree").mkdir(parents=True)
    other_id = single_file.WAI_ID if model_id == single_file.ILLUSTRIOUS_ID else single_file.ILLUSTRIOUS_ID
    other = tmp_path / f"{single_file._target(other_id)[0].name}-k3j9_0q1"
    (other / "tree").mkdir(parents=True)
    assert single_file.resolve_model(model_id, "fp8") == str(target)
    assert note.is_file() and (undotted / "tree").is_dir() and (other / "tree").is_dir()
    assert len(conversion) == 1


def test_the_sweep_never_fails_a_load(monkeypatch, conversion, tmp_path, model_id, caplog):
    target, _, _ = single_file._target(model_id)
    # Work with a file another process still holds, and work whose listing is
    # refused: neither stops the load, and neither is reported gone.
    held = tmp_path / f"{target.name}-held_0a1"
    (held / "tree").mkdir(parents=True)
    unlisted = tmp_path / f"{target.name}-unlist_1"
    (unlisted / "tree").mkdir(parents=True)
    refused = {unlisted}
    rmtree, iterdir = shutil.rmtree, Path.iterdir

    def held_rmtree(path, *args, ignore_errors=False, **kwargs):
        if Path(path) != held:
            return rmtree(path, *args, ignore_errors=ignore_errors, **kwargs)
        if not ignore_errors:
            raise PermissionError(32, "The process cannot access the file", str(held / "tree"))

    def refusing_iterdir(self):
        if self in refused:
            raise PermissionError(13, "Access is denied", str(self))
        return iterdir(self)

    monkeypatch.setattr(shutil, "rmtree", held_rmtree)
    monkeypatch.setattr(Path, "iterdir", refusing_iterdir)
    first = single_file.resolve_model(model_id, "fp8")
    assert first == str(target)
    assert held.is_dir() and unlisted.is_dir()
    assert "could not remove an interrupted conversion yet" in caplog.text
    assert "removed an interrupted conversion" not in caplog.text
    # Nor does a cache directory that cannot be listed.
    refused.add(tmp_path)
    assert single_file.resolve_model(model_id, "fp8") == first
    assert len(conversion) == 1


def test_the_sweep_leaves_a_link_named_like_work_alone(conversion, tmp_path, model_id, caplog):
    target, _, _ = single_file._target(model_id)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "tree").mkdir(parents=True)
    link = tmp_path / f"{target.name}-linked01"
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(elsewhere), str(link))
    else:
        link.symlink_to(elsewhere, target_is_directory=True)
    single_file.resolve_model(model_id, "fp8")
    assert link.exists() and (elsewhere / "tree").is_dir()
    assert "interrupted" not in caplog.text


def test_single_file_caches_cannot_be_confused(conversion, model_id):
    assert single_file.converted_tree(model_id) is None
    others = [single_file.resolve_model(other, "fp8") for other in RECIPES if other != model_id]
    assert single_file.converted_tree(model_id) is None
    tree = single_file.resolve_model(model_id, "fp8")
    assert len(set([tree, *others])) == len(RECIPES)
    assert single_file.converted_tree(model_id.upper()) == tree
    marker = Path(tree, "local-diffusion-conversion.json")
    marker.write_text(Path(others[0], marker.name).read_text(), encoding="utf-8")
    assert single_file.converted_tree(model_id) is None


def test_conversion_uses_only_pinned_weights_and_fixed_epsilon_euler_a(monkeypatch, tmp_path, model_id):
    downloads = []
    kwargs_seen = {}

    source = tmp_path / "checkpoint.safetensors"
    source.write_bytes(b"checkpoint fixture")
    recipe = RECIPES[model_id]
    if "source_sha256" in recipe:
        monkeypatch.setitem(recipe, "source_sha256", hashlib.sha256(source.read_bytes()).hexdigest())

    def download(**kwargs):
        downloads.append(kwargs)
        return str(source) if "filename" in kwargs else str(tmp_path)

    pipe = SimpleNamespace(scheduler=diffusers.EulerDiscreteScheduler())

    def save(path, **kwargs):
        assert isinstance(pipe.scheduler, diffusers.EulerAncestralDiscreteScheduler)
        assert pipe.scheduler.config.prediction_type == "epsilon"
        assert kwargs == {"safe_serialization": True}

    pipe.save_pretrained = save

    def load(path, **kwargs):
        assert path == str(source)
        kwargs_seen.update(kwargs)
        return pipe

    monkeypatch.setattr(huggingface_hub, "snapshot_download", download)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", download)
    monkeypatch.setattr(diffusers.StableDiffusionXLPipeline, "from_single_file", load)
    single_file._convert(tmp_path, model_id)
    config, weights = downloads
    assert weights == recipe["source"]
    assert config["revision"] == single_file.SDXL_CONFIG["revision"]
    assert config["allow_patterns"] == ["*.json", "tokenizer/*.txt", "tokenizer_2/*.txt"]
    assert kwargs_seen == {
        "config": str(tmp_path), "local_files_only": True,
        "dtype": torch.bfloat16, "add_watermarker": False,
    }


@pytest.mark.parametrize("model_id", [single_file.WAI_ID, single_file.ROUWEI_ID])
def test_hash_mismatch_refuses_before_loading_or_publishing(monkeypatch, tmp_path, model_id):
    source = tmp_path / "bad.safetensors"
    source.write_bytes(b"wrong checkpoint")
    monkeypatch.setattr(single_file, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda **kwargs: str(tmp_path))
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda **kwargs: str(source))

    def load(*args, **kwargs):
        raise AssertionError("must verify checkpoint before the loader runs")

    monkeypatch.setattr(diffusers.StableDiffusionXLPipeline, "from_single_file", load)
    with pytest.raises(RuntimeError, match="SHA-256"):
        single_file.resolve_model(model_id, "fp8")
    assert single_file.converted_tree(model_id) is None
    assert not list((tmp_path / "cache").glob("*/model_index.json"))


@pytest.mark.parametrize("quant", ["fp8", "int8", "none"])
def test_backend_quantizes_the_converted_tree_but_keeps_the_public_id(monkeypatch, tmp_path, quant, model_id):
    tree = str(tmp_path / "converted")
    configured = dataclasses.replace(
        module.settings, model_id=model_id, quantization=quant, device="cpu", offload="none",
    )
    monkeypatch.setattr(module, "settings", configured)
    monkeypatch.setattr(single_file, "resolve_model", lambda model, mode: tree)
    quant_config = object() if quant != "none" else None

    def quantize(settings):
        assert settings.model_id == tree and settings.quantization == quant
        return quant_config

    def unused(model):
        assert model == tree
        return "StableDiffusionXLPipeline", {}

    class Pipe:
        scheduler = diffusers.EulerAncestralDiscreteScheduler()

        def to(self, device):
            return self

        def __call__(self, generator=None, callback_on_step_end=None, negative_prompt=""):
            pass

    def load(model, **kwargs):
        assert model == tree
        assert kwargs.get("quantization_config") is quant_config
        return Pipe()

    monkeypatch.setattr(loading, "quantization_config", quantize)
    monkeypatch.setattr(loading, "unused_components", unused)
    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", load)
    backend = module.DiffusersBackend()
    backend.load()
    assert backend.is_ready()
    assert module.settings.model_id == model_id
    assert backend.describe()["model_id"] == model_id
    assert backend.applied(GenerateRequest(
        prompt="a landscape", mu=1.15,
    )).mu is None
