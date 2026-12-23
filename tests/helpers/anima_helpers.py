"""Deterministic CPU stubs for the Anima pipeline and refine tests."""
from __future__ import annotations

from types import SimpleNamespace

import torch
from diffusers import FlowMatchEulerDiscreteScheduler, ModelMixin

MEAN = [0.25, -0.5, 0.125]
STD = [2.0, 0.5, 4.0]


class _Tokenizer:
    def __init__(self):
        self.prompts = []

    def __call__(self, prompts, **kwargs):
        self.prompts.extend(prompts)
        # Distinct positive and negative embeddings let tests observe whether
        # the negative pass is really used in the denoising arithmetic.
        values = [[2 if prompt == "sunny garden" else 5] for prompt in prompts]
        ids = torch.tensor(values, dtype=torch.long, device="cpu")
        return SimpleNamespace(input_ids=ids, attention_mask=torch.ones_like(ids))


class _CPUModel(ModelMixin):
    def __init__(self):
        super().__init__()
        self.weight = torch.nn.Parameter(torch.zeros(1, device="cpu"))


class _TextEncoder(_CPUModel):
    def forward(self, input_ids, attention_mask, output_hidden_states):
        return SimpleNamespace(last_hidden_state=input_ids.float().unsqueeze(-1))


class _Conditioner(_CPUModel):
    def forward(self, source_hidden_states, target_input_ids,
                target_attention_mask, source_attention_mask):
        # Include both encoder paths without requiring either model's weights.
        return (source_hidden_states + target_input_ids.unsqueeze(-1)) / 100


class _Transformer(_CPUModel):
    def __init__(self):
        super().__init__()
        self.config = SimpleNamespace(in_channels=3)
        self.calls = []

    def forward(self, hidden_states, timestep, padding_mask,
                encoder_hidden_states, return_dict):
        condition = encoder_hidden_states.mean(dim=(1, 2)).view(-1, 1, 1, 1, 1)
        prediction = hidden_states * 0.1 + condition
        self.calls.append((hidden_states.clone(), prediction.clone()))
        return (prediction,)


class _VAE(_CPUModel):
    temperal_downsample = [False, True, True]

    def __init__(self):
        super().__init__()
        self.config = SimpleNamespace(
            z_dim=3, latents_mean=[0.0] * 3, latents_std=[1.0] * 3,
        )
        self.decode_calls = 0

    def decode(self, latents, return_dict):
        self.decode_calls += 1
        return (latents.repeat_interleave(8, dim=-2).repeat_interleave(8, dim=-1),)


class _Posterior:
    """Mode and sample differ, so a sampled encode cannot pass for the mode."""

    def __init__(self, mode):
        self._mode = mode

    def mode(self):
        return self._mode

    def sample(self, generator=None):
        return self._mode + 100 + torch.randn(self._mode.shape, generator=generator)


class _EncodingVAE(_VAE):
    def __init__(self):
        super().__init__()
        self.config = SimpleNamespace(z_dim=3, latents_mean=list(MEAN), latents_std=list(STD))
        self.encoded = []

    def encode(self, image):
        self.encoded.append(image.clone())
        return SimpleNamespace(latent_dist=_Posterior(image[..., ::8, ::8]))


def _text_pipe(cls):
    pipe = cls(
        tokenizer=_Tokenizer(), t5_tokenizer=_Tokenizer(),
        text_encoder=_TextEncoder(), text_conditioner=_Conditioner(),
        transformer=_Transformer(), vae=_EncodingVAE(),
        scheduler=FlowMatchEulerDiscreteScheduler(shift=3.0),
    )
    pipe.set_progress_bar_config(disable=True)
    return pipe
