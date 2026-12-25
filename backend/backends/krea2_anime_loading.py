"""Pinned two-pass loader for Krea 2 Anime-tuned Turbo.

ricecake/Krea-2-Anime-tuned-Turbo publishes a drop-in Diffusers `transformer/`
folder for Krea2Pipeline alongside ComfyUI single files. Its text encoder,
tokenizer, scheduler and VAE come from krea/Krea-2-Turbo without downloading
Krea 2 Turbo's own 26 GB transformer weights.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

# Set remote-kernel policy before any diffusers import.
from .. import config as _config  # noqa: F401  # pyright: ignore[reportUnusedImport]
from ..model_defaults import KREA2_ANIME_TURBO_MODEL_ID

log = logging.getLogger(__name__)

MODEL_ID = KREA2_ANIME_TURBO_MODEL_ID
REVISION = "13b49e348c27d01d0b558f8dc9d2a87b7d377529"
BASE_MODEL_ID = "krea/Krea-2-Turbo"
BASE_REVISION = "98e0fe118d17c9e3547fbb2e25acdbae2cadf7c7"

TRANSFORMER_CONFIG_PATTERNS = ["transformer/config.json"]
TRANSFORMER_WEIGHT_PATTERNS = ["transformer/*"]
BASE_CONFIG_PATTERNS = [
    "model_index.json",
    "scheduler/scheduler_config.json",
    "text_encoder/config.json",
    "transformer/config.json",
    "vae/config.json",
]
BASE_WEIGHT_PATTERNS = [
    "model_index.json",
    "scheduler/*",
    "text_encoder/*",
    "tokenizer/*",
    "vae/*",
]


def matches(model_id: str) -> bool:
    return model_id.lower() == MODEL_ID.lower()


def resolve_model(model_id: str, *, weights: bool = False, quantization: str | None = None) -> str:
    """Resolve configs then weights from both pinned repositories.

    Pass 1 (`weights=False`) validates ricecake's transformer config before any
    multi-GB download and returns krea/Krea-2-Turbo's config snapshot so
    `loading.component_libraries` and `loading.quantization_config` see the
    standard Krea2Pipeline layout. Pass 2 (`weights=True`) downloads ricecake's
    `transformer/*` and krea/Krea-2-Turbo's non-transformer components only.
    """
    if not matches(model_id):
        return model_id
    if quantization == "nunchaku":
        raise RuntimeError(
            "Krea 2 Anime-tuned Turbo is not a Nunchaku Lite checkpoint. "
            "Use AURADREAM_QUANT=fp8, int8 or none."
        )
    from huggingface_hub import snapshot_download

    if not weights:
        log.info("resolving %s (configs)", MODEL_ID)
        ricecake = Path(
            snapshot_download(MODEL_ID, revision=REVISION, allow_patterns=TRANSFORMER_CONFIG_PATTERNS)
        )
        config_path = ricecake / "transformer" / "config.json"
        with open(config_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
        if not isinstance(cfg, dict) or cfg.get("_class_name") != "Krea2Transformer2DModel":
            raise RuntimeError(
                f"{MODEL_ID} transformer/config.json did not declare Krea2Transformer2DModel"
            )
        if quantization in ("fp8", "int8"):
            qcfg = cfg.get("quantization_config")
            method = qcfg.get("quant_method") if isinstance(qcfg, dict) else None
            if method:
                raise RuntimeError(
                    f"{MODEL_ID} is already quantized (transformer: quant_method={method!r}); "
                    f"AURADREAM_QUANT={quantization} would stack torchao on top and fail after "
                    "the download."
                )
        log.info("resolving %s shared components (configs)", BASE_MODEL_ID)
        return snapshot_download(BASE_MODEL_ID, revision=BASE_REVISION, allow_patterns=BASE_CONFIG_PATTERNS)

    log.info("resolving %s (weights)", MODEL_ID)
    snapshot_download(MODEL_ID, revision=REVISION, allow_patterns=TRANSFORMER_WEIGHT_PATTERNS)
    log.info("resolving %s shared components (weights)", BASE_MODEL_ID)
    return snapshot_download(BASE_MODEL_ID, revision=BASE_REVISION, allow_patterns=BASE_WEIGHT_PATTERNS)


def load_transformer_override(quant: Any) -> dict[str, Any]:
    """Load ricecake's pinned Krea2Transformer2DModel as a pipeline override."""
    import torch
    from diffusers import Krea2Transformer2DModel  # pyright: ignore[reportPrivateImportUsage]
    from huggingface_hub import snapshot_download

    from . import loading

    snapshot = snapshot_download(
        MODEL_ID,
        revision=REVISION,
        allow_patterns=TRANSFORMER_WEIGHT_PATTERNS,
        local_files_only=True,
    )
    kwargs: dict[str, Any] = {
        "subfolder": "transformer",
        "dtype": torch.bfloat16,
        "local_files_only": True,
    }
    if quant is not None:
        kwargs["quantization_config"] = quant.quant_mapping["transformer"]
    log.info("loading %s transformer override", MODEL_ID)
    with loading.checkpoint_files_released(quant is not None):
        transformer = Krea2Transformer2DModel.from_pretrained(snapshot, **kwargs)
    if quant is not None:
        loading.own_tensors(transformer)
    return {"transformer": transformer}
