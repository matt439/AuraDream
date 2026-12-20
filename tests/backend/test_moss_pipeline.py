"""MossYumePipeline forward pass, quantization, CFG, seeding and cancellation tests."""
from __future__ import annotations

from contextlib import nullcontext
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from PIL import Image
from torchao.quantization import Float8WeightOnlyConfig, Int8WeightOnlyConfig, quantize_

from backend import model_defaults, model_info, prompt_sources
from backend.backends.base import Cancelled
from backend.backends.moss_pipeline import MossYumePipeline
from backend.backends.moss_transformer import MOSSImageScheduler, MOSSImageTransformer

MODEL = model_defaults.MOSSYUME_MODEL_ID


class _FakeTokenizer:
    def apply_chat_template(self, messages, *, tokenize=False, add_generation_prompt=True, enable_thinking=True):
        assert not tokenize and add_generation_prompt and enable_thinking
        return f"<user>{messages[0]['content']}<think>"

    def __call__(self, text, *, return_tensors="pt", truncation=True, max_length=4096):
        tokens = [min(len(word), 31) for word in text.split()][:max_length] or [1]
        return _BatchEncoding({"input_ids": torch.tensor([tokens], dtype=torch.long)})


class _BatchEncoding(dict):
    def to(self, device):
        return _BatchEncoding({k: v.to(device) for k, v in self.items()})


class _FakeTextEncoder(torch.nn.Module):
    def __init__(self, text_dim: int = 16, dtype: torch.dtype = torch.bfloat16) -> None:
        super().__init__()
        self.embed = torch.nn.Embedding(32, text_dim)
        self.output_dtype = dtype

    @property
    def device(self) -> torch.device:
        return next(self.parameters()).device

    def forward(self, input_ids, use_cache=False, return_dict=True):
        assert use_cache is False and return_dict is True
        return SimpleNamespace(last_hidden_state=self.embed(input_ids).to(self.output_dtype))


