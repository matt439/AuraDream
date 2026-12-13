"""Pinned, CPU-only conversion of Z-Anime Distill-8-Step into a ZImagePipeline tree.

Only the denoiser weights come from SeeSee21/Z-Anime's pinned split file.
The official Z-Image parent supplies the transformer config, Qwen3-4B encoder,
FLUX VAE and tokenizer, with the Z-Anime shift-6 FlowMatch Euler scheduler.
Quantization is applied later by the normal per-component loader.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

# Set remote-kernel policy before any diffusers import.
from .. import config as _config  # noqa: F401
from ..model_defaults import Z_ANIME_DISTILL_MODEL_ID
from .single_file import CONVERSION_MARKER, HubFile, HubRepo, cache_root, sweep_work

log = logging.getLogger(__name__)

MODEL_ID = Z_ANIME_DISTILL_MODEL_ID
REPO_ID = "SeeSee21/Z-Anime"
SOURCE: HubFile = {
    "repo_id": REPO_ID,
    "filename": "diffusion_models/z-anime-distill-8step-bf16.safetensors",
    "revision": "5ae02cc517391bc391363803f828f6069940cdcb",
}
SOURCE_SHA256 = "63b560e512306d2d97518e93cb0f3f306b014a0b4082da3a6b8a046d2677f8e1"
SHARED: HubRepo = {
    "repo_id": "Tongyi-MAI/Z-Image",
    "revision": "04cc4abb7c5069926f75c9bfde9ef43d49423021",
}
SHARED_PATTERNS = [
    "transformer/config.json",
    "text_encoder/*",
    "tokenizer/*",
    "vae/*",
]
SHIFT = 6.0
RECIPE: dict[str, Any] = {
    "version": 1,
    "source": SOURCE,
    "source_sha256": SOURCE_SHA256,
    "shared": SHARED,
    "dtype": "bfloat16",
    "scheduler": "FlowMatchEulerDiscreteScheduler",
    "shift": SHIFT,
}


def matches(model_id: str) -> bool:
    return model_id.lower() == MODEL_ID.lower()


def _load_transformer(config: Path, checkpoint: dict[str, Any]) -> Any:
    """Convert the split Z-Anime denoiser weights and require a strict load."""
    from accelerate import init_empty_weights
    from diffusers.loaders.single_file_utils import convert_z_image_transformer_checkpoint_to_diffusers
    from diffusers.models.transformers.transformer_z_image import ZImageTransformer2DModel

    state = convert_z_image_transformer_checkpoint_to_diffusers(dict(checkpoint))
    with init_empty_weights():
        config_dict = ZImageTransformer2DModel.load_config(config)
        assert isinstance(config_dict, dict), "load_config returns a dictionary unless unused kwargs are requested"
        transformer = ZImageTransformer2DModel.from_config(config_dict)
    assert not isinstance(transformer, tuple), "from_config returns a model unless unused kwargs are requested"
    transformer.load_state_dict(state, strict=True, assign=True)
    return transformer


def _convert(destination: Path) -> None:
    import torch
    from diffusers import ZImagePipeline  # pyright: ignore[reportPrivateImportUsage]
    from diffusers.models.autoencoders.autoencoder_kl import AutoencoderKL
    from diffusers.schedulers.scheduling_flow_match_euler_discrete import FlowMatchEulerDiscreteScheduler
    from huggingface_hub import hf_hub_download, snapshot_download
    from safetensors.torch import load_file
    from transformers import AutoTokenizer, Qwen3Model

    shared = Path(snapshot_download(**SHARED, allow_patterns=SHARED_PATTERNS))
    source = hf_hub_download(**SOURCE)
    with open(source, "rb") as fh:
        actual_hash = hashlib.file_digest(fh, "sha256").hexdigest()
    if actual_hash != SOURCE_SHA256:
        raise RuntimeError(f"Z-Anime Distill-8-Step checkpoint SHA-256 mismatch: {source}")
    checkpoint = load_file(source, device="cpu")
    transformer = _load_transformer(shared / "transformer", checkpoint)
    del checkpoint
    pipe = ZImagePipeline(
        transformer=transformer.to(dtype=torch.bfloat16),
        text_encoder=Qwen3Model.from_pretrained(shared / "text_encoder", dtype=torch.bfloat16, local_files_only=True),
        vae=AutoencoderKL.from_pretrained(shared / "vae", dtype=torch.bfloat16, local_files_only=True),
        tokenizer=AutoTokenizer.from_pretrained(shared / "tokenizer", local_files_only=True),
        scheduler=FlowMatchEulerDiscreteScheduler(shift=SHIFT),
    )
    pipe.save_pretrained(destination, safe_serialization=True)


def _target() -> tuple[Path, Path, str]:
    recipe = json.dumps(RECIPE, sort_keys=True, indent=2) + "\n"
    digest = hashlib.sha256(recipe.encode()).hexdigest()[:16]
    target = cache_root() / f"z-anime-distill-8step-{digest}"
    return target, target / CONVERSION_MARKER, recipe


def _converted(target: Path, marker: Path, recipe: str) -> bool:
    return (
        marker.is_file()
        and (target / "model_index.json").is_file()
        and marker.read_text(encoding="utf-8") == recipe
    )


def converted_tree(model_id: str) -> str | None:
    """Look up an existing converted tree without downloading or converting."""
    if not matches(model_id):
        return None
    target, marker, recipe = _target()
    return str(target) if _converted(target, marker, recipe) else None


def resolve_model(model_id: str, quantization: str) -> str:
    """Return the cached standard ZImagePipeline tree; keep the public id outside loading."""
    if not matches(model_id):
        return model_id
    if quantization == "nunchaku":
        raise RuntimeError(
            "Z-Anime Distill-8-Step is not a Nunchaku Lite checkpoint. "
            "Use AURADREAM_QUANT=fp8, int8 or none."
        )
    from huggingface_hub.utils._fixes import WeakFileLock

    target, marker, recipe = _target()
    root = target.parent
    root.mkdir(parents=True, exist_ok=True)
    with WeakFileLock(root / f"{target.name}.lock"):
        sweep_work(target)
        if _converted(target, marker, recipe):
            return str(target)
        if target.exists():
            raise RuntimeError(f"Incomplete converted model cache; remove {target} and retry.")
        log.info("converting Z-Anime Distill-8-Step on CPU once: %s", target)
        with TemporaryDirectory(prefix=f"{target.name}-", dir=root, ignore_cleanup_errors=True) as work:
            tree = Path(work) / "tree"
            _convert(tree)
            if not (tree / "model_index.json").is_file():
                raise RuntimeError("Z-Anime Distill-8-Step conversion did not produce model_index.json")
            (tree / marker.name).write_text(recipe, encoding="utf-8")
            tree.rename(target)
    log.info("converted model cached: %s", target)
    return str(target)
