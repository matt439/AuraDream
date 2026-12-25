"""The refine pass: a gallery image scaled up and re-denoised part of the way.

The size guides say it in the authors' own words - FLUX.1's "render at 1-2 MP
and upscale", WAI's 1024x1344 followed by a 1.5x hires pass at denoising
strength 0.35-0.5 - and until this module the app could only render directly
at the requested size, where the same seed is a new sample and a checkpoint
past its documented range doubles subjects or drops them. A refine pass keeps
the picture: the source is resized to the requested size, encoded by the VAE,
noised to the point on the schedule its `strength` names and denoised from
there under the request's own prompt and settings.

The default Lanczos pass loads no new weights. diffusers ships an image-to-image class beside
most text-to-image ones (`FluxImg2ImgPipeline` beside `FluxPipeline`), taking
the same components, so the backend builds that sibling over the pipeline it
already holds (`build`) and the two share every module, hook and adapter.
Which checkpoints have one is therefore the installed diffusers' answer
(`sibling`), not a table here: FLUX.1, SDXL, Z-Image and Qwen-Image do; Krea
2, FLUX.2 [klein], ERNIE-Image and Lumina 2 do not. The exact app-owned
Anima Turbo, Aesthetic and Preview classes have explicitly registered
siblings; each runtime qualification is a separate check. NewBie has none.
WAI and RouWei can explicitly opt into the pinned
Anime6B GAN before the VAE encode; its temporary net is released before the
diffusion pass. The default path and its existing pixels stay unchanged.

An inpaint is a refine pass with a mask: the same source and strength, at the
source's own size, through the inpaint class diffusers ships beside the
pipeline (`sibling(..., "Inpaint")`, the same naming and exact-export rule),
built the same way (`build`). The classes re-impose the kept region on the
latents every step, but decode the whole picture, so what they keep is the
VAE's round trip of the source; `composite` pastes the result back over the
source's own pixels with the mask as alpha. Which checkpoints get one is the
profile's (`inpaint_supported`) as well as the library's: see
`model_defaults.INPAINT_DEFERRED`.

The source is a gallery *id*, for the reason a reference image is: a path
from the request joined onto a directory is an arbitrary-file read.

Pure constants, schedule rounding, geometry and mask helpers live in
`backend/refine_rules.py` (re-exported here); this module holds runtime I/O,
pipeline sibling resolution, masked-area `request_region`, and upscaler
execution.
"""
from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .refine_rules import (
    ANIME6B as ANIME6B,
    ANIME6B_BYTES as ANIME6B_BYTES,
    ANIME6B_LABEL as ANIME6B_LABEL,
    ANIME6B_MAX_SOURCE_PIXELS as ANIME6B_MAX_SOURCE_PIXELS,
    ANIME6B_MAX_SOURCE_SIDE as ANIME6B_MAX_SOURCE_SIDE,
    ANIME6B_SHA256 as ANIME6B_SHA256,
    ANIME6B_URL as ANIME6B_URL,
    CARRIED as CARRIED,
    CROP_ANCHORS as CROP_ANCHORS,
    DEFAULT_SCALE as DEFAULT_SCALE,
    DEFAULT_STRENGTH as DEFAULT_STRENGTH,
    INPAINT_REQUIRED as INPAINT_REQUIRED,
    KINDS as KINDS,
    LATENT_BLOCK as LATENT_BLOCK,
    REQUIRED as REQUIRED,
    Upscaler as Upscaler,
    canonical_mask as canonical_mask,
    check_upscaler_size as check_upscaler_size,
    fitted as fitted,
    leaves_a_step as leaves_a_step,
    mask_image_from_path as mask_image_from_path,
    pipeline_mask as pipeline_mask,
    scaled as scaled,
    start_index_for_profile as start_index_for_profile,
    steps_run_for_profile as steps_run_for_profile,
    upscaler_reason as upscaler_reason,
    upscaler_supported as upscaler_supported,
)

if TYPE_CHECKING:
    from PIL.Image import Image

    from .mask_crop import Crop


def check_upscaler_source(image_id: int) -> None:
    from PIL import Image as PILImage

    from . import storage

    (path,) = storage.reference_paths([image_id], noun="source image")
    try:
        with PILImage.open(path) as handle:
            check_upscaler_size(*handle.size)
    except (OSError, PILImage.DecompressionBombError) as exc:
        raise ValueError(f"source image {image_id} could not be read for {ANIME6B_LABEL}: {exc}") from exc