class _FakeFlux2Vae(torch.nn.Module):
    def __init__(self, latent_channels: int = 16) -> None:
        super().__init__()
        self.config = SimpleNamespace(batch_norm_eps=1e-4)
        self.bn = SimpleNamespace(
            running_mean=torch.zeros(latent_channels),
            running_var=torch.ones(latent_channels),
        )
        # Pointwise linear projection avoids oneDNN mkldnn_convolution on CPU CI.
        self.proj = torch.nn.Linear(latent_channels // 4, 3)
        self.dtype = torch.float32

    @property
    def device(self) -> torch.device:
        return next(self.parameters()).device

    def decode(self, z, return_dict=False):
        out = torch.tanh(self.proj(z.float().permute(0, 2, 3, 1)).permute(0, 3, 1, 2))
        # Upsample 8x so (H/16 * 2) * 8 = H.
        out = torch.nn.functional.interpolate(out, scale_factor=8, mode="nearest")
        return (out,)


def _tiny_pipeline(quant_mode: str = "fp32") -> MossYumePipeline:
    torch.manual_seed(0)
    dtype = torch.float32 if quant_mode == "fp32" else torch.bfloat16
    transformer = MOSSImageTransformer(
        dim=32, ffn_dim=64, num_heads=2, num_layers=2, text_dim=16, freq_dim=16, latent_channels=16,
    ).to(dtype=dtype)
    if quant_mode == "fp8":
        quantize_(transformer, Float8WeightOnlyConfig())
    elif quant_mode == "int8":
        quantize_(transformer, Int8WeightOnlyConfig())
    return MossYumePipeline(
        transformer=transformer,
        scheduler=MOSSImageScheduler(num_train_timesteps=1000, shift=5.0, training_shift=1.0),
        text_encoder=_FakeTextEncoder(16, dtype=dtype),
        tokenizer=_FakeTokenizer(),
        vae=_FakeFlux2Vae(16),
    )


@pytest.mark.parametrize("quant_mode", ["bf16", "fp8", "int8"])
def test_pipeline_runs_cleanly_under_bf16_fp8_and_int8(quant_mode):
    pipe = _tiny_pipeline(quant_mode)
    # On CPU-only Windows CI runners, heterogeneous Azure VM CPUs can trap with
    # 0xc000001d (STATUS_ILLEGAL_INSTRUCTION) inside bf16 flash_attention_for_cpu
    # or oneDNN brg_matmul; keep math SDPA and disable mkldnn there while
    # GPU/Linux use the default dispatch.
    win_cpu = sys.platform == "win32" and not torch.cuda.is_available()
    sdpa_ctx = (
        torch.nn.attention.sdpa_kernel(torch.nn.attention.SDPBackend.MATH)
        if win_cpu
        else nullcontext()
    )
    prev_mkldnn = torch.backends.mkldnn.enabled
    if win_cpu:
        torch.backends.mkldnn.enabled = False
    try:
        with sdpa_ctx:
            result = pipe(
                "1girl, anime illustration",
                height=32,
                width=32,
                num_inference_steps=2,
                guidance_scale=4.0,
                negative_prompt="blurry",
                generator=torch.Generator("cpu").manual_seed(42),
            )
    finally:
        if win_cpu:
            torch.backends.mkldnn.enabled = prev_mkldnn
    assert len(result.images) == 1
    assert isinstance(result.images[0], Image.Image)
    assert result.images[0].size == (32, 32)
    pixels = np.asarray(result.images[0], dtype=np.float32)
    assert np.isfinite(pixels).all()


def test_seeded_repeatability_and_batch_generators():
    pipe = _tiny_pipeline("fp32")
    out_a = pipe(
        "anime landscape", height=32, width=32, num_inference_steps=2, guidance_scale=1.0,
        generator=torch.Generator("cpu").manual_seed(123), output_type="pt",
    ).images
    out_b = pipe(
        "anime landscape", height=32, width=32, num_inference_steps=2, guidance_scale=1.0,
        generator=torch.Generator("cpu").manual_seed(123), output_type="pt",
    ).images
    assert torch.allclose(out_a, out_b)

    batch = pipe(
        "anime landscape", height=32, width=32, num_inference_steps=2, guidance_scale=1.0,
        num_images_per_prompt=2,
        generator=[torch.Generator("cpu").manual_seed(123), torch.Generator("cpu").manual_seed(124)],
        output_type="pt",
    ).images
    assert batch.shape[0] == 2
    assert torch.allclose(batch[0], out_a[0])
    assert not torch.allclose(batch[0], batch[1])


def test_cfg_threshold_gates_uncond_pass():
    pipe = _tiny_pipeline("fp32")
    calls = 0
    original = pipe.transformer.forward

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    pipe.transformer.forward = counted  # type: ignore[method-assign]
    pipe("cat", height=32, width=32, num_inference_steps=2, guidance_scale=1.0, output_type="latent")
    assert calls == 2
    calls = 0
    pipe("cat", height=32, width=32, num_inference_steps=2, guidance_scale=4.0, negative_prompt="bad", output_type="latent")
    assert calls == 4


def test_callback_cancels_cooperatively_and_frees_hooks(monkeypatch):
    pipe = _tiny_pipeline("fp32")
    freed = []
    monkeypatch.setattr(pipe, "maybe_free_model_hooks", lambda: freed.append(True))
    seen_steps = []

    def stop_after_first(_pipe, step_index, _timestep, kwargs):
        seen_steps.append(step_index)
        assert "latents" in kwargs
        raise Cancelled()

    with pytest.raises(Cancelled):
        pipe(
            "cat", height=32, width=32, num_inference_steps=4, guidance_scale=1.0,
            callback_on_step_end=stop_after_first, output_type="latent",
        )
    assert seen_steps == [0]
    assert freed == [True]


def test_profile_guide_grounding_and_model_info():
    profile = model_defaults.defaults_for(MODEL)
    assert (profile["steps"], profile["guidance_scale"], profile["mu"]) == (30, 4.0, None)
    assert profile["cfg_threshold"] == 1.0
    assert profile["mu_supported"] is False
    assert profile["negative_prompt_supported"] is True
    assert profile["refine_supported"] is False and profile["inpaint_supported"] is False
    assert profile["refine_settled"] is True
    guide = model_defaults.guide_for(MODEL)
    assert guide["pixels_word"] == "trained" and len(guide["examples"]) == 1
    assert guide["tag_helper"]["vocabulary"] == "danbooru"
    assert guide["tag_helper"]["vocabulary_cutoff"] == "2026-09-04"
    assert prompt_sources.sources_for(MODEL).guide_name == "MOSSYUME_GUIDE"
    detail = model_info.details_for(MODEL)
    assert detail["megapixels"] == "4.19 MP" and detail["megapixels_label"] == "Trained max"
    assert detail["url"] == "https://huggingface.co/duongve/MossYume"
