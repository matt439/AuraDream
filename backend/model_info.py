"""Cold, compact catalogue facts from the app's sourced guides and profiles.

The size labels show upper recommended or documented areas, not starting sizes
or a measured quality ranking. Native, documented, trained and example bounds
retain their own labels. Notes distinguish author guidance from local advice.
Sources are backend/guides.py,
docs/anime-model-guide.md and (for Z-Anime's iteration advice) docs/verified.md;
Hugging Face access comes from the catalogue's gate word.
Download references and offline cache inventories are retained, with their
selected files/revisions and source URLs, in model-downloads.json.
"""
from collections.abc import Callable
from functools import lru_cache
import json
from pathlib import Path, PurePosixPath
import time
from typing import Any

from .launch import CHECKPOINTS, FORMATS as FORMATS, catalogue_entry, written_id
from .model_benchmarks import speed_for
from .instruction_edit import INSTRUCTION_EDIT_UNAVAILABLE
from .model_defaults import (
    ANIMA_TURBO_V12_MODEL_ID,
    KREA2_ANIME_TURBO_MODEL_ID,
    MOSSYUME_MODEL_ID,
    NOVA_MODEL_ID,
    Z_ANIME_DISTILL_MODEL_ID,
    defaults_for,
)
from .refine_qualification import envelope_for
from .tiled_refine_contract import MODEL_ID as TILED_REFINE_MODEL, QUANTIZATION as TILED_REFINE_QUANT


_FLUX_SIZE = (
    "2 MP",
    "The FLUX.1 guide suggests rendering at 1–2 MP before Refine; the author "
    "documents 0.1–2 MP at any aspect ratio.",
)
_KLEIN_SIZE = (
    "2 MP",
    "Official klein examples use 1.05 MP. FLUX.2 guidance recommends up to "
    "2 MP and documents a 4 MP maximum; reference inputs are resized to about 1 MP.",
)
_ANIMA_SIZE = (
    "2.36 MP",
    "Anima's documented area span is 512-square to 1536-square, about 0.26–2.36 MP. "
    "Only a 1.05 MP square has been measured locally; equal area does not "
    "establish equal quality at every aspect ratio.",
)
_FLUX3_SIZE = (
    "1.05 MP",
    "BFL's FLUX 3 cards give their figures at 1024×1024, the Diffusers default; "
    "they publish no output size range, so this is an example, not a published "
    "maximum. Only 1024×1024 has been measured on this card (2026-11-10).",
)

