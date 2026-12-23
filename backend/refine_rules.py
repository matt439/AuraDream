"""Pure refine/inpaint constants, rounding, geometry and mask helpers.

A true leaf module: imports only the standard library (and Pillow/numpy lazily
for image helpers), never `backend.*`. Runtime I/O, pipeline sibling resolution
and GAN upscaler execution stay in `backend/refine.py`, which re-exports these
names so existing `refine.<name>` references continue to work.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from PIL.Image import Image

# The strength a pass runs at where the checkpoint's profile names none.
DEFAULT_STRENGTH = 0.4

# What the Refine button multiplies the source's sides by, and `--scale`'s default.
DEFAULT_SCALE = 1.5

# The sole optional GAN preprocess. The WAI and RouWei guides cite this
# kind of hires pass; other checkpoints and masked passes stay Lanczos-only.
Upscaler = Literal["realesrgan-x4plus-anime6b"]
ANIME6B: Upscaler = "realesrgan-x4plus-anime6b"
ANIME6B_LABEL = "R-ESRGAN 4x+ Anime6B"
ANIME6B_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth"
ANIME6B_BYTES = 17_938_799
# Computed from the bounded official release asset 43714889 on 2026-10-18.
ANIME6B_SHA256 = "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da"
# Bound the stitched 4x RGB canvas to 64 Mi pixels (about 192 MB of RGB bytes).
ANIME6B_MAX_SOURCE_PIXELS = 4_194_304
ANIME6B_MAX_SOURCE_SIDE = 4096

# What the sibling's `__call__` has to take to be a refine pass at all.
REQUIRED = frozenset({"image", "strength", "generator", "callback_on_step_end"})
INPAINT_REQUIRED = REQUIRED | {"mask_image"}
KINDS = ("Img2Img", "Inpaint")
CARRIED = frozenset(
    {
        "prompt",
        "num_inference_steps",
        "guidance_scale",
        "num_images_per_prompt",
        "generator",
        "callback_on_step_end",
        "negative_prompt",
        "true_cfg_scale",
        "sigmas",
        "use_pe",
        "system_prompt",
    }
)

CROP_ANCHORS = (
    "center", "top", "bottom", "left", "right",
    "top-left", "top-right", "bottom-left", "bottom-right",
)

# The side of the square of pixels one latent cell covers in every enabled
# inpaint family (the VAEs of FLUX.1, SDXL and Z-Image all downsample by 8),
# where the runner names none of its own (`vae_scale_factor`).
LATENT_BLOCK = 8


def upscaler_supported(model_id: str) -> bool:
    return model_id.lower() in {"lyliaengine/waiillustrioussdxl_v170", "minthy/rouwei-0.8"}


def upscaler_reason(request: Any, model_id: str) -> str | None:
    """Refuse an explicit choice before any applied() normalisation."""
    choice = getattr(request, "upscaler", None)
    if choice is None:
        return None
    if choice != ANIME6B:
        return "the requested Refine upscaler is not supported by this build"
    if request.refine is None or request.mask is not None or request.outpaint is not None:
        return f"{ANIME6B_LABEL} needs an ordinary Refine pass; it cannot be paired with a mask or outpaint"
    if not upscaler_supported(model_id):
        return f"{ANIME6B_LABEL} is offered only for WAI v17 and RouWei ordinary Refine passes"
    return None


def check_upscaler_size(width: int, height: int) -> None:
    if min(width, height) < 1 or max(width, height) > ANIME6B_MAX_SOURCE_SIDE or width * height > ANIME6B_MAX_SOURCE_PIXELS:
        raise ValueError(f"{ANIME6B_LABEL} supports source images up to 4.19 MP and 4096 pixels per side; use a smaller source")


def start_index_for_profile(
    steps: int, strength: float, profile: Mapping[str, Any], inpaint: bool = False
) -> int | None:
    """The supported checkpoint's integer start in its denoising schedule."""
    if not profile["inpaint_supported" if inpaint else "refine_supported"]:
        return None
    policy = profile.get("inpaint_rounding" if inpaint else "refine_rounding")
    if policy is None:
        policy = "flow" if profile["mu_supported"] else "sdxl"
    if policy == "flow":
        return int(max(steps - min(steps * strength, steps), 0))
    if policy == "sdxl":
        return max(steps - min(int(steps * strength), steps), 0)
    return None


