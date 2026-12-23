"""Diffusers/torch pipeline stubs shared by refine, schedule, Klein, Kontext, and FLUX 3 tests."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import torch
from diffusers import FlowMatchEulerDiscreteScheduler
from diffusers.models import ModelMixin
from PIL import Image

from backend.backends import flux3_loading
from backend.backends.flux3_pipeline import Flux3KleinPipeline

SIBLINGS = {
    "FluxPipeline": "FluxImg2ImgPipeline",
    "StableDiffusionXLPipeline": "StableDiffusionXLImg2ImgPipeline",
    "ZImagePipeline": "ZImageImg2ImgPipeline",
    "QwenImagePipeline": "QwenImageImg2ImgPipeline",
}

STEPS = 8
CHANNELS = 8      # packed latent channels (the real transformer's 128)
HIDDEN = 2        # per stacked layer (Qwen3-VL-4B's 2560)


class KleinLikePipeline:
    """A `__call__` with no `negative_prompt`, and a VAE that owns the tiling switches."""

    def __init__(self):
        self.calls: list[dict] = []
        self.vae = type("Vae", (), {"tiled": False, "sliced": False})()
        self.vae.enable_tiling = lambda: setattr(self.vae, "tiled", True)
        self.vae.enable_slicing = lambda: setattr(self.vae, "sliced", True)

    def to(self, device):
        return self

    def __call__(
        self,
        prompt,
        width,
        height,
        num_inference_steps,
        guidance_scale,
        num_images_per_prompt,
        generator,
        callback_on_step_end,
        sigmas=None,
    ):
        self.calls.append(dict(prompt=prompt, guidance_scale=guidance_scale))
        image = Image.new("RGB", (width, height))
        return type("Result", (), {"images": [image] * num_images_per_prompt})()


class RefinableMain(KleinLikePipeline):
    """A text-to-image stand-in with what `refine.build` reads off a real
    pipeline - its components and its config - and the offload reset."""

    def __init__(self):
        super().__init__()
        self.scheduler = SimpleNamespace(sigmas=[1.0, 0.5, 0.0])
        self.denoiser = object()
        self.freed = 0

    @property
    def components(self):
        return {"scheduler": self.scheduler, "denoiser": self.denoiser, "vae": self.vae}

    @property
    def config(self):
        return {"flag": True}

    def maybe_free_model_hooks(self):
        self.freed += 1

    def __call__(self, prompt, width, height, num_inference_steps, guidance_scale,
                 num_images_per_prompt, generator, callback_on_step_end, sigmas=None,
                 negative_prompt=None):
        self.calls.append(dict(prompt=prompt, negative_prompt=negative_prompt))
        image = Image.new("RGB", (width, height))
        return type("Result", (), {"images": [image] * num_images_per_prompt})()


class StubPipeline:
    """The timestep half of Krea2Pipeline/FluxPipeline, and nothing else.

    Both build the default ramp, derive a mu of their own and hand both to
    `retrieve_timesteps`, which is where the shift is actually applied.
    """

    def __init__(self, scheduler, own_mu: float = 1.15):
        self.scheduler = scheduler
        self.own_mu = own_mu
        self.sigmas_arg = None
        self.generators = None
        self.steps_run = 0
        self.grad_modes: list[tuple[bool, bool]] = []

    def __call__(
        self,
        prompt,
        width,
        height,
        num_inference_steps,
        guidance_scale,
        num_images_per_prompt,
        generator,
        callback_on_step_end,
        sigmas=None,
        negative_prompt=None,
    ):
        from diffusers.pipelines.krea2.pipeline_krea2 import retrieve_timesteps

        self.sigmas_arg = sigmas
        self.generators = generator
        self.grad_modes.append((torch.is_grad_enabled(), torch.is_inference_mode_enabled()))
        ramp = (
            np.linspace(1.0, 1 / num_inference_steps, num_inference_steps)
            if sigmas is None
            else sigmas
        )
        retrieve_timesteps(self.scheduler, num_inference_steps, None, sigmas=ramp, mu=self.own_mu)
        # The denoising loop's one hand-back, as the real pipelines do it - so
        # the backend's progress, cancel and per-image generator code is run by
        # a test rather than only read.
        for step in range(num_inference_steps):
            self.steps_run += 1
            callback_on_step_end(self, step, None, {})
        image = Image.new("RGB", (width, height))
        return type("Result", (), {"images": [image] * num_images_per_prompt})()


class _Processor:
    """`AutoProcessor` as the encoder step uses it: a chat template and its tokenizer."""

    def __init__(self):
        self.prompts: list[str] = []
        self.windows: list[int] = []
        self.tokenizer = self._tokenize

    def apply_chat_template(self, messages, tokenize, add_generation_prompt):
        (message,) = messages
        assert message["role"] == "user" and not tokenize and add_generation_prompt
        return f"<user>{message['content']}</user><assistant>"

    def _tokenize(self, text, return_tensors, truncation, max_length, padding=None, padding_side=None):
        content = text.removeprefix("<user>").split("</user>")[0]
        words = content.split() or [""]
        ids = [3 if word == "sunny" else 7 if word == "rain" else 5 for word in words][:max_length]
        mask = [1] * len(ids)
        if padding == "max_length":
            self.prompts.append(content)
            self.windows.append(max_length)
            mask += [0] * (max_length - len(ids))
            ids += [0] * (max_length - len(ids))
        return {"input_ids": torch.tensor([ids]), "attention_mask": torch.tensor([mask])}


class _CPUModel(ModelMixin):
    def __init__(self):
        super().__init__()
        self.weight = torch.nn.Parameter(torch.zeros(1, device="cpu"))


class _TextEncoder(_CPUModel):
    def forward(self, input_ids, attention_mask, position_ids, output_hidden_states, use_cache):
        assert output_hidden_states and not use_cache
        # Padding positions sit at 1, as the training environment had them.
        assert torch.equal(position_ids[attention_mask == 0], torch.ones_like(position_ids[attention_mask == 0]))
        base = (input_ids.float() * attention_mask).unsqueeze(-1).repeat(1, 1, HIDDEN)
        return SimpleNamespace(hidden_states=tuple(base * (layer + 1) / 100 for layer in range(37)))


class _Transformer(_CPUModel):
    def __init__(self, flow_map: bool):
        super().__init__()
        self.config = SimpleNamespace(in_channels=CHANNELS)
        self.flow_map = flow_map
        self.calls: list[dict] = []

    def forward(self, hidden_states, encoder_hidden_states, timestep, img_ids, txt_ids, return_dict,
                target_timestep=None, image_cond_hidden_states=None, image_cond_ids=None):
        # The real transformer refuses a target on a non-flow-map model and
        # requires one on a flow-map model; so does this one.
        assert (target_timestep is not None) is self.flow_map
        assert encoder_hidden_states.shape[-1] == 8 * HIDDEN
        assert txt_ids.shape[0] == encoder_hidden_states.shape[1]
        condition = encoder_hidden_states.mean(dim=(1, 2)).view(-1, 1, 1)
        reference = 0 if image_cond_hidden_states is None else image_cond_hidden_states.mean()
        prediction = hidden_states * 0.1 + condition + reference
        self.calls.append({
            "latents": hidden_states.clone(), "prediction": prediction.clone(),
            "timestep": timestep.clone(),
            "target": None if target_timestep is None else target_timestep.clone(),
            "references": image_cond_hidden_states is not None,
        })
        return (prediction,)


class _VAE(_CPUModel):
    def __init__(self):
        super().__init__()
        self.config = SimpleNamespace(block_out_channels=[1, 1, 1, 1], batch_norm_eps=1e-4)
        self.bn = SimpleNamespace(running_mean=torch.zeros(CHANNELS), running_var=torch.ones(CHANNELS))
        self.decode_calls = 0
        self.encode_calls = 0

    def decode(self, latents, return_dict):
        self.decode_calls += 1
        assert latents.shape[1] == CHANNELS // 4
        image = latents[:, :1].repeat(1, 3, 1, 1).repeat_interleave(8, dim=-2).repeat_interleave(8, dim=-1)
        return (torch.tanh(image),)

    def encode(self, image):
        self.encode_calls += 1
        pooled = torch.nn.functional.avg_pool2d(image[:, :1], 8).repeat(1, CHANNELS // 4, 1, 1)
        return SimpleNamespace(latent_dist=SimpleNamespace(mode=lambda: pooled))


def _pipe(cls):
    pipeline = cls(
        tokenizer=_Processor(), text_encoder=_TextEncoder(),
        transformer=_Transformer(flow_map=cls is Flux3KleinPipeline), vae=_VAE(),
        scheduler=FlowMatchEulerDiscreteScheduler(shift=flux3_loading.SHIFT),
    )
    pipeline.set_progress_bar_config(disable=True)
    return pipeline


def _generator(seed):
    return torch.Generator(device="cpu").manual_seed(seed)


def _render(pipe, **changes):
    args = dict(prompt="sunny garden", width=32, height=32, num_inference_steps=3, generator=_generator(17))
    args.update(changes)
    return pipe(**args).images
