"""Krea 2 Anime-tuned Turbo two-pass loading, override, hub access and profile tests."""
from __future__ import annotations

import dataclasses
import fnmatch
import json
from pathlib import Path

import diffusers
import huggingface_hub
import pytest
import torch

from backend import hub_access, model_defaults, model_info, prompt_encoding, prompt_sources
from backend.backends import diffusers_backend as backend_module
from backend.backends import krea2_anime_loading as module
from backend.backends import loading

MODEL = model_defaults.KREA2_ANIME_TURBO_MODEL_ID


@pytest.fixture
def krea2_repos(tmp_path, monkeypatch):
    ricecake_files = {
        "transformer/config.json": {"_class_name": "Krea2Transformer2DModel"},
        "transformer/diffusion_pytorch_model-00001-of-00003.safetensors": "shard1",
        "krea2_anime_tuned_turbo_bf16.safetensors": "unwanted-single-file",
    }
    base_files = {
        "model_index.json": {
            "_class_name": "Krea2Pipeline",
            "transformer": ["diffusers", "Krea2Transformer2DModel"],
            "text_encoder": ["transformers", "Qwen3VLModel"],
            "tokenizer": ["transformers", "Qwen2TokenizerFast"],
            "vae": ["diffusers", "AutoencoderKLQwenImage"],
            "scheduler": ["diffusers", "FlowMatchEulerDiscreteScheduler"],
        },
        "transformer/config.json": {"_class_name": "Krea2Transformer2DModel"},
        "transformer/diffusion_pytorch_model-00001-of-00003.safetensors": "unwanted-base-transformer",
        "text_encoder/config.json": {},
        "text_encoder/model.safetensors": "encoder-weights",
        "tokenizer/tokenizer.json": "vocab",
        "vae/config.json": {},
        "vae/diffusion_pytorch_model.safetensors": "vae-weights",
        "scheduler/scheduler_config.json": {},
    }
    calls = []

    def snapshot(repo_id, *, revision, allow_patterns, local_files_only=False):
        if repo_id == module.MODEL_ID:
            assert revision == module.REVISION
            files, root = ricecake_files, tmp_path / "ricecake"
        else:
            assert repo_id == module.BASE_MODEL_ID
            assert revision == module.BASE_REVISION
            files, root = base_files, tmp_path / "base"
        selected = [
            name for name in files if any(fnmatch.fnmatchcase(name, pattern) for pattern in allow_patterns)
        ]
        calls.append((repo_id, selected, local_files_only))
        for name in selected:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            value = files[name]
            path.write_text(json.dumps(value) if isinstance(value, dict) else value, encoding="utf-8")
        return str(root)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot)

    def local_file(model_id, filename):
        assert Path(model_id) == tmp_path / "base"
        return str(Path(model_id) / filename)

    monkeypatch.setattr(loading, "hub_file", local_file)
    return tmp_path / "ricecake", tmp_path / "base", calls, ricecake_files