def steps_run_for_profile(
    steps: int, strength: float, profile: Mapping[str, Any] | None = None, inpaint: bool = False
) -> int:
    """The profiled sibling's count, or the floor until its family is known."""
    start = start_index_for_profile(steps, strength, profile, inpaint) if profile is not None else None
    return max(1, int(steps * strength) if start is None else steps - start)


def leaves_a_step(steps: int, strength: float) -> bool:
    """Whether every pipeline here runs at least one step at this strength."""
    return int(steps * strength) >= 1


def scaled(width: int, height: int, factor: float) -> tuple[int, int]:
    """A source's size times `factor`, each side on the VAE's 16-pixel grid."""
    return (
        max(16, int(width * factor / 16 + 0.5) * 16),
        max(16, int(height * factor / 16 + 0.5) * 16),
    )


def fitted(image: "Image", width: int, height: int, crop_anchor: str = "center") -> "Image":
    """`image` at exactly `width` x `height`: scaled to cover, then cropped."""
    from PIL import Image as PILImage

    if crop_anchor not in CROP_ANCHORS:
        raise ValueError(f"unknown crop anchor {crop_anchor!r}")
    if image.size == (width, height):
        return image
    cover = max(width / image.width, height / image.height)
    resized = image.resize(
        (max(width, round(image.width * cover)), max(height, round(image.height * cover))),
        PILImage.Resampling.LANCZOS,
    )
    horizontal, vertical = resized.width - width, resized.height - height
    left = 0 if "left" in crop_anchor else horizontal if "right" in crop_anchor else horizontal // 2
    top = 0 if "top" in crop_anchor else vertical if "bottom" in crop_anchor else vertical // 2
    return resized.crop((left, top, left + width, top + height))


def canonical_mask(image: "Image") -> "Image":
    """Any picture given as a mask, as the one `L` channel a mask is kept in."""
    from PIL import Image as PILImage

    mode = image.mode
    if mode == "L":
        return image.copy()
    if mode in ("I;16", "I;16L", "I;16B", "I;16N", "I"):
        import numpy as np

        levels = np.asarray(image, dtype=np.int64)
        return PILImage.fromarray((np.clip(levels, 0, 65535) >> 8).astype(np.uint8), "L")
    transparent = "A" in image.getbands() or (mode == "P" and "transparency" in image.info)
    if transparent:
        rgba = image.convert("RGBA")
        return PILImage.alpha_composite(PILImage.new("RGBA", rgba.size, (0, 0, 0, 255)), rgba).convert("L")
    if mode in ("1", "RGB", "P"):
        return image.convert("L")
    raise ValueError(f"a mask is a greyscale, RGB or palette picture, not one in mode {mode}")


def mask_hash(mask: "Image") -> str:
    """The name a mask is stored and asked for by: all 64 hex digits of the
    SHA-256 of its size and its decoded `L` levels."""
    if mask.mode != "L":
        raise ValueError(f"a mask is one luminance channel, not {mask.mode}")
    digest = hashlib.sha256(f"L {mask.width}x{mask.height}\n".encode("ascii"))
    digest.update(mask.tobytes())
    return digest.hexdigest()


def mask_image_from_path(path: Path, mask: str, width: int, height: int) -> "Image":
    """Load a verified mask file at the expected `(width, height)` as `L`."""
    from PIL import Image as PILImage

    with PILImage.open(path) as handle:
        image = handle.convert("L")
    if image.size != (width, height):
        raise ValueError(
            f"mask {mask[:16]} is {image.width}x{image.height}, not the {width}x{height} it covers"
        )
    return image


def pipeline_mask(mask: "Image", block: int = LATENT_BLOCK) -> "Image":
    """The mask the inpaint class is handed for a painted `mask`: every
    latent cell that holds any painted pixel, all white; the rest black."""
    from PIL import Image as PILImage

    block = max(1, int(block))
    width, height = mask.size
    positive_levels = [0] + [255] * 255
    painted = mask.convert("L").point(positive_levels)
    if block == 1:
        return painted
    cells_w, cells_h = -(-width // block), -(-height // block)
    padded = PILImage.new("L", (cells_w * block, cells_h * block), 0)
    padded.paste(painted, (0, 0))
    cells = padded.reduce(block).point(positive_levels)
    return cells.resize(padded.size, PILImage.Resampling.NEAREST).crop((0, 0, width, height))