# Exact catalogue selectors: no inherited Illustrious range on WAI or RouWei,
# no Turbo range on Krea Raw, and no bare 'anima' match catching Animagine.
_FACTS: dict[str, tuple[str, tuple[str, str]]] = {
    "black-forest-labs/FLUX.1-Krea-dev": ("Photorealism", (
        "1.64 MP",
        "Krea recommends 1024–1280 sides; 1280-square is 1.6384 MP. "
        "Shape still matters; the broader "
        "FLUX.1 family documents up to 2 MP.",
    )),
    "krea/Krea-2-Turbo": ("General", (
        "4 MP",
        "Krea documents 1024–2048 sides, with a 2048-square example (4.19 MP). "
        "Pretraining topped out at 1024 pixels; 1 MP is the most familiar size.",
    )),
    KREA2_ANIME_TURBO_MODEL_ID: ("Anime", (
        "4 MP",
        "The author documents 1K to 2K resolutions for the standalone Turbo-tuned "
        "checkpoint (up to 4.19 MP at 2048-square), matching Krea 2 Turbo. It has not "
        "been measured locally yet.",
    )),
    "krea/Krea-2-Raw": ("General", (
        "1 MP",
        "Raw was trained up to 1k, about 1 MP. Larger sizes are outside that "
        "training; Krea recommends Turbo for inference and Raw for training.",
    )),
    "cagliostrolab/animagine-xl-4.0": ("Anime", (
        "1 MP",
        "Author-recommended square, portrait and landscape shapes cover "
        "0.98–1.05 MP. Larger areas can degrade; use the highlighted aspect presets.",
    )),
    "KBlueLeaf/Kohaku-XL-Zeta": ("Anime", (
        "1 MP",
        "The author recommends 1024-square (1.05 MP) or a similar total pixel "
        "count at another aspect ratio. Larger areas are locally unmeasured.",
    )),
    "OnomaAIResearch/Illustrious-XL-v2.0": ("Anime", (
        "2.25 MP",
        "The authors describe about 1–2.25 MP native output, with varied aspect "
        "ratios; the larger training square is exactly 2.36 MP. About 4 MP is "
        "possible with quality loss. The 2.25 MP native bound is the authors' "
        "approximate wording, not a measured optimum.",
    )),
    "LyliaEngine/waiIllustriousSDXL_v170": ("Stylised anime", (
        "1.38 MP",
        "The author's 1.05–1.38 MP reference sizes include a "
        "portrait. These are examples, not a published operating range or maximum. "
        "The author's showcase uses a separate hires pass.",
    )),
    "Minthy/RouWei-0.8": ("Anime", (
        "1.5 MP",
        "The author recommends about 1–1.5 MP, any aspect ratio with sides "
        "divisible by 64. App presets use multiples of 16, so not every preset "
        "follows that divisibility recommendation.",
    )),
    "Laxhar/noobai-XL-Vpred-1.0": ("Anime", (
        "1 MP",
        "The author recommends about 1 MP: seven listed shapes cover "
        "1.01–1.05 MP, with 832×1216 emphasized. No larger native range is established.",
    )),
    "SeeSee21/Z-Anime": ("Anime", (
        "2 MP",
        "Local checks recommend up to 2 MP for practical iteration. The author "
        "documents 0.26–4.2 MP at any aspect ratio, a broader supported range. "
        "The coherent 4.19 MP sample took 8 minutes 39 seconds and nearly filled the card.",
    )),
    Z_ANIME_DISTILL_MODEL_ID: ("Anime", (
        "4.2 MP",
        "The author documents approximately 512×512 through 2048×2048 (0.26–4.2 MP) "
        "at any aspect ratio. Distill-8-Step has not been measured locally yet.",
    )),
    "circlestone-labs/Anima": ("Stylised anime", _ANIMA_SIZE),
    ANIMA_TURBO_V12_MODEL_ID: ("Stylised anime", (
        "2.36 MP",
        "Anima's documented area span is 512-square to 1536-square, about 0.26–2.36 MP. "
        "Turbo v1.2 has not been measured locally yet; equal area does not "
        "establish equal quality at every aspect ratio.",
    )),
    "circlestone-labs/Anima@aesthetic-v1.1": ("Stylised anime", _ANIMA_SIZE),
    "Gazingstars123/Anima-2.9B": ("Stylised anime", (
        "1.77 MP",
        "The preview author's recommended 812×1216 and 1152×1536 shapes span "
        "about 0.99–1.77 MP. The listed 1536-square size (2.36 MP) is marked "
        "'iffy'; it is not the recommended upper figure here. This variant "
        "was checked locally at 1024×1024 and 1152×1536 with Windows FP8 and model "
        "offload; other sizes and loading settings remain unmeasured.",
    )),
    NOVA_MODEL_ID: ("Stylised anime", (
        "1.61 MP",
        "The author's 960×1680 cover image gives a reference size. "
        "AuraDream tested 1024×1024 with Windows FP8 and model offload.",
    )),
    "duongve/NetaYume-Lumina-Image-2.0": ("Stylised anime", (
        "1.57 MP",
        "Inherited/v2 examples cover 1.05–1.57 MP, "
        "including square and portrait; they establish no v4 operating range "
        "or maximum. Larger areas are locally unmeasured.",
    )),
    MOSSYUME_MODEL_ID: ("Anime", (
        "4.19 MP",
        "Trained across dynamic resolutions from 1024px to 2048px, with native "
        "support up to 2048-square (4.19 MP). MossYume v0.2 has not been measured "
        "locally yet.",
    )),
    "NewBie-AI/NewBie-image-Exp0.1": ("Anime", (
        "1.05 MP",
        "The author's quickstart and local check use a 1.05 MP square. "
        "This is an example, not a published minimum, maximum or square-only "
        "requirement; higher areas are locally unmeasured.",
    )),
    "black-forest-labs/FLUX.1-dev": ("General", _FLUX_SIZE),
    "black-forest-labs/FLUX.1-schnell": ("General", _FLUX_SIZE),
    "black-forest-labs/FLUX.2-klein-4B": ("General", _KLEIN_SIZE),
    "black-forest-labs/FLUX.2-klein-9B": ("General", _KLEIN_SIZE),
    "black-forest-labs/FLUX.2-klein-base-4B": ("General", _KLEIN_SIZE),
    "black-forest-labs/FLUX.2-klein-base-9B": ("General", _KLEIN_SIZE),
    "Tongyi-MAI/Z-Image-Turbo": ("General", (
        "2 MP",
        "The guide puts 1–2 MP within the training range. The author documents "
        "512-square to 2048-square total area at any aspect ratio; about 4 MP "
        "is the documented ceiling, beyond the training range.",
    )),
    "Qwen/Qwen-Image": ("Text rendering", (
        "1.76 MP",
        "The author's reference shapes cover about 1.5–1.76 MP; the largest "
        "is 1328-square, also the upper training size. Several 1.5 MP presets "
        "match the reference shapes exactly. 2 MP is just "
        "above those examples and 4 MP well above them.",
    )),
    "baidu/ERNIE-Image-Turbo": ("General", (
        "1 MP",
        "Baidu documents seven recommended shapes at about 1 MP. Larger "
        "local renders have completed, but those do not establish a quality "
        "recommendation beyond the author's sizes.",
    )),
    # Measured on this card at 1024×1024 only (2026-11-10); BFL's cards
    # publish no output size range.
    "black-forest-labs/flux-3-image-klein": ("General", _FLUX3_SIZE),
    "black-forest-labs/flux-3-image-klein-base": ("General", _FLUX3_SIZE),
    # By its exact id, the catalogue's last entry. An edit renders at its
    # source's frozen size, never a chosen one: the figure is the one
    # qualified size, docs/verified.md's 2026-10-27 trial.
    "black-forest-labs/FLUX.1-Kontext-dev": ("Instruction editor", (
        "0.26 MP",
        "Only square sources are qualified here, rendering at 512×512. BFL's "
        "API keeps an edit near the input's size, rounded to multiples of 32, at "
        "about 1 MP; that is FLUX.1 Kontext [pro]'s endpoint, unmeasured here.",
    )),
}


