"""Pinned, CPU-only conversion of MossYume v0.2 into a MossYumePipeline tree.

duongve/MossYume publishes a single denoiser file with fused `*.proj.qkv.weight`
tensors; splitting each into `q`, `k`, `v` loads strictly into the app-owned
MOSSImageTransformer. OpenMOSS-Team/MOSS-Image-SFT supplies the transformer and
scheduler configs, Qwen3.5-9B encoder, tokenizer and FLUX.2 VAE.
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
from ..model_defaults import MOSSYUME_MODEL_ID
from .single_file import CONVERSION_MARKER, HubFile, HubRepo, cache_root, sweep_work

log = logging.getLogger(__name__)

MODEL_ID = MOSSYUME_MODEL_ID
REPO_ID = "duongve/MossYume"
SOURCE: HubFile = {
    "repo_id": REPO_ID,
    "filename": "diffusion_models/MossYume_v02.safetensors",
    "revision": "f9dfd829d24028cbe4586388c8a8fbb8e5dab284",
}
SOURCE_SHA256 = "9ec3e34b02a6fb876c099f3d8bc963db9f2db3e7ffd9c3476f2fa5e87896c3a0"
SHARED: HubRepo = {
    "repo_id": "OpenMOSS-Team/MOSS-Image-SFT",
    "revision": "f972bd4b4b9e3852133cc5da954d87bc32cd8fb9",
}
SHARED_PATTERNS = [
    "transformer/config.json",
    "scheduler/scheduler_config.json",
    "text_encoder/*",
    "tokenizer/*",
    "vae/*",
]
SHIFT = 5.0
RECIPE: dict[str, Any] = {
    "version": 1,
    "source": SOURCE,
    "source_sha256": SOURCE_SHA256,
    "shared": SHARED,
    "dtype": "bfloat16",
    "scheduler": "MOSSImageScheduler",
    "shift": SHIFT,
}


def matches(model_id: str) -> bool:
    return model_id.lower() == MODEL_ID.lower()


def _convert_checkpoint(checkpoint: dict[str, Any]) -> dict[str, Any]:
    """Split fused `*.proj.qkv.weight` tensors into `q`, `k`, `v`."""
    converted: dict[str, Any] = {}
    for key, value in checkpoint.items():
        if key.endswith(".proj.qkv.weight"):
            if value.ndim < 1 or value.shape[0] % 3 != 0:
                raise ValueError(f"Expected first dim divisible by 3 for {key}, got {tuple(value.shape)}")
            prefix = key.removesuffix(".proj.qkv.weight")
            q, k, v = value.chunk(3, dim=0)
            for name, part in (("q", q), ("k", k), ("v", v)):
                target_key = f"{prefix}.proj.{name}.weight"
                if target_key in converted or target_key in checkpoint:
                    raise ValueError(f"Duplicate MOSS checkpoint key: {target_key}")
                converted[target_key] = part.contiguous()
        else:
            if key in converted:
                raise ValueError(f"Duplicate MOSS checkpoint key: {key}")
            converted[key] = value
    return converted


def _load_transformer(config: Path, checkpoint: dict[str, Any]) -> Any:
    """Allocate MOSSImageTransformer on meta and require a strict load."""
    from accelerate import init_empty_weights

    from .moss_transformer import MOSSImageTransformer

    state = _convert_checkpoint(checkpoint)
    with init_empty_weights():
        config_dict = MOSSImageTransformer.load_config(config)
        assert isinstance(config_dict, dict), "load_config returns a dictionary unless unused kwargs are requested"
        transformer = MOSSImageTransformer.from_config(config_dict)
    assert not isinstance(transformer, tuple), "from_config returns a model unless unused kwargs are requested"
    transformer.load_state_dict(state, strict=True, assign=True)
    return transformer


def _convert(destination: Path) -> None:
    import torch
    from diffusers import AutoencoderKLFlux2  # pyright: ignore[reportPrivateImportUsage]
    from huggingface_hub import hf_hub_download, snapshot_download
    from safetensors.torch import load_file
    from transformers import AutoTokenizer, Qwen3_5Model

    from .moss_pipeline import MossYumePipeline
    from .moss_transformer import MOSSImageScheduler

    shared = Path(snapshot_download(**SHARED, allow_patterns=SHARED_PATTERNS))
    source = hf_hub_download(**SOURCE)
    with open(source, "rb") as fh:
        actual_hash = hashlib.file_digest(fh, "sha256").hexdigest()
    if actual_hash != SOURCE_SHA256:
        raise RuntimeError(f"MossYume v0.2 checkpoint SHA-256 mismatch: {source}")
    checkpoint = load_file(source, device="cpu")
    transformer = _load_transformer(shared / "transformer", checkpoint)
    del checkpoint

    loaded_scheduler = MOSSImageScheduler.from_pretrained(shared / "scheduler", local_files_only=True, shift=SHIFT)
    assert not isinstance(loaded_scheduler, tuple)
    assert float(loaded_scheduler.config["shift"]) == SHIFT
    pipe = MossYumePipeline(
        transformer=transformer.to(dtype=torch.bfloat16),
        scheduler=loaded_scheduler,
        text_encoder=Qwen3_5Model.from_pretrained(shared / "text_encoder", dtype=torch.bfloat16, local_files_only=True),
        tokenizer=AutoTokenizer.from_pretrained(shared / "tokenizer", local_files_only=True),
        vae=AutoencoderKLFlux2.from_pretrained(shared / "vae", dtype=torch.bfloat16, local_files_only=True),
    )
    pipe.save_pretrained(destination, safe_serialization=True)


def _target() -> tuple[Path, Path, str]:
    recipe = json.dumps(RECIPE, sort_keys=True, indent=2) + "\n"
    digest = hashlib.sha256(recipe.encode()).hexdigest()[:16]
    target = cache_root() / f"mossyume-v0.2-{digest}"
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
    """Return the cached MossYumePipeline tree; keep the public id outside loading."""
    if not matches(model_id):
        return model_id
    if quantization == "nunchaku":
        raise RuntimeError(
            "MossYume v0.2 is not a Nunchaku Lite checkpoint. "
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
        log.info("converting MossYume v0.2 on CPU once: %s", target)
        with TemporaryDirectory(prefix=f"{target.name}-", dir=root, ignore_cleanup_errors=True) as work:
            tree = Path(work) / "tree"
            _convert(tree)
            if not (tree / "model_index.json").is_file():
                raise RuntimeError("MossYume v0.2 conversion did not produce model_index.json")
            (tree / marker.name).write_text(recipe, encoding="utf-8")
            tree.rename(target)
    log.info("converted model cached: %s", target)
    return str(target)
