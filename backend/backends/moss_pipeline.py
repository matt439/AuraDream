"""App-owned text-to-image pipeline for MossYume v0.2 (MOSS-Image architecture).

Adapted from OpenMOSS-Team/MOSS-Image-SFT (`pipeline_moss_image.py`, commit
f972bd4b4b9e3852133cc5da954d87bc32cd8fb9), licensed under the Apache License,
Version 2.0 (see NOTICE). Uses AuraDream's `guidance_scale > 1.0` CFG gate,
ordinary CFG without layer skipping (matching duongve/MossYume's ComfyUI
recipe), and mandatory `callback_on_step_end` for progress and cancellation.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Callable

# Set remote-kernel policy before any diffusers import.
from .. import config as _config  # noqa: F401  # pyright: ignore[reportUnusedImport]

import torch
from diffusers.image_processor import VaeImageProcessor
from diffusers.pipelines.pipeline_utils import DiffusionPipeline, ImagePipelineOutput
from diffusers.utils.torch_utils import randn_tensor

from .moss_transformer import MOSSImageScheduler, MOSSImageTransformer

MOSS_SEQUENCE = 4096


def _require_str_prompts(prompts: Sequence[object]) -> None:
    if not prompts or not all(isinstance(item, str) for item in prompts):
        raise ValueError("prompt must be a string or a nonempty list of strings.")


class MossYumePipeline(DiffusionPipeline):
    """MOSS-Image text-to-image pipeline with AuraDream's callback and CFG rules."""

    model_cpu_offload_seq = "text_encoder->transformer->vae"
    _optional_components: list[str] = []

    def __init__(
        self,
        transformer: MOSSImageTransformer,
        scheduler: MOSSImageScheduler,
        text_encoder: Any,
        tokenizer: Any,
        vae: Any,
    ) -> None:
        super().__init__()
        self.register_modules(
            transformer=transformer,
            scheduler=scheduler,
            text_encoder=text_encoder,
            tokenizer=tokenizer,
            vae=vae,
        )
        self.image_processor = VaeImageProcessor(vae_scale_factor=16)

    @torch.no_grad()
    def encode_prompt(self, prompt: str | list[str], max_sequence_length: int = 4096) -> tuple[torch.Tensor, torch.Tensor]:
        prompts = [prompt] if isinstance(prompt, str) else list(prompt)
        _require_str_prompts(prompts)
        rows: list[torch.Tensor] = []
        # Unpadded individual forwards avoid padding effects in Qwen3.5 GDN layers.
        for value in prompts:
            formatted = self.tokenizer.apply_chat_template(
                [{"role": "user", "content": value}],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=True,
            )
            inputs = self.tokenizer(
                formatted, return_tensors="pt", truncation=True, max_length=max_sequence_length,
            ).to(self._execution_device)
            output = self.text_encoder(**inputs, use_cache=False, return_dict=True)
            rows.append(output.last_hidden_state[0])
        length = max(row.shape[0] for row in rows)
        embeds = rows[0].new_zeros(len(rows), length, rows[0].shape[-1])
        mask = torch.zeros(len(rows), length, device=embeds.device, dtype=torch.bool)
        for index, row in enumerate(rows):
            embeds[index, : row.shape[0]] = row
            mask[index, : row.shape[0]] = True
        return embeds, mask

    @torch.no_grad()
    def __call__(
        self,
        prompt: str | list[str] | None = None,
        *,
        height: int = 1024,
        width: int = 1024,
        num_inference_steps: int = 30,
        guidance_scale: float = 4.0,
        negative_prompt: str | list[str] | None = None,
        num_images_per_prompt: int = 1,
        generator: torch.Generator | list[torch.Generator] | None = None,
        latents: torch.Tensor | None = None,
        max_sequence_length: int = 4096,
        output_type: str = "pil",
        return_dict: bool = True,
        callback_on_step_end: Callable[..., dict[str, Any] | None] | None = None,
        callback_on_step_end_tensor_inputs: tuple[str, ...] = ("latents",),
    ) -> ImagePipelineOutput | tuple[Any]:
        del callback_on_step_end_tensor_inputs  # latents is always supplied to the callback
        if height <= 0 or width <= 0 or height % 16 or width % 16:
            raise ValueError("height and width must be positive multiples of 16.")
        if output_type not in {"pil", "np", "pt", "latent"}:
            raise ValueError("output_type must be pil, np, pt or latent.")
        if num_images_per_prompt < 1 or not math.isfinite(guidance_scale) or guidance_scale < 0:
            raise ValueError("Invalid image count or guidance scale.")
        if not 1 <= max_sequence_length <= 4096:
            raise ValueError("max_sequence_length must be between 1 and 4096.")
        if prompt is None:
            raise ValueError("prompt is required.")

        try:
            device = self._execution_device
            prompt_embeds, prompt_attention_mask = self.encode_prompt(prompt, max_sequence_length)
            batch = prompt_embeds.shape[0]
            positive = prompt_embeds.to(device).repeat_interleave(num_images_per_prompt, 0)
            positive_mask = prompt_attention_mask.to(device).repeat_interleave(num_images_per_prompt, 0)
            do_cfg = guidance_scale > 1.0
            negative: torch.Tensor | None = None
            negative_mask: torch.Tensor | None = None
            if do_cfg:
                neg_value = "" if negative_prompt is None else negative_prompt
                negatives = [neg_value] * batch if isinstance(neg_value, str) else list(neg_value)
                if len(negatives) != batch:
                    raise ValueError("negative_prompt must match prompt batch size.")
                neg_embeds, neg_mask = self.encode_prompt(negatives, max_sequence_length)
                negative = neg_embeds.to(device).repeat_interleave(num_images_per_prompt, 0)
                negative_mask = neg_mask.to(device).repeat_interleave(num_images_per_prompt, 0)

            latent_channels = int(self.transformer.config["latent_channels"])
            shape = (batch * num_images_per_prompt, latent_channels, height // 16, width // 16)
            if latents is None:
                # Sample in fp32: promoting bf16 noise afterward cannot restore its precision.
                current: torch.Tensor = randn_tensor(shape, generator=generator, device=device, dtype=torch.float32)
            elif tuple(latents.shape) != shape:
                raise ValueError(f"latents must have shape {shape}.")
            else:
                current = latents.to(device=device, dtype=torch.float32)

            self.scheduler.set_timesteps(num_inference_steps, device=device)
            timesteps = self.scheduler.timesteps
            assert timesteps is not None
            # Diffusers' torch.compiler.disable wrapper loses the original
            # progress_bar(iterable=None, total=None) signature statically.
            with self.progress_bar(total=len(timesteps)) as progress_bar:  # pyright: ignore[reportCallIssue]
                for step_index, timestep in enumerate(timesteps):
                    prediction = self.transformer(current, timestep, positive, positive_mask).sample.float()
                    if do_cfg:
                        assert negative is not None and negative_mask is not None
                        uncond = self.transformer(current, timestep, negative, negative_mask).sample.float()
                        prediction = uncond + guidance_scale * (prediction - uncond)
                    current = self.scheduler.step(prediction, timestep, current, return_dict=False)[0]
                    if callback_on_step_end is not None:
                        updates = callback_on_step_end(self, step_index, timestep, {"latents": current})
                        if isinstance(updates, dict) and "latents" in updates:
                            current = updates["latents"]
                    progress_bar.update()

            if output_type == "latent":
                images: Any = current
            else:
                z = current.float()
                bn = self.vae.bn
                eps = float(self.vae.config.batch_norm_eps)
                z = (
                    z * (bn.running_var.float() + eps).sqrt().to(z.device).view(1, -1, 1, 1)
                    + bn.running_mean.float().to(z.device).view(1, -1, 1, 1)
                )
                b, c, h, w = z.shape
                z = z.reshape(b, c // 4, 2, 2, h, w).permute(0, 1, 4, 2, 5, 3).reshape(b, c // 4, 2 * h, 2 * w)
                z = z.to(dtype=self.vae.dtype)
                decoded = self.vae.decode(z, return_dict=False)[0].clamp(-1, 1)
                images = self.image_processor.postprocess(decoded, output_type=output_type)
            return ImagePipelineOutput(images=images) if return_dict else (images,)
        finally:
            self.maybe_free_model_hooks()