# Size evidence weaker or different than a recommendation stays visible even
# when its tooltip is closed. Never turn an author's example into a maximum.
_SIZE_LABELS = {
    "krea/Krea-2-Turbo": "Documented max",
    KREA2_ANIME_TURBO_MODEL_ID: "Documented max",
    "krea/Krea-2-Raw": "Trained max",
    MOSSYUME_MODEL_ID: "Trained max",
    "OnomaAIResearch/Illustrious-XL-v2.0": "Native max",
    "circlestone-labs/Anima": "Documented max",
    ANIMA_TURBO_V12_MODEL_ID: "Documented max",
    Z_ANIME_DISTILL_MODEL_ID: "Documented max",
    "circlestone-labs/Anima@aesthetic-v1.1": "Documented max",
    NOVA_MODEL_ID: "Reference size",
    "LyliaEngine/waiIllustriousSDXL_v170": "Reference size",
    "Qwen/Qwen-Image": "Reference size",
    "duongve/NetaYume-Lumina-Image-2.0": "Largest example",
    "NewBie-AI/NewBie-image-Exp0.1": "Largest example",
    "black-forest-labs/FLUX.1-Kontext-dev": "Qualified size",
    "black-forest-labs/flux-3-image-klein": "Reference size",
    "black-forest-labs/flux-3-image-klein-base": "Reference size",
}


# Checkpoints whose torchao builds are larger than this 16 GB card: the
# official repo's row says so, the lite-infer 4-bit row does not. From the
# catalogue's own record (launch.CHECKPOINTS' comment, docs/verified.md).
_FIT = {
    "Qwen/Qwen-Image": ("Over 16 GB", (
        "Larger than a 16 GB card at FP8, INT8 or BF16 (the 20B transformer "
        "alone is about 20 GB at one byte a weight). Only the 4-bit Nunchaku build (WSL) has run "
        "on this card, at about 12 GiB. FP8 with sequential offload stopped at a free-RAM "
        "guard during the load on a 64 GB machine; BF16 with sequential offload is untried."
    )),
    # The one measured edit setup (docs/verified.md, stage 3's first trial).
    "black-forest-labs/FLUX.1-Kontext-dev": ("512×512 only", (
        "14.5 GB at 512×512, fp8, model offload (2026-10-27): 14,500 MiB whole-card "
        "by nvidia-smi, about 1.5 GB of headroom, with no spill into shared memory. "
        "Other sizes, quantizations and offloads are unmeasured and held."
    )),
}


_GIB = 1024 ** 3
_5080 = "the 16 GB RTX 5080"
_FP8_ON_5080 = f"FP8 with model offload peaked at {{}} on {_5080} ({{}})"
# What a checkpoint needs on the card, for a card smaller than the 5080
# (`card_fit`): (GiB to compare with the card's total memory, how that
# figure is known). Measured peaks are docs/verified.md's allocator peaks,
# fp8 with model offload on the 5080, quoted as recorded there (FLUX.1 Krea
# [dev]'s is backend/doctor.py's DEFAULT_PEAK_GIB); an unmeasured
# checkpoint carries its measured sibling's figure, or its transformer's
# size at one byte a weight, each said as such. Only the FLUX-size
# checkpoints are listed: every other catalogue entry peaked at 6.8 GiB
# allocated or less at fp8 or int8 on an ordinary first image at 1024x1024
# (Z-Anime Base's 10.35 GiB, 2026-09-19, was the first image after a
# cancellation; its repeat took 6.78), so a card under that is not sized
# here. FLUX 3 [Klein] and Klein Base are among those: 6.08 GiB allocated
# on a plain first image at fp8 (7.40 with one reference) on the 5080,
# 2026-11-10 (FLUX.2 [klein] 4B's was 4.58). BF16's larger peaks are `_BF16_NEEDS`.
_CARD_NEEDS: dict[str, tuple[float, str]] = {
    "black-forest-labs/FLUX.1-Krea-dev": (12.00, _FP8_ON_5080.format(
        "12.00 GiB allocated (12.63 reserved) at 1024×1024", "2026-10-27")),
    "black-forest-labs/FLUX.1-schnell": (11.99, _FP8_ON_5080.format(
        "11.99 GiB allocated (12.66 reserved) at 1024×1024", "2026-10-05")),
    "black-forest-labs/FLUX.1-dev": (12.00, (
        "FP8 is unmeasured here; FLUX.1 [dev] has the same 12B transformer as FLUX.1 Krea [dev] "
        f"and [schnell], which peaked at about 12.0 GiB allocated at 1024×1024 with FP8 and "
        f"model offload on {_5080}")),
    "krea/Krea-2-Turbo": (13e9 / _GIB, f"FP8 with model offload took about 13 GB of {_5080} at 1 MP (2026-09)"),
    KREA2_ANIME_TURBO_MODEL_ID: (13e9 / _GIB, (
        "FP8 is unmeasured here; Krea 2 Turbo, which it is tuned from, took about 13 GB of "
        f"{_5080} at 1 MP with FP8 and model offload (2026-09)"
    )),
    "krea/Krea-2-Raw": (13e9 / _GIB, (
        "FP8 is unmeasured here; Krea 2 Turbo, distilled from it, took about 13 GB of "
        f"{_5080} at 1 MP with FP8 and model offload (2026-09)")),
    "black-forest-labs/FLUX.2-klein-9B": (9e9 / _GIB, (
        "FP8 is unmeasured here; the 9B transformer alone is about 9 GB at one byte a weight, "
        "and model offload keeps it whole on the card")),
    "black-forest-labs/FLUX.2-klein-base-9B": (9e9 / _GIB, (
        "FP8 is unmeasured here; the 9B transformer alone is about 9 GB at one byte a weight, "
        "and model offload keeps it whole on the card")),
    "baidu/ERNIE-Image-Turbo": (8.53, _FP8_ON_5080.format(
        "8.53 GiB allocated (8.93 reserved) at 1 MP", "2026-10-25")),
    MOSSYUME_MODEL_ID: (8.4, (
        "FP8 is unmeasured here; the Qwen3.5-9B text encoder alone is about 8.4 GB "
        "at one byte a weight (16.8 GB in BF16), and model offload keeps each component "
        "whole on the card"
    )),
    "black-forest-labs/FLUX.1-Kontext-dev": (12.00, _FP8_ON_5080.format(
        "12.00 GiB allocated (12.55 reserved) at 512×512", "2026-10-27")),
}
# The Nunchaku 4-bit builds, measured as NVFP4 under WSL with model offload
# at 1 MP on the 5080 (docs/verified.md's first table); only those above
# 8 GiB (the rest peaked at 7.4 GiB or less). INT4 is unmeasured, so its
# row says "Likely".
_LITE_NEEDS: dict[str, tuple[float, str]] = {
    "krea/Krea-2-Turbo": (8.1, f"The NVFP4 build peaked at 8.1 GiB at 1 MP on {_5080} (WSL, 2026-09-05)"),
    "Qwen/Qwen-Image": (11.75, f"The NVFP4 build peaked at 11.75 GiB at 1 MP on {_5080} (WSL, 2026-09-08)"),
}
# Full BF16 (quantization none) with model offload, where docs/verified.md's
# 2026-10-25 table (FLUX 3 [Klein]'s, 2026-11-10) records a peak above 7 GiB
# for a checkpoint `_CARD_NEEDS` does not list (Windows, 1024x1024, on the
# 5080). For the listed ones the fp8 figure stands as a floor. Klein Base's
# BF16 is unmeasured, so it is not sized.
_BF16_ON_5080 = f"BF16 with model offload peaked at {{}} allocated at 1024×1024 on {_5080} (2026-10-25)"
_BF16_NEEDS: dict[str, tuple[float, str]] = {
    "Tongyi-MAI/Z-Image-Turbo": (12.07, _BF16_ON_5080.format("12.07 GiB")),
    "SeeSee21/Z-Anime": (12.55, _BF16_ON_5080.format("12.55 GiB")),
    "black-forest-labs/FLUX.2-klein-4B": (7.83, _BF16_ON_5080.format("7.83 GiB")),
    "black-forest-labs/FLUX.2-klein-base-4B": (7.84, _BF16_ON_5080.format("7.84 GiB")),
    "NewBie-AI/NewBie-image-Exp0.1": (7.28, _BF16_ON_5080.format("7.28 GiB")),
    "black-forest-labs/flux-3-image-klein": (10.95, (
        f"BF16 with model offload peaked at 10.95 GiB allocated at 1024×1024 on {_5080} "
        "(2026-11-10); with one reference it went past 15.5 GB of that card, desktop "
        "included, and was stopped")),
}
_PEAKS_LEAVE_OUT = "Allocator peaks leave out the CUDA context and the desktop."
_SEQUENTIAL = (
    "Sequential offload needs far less, much more slowly: 2.44 GiB allocated or less "
    "at BF16 on the 5080 for the FLUX.1, Krea 2, klein 9B and ERNIE checkpoints."
)


