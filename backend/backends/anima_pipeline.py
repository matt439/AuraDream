"""Standard pipeline interface around Diffusers' Anima text-to-image blocks.

Keep the upstream encoding, conditioning, schedule and decode implementations.
The small loop extension supplies the app's mandatory per-step callback; the
ordinary DiffusionPipeline owns component loading, quantization and offload.
"""
from __future__ import annotations

from typing import Any, Callable

# Set remote-kernel policy before importing Diffusers, including direct imports.
from .. import config as _config  # noqa: F401  # pyright: ignore[reportUnusedImport]

import torch
from diffusers.guiders.classifier_free_guidance import ClassifierFreeGuidance
from diffusers.image_processor import VaeImageProcessor
from diffusers.models.autoencoders.autoencoder_kl_qwenimage import AutoencoderKLQwenImage
from diffusers.models.condition_embedders.condition_embedder_anima import AnimaTextConditioner
from diffusers.models.transformers.transformer_cosmos import CosmosTransformer3DModel
from diffusers.modular_pipelines.anima.denoise import AnimaDenoiseStep
from diffusers.modular_pipelines.anima.encoders import AnimaTextEncoderStep
from diffusers.modular_pipelines.anima.modular_blocks_anima import AnimaCoreDenoiseStep, AnimaDecodeStep
from diffusers.modular_pipelines.modular_pipeline import PipelineState
from diffusers.pipelines.pipeline_utils import DiffusionPipeline, ImagePipelineOutput
from diffusers.schedulers.scheduling_flow_match_euler_discrete import FlowMatchEulerDiscreteScheduler
from transformers import Qwen2Tokenizer, Qwen3Model
from transformers.models.t5.tokenization_t5 import T5Tokenizer as T5TokenizerFast


class _CallbackDenoiseStep(AnimaDenoiseStep):
    """Report only completed scheduler steps, allowing Cancelled to unwind."""

    callback: Callable[..., Any] | None = None

    def loop_step(self, components: Any, state: Any, *, i: Any, t: Any, **kwargs: Any) -> Any:
        components, state = super().loop_step(components, state, i=i, t=t, **kwargs)
        if self.callback is not None:
            updates = self.callback(components, i, t, {"latents": state.latents})
            if updates is not None and "latents" in updates:
                # loop_step annotates PipelineState but actually returns the
                # dynamic BlockState built by AnimaDenoiseLoopWrapper.
                state.latents = updates["latents"]  # pyright: ignore[reportAttributeAccessIssue]
        return components, state


