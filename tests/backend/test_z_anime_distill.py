"""Z-Anime Distill-8-Step conversion, profile, encoder and error-link tests."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from pathlib import Path

import httpx
import huggingface_hub
import pytest
from huggingface_hub.errors import RepositoryNotFoundError

from backend import main, model_defaults, model_info, prompt_encoding, prompt_sources
from backend.backends import z_anime_loading as module

MODEL = model_defaults.Z_ANIME_DISTILL_MODEL_ID


@pytest.fixture
def conversion(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(module, "cache_root", lambda: tmp_path)

    def fake_convert(destination: Path) -> None:
        calls.append(destination)
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "model_index.json").write_text('{"_class_name": "ZImagePipeline"}', encoding="utf-8")

    monkeypatch.setattr(module, "_convert", fake_convert)
    return calls


def test_profile_overrides_base_z_anime_with_8_step_zero_cfg():
    base = model_defaults.defaults_for("SeeSee21/Z-Anime")
    distill = model_defaults.defaults_for(MODEL)
    assert (base["steps"], base["guidance_scale"]) == (40, 4.0)
    assert (distill["steps"], distill["guidance_scale"], distill["mu"]) == (8, 0.0, None)
    assert distill["mu_static"] == math.log(6)
    assert distill["cfg_threshold"] == 0.0
    assert distill["refine_supported"] is True
    assert distill["refine_strength"] == 0.25
    assert distill["refine_tight_pixels"] is None
    assert distill["inpaint_supported"] is True
    assert distill["negative_prompt_supported"] is True
    assert distill["true_cfg_supported"] is False
    assert "mu 1.79" in model_defaults.hints_for(MODEL)["mu"]


def test_guide_and_grounding_match_distill_8step_card():
    guide = model_defaults.guide_for(MODEL)
    assert guide["pixels_word"] == "documented"
    assert guide["tag_helper"] is None
    assert guide["examples"]
    sources = prompt_sources.sources_for(MODEL)
    assert sources.guide_name == "Z_ANIME_DISTILL_GUIDE"
    assert any("8 steps" in ex.text for ex in sources.excerpts)
    detail = model_info.details_for(MODEL)
    assert detail["megapixels"] == "4.2 MP" and detail["megapixels_label"] == "Documented max"
    assert detail["url"] == "https://huggingface.co/SeeSee21/Z-Anime"


def test_encoder_table_uses_pinned_z_image_tokenizer():
    (spec,) = prompt_encoding.encoders_for(MODEL)
    assert spec.name == "Qwen3-4B"
    assert spec.source.repo == module.SHARED["repo_id"]
    assert spec.source.revision == module.SHARED["revision"]
    assert spec.source.subfolder == "tokenizer"
    assert spec.source.tree == MODEL
    assert spec.chat_thinking is True


def test_resolve_model_converts_once_and_refuses_nunchaku(conversion):
    assert module.converted_tree(MODEL) is None
    with pytest.raises(RuntimeError, match="not a Nunchaku Lite"):
        module.resolve_model(MODEL, "nunchaku")
    assert not conversion

    tree = module.resolve_model(MODEL.upper(), "fp8")
    assert Path(tree).name.startswith("z-anime-distill-8step-")
    assert module.converted_tree(MODEL) == tree
    assert json.loads(Path(tree, "local-diffusion-conversion.json").read_text()) == module.RECIPE
    for quant in ("fp8", "int8", "none"):
        assert module.resolve_model(MODEL, quant) == tree
    assert len(conversion) == 1
    assert module.resolve_model("SeeSee21/Z-Anime", "fp8") == "SeeSee21/Z-Anime"


def test_convert_verifies_sha256_before_loading_weights(tmp_path, monkeypatch):
    bad_file = tmp_path / "bad.safetensors"
    bad_file.write_bytes(b"corrupted")
    assert hashlib.sha256(bad_file.read_bytes()).hexdigest() != module.SOURCE_SHA256
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda **kwargs: str(tmp_path))
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda **kwargs: str(bad_file))
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        module._convert(tmp_path / "out")


def test_load_failure_links_selector_to_real_hub_repo(monkeypatch):
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, model_id=MODEL))
    response = httpx.Response(404, request=httpx.Request("GET", "https://huggingface.co/x"))
    _, kind, page = main._load_failure(RepositoryNotFoundError("404", response=response))
    assert kind == "not_found"
    assert page == "https://huggingface.co/SeeSee21/Z-Anime"


def test_configured_denoiser_uses_converted_tree_and_skips_hub_when_unconverted(monkeypatch, conversion):
    from backend.backends import diffusers_backend, loading

    monkeypatch.setattr(diffusers_backend, "settings", dataclasses.replace(diffusers_backend.settings, model_id=MODEL))
    resolve_calls = []

    def fake_resolve(source_id: str) -> str:
        resolve_calls.append(source_id)
        return source_id

    sentinel = object()
    monkeypatch.setattr(loading, "resolve_model", fake_resolve)
    monkeypatch.setattr(loading, "denoiser", lambda source_id: (sentinel, source_id))

    # Unconverted: never touches Hub with `@`.
    assert diffusers_backend.DiffusersBackend._configured_denoiser() is None
    assert resolve_calls == []

    # Converted: resolves the local converted tree.
    tree = module.resolve_model(MODEL, "fp8")
    assert diffusers_backend.DiffusersBackend._configured_denoiser() == (sentinel, tree)
    assert resolve_calls == [tree]


def test_configured_denoiser_skips_hub_for_unconverted_single_file_and_netayume(monkeypatch):
    from backend.backends import diffusers_backend, loading, netayume_loading, single_file

    resolve_calls = []
    monkeypatch.setattr(loading, "resolve_model", lambda src: resolve_calls.append(src) or src)
    monkeypatch.setattr(single_file, "converted_tree", lambda _id: None)
    monkeypatch.setattr(netayume_loading, "converted_tree", lambda _id: None)
    for model_id in (single_file.ILLUSTRIOUS_ID, netayume_loading.MODEL_ID):
        monkeypatch.setattr(diffusers_backend, "settings", dataclasses.replace(diffusers_backend.settings, model_id=model_id))
        assert diffusers_backend.DiffusersBackend._configured_denoiser() is None
    assert resolve_calls == []


def test_load_transformer_converts_and_strictly_loads_tiny_z_image(tmp_path, monkeypatch):
    import diffusers.loaders.single_file_utils as sfu
    from diffusers.models.transformers.transformer_z_image import ZImageTransformer2DModel
    import torch

    tiny = ZImageTransformer2DModel(
        all_patch_size=(2,),
        all_f_patch_size=(1,),
        in_channels=4,
        dim=32,
        n_layers=1,
        n_refiner_layers=1,
        n_heads=2,
        n_kv_heads=2,
        cap_feat_dim=16,
        axes_dims=[4, 6, 6],
        axes_lens=[16, 16, 16],
    )
    tiny.save_config(tmp_path)
    expected = tiny.state_dict()
    called_with = []

    def fake_convert(state):
        called_with.append(set(state))
        return expected

    monkeypatch.setattr(sfu, "convert_z_image_transformer_checkpoint_to_diffusers", fake_convert)
    loaded = module._load_transformer(tmp_path, {"raw.weight": torch.ones(1)})
    assert isinstance(loaded, ZImageTransformer2DModel)
    assert called_with == [{"raw.weight"}]
    for key, tensor in expected.items():
        assert torch.equal(loaded.state_dict()[key], tensor), key


@pytest.mark.parametrize("quant", ["fp8", "int8", "none"])
def test_backend_loads_converted_tree_with_quantization_and_keeps_public_id(monkeypatch, tmp_path, quant):
    import diffusers
    import torch

    from backend.backends import diffusers_backend, loading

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
        return "ZImagePipeline", {}

    class Pipe:
        scheduler = diffusers.FlowMatchEulerDiscreteScheduler(shift=6.0)

        def to(self, device):
            assert device == torch.device("cpu")
            return self

        def __call__(self, generator=None, callback_on_step_end=None, negative_prompt=""):
            pass

    loaded_paths = []

    def fake_from_pretrained(model_id, **kwargs):
        assert model_id == tree
        assert kwargs.get("quantization_config") is quant_config
        loaded_paths.append(model_id)
        return Pipe()

    monkeypatch.setattr(loading, "quantization_config", quantize)
    monkeypatch.setattr(loading, "unused_components", unused)
    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", fake_from_pretrained)

    backend = diffusers_backend.DiffusersBackend()
    backend.load()
    assert backend.is_ready()
    assert loaded_paths == [tree]
    assert diffusers_backend.settings.model_id == MODEL
    assert backend.describe()["model_id"] == MODEL