def card_fit(
    checkpoint_repo: str, lite_format: str | None, quantization: str | None,
    offload: str, card_memory: int | None,
) -> tuple[str, str] | None:
    """The fit badge and note when this card is smaller than what the build
    needs, else None (an unknown card, a large enough one, or a loader that
    was not sized: sequential offload, or Nunchaku on an official repo).
    FP8's figure stands for INT8 too (the same size on the card, within
    0.4 GiB where measured) and as a floor for BF16, which is larger."""
    if card_memory is None or offload == "sequential":
        return None
    if lite_format is None:
        if quantization == "nunchaku":
            return None
        need, known = _CARD_NEEDS.get(checkpoint_repo, (0.0, ""))
        if not known and quantization == "none":
            need, known = _BF16_NEEDS.get(checkpoint_repo, (0.0, ""))
    else:
        need, known = _LITE_NEEDS.get(checkpoint_repo, (0.0, ""))
    total = card_memory / _GIB
    if not known or total >= need:
        return None
    size = f"{round(total)} GB"
    badge = f"Over {size}" if lite_format in (None, "nvfp4") else f"Likely over {size}"
    if lite_format == "int4":
        known = "The INT4 build is unmeasured. " + known
    note = f"{known}; this card has {total:.1f} GiB. {_PEAKS_LEAVE_OUT}"
    if checkpoint_repo in _CARD_NEEDS and lite_format is None and checkpoint_repo != "black-forest-labs/FLUX.1-Kontext-dev":
        note += f" {_SEQUENTIAL}"
    return badge, note


_LOGIN = "then sign in once with `uv run hf auth login` and a read token"
# Hugging Face access before the first download, from the catalogue's own gate
# word (launch.CHECKPOINTS, as the --menu prints it). lite-infer's re-uploads
# are not gated.
_ACCESS = {
    "click-through": ("Accept licence", (
        "Gated on Hugging Face: accept the licence on the model page (a click-through), "
        f"{_LOGIN}, before the first download."
    )),
    "manual": ("Needs approval", (
        "Gated on Hugging Face: request access on the model page. Its authors approve "
        f"each request by hand, which can take days; once approved, {_LOGIN}."
    )),
}
_ACCESS_OVERRIDES = {
    KREA2_ANIME_TURBO_MODEL_ID: (
        "Needs approval",
        "Gated on Hugging Face: accept the licence on this model page (a click-through) "
        "and request manual approval on krea/Krea-2-Turbo for its shared text encoder and "
        f"VAE (manual approval can take days); once approved, {_LOGIN}.",
    ),
}
_OPEN = ("Open", "Not gated on Hugging Face: downloads without a sign-in or licence step.")
_LITE_OPEN = ("Open", (
    "This lite-infer 4-bit build is not gated on Hugging Face: downloads without a "
    "sign-in or licence step. The model-page link opens the official repo."
))