def _upscale_cancel(should_cancel: Callable[[], bool] | None) -> None:
    if should_cancel is not None and should_cancel():
        from .backends.base import Cancelled

        raise Cancelled


def _anime6b_path():
    from .legacy_names import hf_home_dir

    # A download kept under the old HF_HOME/local-diffusion is not repeated.
    return hf_home_dir("upscalers") / ANIME6B_SHA256 / "RealESRGAN_x4plus_anime_6B.pth"


def _verify_anime6b(path: Any) -> None:
    import hashlib

    if path.stat().st_size != ANIME6B_BYTES:
        raise ValueError(f"{ANIME6B_LABEL} has the wrong file size; the cached weights need repair")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(262_144):
            digest.update(chunk)
    if digest.hexdigest() != ANIME6B_SHA256:
        raise ValueError(f"{ANIME6B_LABEL} failed its SHA256 check; the cached weights need repair")


def anime6b_weights(should_cancel: Callable[[], bool] | None = None) -> Any:
    """Fetch the one pinned author asset only after an explicit job opt-in.

    Existing wrong-sized/hash files refuse rather than being overwritten.
    A new download is capped, verified and atomically published; cleanup only
    touches the unique partial file this call created.
    """
    import os
    import shutil
    import tempfile
    import urllib.request
    from pathlib import Path

    _upscale_cancel(should_cancel)
    target = _anime6b_path()
    if target.exists():
        _verify_anime6b(target)
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < ANIME6B_BYTES * 2:
        raise OSError(f"not enough free disk space to download {ANIME6B_LABEL}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix="anime6b-", suffix=".part", delete=False) as output:
            temporary = Path(output.name)
            request = urllib.request.Request(ANIME6B_URL, headers={"User-Agent": "AuraDream"})
            with urllib.request.urlopen(request, timeout=60) as response:
                length = response.headers.get("Content-Length")
                if length is not None and int(length) != ANIME6B_BYTES:
                    raise ValueError(f"{ANIME6B_LABEL} download has the wrong file size")
                size = 0
                while chunk := response.read(min(262_144, ANIME6B_BYTES - size + 1)):
                    _upscale_cancel(should_cancel)
                    size += len(chunk)
                    if size > ANIME6B_BYTES:
                        raise ValueError(f"{ANIME6B_LABEL} download exceeded its expected file size")
                    output.write(chunk)
        _upscale_cancel(should_cancel)
        _verify_anime6b(temporary)
        if target.exists():  # Another process may have completed this same pin.
            _verify_anime6b(target)
        else:
            os.replace(temporary, target)
        return target
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _anime6b_net():
    """The pinned BasicSR RRDBNet's 4x, six-block configuration.

    Adapted from BasicSR 651835a1b9d38dbbdaf45750f56906be2364f01a,
    basicsr/archs/rrdbnet_arch.py (Apache-2.0). Parameter names and forward
    arithmetic are unchanged. Registry, unused scale-1/2 branches and custom
    initialization are omitted: every tensor is strictly restored below.
    Full licences and attribution: LICENSES/RealESRGAN-Anime6B.txt.
    Imports stay local so status, schemas and previews remain cold.
    """
    import torch
    from torch import nn
    from torch.nn import functional as F

    class ResidualDenseBlock(nn.Module):
        def __init__(self):
            super().__init__()
            self.conv1 = nn.Conv2d(64, 32, 3, 1, 1)
            self.conv2 = nn.Conv2d(96, 32, 3, 1, 1)
            self.conv3 = nn.Conv2d(128, 32, 3, 1, 1)
            self.conv4 = nn.Conv2d(160, 32, 3, 1, 1)
            self.conv5 = nn.Conv2d(192, 64, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x: Any) -> Any:
            x1 = self.lrelu(self.conv1(x))
            x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
            x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
            x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
            x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
            return x5 * 0.2 + x

    class RRDB(nn.Module):
        def __init__(self):
            super().__init__()
            self.rdb1 = ResidualDenseBlock()
            self.rdb2 = ResidualDenseBlock()
            self.rdb3 = ResidualDenseBlock()

        def forward(self, x: Any) -> Any:
            return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x

    class RRDBNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.conv_first = nn.Conv2d(3, 64, 3, 1, 1)
            self.body = nn.Sequential(*(RRDB() for _ in range(6)))
            self.conv_body = nn.Conv2d(64, 64, 3, 1, 1)
            self.conv_up1 = nn.Conv2d(64, 64, 3, 1, 1)
            self.conv_up2 = nn.Conv2d(64, 64, 3, 1, 1)
            self.conv_hr = nn.Conv2d(64, 64, 3, 1, 1)
            self.conv_last = nn.Conv2d(64, 3, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x: Any) -> Any:
            feat = self.conv_first(x)
            feat = feat + self.conv_body(self.body(feat))
            feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
            feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
            return self.conv_last(self.lrelu(self.conv_hr(feat)))

    # Constructing Conv2d runs random initialization even though strict state
    # loading replaces it. Do not consume the diffusion process's RNG state.
    with torch.random.fork_rng(devices=[]):
        return RRDBNet()


def anime6b_upscale(image: "Image", should_cancel: Callable[[], bool] | None = None, *, device: str = "cpu") -> "Image":
    """The frozen GAN preprocess: 4x, FP32, 256px tiles, 10px context.

    Follows Real-ESRGAN's RGB conversion, right/bottom reflection pre-pad,
    tile context/cropping and round-to-8-bit output. Tiles and the net leave
    the device before the VAE runs. These pixel-deciding choices belong to
    ANIME6B: changing them needs a new reproduction identifier.
    """
    import numpy as np
    import torch
    from PIL import Image as PILImage
    from torch.nn import functional as F

    check_upscaler_size(*image.size)
    path = anime6b_weights(should_cancel)
    _upscale_cancel(should_cancel)
    state = torch.load(path, map_location="cpu", weights_only=True)
    if not isinstance(state, dict) or not isinstance(state.get("params_ema"), dict):
        raise ValueError(f"{ANIME6B_LABEL} weights have no params_ema state")
    model = _anime6b_net()
    model.load_state_dict(state["params_ema"], strict=True)
    del state
    _upscale_cancel(should_cancel)
    model.eval().to(device=device, dtype=torch.float32)
    source = image.convert("RGB")
    width, height = source.size
    # App gallery images are >=256px. Still handle a tiny test/input safely.
    pad = min(10, width - 1, height - 1)
    inputs = torch.from_numpy(np.asarray(source).copy()).permute(2, 0, 1).unsqueeze(0).float().div_(255)
    if pad:
        inputs = F.pad(inputs, (0, pad, 0, pad), "reflect")
    result = PILImage.new("RGB", (width * 4, height * 4))
    try:
        with torch.no_grad():
            for top in range(0, height, 256):
                for left in range(0, width, 256):
                    _upscale_cancel(should_cancel)
                    right, bottom = min(width, left + 256), min(height, top + 256)
                    x0, y0 = max(0, left - 10), max(0, top - 10)
                    x1, y1 = min(width + pad, right + 10), min(height + pad, bottom + 10)
                    tile = inputs[:, :, y0:y1, x0:x1].to(device)
                    output = model(tile)
                    _upscale_cancel(should_cancel)
                    pixels = output[0, :, (top - y0) * 4:(bottom - y0) * 4,
                                    (left - x0) * 4:(right - x0) * 4]
                    array = pixels.clamp(0, 1).mul(255).round().to(device="cpu", dtype=torch.uint8).permute(1, 2, 0).numpy()
                    result.paste(PILImage.fromarray(array), (left * 4, top * 4))
                    del tile, output, pixels, array
    finally:
        del model
    return result

def sibling(pipeline: type, kind: str = "Img2Img") -> type | None:
    """The image-to-image (or inpaint) class diffusers ships beside this one.

    Found by the library's own naming - `StableDiffusionXLPipeline`'s is
    `StableDiffusionXLImg2ImgPipeline`, its inpaint class
    `StableDiffusionXLInpaintPipeline` - and only for the class diffusers
    itself exports under that name: a local pipeline that merely shares one
    (the tests' stand-ins, a custom class) has components nobody checked
    against the sibling's. The three exact app-owned Anima classes are the
    deliberate extensions, sharing the same signature checks; resolving a
    class grants no runtime qualification. None where there is no such class,
    or where its call could not run what the text-to-image one runs (`REQUIRED`,
    or `INPAINT_REQUIRED` for an inpaint, and `CARRIED`).
    """
    if kind not in KINDS:
        raise ValueError(f"no sibling kind {kind!r}; one of {', '.join(KINDS)}")
    name = getattr(pipeline, "__name__", "")
    if not name.endswith("Pipeline") or any(infix in name for infix in KINDS):
        return None
    if kind == "Img2Img" and name in {
        "AnimaTurboPipeline", "AnimaAestheticPipeline", "AnimaPreviewPipeline",
    }:
        # Import only while resolving an already loaded pipeline class. The
        # schemas, storage and cold status paths import this leaf module too.
        from .backends.anima_pipeline import AnimaAestheticPipeline, AnimaPreviewPipeline, AnimaTurboPipeline

        if not any(pipeline is known for known in (AnimaTurboPipeline, AnimaAestheticPipeline, AnimaPreviewPipeline)):
            return None
        from .backends.anima_refine import IMG2IMG

        found = IMG2IMG[pipeline]
    else:
        import diffusers

        if getattr(diffusers, name, None) is not pipeline:
            return None
        found = getattr(diffusers, f"{name[: -len('Pipeline')]}{kind}Pipeline", None)
    if found is None:
        return None
    try:
        own = set(inspect.signature(pipeline.__call__).parameters)
        params = set(inspect.signature(found.__call__).parameters)
    except (TypeError, ValueError):
        return None
    required = INPAINT_REQUIRED if kind == "Inpaint" else REQUIRED
    if not required <= params or (CARRIED & own) - params:
        return None
    return found


def library_strength(cls: type) -> float | None:
    """The `strength` default of a sibling's own call signature, or None.

    Where an inpaint's Strength box starts until a profile has a measured
    value: no catalogue author documents inpainting with base weights, so the
    only number there is is the library's, and it is said as the library's,
    never the checkpoint's. Read rather than copied, so an upgrade of
    diffusers cannot leave it stale.
    """
    try:
        param = inspect.signature(cls.__call__).parameters.get("strength")
    except (TypeError, ValueError):
        return None
    default = None if param is None else param.default
    if isinstance(default, bool) or not isinstance(default, (int, float)):
        return None
    return float(default)


def build(pipe: Any, cls: type, **extra_components: Any) -> Any:
    """`cls` over the loaded pipeline's own components.

    Constructed directly rather than through `cls.from_pipe`, which ends in
    `new_pipeline.to(dtype=...)` - float32 unless told otherwise - over
    modules this pipeline is still using, torchao-quantized ones among them.
    A constructor only registers what it is given: no weight is read, cast or
    moved, and the offload hooks, which live on the modules, come along.
    Config values the sibling's constructor takes (SDXL's
    `force_zeros_for_empty_prompt`) are the loaded pipeline's.
    """
    components = {**pipe.components, **extra_components}
    config = pipe.config
    kwargs: dict[str, Any] = {}
    for name, param in inspect.signature(cls.__init__).parameters.items():
        if name == "self" or param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        if name in components:
            kwargs[name] = components[name]
        elif name in config:
            kwargs[name] = config[name]
        elif param.default is param.empty:
            raise RuntimeError(
                f"{cls.__name__} needs a {name}, which {type(pipe).__name__} has not got"
            )
    return cls(**kwargs)


def start_index(steps: int, strength: float, model_id: str, inpaint: bool = False) -> int | None:
    """The supported checkpoint's integer start in its denoising schedule."""
    from .model_defaults import defaults_for

    return start_index_for_profile(steps, strength, defaults_for(model_id), inpaint)


def steps_run(
    steps: int, strength: float, model_id: str | None = None, inpaint: bool = False
) -> int:
    """The profiled sibling's count, or the floor until its family is known."""
    from .model_defaults import defaults_for

    profile = defaults_for(model_id) if model_id is not None else None
    return steps_run_for_profile(steps, strength, profile, inpaint)


def source_image(image_id: int, width: int, height: int, *, upscaler: str | None = None,
                 should_cancel: Any = None, device: str = "cpu", crop_anchor: str = "center") -> "Image":
    """The gallery image a refine pass starts from, at the requested size.

    Decoded here and the file handle closed, as the reference images are: the
    pipeline holds it across the whole denoise. Raises ValueError naming an
    id the gallery has not got, or a row whose file is gone.
    """
    from PIL import Image as PILImage

    from . import storage

    (path,) = storage.reference_paths([image_id], noun="source image")
    with PILImage.open(path) as handle:
        if upscaler is not None:
            check_upscaler_size(*handle.size)
        source = handle.convert("RGB")
    if upscaler is not None:
        if upscaler != ANIME6B:
            raise ValueError("the requested Refine upscaler is not supported by this build")
        source = anime6b_upscale(source, should_cancel, device=device)
    return fitted(source, width, height, crop_anchor)


def inpaint_source(image_id: int, width: int, height: int) -> "Image":
    """The gallery image an inpaint starts from, at its own size.

    Never resized: the mask was painted on these pixels, and the composite
    puts them back exactly. A request at another size is a mistake the
    submit check names first; here it raises rather than misaligning the mask.
    """
    from PIL import Image as PILImage

    from . import storage

    (path,) = storage.reference_paths([image_id], noun="source image")
    with PILImage.open(path) as handle:
        image = handle.convert("RGB")
    if image.size != (width, height):
        raise ValueError(
            f"source image {image_id} is {image.width}x{image.height}; "
            f"an inpaint runs at its source's size, not {width}x{height}"
        )
    return image


def outpaint_source(image_id: int, spec: Any, width: int, height: int) -> "Image":
    """The picture an outpaint hands the inpaint class: the gallery image on
    its padded canvas, the new area holding the fill `spec` names
    (`outpaint.padded`), at exactly `width` x `height`.

    The source is never resized, as an inpaint's is not; a request whose
    size is not the source's plus the padding is a mistake the submit check
    names first, and here it raises rather than misplacing the source.
    """
    from PIL import Image as PILImage

    from . import outpaint, storage

    (path,) = storage.reference_paths([image_id], noun="source image")
    with PILImage.open(path) as handle:
        image = handle.convert("RGB")
    canvas = (image.width + spec.left + spec.right, image.height + spec.top + spec.bottom)
    if canvas != (width, height):
        raise ValueError(
            f"source image {image_id} is {image.width}x{image.height}; an outpaint of it by "
            f"{outpaint.sides(spec)} runs at {canvas[0]}x{canvas[1]}, not {width}x{height}"
        )
    return outpaint.padded(image, spec)


def mask_image(mask: str, width: int, height: int) -> "Image":
    """The stored mask a request names by hash, as one luminance channel."""
    from . import storage

    return mask_image_from_path(storage.mask_path(mask), mask, width, height)


def request_region(request: Any) -> "Crop | None":
    """The masked-area crop a request asks for, from its stored or outpaint mask."""
    from . import mask_crop

    spec = getattr(request, "mask_crop", None)
    if spec is None:
        return None
    if request.mask is not None:
        painted = mask_image(request.mask, request.width, request.height)
    elif request.outpaint is not None:
        from . import outpaint

        painted = outpaint.mask(request.width, request.height, request.outpaint)
    else:
        raise ValueError(mask_crop.MASK_CROP_NEEDS_A_MASK)
    return mask_crop.region(painted, spec)


def composite(mask: "Image", source: "Image", image: "Image", processor: Any = None) -> "Image":
    """`image` over `source` where `mask` is white, `source` where it is black.

    The library's own `VaeImageProcessor.apply_overlay` - what the inpaint
    classes call themselves with `padding_mask_crop` - with the mask's grey
    levels as the alpha, so a feathered edge blends and every unmasked pixel
    is the source's exactly rather than its VAE round trip. Always, not a
    setting: it is what an inpaint is in this app, and the PNG records it as
    `"mask_blend": "overlay"`. `processor` is the runner's own where there is
    one; any `VaeImageProcessor` does the same without crop coordinates.
    """
    if not (mask.size == source.size == image.size):
        raise ValueError(
            f"cannot composite a {image.width}x{image.height} result over a "
            f"{source.width}x{source.height} source with a {mask.width}x{mask.height} mask"
        )
    if not callable(getattr(processor, "apply_overlay", None)):
        from diffusers.image_processor import VaeImageProcessor

        processor = VaeImageProcessor()
    return processor.apply_overlay(mask.convert("L"), source.convert("RGB"), image.convert("RGB"))
