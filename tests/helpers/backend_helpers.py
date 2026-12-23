"""Small helpers the backend and catalogue tests share.

`DiffusersBackend` is imported inside `loaded_backend`, so importing this
module for `catalogue_repos` alone does not pull in torch and diffusers.
"""
from __future__ import annotations

import inspect
from typing import TYPE_CHECKING

from backend import launch

if TYPE_CHECKING:
    from backend.backends.diffusers_backend import DiffusersBackend

CASES = [
    ("black-forest-labs/FLUX.1-Krea-dev", "FluxPipeline"),
    ("krea/Krea-2-Turbo", "Krea2Pipeline"),
    ("ricecake/Krea-2-Anime-tuned-Turbo", "Krea2Pipeline"),
    ("krea/Krea-2-Raw", "Krea2Pipeline"),
    ("black-forest-labs/FLUX.2-klein-4B", "Flux2KleinPipeline"),
    ("black-forest-labs/FLUX.2-klein-base-4B", "Flux2KleinPipeline"),
    ("black-forest-labs/FLUX.1-dev", "FluxPipeline"),
    ("black-forest-labs/FLUX.1-schnell", "FluxPipeline"),
    ("Tongyi-MAI/Z-Image-Turbo", "ZImagePipeline"),
    ("SeeSee21/Z-Anime", "ZImagePipeline"),
    ("SeeSee21/Z-Anime@distill-8step", "ZImagePipeline"),
    ("Qwen/Qwen-Image", "QwenImagePipeline"),
    ("baidu/ERNIE-Image-Turbo", "ErnieImagePipeline"),
    ("cagliostrolab/animagine-xl-4.0", "StableDiffusionXLPipeline"),
    ("KBlueLeaf/Kohaku-XL-Zeta", "StableDiffusionXLPipeline"),
    ("OnomaAIResearch/Illustrious-XL-v2.0", "StableDiffusionXLPipeline"),
    ("LyliaEngine/waiIllustriousSDXL_v170", "StableDiffusionXLPipeline"),
    ("Minthy/RouWei-0.8", "StableDiffusionXLPipeline"),
    ("Laxhar/noobai-XL-Vpred-1.0", "StableDiffusionXLPipeline"),
    ("duongve/NetaYume-Lumina-Image-2.0", "Lumina2Pipeline"),
]

# The scheduler config published by FLUX.1 Krea dev and dev.
FLUX1 = {
    "base_image_seq_len": 256, "base_shift": 0.5, "max_image_seq_len": 4096, "max_shift": 1.15,
    "num_train_timesteps": 1000, "shift": 3.0, "use_dynamic_shifting": True,
}


def catalogue_repos() -> list[str]:
    """Every catalogue checkpoint id, its Nunchaku Lite repos included."""
    return [c.repo for c in launch.CHECKPOINTS] + [
        c.lite_repo(fmt) for c in launch.CHECKPOINTS for fmt, _ in launch.FORMATS if c.lite
    ]


def loaded_backend(pipe) -> DiffusersBackend:
    """A DiffusersBackend 'loaded' with `pipe` and no weights."""
    from backend.backends.diffusers_backend import DiffusersBackend

    backend = DiffusersBackend()
    backend._pipe = pipe
    backend._call_params = set(inspect.signature(pipe.__call__).parameters)
    return backend


def patch_conversion_cache(module, monkeypatch, tmp_path):
    """Redirect a converter module's cache root to `tmp_path` and stub `_convert`."""
    monkeypatch.setattr(module, "cache_root", lambda: tmp_path)
    calls = []

    def convert(path, *args):
        calls.append((path, *args) if args else path)
        path.mkdir()
        (path / "model_index.json").write_text("{}")

    monkeypatch.setattr(module, "_convert", convert)
    return calls