@lru_cache(maxsize=1)
def download_references() -> dict[str, Any]:
    """Retained metadata only; no Hub calls or model imports."""
    return json.loads(Path(__file__).with_name("model-downloads.json").read_text(encoding="utf-8"))


_cache_revision = 0


def cache_revision() -> int:
    return _cache_revision


def invalidate_cache_facts() -> None:
    """A failed load can have downloaded some files too."""
    global _cache_revision
    _cached_state.cache_clear()
    _cache_revision += 1


def _relative_file(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(path.parts) and not path.is_absolute() and all(part not in {".", ".."} for part in path.parts) and "\\" not in name and ":" not in name


def _file_set_state(files: dict[str, int], indexes: dict[str, Any], find: Callable[[str], Path | None]) -> str:
    """Check names, sizes and small JSON descriptors, never weight contents.

    The retained list includes every shard and tokenizer asset the selected
    loader downloads. An index or descriptor cannot stand in for its files.
    """
    present = False
    complete = True
    for name, expected_size in files.items():
        if not _relative_file(name) or type(expected_size) is not int or expected_size <= 0:
            return "unknown"
        path = find(name)
        if path is None:
            complete = False
            continue
        present = True
        if path.stat().st_size != expected_size:
            complete = False
            continue
        if name in indexes:
            # A cached descriptor from another recipe, or a damaged shard map,
            # cannot validate the expected files merely by having the same size.
            if expected_size > 2_000_000:
                return "unknown"
            try:
                if json.loads(path.read_text(encoding="utf-8")) != indexes[name]:
                    complete = False
            except (ValueError, UnicodeError):
                complete = False
    return "complete" if complete and files else "partial" if present else "absent"


def _hub_source_state(source: dict[str, Any], names: list[str] | None, cache_dir: str) -> str:
    if names is None:
        return "unknown"
    from huggingface_hub import try_to_load_from_cache

    unexpected_revision = False

    def find(name: str) -> Path | None:
        nonlocal unexpected_revision
        cached = try_to_load_from_cache(source["repo_id"], name, revision=source["revision"], cache_dir=cache_dir)
        if not isinstance(cached, str) and source["revision"] == "main":
            repo_dir = Path(cache_dir) / ("models--" + source["repo_id"].replace("/", "--"))
            if not (repo_dir / "refs" / "main").exists():
                cached = try_to_load_from_cache(source["repo_id"], name, revision=source["commit"], cache_dir=cache_dir)
        if not isinstance(cached, str):
            return None
        path = Path(cached)
        if not path.is_file():
            return None
        # main is mutable. An inventory observed at one commit proves nothing
        # about a different cached revision, even when some files share sizes.
        if path.parents[len(PurePosixPath(name).parts) - 1].name != source["commit"]:
            unexpected_revision = True
            return None
        return path

    state = _file_set_state({name: source["files"][name] for name in names}, source["indexes"], find)
    return "unknown" if unexpected_revision else state


def _conversion_target(model_id: str):
    from .backends import anima_loading, moss_loading, netayume_loading, newbie_loading, single_file, z_anime_loading

    if model_id.lower() in single_file._CHECKPOINTS:
        return single_file._target(model_id)
    if anima_loading.matches(model_id):
        return anima_loading._target(model_id)
    if model_id.lower() == netayume_loading.MODEL_ID.lower():
        return netayume_loading._target()
    if model_id.lower() == newbie_loading.MODEL_ID.lower():
        return newbie_loading._target()
    if z_anime_loading.matches(model_id):
        return z_anime_loading._target()
    if moss_loading.matches(model_id):
        return moss_loading._target()
    return None


@lru_cache(maxsize=256)
def _cached_state(model_id: str, cache_dir: str, converted_home: str, minute: int, revision: int) -> tuple[str, str]:
    # converted_home and minute are cache keys: a changed HF_HOME and files
    # downloaded outside this process are rechecked without scanning the cache.
    references = download_references()
    recipe = references["models"].get(model_id)
    if recipe is None:
        return "unknown", "Could not establish that every required model file is cached."
    unverified_conversion = False
    try:
        if recipe["kind"] == "converted":
            conversion = _conversion_target(model_id)
            if conversion is None:
                return "unknown", "Could not establish that every required model file is cached."
            target, marker, recipe_text = conversion
            converted = recipe["converted"]
            if json.loads(recipe_text) != converted["recipe"]:
                return "unknown", "The cached-file reference does not cover this conversion recipe."
            if target.exists() and not converted.get("files"):
                # A newly supported converter can have a complete source
                # inventory before its output has ever been serialized.
                # Its marker alone cannot establish complete converted files.
                unverified_conversion = True
            elif target.exists():
                marker_ok = marker.is_file() and marker.read_text(encoding="utf-8") == recipe_text
                state = _file_set_state(converted["files"], converted["indexes"],
                                        lambda name: target / name if (target / name).is_file() else None)
                if marker_ok and state == "complete":
                    return "complete", "The required converted model files are on disk. A first load still takes time."
                return "partial", "Some converted model files are missing or incomplete; loading may need repair."
        states = [_hub_source_state(references["sources"][item["source"]], item["files"], cache_dir)
                  for item in recipe["sources"]]
        if all(state == "complete" for state in states):
            if recipe["kind"] == "converted":
                return "complete", "The source files are cached; the first load still converts them locally."
            return "complete", "The required model files for the checked cached revision are on disk. A first load still takes time."
        if unverified_conversion:
            return "unknown", "The converted files have no complete size reference, and not every required source file is cached."
        if "unknown" in states:
            return "unknown", "Could not establish that every required model file is cached."
        if any(state != "absent" for state in states):
            return "partial", "Some required model files are missing or incomplete. The remaining download size is unknown."
        return "absent", "The required model files are not cached. A first load downloads them."
    except (OSError, ValueError, UnicodeError, KeyError, TypeError):
        return "unknown", "Could not establish that every required model file is cached."


def download_reference_bytes(model_id: str) -> int | None:
    """Selected-file reference size, never an estimate of bytes still missing."""
    references = download_references()
    recipe = references["models"].get(written_id(model_id))
    known = recipe is not None and all(item["files"] is not None for item in recipe["sources"])
    if not known:
        return None
    return sum(references["sources"][item["source"]]["files"][name]
               for item in recipe["sources"] for name in item["files"])


def download_facts(model_id: str) -> dict[str, str]:
    # A renamed lite-infer id reads its entry's recipe (`launch.written_id`).
    model_id = written_id(model_id)
    references = download_references()
    recipe = references["models"].get(model_id)
    size = download_reference_bytes(model_id)
    if size is not None:
        amount = f"{size / 1_000_000_000:.1f}".rstrip("0").rstrip(".")
        download = f"~{amount} GB" if size >= 100_000_000 else "<0.1 GB"
        observed_at = recipe.get("observed_at", references["observed_at"])
        note = (f"About {amount} GB for the full image-model download, from selected-file metadata checked "
                f"{observed_at}. This is not the amount still missing; cached files may reduce it. "
                "Future unpinned repository updates may change it.")
    else:
        download = "Unknown"
        note = "The full image-model download size is unknown; no complete selected-file size reference is available."
    from huggingface_hub.constants import HF_HOME, HF_HUB_CACHE

    state, cache_note = _cached_state(model_id, str(HF_HUB_CACHE), str(HF_HOME),
                                     int(time.monotonic() // 60), _cache_revision)
    return {"download": download, "download_note": note,
            "cache": {"complete": "On disk", "partial": "Part cached", "absent": "Not cached", "unknown": "Unknown"}[state],
            "cache_state": state, "cache_note": cache_note}


_EDIT_CATALOGUE_NOTE = (
    "Instruction editing runs only on FLUX.1 Kontext [dev]; its row says whether "
    "it can run now."
)
_EDIT_READY_NOTE = "Edit by instruction… runs on this checkpoint with the loader chosen here."


def _instruction_edit_facts(model_id: str, *, catalogued: bool, reason: str | None) -> dict[str, str]:
    """Whether Edit by instruction runs on `model_id`, as the Models notes say
    it. `reason` is the backend's live answer for the loader being chosen
    (`instruction_edit_refusal`; the closed gate's words cold). The editor's
    catalogue row says Yes only where that answer is None, else Held with
    it; a custom id whose profile is the editor's (a case variant) is Held,
    never Yes; any other row, No."""
    if defaults_for(model_id).get("instruction_edit_candidate"):
        if catalogued and reason is None:
            return {"instruction_edit": "Yes", "instruction_edit_note": _EDIT_READY_NOTE}
        return {"instruction_edit": "Held", "instruction_edit_note": reason or INSTRUCTION_EDIT_UNAVAILABLE}
    return {"instruction_edit": "No", "instruction_edit_note": _EDIT_CATALOGUE_NOTE if catalogued else ""}


# What a render's latents are, by exact catalogue id, as `latent_preview`
# keys its maps (the VAE's class and channel count): the live preview draws
# only where one is fitted (`latent_preview.FACTORS`). From the loaders and
# docs/verified.md: FLUX.1, Z-Image, Lumina and NewBie decode through the
# 16-channel `AutoencoderKL`, Krea 2, Qwen-Image and Anima through
# `AutoencoderKLQwenImage`; SDXL's VAE has four channels (its map fitted on
# the CPU, 2026-11-12), and FLUX.2 [klein], ERNIE and FLUX 3 use FLUX.2's,
# which has none yet.
_FLUX_LATENTS = "AutoencoderKL/16"
_QWEN_LATENTS = "AutoencoderKLQwenImage/16"
_SDXL_LATENTS = "AutoencoderKL/4"
_FLUX2_LATENTS = "AutoencoderKLFlux2/32"
_LATENTS: dict[str, str] = {
    "black-forest-labs/FLUX.1-Krea-dev": _FLUX_LATENTS,
    "krea/Krea-2-Turbo": _QWEN_LATENTS,
    KREA2_ANIME_TURBO_MODEL_ID: _QWEN_LATENTS,
    "krea/Krea-2-Raw": _QWEN_LATENTS,
    "cagliostrolab/animagine-xl-4.0": _SDXL_LATENTS,
    "KBlueLeaf/Kohaku-XL-Zeta": _SDXL_LATENTS,
    "OnomaAIResearch/Illustrious-XL-v2.0": _SDXL_LATENTS,
    "LyliaEngine/waiIllustriousSDXL_v170": _SDXL_LATENTS,
    "Minthy/RouWei-0.8": _SDXL_LATENTS,
    "Laxhar/noobai-XL-Vpred-1.0": _SDXL_LATENTS,
    "SeeSee21/Z-Anime": _FLUX_LATENTS,
    Z_ANIME_DISTILL_MODEL_ID: _FLUX_LATENTS,
    "circlestone-labs/Anima": _QWEN_LATENTS,
    ANIMA_TURBO_V12_MODEL_ID: _QWEN_LATENTS,
    "circlestone-labs/Anima@aesthetic-v1.1": _QWEN_LATENTS,
    "Gazingstars123/Anima-2.9B": _QWEN_LATENTS,
    NOVA_MODEL_ID: _QWEN_LATENTS,
    "duongve/NetaYume-Lumina-Image-2.0": _FLUX_LATENTS,
    MOSSYUME_MODEL_ID: _FLUX2_LATENTS,
    "NewBie-AI/NewBie-image-Exp0.1": _FLUX_LATENTS,
    "black-forest-labs/FLUX.1-dev": _FLUX_LATENTS,
    "black-forest-labs/FLUX.1-schnell": _FLUX_LATENTS,
    "black-forest-labs/FLUX.2-klein-4B": _FLUX2_LATENTS,
    "black-forest-labs/FLUX.2-klein-9B": _FLUX2_LATENTS,
    "black-forest-labs/FLUX.2-klein-base-4B": _FLUX2_LATENTS,
    "black-forest-labs/FLUX.2-klein-base-9B": _FLUX2_LATENTS,
    "Tongyi-MAI/Z-Image-Turbo": _FLUX_LATENTS,
    "Qwen/Qwen-Image": _QWEN_LATENTS,
    "baidu/ERNIE-Image-Turbo": _FLUX2_LATENTS,
    "black-forest-labs/flux-3-image-klein": _FLUX2_LATENTS,
    "black-forest-labs/flux-3-image-klein-base": _FLUX2_LATENTS,
    "black-forest-labs/FLUX.1-Kontext-dev": _FLUX_LATENTS,
}

# The flags the Models notes and docs/usage.md's table say beside Refine, in
# the order both say them.
CAPABILITIES: tuple[tuple[str, str], ...] = (
    ("inpaint", "Inpaint"),
    ("outpaint", "Outpaint"),
    ("references", "References"),
    ("lora", "LoRA"),
    ("negative_prompt", "Negative prompt"),
    ("preview", "Live preview"),
    ("expand", "Expand"),
    ("tiled_refine", "Tiled Refine"),
)
_YES_NO = {True: "Yes", False: "No"}
# An inpaint class diffusers ships that this app has not enabled yet
# (`model_defaults.INPAINT_DEFERRED`), as the Inpaint dialog says it.
NOT_YET = "Not yet"
_CAPABILITIES_BASIS = "From the checkpoint's id, before a load."


def _catalogue_entry(model_id: str):
    return catalogue_entry(model_id)


def capabilities_for(model_id: str, quantization: str | None = None) -> dict[str, str] | None:
    """Each `CAPABILITIES` flag for a catalogue
    selection, or None for an id outside the catalogue (whose loaded
    pipeline decides). Cold, and nothing of its own: each word is asked of
    the place that decides it at run time, by the id alone.

    Inpaint and outpaint are the profile's `inpaint_supported` (one gate for
    both), Not yet where the family is deferred; references and the
    negative prompt its `reference_supported` and
    `negative_prompt_supported`; LoRA is `loading.lora_refusal`, and No on a
    Nunchaku build or under `quantization` "nunchaku", whose layers an
    adapter cannot attach to (peft, the environment's part, is not asked);
    the live preview is whether `latent_preview` has a map for the
    checkpoint's latents (`_LATENTS`); Expand is
    `loading.prompt_expander_by_id`. An edit-only checkpoint never renders
    from a prompt and its edits take no LoRA or references, so it answers No
    to all but the preview its edits draw."""
    checkpoint = _catalogue_entry(model_id)
    if checkpoint is None:
        return None
    from . import latent_preview
    from .backends import loading

    profile = defaults_for(model_id)
    generates = profile.get("text_to_image_supported", True)
    inpaint = (
        "Yes" if profile["inpaint_supported"]
        else NOT_YET if profile.get("inpaint_deferred") else "No"
    )
    nunchaku = model_id != checkpoint.repo or quantization == loading.NUNCHAKU
    return {
        "inpaint": inpaint,
        "outpaint": inpaint,
        "references": _YES_NO[bool(profile["reference_supported"])],
        "lora": _YES_NO[generates and not nunchaku and loading.lora_refusal(checkpoint.repo) is None],
        "negative_prompt": _YES_NO[bool(profile["negative_prompt_supported"])],
        "preview": _YES_NO[_LATENTS[checkpoint.repo] in latent_preview.FACTORS],
        "expand": _YES_NO[generates and loading.prompt_expander_by_id(checkpoint.repo)],
        "tiled_refine": (
            "Limited" if model_id == TILED_REFINE_MODEL and quantization in (None, TILED_REFINE_QUANT) else "No"
        ),
    }


def _capabilities_note(model_id: str, quantization: str | None) -> str:
    """The flags as one Models note, "" outside the catalogue: nothing is
    claimed for a custom id before its pipeline has loaded."""
    flags = capabilities_for(model_id, quantization)
    if flags is None:
        return ""
    words = "; ".join(f"{label} {flags[key].lower()}" for key, label in CAPABILITIES)
    return f"{words}. {_CAPABILITIES_BASIS}"


CAPABILITY_TABLE_START = "<!-- capability-table: generated by tools/capability_table.py --write -->"
CAPABILITY_TABLE_END = "<!-- /capability-table -->"


def capability_table() -> str:
    """docs/usage.md's table, one row per catalogue entry in the catalogue's
    order: Refine as `details_for` says it, then every `CAPABILITIES` flag
    as `capabilities_for` does, for the official repo cold (no quantization
    chosen). `tests/backend/test_capabilities.py` holds the document to it."""
    lines = [
        "| Checkpoint | Refine | " + " | ".join(label for _, label in CAPABILITIES) + " |",
        "|---|" + "---|" * (len(CAPABILITIES) + 1),
    ]
    for entry in CHECKPOINTS:
        flags = capabilities_for(entry.repo)
        assert flags is not None
        words = [details_for(entry.repo)["refine"], *(flags[key] for key, _ in CAPABILITIES)]
        lines.append(f"| {entry.name} | " + " | ".join(words) + " |")
    return "\n".join(lines)


def details_for(
    model_id: str, quantization: str | None = None, offload: str = "model",
    *, edit_reason: str | None = INSTRUCTION_EDIT_UNAVAILABLE, card_memory: int | None = None,
) -> dict[str, str]:
    """A row's compact facts. `edit_reason` is the backend's live answer
    for an edit with the loader being chosen (`main`'s model listing passes
    it); cold, the closed gate's words. `card_memory` is the server's card
    in bytes (`card_facts.total_memory`, which `main` passes): a card
    smaller than the build needs gets its own fit badge (`card_fit`);
    None, or a card large enough, keeps the 5080's rows as they were."""
    checkpoint = _catalogue_entry(model_id)
    if checkpoint is None:
        return {
            "style": "Custom", "refine": "After load",
            "refine_note": "The loaded pipeline decides whether Refine is available.",
            "megapixels": "Unknown",
            "megapixels_label": "Max recommended",
            "megapixels_note": "No catalogue size guidance; check the checkpoint's model card.",
            "favourite_id": model_id, "url": "",
            "access": "Unknown",
            "access_note": "Not in the catalogue; its model page says whether it is gated.",
            "fit": "", "fit_note": "",
            "capabilities_note": "",
            **_instruction_edit_facts(model_id, catalogued=False, reason=edit_reason),
            **download_facts(model_id),
            **speed_for(model_id, quantization, offload),
        }
    style, (megapixels, note) = _FACTS[checkpoint.repo]
    lite = model_id != checkpoint.repo
    access, access_note = (
        _LITE_OPEN if lite else _ACCESS_OVERRIDES.get(
            checkpoint.repo,
            next((value for prefix, value in _ACCESS.items() if checkpoint.gate.startswith(prefix)), _OPEN),
        )
    )
    profile = defaults_for(model_id)
    measured_refine = envelope_for(model_id)
    fit, fit_note = ("", "") if lite else _FIT.get(checkpoint.repo, ("", ""))
    lite_format = checkpoint.lite_format(model_id)
    on_card = card_fit(checkpoint.repo, lite_format, quantization, offload, card_memory)
    if on_card is not None:
        # The card's own words first; a fact it does not cover (Kontext's
        # one qualified size, measured on the 5080) stays after them.
        fit, fit_note = on_card[0], on_card[1] + (f" On the 5080: {fit_note}" if fit_note else "")
    return {
        "style": style,
        "refine": "Yes" if profile["refine_supported"] else "No",
        "refine_note": (
            ("Measured only on RTX 5080, Windows, fp8/model offload, Eager/Native and diffusers 0.42.1: "
             f"1024×1024 source and output, {measured_refine.steps} steps, CFG {measured_refine.guidance_scale:g}; "
             "strengths 0.125, 0.25 or 0.4.")
            if measured_refine is not None else
            (
                "This app has a compatible image-to-image Refine pass for this checkpoint. "
                "Tiled Refine is a separate 1024×1024 to 2048×2048 recipe on Windows RTX 5080 "
                "with FP8, model offload, Eager/Native and diffusers 0.42.1."
            )
            if model_id == TILED_REFINE_MODEL else
            "This app has a compatible image-to-image Refine pass for this checkpoint."
            if profile["refine_supported"] else
            "This app has no compatible image-to-image Refine pass for this checkpoint."
        ),
        "megapixels": megapixels,
        "megapixels_label": _SIZE_LABELS.get(checkpoint.repo, "Max recommended"),
        # An editor renders at its source's frozen size, which no Size box sets.
        "megapixels_note": note + (
            " Direct generation, not Refine; no GPU memory guarantee."
            if profile.get("text_to_image_supported", True) else
            " An edit's size follows its source; no GPU memory guarantee."
        ),
        # Canonical id across Nunchaku builds (Anima's two releases stay distinct);
        # field name kept for compatibility.
        "favourite_id": checkpoint.repo,
        "url": f"https://huggingface.co/{checkpoint.repo.split('@', 1)[0]}",
        "access": access,
        "access_note": access_note,
        "fit": fit,
        "fit_note": fit_note,
        # A note only, like the edit's: no column of its own.
        "capabilities_note": _capabilities_note(model_id, quantization),
        **_instruction_edit_facts(model_id, catalogued=True, reason=edit_reason),
        **download_facts(model_id),
        **speed_for(model_id, quantization, offload),
    }
