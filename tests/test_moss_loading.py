"""MossYume v0.2 QKV checkpoint conversion, SHA-256 check, cache and loader tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import huggingface_hub
import pytest
import torch

from backend.backends import loading, moss_loading as module
from backend.backends.moss_transformer import MOSSImageTransformer

MODEL = module.MODEL_ID


@pytest.fixture
def conversion(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(module, "cache_root", lambda: tmp_path)

    def fake_convert(destination: Path) -> None:
        calls.append(destination)
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "model_index.json").write_text('{"_class_name": "MossYumePipeline"}', encoding="utf-8")

    monkeypatch.setattr(module, "_convert", fake_convert)
    return calls


def test_convert_checkpoint_splits_qkv_and_strictly_loads_tiny_transformer(tmp_path):
    tiny = MOSSImageTransformer(
        dim=32, ffn_dim=64, num_heads=2, num_layers=2, text_dim=16, freq_dim=16, latent_channels=16,
    )
    tiny.save_config(tmp_path)
    raw = {}
    state = tiny.state_dict()
    for i in range(2):
        q = state[f"layers.{i}.proj.q.weight"]
        k = state[f"layers.{i}.proj.k.weight"]
        v = state[f"layers.{i}.proj.v.weight"]
        raw[f"layers.{i}.proj.qkv.weight"] = torch.cat((q, k, v), dim=0)
    for key, value in state.items():
        if not any(key.endswith(f".proj.{name}.weight") for name in ("q", "k", "v")):
            raw[key] = value

    loaded = module._load_transformer(tmp_path, raw)
    assert isinstance(loaded, MOSSImageTransformer)
    for key, expected in state.items():
        assert torch.equal(loaded.state_dict()[key], expected), key


def test_convert_checkpoint_rejects_bad_qkv_dim_and_duplicates():
    with pytest.raises(ValueError, match="divisible by 3"):
        module._convert_checkpoint({"layers.0.proj.qkv.weight": torch.zeros(10, 4)})
    with pytest.raises(ValueError, match="Duplicate"):
        module._convert_checkpoint({
            "layers.0.proj.qkv.weight": torch.zeros(9, 4),
            "layers.0.proj.q.weight": torch.zeros(3, 4),
        })


def test_resolve_model_converts_once_and_refuses_nunchaku(conversion):
    assert module.converted_tree(MODEL) is None
    with pytest.raises(RuntimeError, match="not a Nunchaku Lite"):
        module.resolve_model(MODEL, "nunchaku")
    assert not conversion

    tree = module.resolve_model(MODEL.upper(), "fp8")
    assert Path(tree).name.startswith("mossyume-v0.2-")
    assert module.converted_tree(MODEL) == tree
    assert json.loads(Path(tree, "local-diffusion-conversion.json").read_text()) == module.RECIPE
    for quant in ("fp8", "int8", "none"):
        assert module.resolve_model(MODEL, quant) == tree
    assert len(conversion) == 1
    assert module.resolve_model("duongve/MossYume", "fp8") == "duongve/MossYume"


def test_convert_verifies_sha256_before_loading(tmp_path, monkeypatch):
    bad_file = tmp_path / "bad.safetensors"
    bad_file.write_bytes(b"corrupted")
    assert hashlib.sha256(bad_file.read_bytes()).hexdigest() != module.SOURCE_SHA256
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda **kwargs: str(tmp_path))
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda **kwargs: str(bad_file))
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        module._convert(tmp_path / "out")


def test_component_libraries_and_lora_refusal(tmp_path, monkeypatch):
    index = {
        "_class_name": "MossYumePipeline",
        "transformer": ["backend.backends.moss_transformer", "MOSSImageTransformer"],
        "scheduler": ["backend.backends.moss_transformer", "MOSSImageScheduler"],
        "text_encoder": ["transformers", "Qwen3_5Model"],
        "tokenizer": ["transformers", "Qwen2Tokenizer"],
        "vae": ["diffusers", "AutoencoderKLFlux2"],
    }
    (tmp_path / "model_index.json").write_text(json.dumps(index), encoding="utf-8")
    monkeypatch.setattr(loading, "hub_file", lambda model_id, filename: str(Path(model_id) / filename))
    assert loading.component_libraries(str(tmp_path)) == {
        "transformer": "diffusers",
        "text_encoder": "transformers",
    }
    assert "MossYume" in (loading.lora_refusal(MODEL) or "")


@pytest.mark.parametrize("quant", ["fp8", "int8", "none"])
def test_backend_loads_converted_tree_with_moss_pipeline_and_keeps_public_id(monkeypatch, tmp_path, quant):
    import dataclasses
    import diffusers

    from backend.backends import diffusers_backend, moss_pipeline
    from backend.backends.moss_transformer import MOSSImageScheduler

    tree = str(tmp_path / "converted")
    configured = dataclasses.replace(
        diffusers_backend.settings, model_id=MODEL, quantization=quant, device="cpu", offload="none",
    )
    monkeypatch.setattr(diffusers_backend, "settings", configured)
    monkeypatch.setattr(module, "resolve_model", lambda model_id, quantization: tree)
    quant_config = object() if quant != "none" else None

    def quantize(settings):
        assert settings.model_id == tree and settings.quantization == quant
        return quant_config

    def unused(model_id):
        assert model_id == tree
        return "MossYumePipeline", {}

    class Pipe:
        scheduler = MOSSImageScheduler(shift=5.0)

        def to(self, device):
            assert device == torch.device("cpu")
            return self

        def __call__(self, generator=None, callback_on_step_end=None, negative_prompt=""):
            pass

    concrete_loads = []

    def fake_from_pretrained(model_id, **kwargs):
        assert model_id == tree
        assert kwargs.get("quantization_config") is quant_config
        concrete_loads.append(model_id)
        return Pipe()

    def wrong_loader(*args, **kwargs):
        pytest.fail("MossYume must load through MossYumePipeline")

    monkeypatch.setattr(loading, "quantization_config", quantize)
    monkeypatch.setattr(loading, "unused_components", unused)
    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", wrong_loader)
    monkeypatch.setattr(moss_pipeline.MossYumePipeline, "from_pretrained", fake_from_pretrained)

    backend = diffusers_backend.DiffusersBackend()
    assert not backend.lora_supported()
    backend.load()
    assert backend.is_ready()
    assert concrete_loads == [tree]
    assert diffusers_backend.settings.model_id == MODEL
    assert backend.describe()["model_id"] == MODEL
    assert not backend.lora_supported()