class AnimaTurboPipeline(DiffusionPipeline):
    """Pinned Turbo weights with the upstream Anima inference implementation.

    A dedicated interface intentionally exposes only supported app controls.
    User LoRAs and custom Mu are not enabled by this initial integration.
    """

    model_cpu_offload_seq = "text_encoder->text_conditioner->transformer->vae"
    _optional_components: list[str] = []

    def __init__(
        self,
        tokenizer: Qwen2Tokenizer,
        t5_tokenizer: T5TokenizerFast,
        text_encoder: Qwen3Model,
        text_conditioner: AnimaTextConditioner,
        transformer: CosmosTransformer3DModel,
        vae: AutoencoderKLQwenImage,
        scheduler: FlowMatchEulerDiscreteScheduler,
    ) -> None:
        super().__init__()
        self.register_modules(
            tokenizer=tokenizer, t5_tokenizer=t5_tokenizer,
            text_encoder=text_encoder, text_conditioner=text_conditioner,
            transformer=transformer, vae=vae, scheduler=scheduler,
        )
        self.image_processor = VaeImageProcessor(vae_scale_factor=self.vae_scale_factor)
        self._encode = AnimaTextEncoderStep()
        self._denoise = AnimaCoreDenoiseStep()
        self._step = _CallbackDenoiseStep()
        self._denoise.sub_blocks["denoise"] = self._step
        self._decode = AnimaDecodeStep()

    @property
    def vae_scale_factor(self) -> int:
        return 2 ** len(self.vae.temperal_downsample)

    @property
    def num_channels_latents(self) -> int:
        return self.transformer.config.in_channels

    @property
    def default_height(self) -> int:
        return 128 * self.vae_scale_factor

    @property
    def default_width(self) -> int:
        return self.default_height

    @staticmethod
    def _unpack_latents(latents: Any, height: int, width: int) -> Any:
        # Anima already stores Qwen-VAE latents as B,C,1,H,W. The shared
        # preview helper removes the singleton frame dimension.
        return latents

    def set_progress_bar_config(self, **kwargs: Any) -> None:
        super().set_progress_bar_config(**kwargs)
        self._step.set_progress_bar_config(**kwargs)

    @torch.no_grad()
    def __call__(
        self,
        prompt: str | list[str],
        height: int = 1024,
        width: int = 1024,
        num_inference_steps: int = 8,
        guidance_scale: float = 1.0,
        negative_prompt: str | list[str] | None = None,
        num_images_per_prompt: int = 1,
        generator: torch.Generator | list[torch.Generator] | None = None,
        callback_on_step_end: Callable[..., Any] | None = None,
        output_type: str = "pil",
    ) -> ImagePipelineOutput:
        # The upstream guider guides at every value except exactly 1. Align
        # the actual pass with this app's >1 threshold, including CFG 0.
        # A fresh guider also clears the previous call's last-step state.
        self.guider = ClassifierFreeGuidance(
            guidance_scale=guidance_scale, enabled=guidance_scale > 1.0,
        )
        state = PipelineState(values={
            "prompt": prompt, "negative_prompt": negative_prompt,
            "height": height, "width": width,
            "num_inference_steps": num_inference_steps,
            "num_images_per_prompt": num_images_per_prompt,
            "generator": generator, "output_type": output_type,
            "max_sequence_length": 512,
        })
        self._step.callback = callback_on_step_end
        try:
            # Each block returns (components, state). The encoder's annotation
            # names AnimaModularPipeline, but it reads only the standard
            # components we register above.
            _, state = self._encode(self, state)  # pyright: ignore[reportArgumentType]
            # SequentialPipelineBlocks logs every escaping exception as an
            # error. Call its blocks directly so cooperative cancellation is
            # handled by the job layer without a misleading error traceback.
            for block in self._denoise.sub_blocks.values():
                _, state = block(self, state)
            _, state = self._decode(self, state)
            # The decode step always sets it; `get` is typed for a key list too.
            return ImagePipelineOutput(images=state.values["images"])
        finally:
            self._step.callback = None
            # In particular, cancellation must offload the resident denoiser.
            self.maybe_free_model_hooks()


class AnimaAestheticPipeline(AnimaTurboPipeline):
    """Aesthetic v1.1 shares Anima's blocks with non-distilled call defaults."""

    @torch.no_grad()
    def __call__(
        self,
        prompt: str | list[str],
        height: int = 1024,
        width: int = 1024,
        num_inference_steps: int = 30,
        guidance_scale: float = 4.0,
        negative_prompt: str | list[str] | None = None,
        num_images_per_prompt: int = 1,
        generator: torch.Generator | list[torch.Generator] | None = None,
        callback_on_step_end: Callable[..., Any] | None = None,
        output_type: str = "pil",
    ) -> ImagePipelineOutput:
        return super().__call__(
            prompt=prompt, height=height, width=width,
            num_inference_steps=num_inference_steps, guidance_scale=guidance_scale,
            negative_prompt=negative_prompt, num_images_per_prompt=num_images_per_prompt,
            generator=generator, callback_on_step_end=callback_on_step_end,
            output_type=output_type,
        )


class AnimaPreviewPipeline(AnimaAestheticPipeline):
    """The 40-layer 2.9B preview uses the same non-distilled inference blocks."""


class AnimaNovaPipeline(AnimaAestheticPipeline):
    """Nova's 40-layer checkpoint uses the same callback-capable blocks."""


class AnimaTurboV12Pipeline(AnimaTurboPipeline):
    """Distinct class for Turbo v1.2 so unmeasured Refine stays held."""
