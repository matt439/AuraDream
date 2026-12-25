"""Pinned CPU conversion of NetaYume v4 into the normal Lumina 2 loader.

Only the denoiser is fine-tuned upstream. The official Lumina 2 parent
supplies its standard Gemma 2 encoder, FLUX VAE, tokenizers and descriptors.
Quantization is applied later by the normal per-component loader.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .. import config as _config  # noqa: F401 - before any diffusers imports  # pyright: ignore[reportUnusedImport]
from .single_file import HubFile, HubRepo, cache_root, conversion_target, is_converted, resolve_converted

log = logging.getLogger(__name__)

MODEL_ID = "duongve/NetaYume-Lumina-Image-2.0"
SOURCE: HubFile = {
    "repo_id": MODEL_ID,
    "filename": "Unet/v4/NetaYumev4_unet.safetensors",
    "revision": "69c29c441119d43405d8373c654b16827d3cf46e",
}
SHARED: HubRepo = {
    "repo_id": "Alpha-VLLM/Lumina-Image-2.0",
    "revision": "53504abd8178b30685b6c4c7a4cd181ff78b73e9",
}
SHARED_PATTERNS = [
    "transformer/config.json", "scheduler/scheduler_config.json",
    "text_encoder/*", "vae/*", "tokenizer/*",
]
# The author's anime instruction. Lumina2Pipeline adds its <Prompt Start>
# separator itself. This fixed part of the recipe never replaces the image
# prompt recorded in the gallery, and is sent explicitly after every load.
SYSTEM_PROMPT = "You are an assistant designed to generate anime images based on textual prompts."
RECIPE = {
    "version": 1,
    "source": SOURCE,
    "shared": SHARED,
    "dtype": "bfloat16",
    "scheduler": "FlowMatchEulerDiscreteScheduler",
    "shift": 6.0,
    "system_prompt": SYSTEM_PROMPT,
}


def _load_transformer(config: Path, checkpoint: dict[str, Any]) -> Any:
    """Use upstream's Lumina mapping, requiring every converted tensor to fit."""
    from accelerate import init_empty_weights
    from diffusers.models.transformers.transformer_lumina2 import Lumina2Transformer2DModel
    from diffusers.loaders.single_file_utils import convert_lumina2_to_diffusers

    # The pinned split file uses the original unprefixed keys. The upstream
    # converter removes norm_final.weight, an unused original Lumina tensor.
    state = convert_lumina2_to_diffusers(dict(checkpoint))
    with init_empty_weights():
        config_dict = Lumina2Transformer2DModel.load_config(config)
        assert isinstance(config_dict, dict), "load_config returns a dictionary unless unused kwargs are requested"
        transformer = Lumina2Transformer2DModel.from_config(config_dict)
    assert not isinstance(transformer, tuple), "from_config returns a model unless unused kwargs are requested"
    transformer.load_state_dict(state, strict=True, assign=True)
    return transformer


def _convert(destination: Path) -> None:
    import torch
    # Diffusers 0.42 explicitly lazy-reexports this public pipeline; keep the
    # public lookup used by conversion's fake-pipeline boundary.
    from diffusers import Lumina2Pipeline  # pyright: ignore[reportPrivateImportUsage]
    from diffusers.models.autoencoders.autoencoder_kl import AutoencoderKL
    from diffusers.schedulers.scheduling_flow_match_euler_discrete import FlowMatchEulerDiscreteScheduler
    from huggingface_hub import hf_hub_download, snapshot_download
    from safetensors.torch import load_file
    from transformers import Gemma2Model
    # Transformers 5's lazy Fast-name fallback returns this same class.
    from transformers.models.gemma.tokenization_gemma import GemmaTokenizer as GemmaTokenizerFast

    shared = Path(snapshot_download(**SHARED, allow_patterns=SHARED_PATTERNS))
    checkpoint = load_file(hf_hub_download(**SOURCE), device="cpu")
    transformer = _load_transformer(shared / "transformer", checkpoint)
    del checkpoint

    def scheduler() -> FlowMatchEulerDiscreteScheduler:
        loaded = FlowMatchEulerDiscreteScheduler.from_pretrained(shared / "scheduler", local_files_only=True)
        assert not isinstance(loaded, tuple), "from_pretrained returns a scheduler unless unused kwargs are requested"
        return loaded

    pipe = Lumina2Pipeline(
        transformer=transformer.to(dtype=torch.bfloat16),
        text_encoder=Gemma2Model.from_pretrained(shared / "text_encoder", dtype=torch.bfloat16, local_files_only=True),
        vae=AutoencoderKL.from_pretrained(shared / "vae", dtype=torch.bfloat16, local_files_only=True),
        tokenizer=GemmaTokenizerFast.from_pretrained(shared / "tokenizer", local_files_only=True),
        scheduler=scheduler(),
    )
    pipe.save_pretrained(destination, safe_serialization=True)


def _target() -> tuple[Path, Path, str]:
    return conversion_target("netayume-lumina-v4", RECIPE, root=cache_root())


def converted_tree(model_id: str) -> str | None:
    """Look up an existing tree without initiating downloads or conversion."""
    if model_id.lower() != MODEL_ID.lower():
        return None
    target, marker, recipe = _target()
    return str(target) if is_converted(target, marker, recipe) else None


def resolve_model(model_id: str, quantization: str) -> str:
    """Resolve only the catalogue's pinned v4 identity; keep public metadata unchanged."""
    if model_id.lower() != MODEL_ID.lower():
        return model_id
    return resolve_converted(
        _target,
        quantization,
        checkpoint_name="NetaYume Lumina v4",
        error_label="NetaYume",
        convert=lambda tree: _convert(tree),
        log_action="converting official NetaYume Lumina v4 on CPU once",
        logger=log,
    )