@pytest.mark.parametrize("quant", ["fp8", "int8", "none"])
def test_two_pass_load_overrides_transformer_without_downloading_base_transformer(monkeypatch, krea2_repos, quant):
    ricecake_dir, base_dir, calls, _ = krea2_repos
    monkeypatch.setattr(
        backend_module,
        "settings",
        dataclasses.replace(
            backend_module.settings, model_id=MODEL, quantization=quant, device="cpu", offload="none",
        ),
    )
    transformer = torch.nn.Linear(4, 4)
    released_flags = []
    owned = []

    from contextlib import contextmanager

    @contextmanager
    def fake_released(active):
        released_flags.append(active)
        yield

    monkeypatch.setattr(loading, "checkpoint_files_released", fake_released)
    monkeypatch.setattr(loading, "own_tensors", lambda mod: owned.append(mod) or 1)

    def load_transformer(path, **kwargs):
        assert Path(path) == ricecake_dir
        assert kwargs["subfolder"] == "transformer"
        assert kwargs["dtype"] == torch.bfloat16
        assert kwargs["local_files_only"] is True
        assert ("quantization_config" in kwargs) == (quant != "none")
        return transformer

    class Krea2Pipeline:
        scheduler = diffusers.FlowMatchEulerDiscreteScheduler()

        def to(self, device):
            return self

        def __call__(self, generator=None, callback_on_step_end=None, negative_prompt="", sigmas=None):
            pass

    def load_pipe(path, **kwargs):
        assert Path(path) == base_dir
        assert kwargs["transformer"] is transformer
        assert ("quantization_config" in kwargs) == (quant != "none")
        return Krea2Pipeline()

    monkeypatch.setattr(diffusers.Krea2Transformer2DModel, "from_pretrained", load_transformer)
    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", load_pipe)

    backend = backend_module.DiffusersBackend()
    backend.load()
    assert backend.is_ready()
    assert backend.describe()["model_id"] == MODEL
    assert not (base_dir / "transformer" / "diffusion_pytorch_model-00001-of-00003.safetensors").exists()
    assert not (ricecake_dir / "krea2_anime_tuned_turbo_bf16.safetensors").exists()
    assert released_flags == [quant != "none", quant != "none"]
    assert owned == ([transformer] if quant != "none" else [])


@pytest.mark.parametrize("bad_case", ["wrong_class", "prequantized", "nunchaku"])
def test_preflight_refuses_before_downloading_weights(krea2_repos, bad_case):
    ricecake_dir, _, calls, ricecake_files = krea2_repos
    if bad_case == "wrong_class":
        ricecake_files["transformer/config.json"] = {"_class_name": "WrongModel"}
        with pytest.raises(RuntimeError, match="Krea2Transformer2DModel"):
            module.resolve_model(MODEL, weights=False, quantization="fp8")
    elif bad_case == "prequantized":
        ricecake_files["transformer/config.json"] = {
            "_class_name": "Krea2Transformer2DModel",
            "quantization_config": {"quant_method": "other"},
        }
        with pytest.raises(RuntimeError, match="already quantized"):
            module.resolve_model(MODEL, weights=False, quantization="fp8")
    else:
        with pytest.raises(RuntimeError, match="not a Nunchaku Lite"):
            module.resolve_model(MODEL, weights=False, quantization="nunchaku")
        assert calls == []
    assert not list(ricecake_dir.rglob("*.safetensors"))


def test_profile_guide_encoder_and_hub_access_sources():
    profile = model_defaults.defaults_for(MODEL)
    assert (profile["steps"], profile["guidance_scale"], profile["mu"]) == (8, 0.0, 1.15)
    assert profile["cfg_threshold"] == 0.0
    assert profile["mu_supported"] is True
    assert profile["negative_prompt_supported"] is True
    assert profile["refine_supported"] is False and profile["inpaint_supported"] is False
    assert loading.lora_refusal(MODEL) is None

    (spec,) = prompt_encoding.encoders_for(MODEL)
    assert spec.name == "Qwen3-VL-4B"
    assert (spec.source.repo, spec.source.subfolder, spec.source.revision) == (
        module.BASE_MODEL_ID, "tokenizer", module.BASE_REVISION,
    )

    sources = hub_access.sources(MODEL)
    assert sources == [
        hub_access.Source(module.MODEL_ID, module.REVISION, "transformer/config.json"),
        hub_access.Source(module.BASE_MODEL_ID, module.BASE_REVISION, "model_index.json"),
    ]

    guide = model_defaults.guide_for(MODEL)
    assert guide["pixels_word"] == "documented" and len(guide["examples"]) == 2
    assert prompt_sources.sources_for(MODEL).guide_name == "KREA2_ANIME_TURBO_GUIDE"
    detail = model_info.details_for(MODEL)
    assert detail["access"] == "Needs approval"
    assert "krea/Krea-2-Turbo" in detail["access_note"]
    assert detail["megapixels"] == "4 MP" and detail["megapixels_label"] == "Documented max"
