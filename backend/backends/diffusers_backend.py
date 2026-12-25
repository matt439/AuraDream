"""In-process backend built on HuggingFace diffusers.

Sizing note: Krea 2 is a ~13B DiT and needs ~25GB in bfloat16, which does not fit
a 16GB card. The default config quantizes the transformer and text encoders to
float8 weight-only via torchao, then leans on accelerate's model offload so only
one component is resident at a time. Peak VRAM lands near 13GB.

Nothing here is Krea-specific: the pipeline class and the set of quantizable
components are both read from the component tree's `model_index.json`, so
`AURADREAM_MODEL_ID` can point at any diffusers text-to-image repo.
Illustrious's official single file is converted to a cached tree first.

`AURADREAM_QUANT=nunchaku` is the other way round: the checkpoint arrives already
quantized (Nunchaku Lite, SVDQuant 4-bit weights and activations, with its own
CUDA kernels) and names its quantizer in its own `config.json`s, so this backend
passes diffusers no quantization config at all. Those kernels are published for
Linux only, which on a Windows box means running the server from WSL 2.
"""
from __future__ import annotations

import inspect
import logging
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import card_facts  # noqa: F401 - re-exported for tests
from .. import compiler_cache, latent_preview, loras, mask_crop, refine, refine_admission, refine_qualification
from .. import tiled_refine_contract
from ..model_selection import current_model_id, current_settings  # noqa: F401
from ..config import ATTENTION_ENVIRONMENT_WARNING as ATTENTION_ENVIRONMENT_WARNING, settings
from ..execution import (
    ExecutionSpec,
    attention_candidate_reason as attention_candidate_reason,
    cache_candidate_reason as cache_candidate_reason,
    canonical_execution,
    canonical_loader_execution,
    compiler_metadata as compiler_metadata,
    regional_candidate_reason as regional_candidate_reason,
    require_configured_loader_available,
    require_default_execution as require_default_execution,
)
from ..instruction_edit import KONTEXT_V1
from ..model_defaults import INPAINT_DEFERRED, defaults_for, inpaint_family, inpaint_start
from ..seeds import wrap_seed
from . import (
    anima_loading,
    attention_selection,
    fbc_cache,
    flux3_loading as flux3_loading,
    flux3_upsampler as flux3_upsampler,
    loading,
    moss_loading,
    netayume_loading,
    newbie_loading,
    regional_compile as regional_compile,
    schedule,
    single_file,
    z_anime_loading,
)
from .base import CancelFn, Cancelled, GenerationBackend, PreviewFn, ProgressFn

if TYPE_CHECKING:
    from PIL.Image import Image

    from ..schemas import GenerateRequest
    from .regional_compile import RegionalRegistration
    from .tiled_refine_adapter import ResultFn as TiledRefineResultFn

log = logging.getLogger(__name__)

# Pipelines whose `do_classifier_free_guidance` is `guidance_scale > 0`. Of the
# 131 diffusers pipelines that take a `negative_prompt` and no `true_cfg_scale`,
# 122 gate at `> 1` (SD3, SDXL, Chroma, Lumina 2, ...) and only these guide from
# zero - so "has negative_prompt" cannot mean 0.0 on its own, as it used to.
_GUIDES_FROM_ZERO = ("Krea2Pipeline", "ZImage")

# What this backend cannot do without. `callback_on_step_end` is the only place
# the pipeline hands control back - the progress source and the mandatory
# cancellation point; `generator` is the per-image seed list every recorded seed
# depends on. A pipeline missing either (the old `callback`/`callback_steps` API,
# say) is refused at load rather than silently drawing unseeded noise under a
# recorded seed with a Cancel that never lands.
_REQUIRED_PARAMS = frozenset({"generator", "callback_on_step_end"})
# Exactly what an instruction edit hands `FluxKontextPipeline.__call__`: the
# source and prompt, the frozen geometry (`InstructionEditGeometry.
# pipeline_kwargs`), the sampling pair and the generator/callback. No
# negative or true CFG, sigmas, strength, mask, latents or attention kwargs.
# Every name must be on the loaded call; none is ever dropped.
_EDIT_PARAMS = frozenset({
    "image", "prompt", "width", "height", "max_area", "_auto_resize", "num_images_per_prompt",
    "max_sequence_length", "num_inference_steps", "guidance_scale", "generator", "callback_on_step_end",
})
_TILE_BASE_CLASS = "StableDiffusionXLPipeline"
_TILED_CONFIG_FILES = (
    "model_index.json",
    "scheduler/scheduler_config.json",
    "text_encoder/config.json",
    "text_encoder_2/config.json",
    "unet/config.json",
    "vae/config.json",
)
_TILED_RECIPE_FILES = (
    *_TILED_CONFIG_FILES,
    "text_encoder/model.safetensors",
    "text_encoder_2/model.safetensors",
    "tokenizer/merges.txt",
    "tokenizer/special_tokens_map.json",
    "tokenizer/tokenizer_config.json",
    "tokenizer/vocab.json",
    "tokenizer_2/merges.txt",
    "tokenizer_2/special_tokens_map.json",
    "tokenizer_2/tokenizer_config.json",
    "tokenizer_2/vocab.json",
    "unet/diffusion_pytorch_model.safetensors",
    "vae/diffusion_pytorch_model.safetensors",
)


def _is_tiled_refine_snapshot(value: object) -> bool:
    recipe = tiled_refine_contract
    return isinstance(value, (str, Path)) and Path(value).parts[-3:] == (
        f"models--{recipe.MODEL_ID.replace('/', '--')}", "snapshots", recipe.REVISION,
    )


def cuda_unavailable_message(torch: Any) -> str:
    """The load's refusal when PyTorch has no CUDA: the driver first, since a
    first-time user's likeliest cause is a missing or old NVIDIA driver; the
    card's compute capability when torch can still read one (it usually
    cannot once `is_available()` is False, and a failed read is left out);
    then the CPU route, which needs both variables (see the check in load)."""
    capability = ""
    try:
        if torch.cuda.device_count() > 0:
            major, minor = torch.cuda.get_device_capability(0)
            capability = f" PyTorch reads the card as compute capability {major}.{minor}."
    except Exception:  # only a detail; the refusal stands without it
        capability = ""
    # Within `short_error`'s 320 characters, so the browser shows it whole.
    return (
        "CUDA is not available to PyTorch. AuraDream needs an NVIDIA card and a driver for "
        "CUDA 13: `nvidia-smi` should run and show CUDA Version 13.0 or later."
        f"{capability} Model offload needs an accelerator too; to run on the CPU set "
        "AURADREAM_OFFLOAD=none and AURADREAM_DEVICE=cpu."
    )


def _pinned_editor_refusal(pipe: Any, params: set[str]) -> str | None:
    """Why a loaded pipeline is not the pinned Kontext editor, or None.

    What stage 3 measured once the weights were in: the class itself, the
    VAE's 8x latent scale the frozen geometry assumes, and every name an edit
    hands the call (`_EDIT_PARAMS`).
    """
    name = type(pipe).__name__
    if name != KONTEXT_V1.pipeline_class:
        return f"The pinned FLUX.1 Kontext [dev] load resolved {name}, not {KONTEXT_V1.pipeline_class}; it was not kept."
    if getattr(pipe, "vae_scale_factor", None) != 8:
        return "The pinned FLUX.1 Kontext [dev] load has no VAE scale factor of 8; it was not kept."
    missing = sorted(_EDIT_PARAMS - params)
    if missing:
        return f"{name}.__call__ takes no {', '.join(missing)}; the pinned FLUX.1 Kontext [dev] load was not kept."
    return None


# One adapter slot. diffusers can hold several and blend them, but every extra
# name has to reach `CellKey`, the embedded metadata and Reuse to be reproducible,
# and one adapter at a weight is the comparison a LoRA is bought for.
_LORA_ADAPTER = "auradream"


from .diffusers_loading import _DiffusersLoadingMixin  # noqa: E402
from .pipeline_ownership import _CacheDisposal, _CallDisposal, _PipelineCandidate  # noqa: E402, F401

class DiffusersBackend(_DiffusersLoadingMixin, GenerationBackend):
    name = "diffusers"

    def __init__(self) -> None:
        # Direct/CLI construction also closes any unused bootstrap window.
        # A model loader is too late to redirect process-global artifact caches.
        compiler_cache._seal_startup()
        self._pipe: Any = None
        self._lock = threading.Lock()
        self._call_params: set[str] = set()
        self._regional_registration: RegionalRegistration | None = None
        self._regional_load_serial = 0
        self._attention_selection: attention_selection.AttentionSelection | None = None
        self._cache_owner: fbc_cache.FirstBlockCacheOwner | None = None
        self._cache_disposal: _CacheDisposal | None = None
        self._pending_cache_disposal: _CacheDisposal | None = None
        self._loaded_execution: ExecutionSpec | None = None
        self._tiled_refine_candidate: Any = None
        # The adapter currently attached to the live pipeline, as
        # (name, weight). Hot-swapped between cells rather than baked into
        # `load()`: diffusers strips and re-attaches the offload hooks around
        # the injection itself, so there is no "adapters must precede
        # enable_model_cpu_offload" rule to obey - and a load path driven from
        # the job worker is the one thing `main.ensure_loaded` exists to stop.
        self._lora: tuple[str, float] | None = None
        # The last generate()'s (allocated, reserved) peak bytes, for
        # `last_peak()`; cleared as each call begins.
        self._peak: tuple[int, int] | None = None
        # The last generate()'s masked-area region (its box and working
        # size), for `last_mask_crop()`; a result beside the peak, cleared
        # the same way.
        self._mask_crop: mask_crop.Crop | None = None
        # What an adapter is matched against, as (source, denoiser): the live
        # pipeline's once there is one, the checkpoint's configs on the meta
        # device before that, and None where neither could be read. The same
        # map either way - the configs are what the live one was built from -
        # so the live answer replaces the configs' once and is kept across an
        # unload of the same checkpoint. A switch invalidates it by public id.
        self._denoiser_cache: tuple[str, "loras.Denoiser | None"] | None = None
        self._denoiser_model_id: str | None = None
        # The refine pass. `_refine_class` is (pipeline class, its
        # image-to-image sibling or None), asked of diffusers once per class;
        # `_refine_pipe` is that sibling built over the live pipeline's own
        # components on the first refine, with its call's parameter names.
        # It holds the same modules the pipeline does, so it goes when the
        # pipeline goes - or an unload would free nothing.
        self._refine_class: tuple[type, type | None] | None = None
        self._refine_pipe: Any = None
        self._refine_params: set[str] = set()
        # The inpaint class, the same way: asked once per pipeline class,
        # built over the same components on the first inpaint, and dropped
        # with the pipeline.
        self._inpaint_class: tuple[type, type | None] | None = None
        self._inpaint_pipe: Any = None
        self._inpaint_params: set[str] = set()
        # diffusers draws its own tqdm bar per denoising loop. Kept on by
        # default; the CLI turns it off because it renders its own status line.
        self._console_progress = True


    def _apply_console_progress(self, pipe: Any) -> None:
        fn = getattr(pipe, "set_progress_bar_config", None)
        if callable(fn):
            fn(disable=not self._console_progress)

    def set_console_progress(self, enabled: bool) -> None:
        # Settable before the load as well as after it, so a CLI can ask for
        # silence up front rather than racing the first generation.
        self._console_progress = enabled
        if self._pipe is not None:
            self._apply_console_progress(self._pipe)
        for runner in (self._refine_pipe, self._inpaint_pipe):
            if runner is not None:
                self._apply_console_progress(runner)

    def load(self) -> None:
        # Configuring a recipe does not grant permission to load it or silently
        # substitute Eager, including when old working weights are still ready.
        selected = current_settings(settings)
        from ..instruction_edit import require_model_available

        require_model_available(
            selected.model_id, qualified=self.instruction_edit_qualified(),
            loader=self.instruction_edit_loader(selected),
        )
        require_configured_loader_available(selected)
        if not self.is_ready() and self._tiled_refine_loader_refusal(selected, check_card=False) is None:
            card_facts.probe(selected.device)
            if self._tiled_refine_loader_refusal(selected) is None:
                from huggingface_hub.errors import LocalEntryNotFoundError, OfflineModeIsEnabled, RevisionNotFoundError

                try:
                    snapshot = self._resolve_public_tiled_refine_snapshot()
                except (LocalEntryNotFoundError, OfflineModeIsEnabled, RevisionNotFoundError) as exc:
                    log.warning("pinned Tiled Refine snapshot unavailable; loading ordinary Animagine: %s", exc)
                else:
                    self._load_prepared(None, tiled_refine_snapshot=snapshot)
                    return
        self._load_prepared(canonical_loader_execution(getattr(selected, "loader_execution", None)))
        if refine_qualification.applies(selected.model_id):
            # Loading already owns framework/device work. Status and Check only
            # read this supplied observation; they never probe for this gate.
            card_facts.probe(selected.device)

    def instruction_edit_qualified(self) -> bool:
        """Released after the card trial (stage 4); reads nothing.

        The literal True opens the seam only: `QUALIFIED_ENVELOPE` still
        decides every load and edit (`instruction_edit_refusal`).
        """
        return True

    def unload(self) -> None:
        with self._lock:
            candidate = self._detach_pipeline_locked()
        candidate.close()

    def try_unload(self) -> bool:
        """Unload unless `load()` holds the lock, without waiting for it.

        `load()` holds `_lock` across the whole of `from_pretrained`, so a
        blocking unload during a download waits the download out and then
        throws away what it built. At shutdown that wait froze the event loop;
        from the Unload button it is the slowest possible way of doing nothing.
        """
        if not self._lock.acquire(blocking=False):
            return False
        try:
            candidate = self._detach_pipeline_locked()
        finally:
            self._lock.release()
        candidate.close()
        return True

    @staticmethod
    def _release() -> None:
        import gc

        import torch

        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def free_cache(self) -> None:
        # The same call unload makes after dropping the pipeline; here the
        # pipeline stays. Under model offload nearly everything the card holds
        # between cells is allocator reserve, so this is most of the VRAM.
        self._release()

    def is_ready(self) -> bool:
        return self._pipe is not None

    # ------------------------------------------------------------- generation

    def _mu_supported(self, pipe: Any) -> bool:
        """Can a requested mu reach this pipeline's schedule? `schedule.mu_supported`."""
        return schedule.mu_supported(pipe, self._call_params)

    def applied(self, request: "GenerateRequest") -> "GenerateRequest":
        """What this pipeline will run, from its parameter list once loaded.

        Before a load the checkpoint profile's guess stands in, which is what
        `/api/status` serves the UI in the same state - so the resume prune and
        the row a job later writes agree whether or not the weights were resident
        when the grid was previewed.
        """
        if getattr(request, "tiled_refine", None) is not None:
            # Durable intent and private candidate saves share structural
            # normalization. Public rendering still refuses this recipe.
            return request.applied(negative_prompt_supported=True, cfg_threshold=1.0)
        request = self._require_execution(request)
        if request.edit is not None:
            # The request's edit branch binds the edit and drops the negative;
            # it reads no other capability, loaded or not. Closed unless this
            # instance answered the literal True (`instruction_edit_qualified`).
            return request.applied(
                negative_prompt_supported=False, cfg_threshold=0.0,
                instruction_edit_supported=self.instruction_edit_qualified() is True,
            )
        if self._pipe is None:
            profile = defaults_for(current_model_id(settings))
            return request.applied(
                negative_prompt_supported=profile["negative_prompt_supported"],
                cfg_threshold=profile["cfg_threshold"],
                mu_supported=profile["mu_supported"],
                true_cfg_supported=profile["true_cfg_supported"],
                reference_supported=profile["reference_supported"],
                # Not a guess even here: whether an adapter can be loaded is a
                # fact about this installation, not about the checkpoint.
                lora_supported=self.lora_supported(),
                refine_supported=profile["refine_supported"],
                inpaint_supported=profile["inpaint_supported"],
            )
        threshold = self.cfg_threshold()
        assert threshold is not None, "a loaded pipeline supplies its guidance threshold"
        return request.applied(
            negative_prompt_supported="negative_prompt" in self._call_params,
            cfg_threshold=threshold,
            mu_supported=self._mu_supported(self._pipe),
            true_cfg_supported=self._true_cfg_supported(),
            reference_supported=self._reference_supported(),
            lora_supported=self.lora_supported(),
            # Preserve read-only/replay intent even on an unqualified host.
            # Admission and every call enforce the measured envelope first.
            refine_supported=(refine.sibling(type(self._pipe)) is not None
                              if refine_qualification.applies(current_model_id(settings))
                              else self._refine_supported()),
            inpaint_supported=self._inpaint_supported(),
        )

    def _reference_supported(self) -> bool:
        """Does this pipeline condition on reference images?

        `Flux2KleinPipeline.__call__` takes `image` as its first parameter,
        resizes each reference to 1 MP, VAE-encodes it and concatenates the
        tokens onto the latent sequence at every step. Nothing else in the
        catalogue has the parameter, and handing one to a pipeline that has not
        got it would silently drop the whole point of the request.
        """
        return "image" in self._call_params and type(self._pipe).__name__ not in {
            "FluxKontextPipeline", "QwenImageEditPipeline", "QwenImageEditPlusPipeline",
        }

    def _refine_supported(self) -> bool:
        """Can this pipeline run a refine pass?

        It can where diffusers ships an image-to-image class beside the
        loaded pipeline's own (`refine.sibling`), since that class runs over
        the components already here. The class is the whole answer, so it is
        asked once per pipeline class and kept.
        """
        pipe = self._pipe
        if pipe is None:
            return False
        selected = current_settings(settings)
        if refine_qualification.applies(selected.model_id) and self.refine_refusal(selected) is not None:
            return False
        if self._refine_class is None or self._refine_class[0] is not type(pipe):
            self._refine_class = (type(pipe), refine.sibling(type(pipe)))
        return self._refine_class[1] is not None

    def _refiner(self, pipe: Any) -> Any:
        """The image-to-image sibling over the live pipeline's components.

        Built on the first refine and kept: a second pipeline object costs
        nothing - it registers the modules the first one holds, hooks and
        adapters included - but building it per cell would re-run a
        constructor for every image of a strength sweep. Its scheduler is the
        same object too, which is what lets `schedule.forced_mu` on the
        loaded pipeline reach a refine pass.
        """
        if self._refine_pipe is None:
            if not self._refine_supported():
                raise RuntimeError(
                    f"{type(pipe).__name__} has no image-to-image counterpart to refine with"
                )
            sibling = self._refine_class
            assert sibling is not None and sibling[1] is not None  # The capability check resolved it.
            runner = refine.build(pipe, sibling[1])
            self._apply_console_progress(runner)
            self._refine_params = set(inspect.signature(runner.__call__).parameters)
            self._refine_pipe = runner
            log.info(
                "refine pass: %s over %s's components", type(runner).__name__, type(pipe).__name__
            )
        return self._refine_pipe

    def _inpaint_supported(self) -> bool:
        """Can this pipeline run an inpaint?

        Where diffusers ships an inpaint class beside the loaded pipeline's
        (`refine.sibling(..., "Inpaint")`) *and* the checkpoint's profile
        enables it. The library exports one for families this app has not
        enabled yet (`INPAINT_DEFERRED`), and a class alone is not the
        decision: an inpaint there is refused, never run unmeasured. The
        loaded class must also be the profile's own `inpaint_family`: a
        hand-entered id the catch-all profile takes (FLUX.1 Kontext, which
        loads as `FluxKontextPipeline` beside its own inpaint class) runs a
        class no one measured, so it is refused too.
        """
        pipe = self._pipe
        if pipe is None:
            return False
        if self._inpaint_class is None or self._inpaint_class[0] is not type(pipe):
            self._inpaint_class = (type(pipe), refine.sibling(type(pipe), "Inpaint"))
        return (
            self._inpaint_class[1] is not None
            and type(pipe).__name__ not in INPAINT_DEFERRED
            and bool(defaults_for(current_model_id(settings))["inpaint_supported"])
            and type(pipe).__name__ == inpaint_family(current_model_id(settings))
        )

    def _inpainter(self, pipe: Any) -> Any:
        """The inpaint class over the live pipeline's components, as `_refiner`."""
        if self._inpaint_pipe is None:
            if not self._inpaint_supported():
                raise RuntimeError(f"{type(pipe).__name__} has no inpaint pass in this app")
            sibling = self._inpaint_class
            assert sibling is not None and sibling[1] is not None  # The capability check resolved it.
            runner = refine.build(pipe, sibling[1])
            self._apply_console_progress(runner)
            self._inpaint_params = set(inspect.signature(runner.__call__).parameters)
            self._inpaint_pipe = runner
            log.info("inpaint: %s over %s's components", type(runner).__name__, type(pipe).__name__)
        return self._inpaint_pipe

    def inpaint_strength(self) -> float | None:
        """Where an inpaint's Strength starts on the loaded pipeline, or None.

        The profile's own measured start where the class's default was
        measured as the wrong one (`model_defaults.inpaint_start`, FLUX.1's
        0.95), else the loaded inpaint class's own `strength` default - the
        library's number, not the checkpoint's (`refine.library_strength`).
        """
        if not self._inpaint_supported():
            return None
        start = inpaint_start(current_model_id(settings))
        if start is not None:
            return start
        sibling = self._inpaint_class
        assert sibling is not None and sibling[1] is not None  # Inpainting is supported above.
        return refine.library_strength(sibling[1])

    def start_sigma(self, request: "GenerateRequest") -> float | None:
        """How much noise this refine pass starts at, read off the schedule.

        `schedule.start_sigma` over the loaded pipeline and its sibling class,
        at the pass's start index (`refine.start_index`, the profile's, which
        is None for a checkpoint the table does not know). None before a
        load, without a sibling, on a scheduler that is not flow matching,
        and where reading it fails: it is the preview's advice, and a
        preview it broke would refuse the pass. An inpaint (or an outpaint, at
        its padded size) asks its own class's recipe in
        `schedule.START_RECIPES`: Z-Image's has one; SDXL's scheduler is not
        flow matching, so no answer there. Only the masked area asks it at
        its region's working size (`denoise_size`), read off the mask file
        alone, as the call runs it.
        """
        pipe = self._pipe
        if pipe is None or request.refine is None or request.strength is None:
            return None
        inpaint = request.inpainting
        steps = request.steps
        assert steps is not None, "the start-sigma request has its applied step count"
        start = refine.start_index(
            steps, request.strength, current_model_id(settings), inpaint
        )
        supported = self._inpaint_supported() if inpaint else self._refine_supported()
        if start is None or not supported:
            return None
        counterpart = self._inpaint_class if inpaint else self._refine_class
        assert counterpart is not None and counterpart[1] is not None  # Supported by the resolved class.
        sibling = counterpart[1]
        try:
            if refine_qualification.applies(current_model_id(settings)) and not inpaint:
                return self._refiner(pipe).start_sigma(steps, request.strength)
            cropped = refine.request_region(request)
            if cropped is not None:
                width, height = request.denoise_size(cropped.working)
                request = request.model_copy(update={"width": width, "height": height})
            return schedule.start_sigma(pipe, sibling, request, start)
        except Exception:  # advice: no answer rather than a refused preview
            log.debug("no start sigma for this pass", exc_info=True)
            return None

    def lora_unavailable_reason(self) -> str | None:
        """Why an adapter cannot be applied here, or None when one can.

        Answerable before the load, because the two things that decide it are
        the environment's: peft, and a base whose linears an adapter can attach
        to. Nunchaku's are not - the checkpoint arrives quantized to 4-bit
        SVDQuant with its own kernels, and the modules PEFT would wrap are not
        `nn.Linear` at all - so it is refused the way `loading.nunchaku_preflight`
        refuses, up front and by name, rather than at the first cell.
        """
        if current_settings(settings).quantization == loading.NUNCHAKU:
            return (
                "AURADREAM_QUANT=nunchaku loads a checkpoint that is already quantized to "
                "4-bit SVDQuant, whose linear layers are not the ones a LoRA attaches "
                "to; run the same checkpoint under fp8, int8 or none to use adapters"
            )
        refusal = loading.lora_refusal(current_model_id(settings))
        if refusal is not None:
            return refusal
        if not loading.importable("peft"):
            return "LoRA adapters need the peft package; `uv sync` installs it"
        if self._pipe is not None and not hasattr(self._pipe, "load_lora_weights"):
            return f"{type(self._pipe).__name__} has no LoRA loader"
        return None

    def lora_supported(self) -> bool:
        return self.lora_unavailable_reason() is None

    def _denoiser(self) -> "loras.Denoiser | None":
        """What an adapter must fit: the live denoiser, else the configs'.

        None when neither can be read - a gated repo without a token, a
        single-file checkpoint not yet converted, a load under way (the
        meta-device build waits for none: `loading.empty_weights`) - and then the fit goes
        unchecked rather than refused: the load that follows either fixes
        the answer or fails with the real reason. An unanswered question is
        asked again on the next call; an answered one is kept.
        """
        model_id = current_model_id(settings)
        if self._denoiser_model_id != model_id:
            self._denoiser_cache = None
            self._denoiser_model_id = model_id
        pipe = self._pipe
        cached = self._denoiser_cache
        if pipe is not None:
            if cached is None or cached[0] != "live":
                self._denoiser_cache = cached = ("live", self._live_denoiser(pipe))
        elif cached is None or cached[1] is None:
            self._denoiser_cache = cached = ("configs", self._configured_denoiser())
        return cached[1]

    @staticmethod
    def _live_denoiser(pipe: Any) -> "loras.Denoiser | None":
        # The pipeline class names its denoiser attribute for its LoRA loader:
        # `transformer_name` on the transformer families, `unet_name` on SDXL.
        component = getattr(pipe, "transformer_name", None) or getattr(pipe, "unet_name", None)
        if not component:
            return None
        module = getattr(pipe, component, None)
        if module is None:
            return None
        try:
            return loras.Denoiser.of(type(pipe), component, module)
        except Exception:  # a pipeline this cannot read is one the fit skips
            log.debug("could not map %s's %s", type(pipe).__name__, component, exc_info=True)
            return None

    @staticmethod
    def _configured_denoiser() -> "loras.Denoiser | None":
        # The same resolution `load()` makes ahead of the weights, minus the
        # one step that must never run from a listing: a single-file
        # checkpoint is read from its cached conversion or not at all.
        model_id = current_model_id(settings)
        try:
            key = model_id.lower()
            converters = (
                (z_anime_loading.matches(model_id), z_anime_loading.converted_tree),
                (anima_loading.matches(model_id), anima_loading.converted_tree),
                (moss_loading.matches(model_id), moss_loading.converted_tree),
                (key == netayume_loading.MODEL_ID.lower(), netayume_loading.converted_tree),
                (key == newbie_loading.MODEL_ID.lower(), newbie_loading.converted_tree),
                (key in single_file._CHECKPOINTS, single_file.converted_tree),
            )
            source_id = model_id
            for matched, lookup in converters:
                if matched:
                    source_id = lookup(model_id)
                    if source_id is None:
                        return None
                    break
            return loading.denoiser(loading.resolve_model(source_id))
        except Exception as exc:  # unanswered, not refused
            log.info("adapter fit unchecked until the load: %s", exc)
            return None

    def lora_mismatch(self, name: str) -> str | None:
        denoiser = self._denoiser()
        return None if denoiser is None else loras.mismatch(name, denoiser)

    def _apply_lora(self, pipe: Any, request: "GenerateRequest") -> None:
        """Bring the live pipeline to the adapter this cell asks for.

        Cheap between cells and that is the point: a weight change is a
        `set_adapters` on modules already injected, so `0-1x0.25` costs one
        load and four re-weightings rather than five reloads. The state is
        tracked here rather than read back off the pipeline because a failed
        injection must leave the object clean *and* this record of it honest -
        otherwise the next cell believes an adapter is attached that is not.
        """
        wanted = (request.lora, round(request.lora_scale, 6)) if request.lora else None
        if wanted == self._lora:
            return
        if self._lora is not None and (wanted is None or wanted[0] != self._lora[0]):
            pipe.unload_lora_weights()
            self._lora = None
        if wanted is None:
            return
        try:
            if self._lora is None:
                log.info("loading LoRA %s", wanted[0])
                pipe.load_lora_weights(str(loras.path_for(wanted[0])), adapter_name=_LORA_ADAPTER)
            pipe.set_adapters([_LORA_ADAPTER], [wanted[1]])
        except Exception:
            # Half-attached is worse than not attached: the cell fails either
            # way, and the rest of the night must not run under an adapter
            # nothing recorded.
            self._lora = None
            try:
                pipe.unload_lora_weights()
            except Exception:  # already failing; do not mask it
                log.debug("could not unload the half-applied adapter", exc_info=True)
            raise
        self._lora = wanted

    def _reference_images(self, ids: list[int]) -> list["Image"]:
        """The reference PNGs as images, in the order the request gave them.

        A local import: this module imports `Image` as the *class* for typing
        only, and the opener is on the module. Decoded here and the file handle
        closed, because the pipeline holds them across the whole denoise.
        """
        from PIL import Image as PILImage

        from .. import storage

        images: list[Image] = []
        for path in storage.reference_paths(ids):
            with PILImage.open(path) as handle:
                images.append(handle.convert("RGB"))
        return images

    def _true_cfg_supported(self) -> bool:
        """Does this pipeline keep real CFG apart from its guidance value?

        FLUX.1's `guidance_scale` is an input the distilled model was trained
        on, and `true_cfg_scale` is the classic uncond pass; on every other
        pipeline here `guidance_scale` is that pass. The parameter's presence
        is the whole answer, and it is what `applied()` keys the recorded
        `true_cfg` on.
        """
        return "true_cfg_scale" in self._call_params

    def generate(
        self,
        request: "GenerateRequest",
        seed: int,
        on_progress: ProgressFn | None = None,
        should_cancel: CancelFn | None = None,
        on_preview: PreviewFn | None = None,
    ) -> list["Image"]:
        # Reset before anything can allocate - the LoRA swap and the Anime6B
        # pre-pass count - and read after the last GPU work. Set only on a
        # return, so a cancelled or failed cell leaves no peak for the next.
        self._peak = None
        self._mask_crop = None
        request = self._require_execution(request)
        if getattr(request, "tiled_refine", None) is not None:
            return self._generate_tiled_refine_candidate(request, seed, on_progress, should_cancel)
        with self._measure_generation_peak():
            return self._generate_images(request, seed, on_progress, should_cancel, on_preview)

    @contextmanager
    def _measure_generation_peak(self) -> Iterator[None]:
        device = self._peak_device() if self._pipe is not None else None
        if device is not None:
            try:
                import torch

                torch.cuda.reset_peak_memory_stats(device)
            except Exception as exc:  # a measurement never fails a cell
                log.debug("VRAM peak reset failed: %s", exc)
                device = None
        yield
        if device is not None:
            try:
                import torch

                self._peak = (torch.cuda.max_memory_allocated(device), torch.cuda.max_memory_reserved(device))
            except Exception as exc:  # a measurement never fails a cell
                log.debug("VRAM peak read failed: %s", exc)
                self._peak = None

    def _require_tiled_refine_owner(self) -> Any:
        self._require_tiled_refine_loader()
        pipe = self._pipe
        reason = self._tiled_refine_owner_refusal(pipe)
        if reason is not None:
            raise ValueError(reason)
        return pipe

    def _tiled_refine_owner_refusal(self, pipe: Any) -> str | None:
        if (
            pipe is None or pipe is not self._tiled_refine_candidate or type(pipe).__name__ != _TILE_BASE_CLASS
            or not _is_tiled_refine_snapshot(getattr(getattr(pipe, "config", None), "_name_or_path", None))
            or not callable(getattr(pipe, "maybe_free_model_hooks", None))
        ):
            return "Reload the pinned Animagine XL 4.0 checkpoint before using Tiled Refine."
        return None if self._lora is None else "Reload the checkpoint to clear its active LoRA before using Tiled Refine."

    def _generate_tiled_refine_candidate(
        self,
        request: GenerateRequest,
        seed: int,
        on_progress: ProgressFn | None = None,
        should_cancel: CancelFn | None = None,
        *,
        on_result: TiledRefineResultFn | None = None,
    ) -> list[Image]:
        """Render a complete private composite per image using the loaded sibling."""
        from .tiled_refine_adapter import generate_candidate

        self._peak = None
        self._mask_crop = None
        return generate_candidate(self, request, seed, on_progress, should_cancel, on_result)

    def last_peak(self) -> tuple[int, int] | None:
        return self._peak

    def last_mask_crop(self) -> mask_crop.Crop | None:
        return self._mask_crop

    def _peak_device(self) -> int | None:
        """The CUDA index the weights run on, or None: `AURADREAM_DEVICE`'s
        card, or card 0 where an offloaded load names no CUDA device. The one
        rule, so the peak measurement and `describe()`'s status line name the
        same card."""
        try:
            import torch

            selected = current_settings(settings)
            device = torch.device(selected.device)
            if torch.cuda.is_available() and (device.type == "cuda" or selected.offload != "none"):
                # PyTorch stubs type `device.index` as `int`, though `torch.device("cuda").index` is `None`.
                index: int | None = getattr(device, "index", None)
                return index if device.type == "cuda" and index is not None else 0
        except Exception as exc:  # a measurement never fails a cell
            log.debug("peak device lookup failed: %s", exc)
        return None

    def _generate_images(
        self,
        request: "GenerateRequest",
        seed: int,
        on_progress: ProgressFn | None = None,
        should_cancel: CancelFn | None = None,
        on_preview: PreviewFn | None = None,
    ) -> list["Image"]:
        request = self._require_execution(request)
        execution = canonical_execution(request.execution)
        if execution is not None and execution.step_cache is not None:
            # Inspect the complete requested pass before adapters, siblings,
            # references or a refine loop can turn it into one-image calls.
            self._require_request_cache_candidate(
                execution, num_images=request.num_images, lora=request.lora, refine=request.refine,
                mask=request.mask, outpaint=request.outpaint is not None, reference=bool(request.reference),
                true_cfg=request.true_cfg,
            )
        pipe = self._pipe
        try:
            if (execution is not None and execution.step_cache is not None) or "execution" in request.model_fields_set:
                with _CallDisposal(self, request_execution=execution) as disposal:
                    return self._generate_images_prepared(request, seed, on_progress, should_cancel, on_preview, disposal)
            if self._cache_disposal is not None or self._pending_cache_disposal is not None:
                with _CallDisposal(self) as disposal:
                    return self._generate_images_prepared(request, seed, on_progress, should_cancel, on_preview, disposal)
            return self._generate_images_prepared(request, seed, on_progress, should_cancel, on_preview, None)
        except BaseException as error:
            # The disposal scope has closed/drained before this boundary.
            # Refine and instruction edits already own their cleanup; only an
            # ordinary base call needs the missed successful-tail offload.
            if request.refine is None and request.edit is None:
                self._cleanup_failed_text_image(pipe, error)
            raise
        finally:
            pipe = None

    def _generate_images_prepared(
        self,
        request: "GenerateRequest",
        seed: int,
        on_progress: ProgressFn | None,
        should_cancel: CancelFn | None,
        on_preview: PreviewFn | None,
        disposal: _CallDisposal | None,
    ) -> list["Image"]:
        """Actual call body; its caller retains public admission and disposal."""
        if self._pipe is None:
            # Loading happens in exactly one place - main.ensure_loaded() - which
            # holds a lock across the whole load. Loading here instead would do
            # it on the generation thread while it holds the job gate, which is
            # the second load path that rule exists to prevent.
            raise RuntimeError("model is not loaded")
        import torch

        pipe = self._pipe
        if request.refine is not None and refine_qualification.applies(current_model_id(settings)):
            self.check_refine_supported(request)
        if getattr(request, "upscaler", None) is not None:
            self.check_refine_supported(request)
        # Run what will be recorded: the negative prompt where the pipeline can
        # apply it, mu where it can take one. Anything dropped here is dropped
        # from the row too, since the callers save `applied()` as well.
        if request.negative_prompt and "negative_prompt" not in self._call_params:
            log.info("this pipeline takes no negative prompt; ignoring it")
        request = self.applied(request)
        # A refine pass runs the pipeline's image-to-image sibling, built over
        # the same components; everything below hands `runner` what it would
        # have handed `pipe`. `applied()` has already dropped the source where
        # there is no sibling, so a source here means there is one.
        # An inpaint is a refine pass with a mask, through the inpaint class
        # instead; `applied()` has dropped a mask the pipeline cannot take
        # along with its source, so a mask here means there is one.
        refining = request.refine is not None
        # An outpaint is an inpaint over a padded copy of its source.
        inpainting = request.inpainting
        if inpainting:
            runner, params = self._inpainter(pipe), self._inpaint_params
        elif refining:
            runner, params = self._refiner(pipe), self._refine_params
        else:
            runner, params = pipe, self._call_params
        total = request.steps
        assert total is not None, "generation runs the request's applied step count"
        # Before the cancel check and the kwargs: a swap that fails must fail
        # the cell, not run it under whatever adapter the last cell left on.
        # On the loaded pipeline either way: the adapter goes into the
        # denoiser, which the sibling shares.
        self._apply_lora(pipe, request)

        if should_cancel is not None and should_cancel():
            raise Cancelled

        # `callback_on_step_end` is the only place the pipeline hands control back
        # mid-generation, so it doubles as the cancellation point: raising here
        # unwinds out of the denoising loop. The step is already finished by then,
        # which is why a cancel lands within one step rather than instantly.
        # The preview sits in its own try/except and switches itself off on
        # the first failure: an exception out of this callback is how Cancelled
        # ends a job, and a wrong-shaped latent must cost a picture, not a night.
        preview = {"on": on_preview is not None, "last": 0.0}
        # Where a refine batch is: its images are denoised one call each (see
        # `_refine`), so progress counts through all of them rather than
        # starting over per image. A text-to-image batch is one call.
        batch = {"index": 0, "count": request.num_images if refining else 1}
        # The size the latents are at: the request's, or a cropped inpaint's
        # working size once its region is read below (`denoise_size`).
        denoise = {"size": request.denoise_size() if request.mask_crop is None else None}

        def _step_end(_pipe: Any, step: int, _timestep: Any, cb_kwargs: dict[str, Any]) -> dict[str, Any]:
            # A refine pass runs the part of the schedule its strength leaves,
            # and how that rounds is the pipeline's own - SDXL and the flow
            # pipelines disagree by a step - so the count is read off the call.
            steps = (getattr(_pipe, "num_timesteps", None) or total) if refining else total
            done = batch["index"] * steps + step + 1
            if on_progress is not None:
                on_progress(done, steps * batch["count"])
            if preview["on"] and on_preview is not None and step + 1 < steps:
                now = time.monotonic()
                if now - preview["last"] >= latent_preview.INTERVAL_SECONDS:
                    try:
                        jpeg = self._preview(runner, cb_kwargs.get("latents"), request, step, denoise["size"])
                    except Exception as exc:  # a preview is never worth a cell
                        log.warning("live preview switched off: %s", exc)
                        preview["on"] = False
                    else:
                        if jpeg is not None:
                            preview["last"] = now
                            on_preview(jpeg, done, steps * batch["count"])
            if should_cancel is not None and should_cancel():
                raise Cancelled
            return cb_kwargs

        # One generator per image, seeded seed+i to match the per-image seeds
        # storage records. A single generator draws the whole batch's noise in
        # one go, so image *i* depended on the batch size and re-running its
        # recorded seed alone reproduced something else. diffusers collapses a
        # one-element list back to the scalar path, so batches of 1 are
        # unchanged. Seed on CPU so results reproduce regardless of offload
        # placement.
        # `wrap_seed` here and at the storage call are the same helper on
        # purpose: image *i* of a batch whose base sits near 2**63 must be drawn
        # from the seed that gets written next to it.
        generator = [
            torch.Generator(device="cpu").manual_seed(wrap_seed(seed + offset))
            for offset in range(request.num_images)
        ]
        if request.edit is not None:
            # A separate call: none of the text-to-image kwargs, sigmas or
            # parameter dropping below applies to an instruction edit.
            return self._edit_images(pipe, request, generator, _step_end, should_cancel, disposal)

        kwargs: dict[str, Any] = {
            "prompt": request.prompt,
            "width": request.width,
            "height": request.height,
            "num_inference_steps": total,
            "guidance_scale": request.guidance_scale,
            "num_images_per_prompt": request.num_images,
            "generator": generator,
            "callback_on_step_end": _step_end,
        }
        # Where guidance switches on is a property of the pipeline, not a
        # constant (docs/design-notes.md, "Where guidance switches on, and
        # applied()"). Below the threshold neither pipeline encodes a negative
        # prompt at all, so nothing is saved by dropping it early - `applied()`
        # drops it so that the recorded settings are honest about what ran,
        # and it has already decided by this line - including what `true_cfg`
        # is: on FLUX the request's own separate scale, which the distilled
        # `guidance_scale` no longer sets.
        # FLUX.2 klein takes no negative prompt at all (`negative_prompt_embeds`
        # only, and the base model's uncond pass runs against ""), so there the
        # question of a threshold never arises.
        # Reference conditioning, where the pipeline has it: klein resizes each
        # to 1 MP itself, encodes it and concatenates the tokens onto the latent
        # sequence at every step - which is why one reference costs 2-3x the
        # time rather than a single VAE encode. `applied()` has already dropped
        # them where there is no such parameter, so this is the row's story too.
        # On a refine pass `image` is the source instead - resized to the
        # requested size here, since SDXL's image-to-image call takes its size
        # from the image and no width or height at all - and `strength` is how
        # far down the schedule the pipeline noises it before denoising back.
        # An inpaint's source is not resized - it runs at its source's size,
        # which the mask was painted at. The class is handed the stored mask
        # widened to the latent cells it touches (`refine.pipeline_mask`), so
        # it repaints everywhere the composite below blends with the painted
        # grey levels - which it is given instead.
        painted = None
        inpaint_source: Image | None = None
        cropped: mask_crop.Crop | None = None
        # An outpaint's picture is its source on the padded canvas, the new
        # area holding the fill (`refine.outpaint_source`); its mask is the
        # one the submit built and stored, read like any other.
        if inpainting:
            source_id, mask = request.refine, request.mask
            assert source_id is not None and mask is not None, "an inpaint has its source and stamped mask"
            if request.outpaint is not None:
                inpaint_source = refine.outpaint_source(
                    source_id, request.outpaint, request.width, request.height
                )
            else:
                inpaint_source = refine.inpaint_source(source_id, request.width, request.height)
            painted = refine.mask_image(mask, request.width, request.height)
            block = getattr(runner, "vae_scale_factor", None)
            block = block if isinstance(block, int) and block > 0 else refine.LATENT_BLOCK
            if request.mask_crop is None:
                kwargs["image"] = inpaint_source
                kwargs["mask_image"] = refine.pipeline_mask(painted, block)
            else:
                # Only the masked area: the box around the mask at its
                # working size, read once per cell, and the class handed
                # that alone - its size on the 16 grid and equal to its
                # image (Z-Image's preprocess takes none). The result is
                # pasted back over the full source below, never through the
                # class's own `padding_mask_crop`.
                cropped = mask_crop.region(painted, request.mask_crop)
                inputs = mask_crop.crop_inputs(inpaint_source, painted, cropped, block)
                kwargs["image"] = inputs.image
                kwargs["mask_image"] = inputs.pipeline_mask
                kwargs["width"], kwargs["height"] = denoise["size"] = request.denoise_size(cropped.working)
            kwargs["strength"] = request.strength
        elif refining:
            source_id = request.refine
            assert source_id is not None, "a refine pass has its source"
            crop = {"crop_anchor": request.crop_anchor} if request.crop_anchor != "center" else {}
            if refine_qualification.applies(current_model_id(settings)):
                kwargs["image"] = refine_admission.load_source(request, current_model_id(settings))
            elif request.upscaler is not None:
                kwargs["image"] = refine.source_image(
                    source_id, request.width, request.height, upscaler=request.upscaler,
                    should_cancel=should_cancel, device=current_settings(settings).device,
                    **crop,
                )
            else:
                kwargs["image"] = refine.source_image(source_id, request.width, request.height, **crop)
            kwargs["strength"] = request.strength
        elif request.reference and self._reference_supported():
            kwargs["image"] = self._reference_images(request.reference)
        if request.negative_prompt:
            kwargs["negative_prompt"] = request.negative_prompt
            if self._true_cfg_supported():
                kwargs["true_cfg_scale"] = request.true_cfg
        # ERNIE-Image's prompt rewriter, where the pipeline has the switch:
        # off, whether or not the component was loaded. The prompt the row
        # records is the prompt the model saw.
        if "use_pe" in params:
            kwargs["use_pe"] = False
        if current_model_id(settings).lower() == netayume_loading.MODEL_ID.lower():
            kwargs["system_prompt"] = netayume_loading.SYSTEM_PROMPT
        # mu is the whole shift, not an addition to the pipeline's own. Where
        # the scheduler shifts dynamically, override the value it is given; where
        # it does not, hand it a pre-shifted schedule - minus the *static* shift
        # it will apply on top regardless, so the total is still e^mu. The
        # Refine preview's start sigma asks the same question (`start_sigma`).
        sigmas, mu = schedule.requested_shift(pipe, total, request.mu)
        if sigmas is not None:
            kwargs["sigmas"] = sigmas

        for key in set(kwargs) - params:
            log.debug("dropping unsupported pipeline arg %r", key)
            kwargs.pop(key)

        # no_grad, NOT inference_mode. `enable_model_cpu_offload()` moves each
        # component across devices from inside forward(), and torchao's quantized
        # tensor subclasses hit torch 2.13's storage-aliasing guard when that move
        # happens under inference_mode:
        #   RuntimeError: Attempted to set the storage of a tensor on device
        #   "cuda:0" to a storage on different device "cpu"
        # no_grad avoids the functionalization path and is otherwise equivalent
        # here. Verified identical outputs for both fp8 and int8.
        with torch.no_grad(), schedule.forced_mu(pipe, mu):
            if refining:
                images = self._refine(pipe, runner, kwargs, generator, batch, should_cancel)
            elif getattr(request, "spatial_conditioning", None) is not None:
                return self._generate_spatial_image(pipe, request, kwargs, should_cancel)
            else:
                try:
                    if disposal is None:
                        return list(self._invoke_pipeline(pipe, kwargs).images)
                    return list(self._invoke_pipeline(pipe, kwargs, disposal=disposal).images)
                finally:
                    if disposal is not None and (disposal.pending or disposal.request_supplied):
                        # Clear this frame's app-owned aliases before sigma and
                        # no_grad unwind. Request-owner close can discover an
                        # unsafe state only after this body has unwound.
                        pipe = runner = None
        if not inpainting:
            return images
        # The class decoded the whole picture, so its "kept" region is the
        # VAE's round trip of the source; put the source's own pixels back
        # wherever the mask does not reach (`refine.composite`).
        processor = getattr(runner, "image_processor", None)
        assert painted is not None and inpaint_source is not None  # Built together in the inpaint branch.
        if cropped is not None:
            # The working-size result back into its box on the full source
            # first; the composite then keeps every unmasked pixel exactly.
            images = [mask_crop.paste_back(inpaint_source, image, cropped.box) for image in images]
        composited = [
            refine.composite(painted, inpaint_source, image, processor)
            for image in images
        ]
        self._mask_crop = cropped
        return composited

    def _cleanup_failed_text_image(self, pipe: Any, error: BaseException, *, pass_name: str = "text-to-image") -> None:
        """Return the loaded owner's hooks after an interrupted call.

        Request cache scopes have closed/drained before this boundary. A
        detached or uncertain cache owner keeps its own disposal responsibility;
        never mutate that model while preserving the original call failure.
        """
        if (pipe is not self._pipe or self._cache_owner is not None
                or self._cache_disposal is not None or self._pending_cache_disposal is not None):
            return
        try:
            free_hooks = getattr(pipe, "maybe_free_model_hooks", None)
            if callable(free_hooks):
                free_hooks()
        except BaseException as cleanup:
            log.error("%s offload cleanup failed: %s", pass_name, cleanup)
            log.debug("%s offload cleanup traceback", pass_name, exc_info=True)
            error.add_note(f"Offloading the failed {pass_name} pipeline also failed: {type(cleanup).__name__}: {cleanup}")
            # The offload state is now uncertain. Refuse another generation by
            # detaching only this expected pipeline and all shared siblings;
            # no reload is attempted from the generation thread.
            candidate = None
            with self._lock:
                if (self._pipe is pipe and self._cache_owner is None
                        and self._cache_disposal is None and self._pending_cache_disposal is None):
                    # Retain one fallback snapshot before detachment, so even
                    # a failed diagnostic retirement cannot leave ready weights.
                    fallback = _PipelineCandidate(
                        self._release, pipe=self._pipe, params=self._call_params,
                        registration=self._regional_registration, execution=self._loaded_execution,
                        attention=self._attention_selection,
                        related=tuple(sibling for sibling in (self._refine_pipe, self._inpaint_pipe)
                                      if sibling is not None),
                    )
                    try:
                        candidate = self._detach_pipeline_locked()
                    except BaseException as detached:
                        error.add_note(f"Detaching the failed text-to-image pipeline also failed: {type(detached).__name__}: {detached}")
                        log.debug("%s cleanup detach traceback", pass_name, exc_info=True)
                        # Only clear the captured owner or its partial detach;
                        # a replacement keeps its own ownership and readiness.
                        if ((self._pipe is pipe or self._pipe is None)
                                and self._cache_owner is None and self._cache_disposal is None
                                and self._pending_cache_disposal is None):
                            self._clear_pipeline_locked()
                            candidate = fallback
                        else:
                            # Ownership changed while detaching. Keep the new
                            # owner or pending cache disposal completely intact.
                            fallback.disown()
                    else:
                        # The normal detach owns all references. Never leave a
                        # second candidate or close an attention owner twice.
                        fallback.disown()
                    fallback = None
            if candidate is not None:
                try:
                    candidate.close()
                except BaseException as disposal:
                    error.add_note(f"Disposing the failed text-to-image pipeline also failed: {type(disposal).__name__}: {disposal}")
                    log.debug("%s cleanup disposal traceback", pass_name, exc_info=True)
        finally:
            free_hooks = None

    def _edit_images(
        self,
        pipe: Any,
        request: "GenerateRequest",
        generator: list[Any],
        step_end: Callable[..., Any],
        should_cancel: CancelFn | None,
        disposal: _CallDisposal | None,
    ) -> list["Image"]:
        """Run one instruction edit through the loaded Kontext pipeline.

        Reached only after `_require_execution` and `applied()` admitted the
        edit: the gate (`instruction_edit_qualified`) and the measured envelope
        (`instruction_edit_refusal`), then the source's aspect. Every refusal comes before the call
        except the result's own checks. The source is reproved from the
        gallery, its proof and pixels read through one open handle
        (`instruction_edit_admission.load_bound_source`). The offload hooks
        are handed back and the prepared source closed on every exit,
        Cancelled and a decode failure included.
        """
        import torch

        from ..instruction_edit import KONTEXT_V1, StoredInstructionEdit
        from ..instruction_edit_admission import load_bound_source

        if type(pipe).__name__ != KONTEXT_V1.pipeline_class:
            raise ValueError(
                f"An instruction edit needs {KONTEXT_V1.pipeline_class}; "
                f"the loaded pipeline is {type(pipe).__name__}."
            )
        if request.num_images != 1 or request.runs != 1 or len(generator) != 1:
            raise ValueError("an instruction edit runs one image per call; batch and Repeat are unavailable")
        missing = sorted(_EDIT_PARAMS - self._call_params)
        if missing:
            raise RuntimeError(
                f"{type(pipe).__name__}.__call__ takes no {', '.join(missing)}; "
                "an instruction edit never drops a parameter of its recipe."
            )
        edit = request.edit
        if not isinstance(edit, StoredInstructionEdit):
            raise ValueError("Bind and verify the instruction-edit source before running it.")
        _, resolved, image = load_bound_source(edit)
        images: list[Image] = []
        try:
            if (request.width, request.height) != resolved.output_size:
                raise ValueError(
                    f"This instruction-edit source requires {resolved.width}x{resolved.height}; "
                    f"the request asks for {request.width}x{request.height}."
                )
            kwargs: dict[str, Any] = {
                "image": image,
                "prompt": request.prompt,
                "num_inference_steps": request.steps,
                "guidance_scale": request.guidance_scale,
                "generator": generator,
                "callback_on_step_end": step_end,
                **resolved.pipeline_kwargs(),
            }
            if frozenset(kwargs) != _EDIT_PARAMS:
                raise RuntimeError("the instruction-edit call does not match its recipe's parameters")
            if should_cancel is not None and should_cancel():
                raise Cancelled
            try:
                # no_grad, never inference_mode (see the text-to-image call).
                # kontext-v1 has no Mu: the scheduler keeps the pipeline's own.
                with torch.no_grad(), schedule.forced_mu(pipe, None):
                    if disposal is None:
                        images = list(self._invoke_pipeline(pipe, kwargs).images)
                    else:
                        images = list(self._invoke_pipeline(pipe, kwargs, disposal=disposal).images)
            finally:
                # The pipeline frees its hooks at the end of a finished call,
                # but a Cancelled or failed one never gets there.
                free_hooks = getattr(pipe, "maybe_free_model_hooks", None)
                if callable(free_hooks):
                    free_hooks()
                free_hooks = None
                kwargs.clear()
        finally:
            image.close()
        if len(images) != 1 or getattr(images[0], "size", None) != resolved.output_size:
            raise RuntimeError(
                f"An instruction edit must return one {resolved.width}x{resolved.height} image; "
                f"{type(pipe).__name__} returned {len(images)}."
            )
        return images

    def _generate_spatial_image(
        self, pipe: Any, request: "GenerateRequest", kwargs: dict[str, Any], should_cancel: CancelFn | None,
    ) -> list["Image"]:
        from ..controlnet_contract import ControlNetSpec
        from ..spatial_conditioning import RegionalPrompts

        spec = request.spatial_conditioning
        if isinstance(spec, ControlNetSpec):
            from . import controlnet_runner

            with controlnet_runner.prepared(self, pipe, request, should_cancel) as (runner, guide):
                return list(self._invoke_pipeline(
                    runner, {**kwargs, "image": guide, "controlnet_conditioning_scale": spec.strength},
                ).images)

        from . import regional_prompts

        assert isinstance(spec, RegionalPrompts), "spatial generator validated the request"
        reason = self.regional_prompts_refusal(current_settings(settings))
        if reason is not None:
            raise ValueError(reason)
        with regional_prompts.prepared(pipe, spec, should_cancel):
            return list(self._invoke_pipeline(pipe, kwargs).images)

    def _refine(
        self,
        pipe: Any,
        runner: Any,
        kwargs: dict[str, Any],
        generators: list[Any],
        batch: dict[str, int],
        should_cancel: CancelFn | None,
    ) -> list["Image"]:
        """Run a refine cell: one image-to-image call per image of the batch.

        One call each, with that image's own generator, because the batch
        path does not keep the per-image seed: before the noise is drawn the
        source goes through the VAE, whose encoding is *sampled*, and
        `FluxImg2ImgPipeline` draws that sample for the whole batch from the
        first generator alone. Image *i* of a batch would then differ from a
        solo run of its recorded seed, which is the one thing a recorded seed
        is for. A single call draws the sample and then the noise from one
        generator, on every pipeline, so the two cannot disagree. The cost is
        a text-encoder pass and a VAE encode per image rather than per batch.

        The sibling never had `enable_model_cpu_offload` called on it - the
        hooks are the modules' own, placed through the loaded pipeline - so
        its end-of-call `maybe_free_model_hooks` does nothing and the last
        component used stays on the card. The loaded pipeline's puts
        everything back, after a cancel or a failure too.
        """
        images: list[Image] = []
        per_call_cleanup = refine_qualification.applies(current_model_id(settings))
        free_hooks = getattr(pipe, "maybe_free_model_hooks", None)
        try:
            for index, generator in enumerate(generators):
                if index and should_cancel is not None and should_cancel():
                    raise Cancelled
                batch["index"] = index
                try:
                    if per_call_cleanup:
                        reason = self.refine_refusal(current_settings(settings))
                        if reason is not None:
                            raise ValueError(reason)
                    result = self._invoke_pipeline(runner, {**kwargs, "num_images_per_prompt": 1, "generator": generator})
                    if per_call_cleanup:
                        reason = self.refine_refusal(current_settings(settings))
                        if reason is not None:
                            raise ValueError(reason)
                finally:
                    # The measured Anima sequence releases the loaded owner
                    # after every one-image call, including cancellation.
                    if per_call_cleanup and callable(free_hooks):
                        free_hooks()
                images.extend(result.images)
        finally:
            if not per_call_cleanup and callable(free_hooks):
                free_hooks()
        return images

    def _preview(
        self, pipe: Any, latents: Any, request: "GenerateRequest", step: int,
        size: tuple[int, int] | None = None,
    ) -> bytes | None:
        """A JPEG of the first image so far, or None when this pipeline cannot show one.

        Keyed on the VAE, since the latent-to-RGB map is the VAE's; unpacked
        through the pipeline's own helper, since the packing is the pipeline's.
        A pipeline with no fitted map or no unpacker is not an error, and says
        so once at DEBUG by switching the preview off through the caller.
        """
        if latents is None:
            raise RuntimeError("the pipeline hands the callback no latents")
        factors = latent_preview.factors_for(getattr(pipe, "vae", None))
        if factors is None:
            raise RuntimeError(f"no latent-to-RGB map for {type(getattr(pipe, 'vae', None)).__name__}")
        # At the size the latents are: a cropped inpaint's working size.
        width, height = size if size is not None else request.denoise_size()
        latent = latent_preview.unpack(pipe, latents, height, width)
        if latent is None:
            raise RuntimeError(f"{type(pipe).__name__} has no _unpack_latents")
        # The latents are at the sigma of the step just taken; the terminal 0 is
        # the last entry, so index step + 1 is always in range. A refine pass
        # starts part of the way down the schedule, at the index its pipeline
        # set on the scheduler; a text-to-image call starts at 0 or sets none.
        try:
            begin = getattr(pipe.scheduler, "begin_index", None) or 0
            sigma = float(pipe.scheduler.sigmas[begin + step + 1])
        except Exception as exc:  # a scheduler without sigmas: draw it plain
            log.debug("preview sigma lookup failed: %s", exc)
            sigma = 0.0
        # SDXL's Euler sigmas are not flow matching's: put the latent in the
        # flow form `render` reads (a flow scheduler's passes unchanged).
        latent, sigma = latent_preview.flow_view(getattr(pipe, "scheduler", None), latent, sigma)
        return latent_preview.render(latent, factors, sigma)

    # ----------------------------------------------------------------- status

    def cfg_threshold(self) -> float | None:
        """Guidance scale above which a negative prompt does anything.

        FLUX.1 bakes `guidance_scale` into the model and only runs an uncond pass
        when `true_cfg_scale > 1`; Krea 2 takes a negative prompt and guides from
        0 up; a pipeline with neither parameter - FLUX.2 klein - has the classic
        `guidance_scale > 1` gate (and, distilled, warns above it). None until a
        pipeline is loaded, since the parameter list is the only honest answer.
        """
        if self._pipe is None:
            return None
        if "true_cfg_scale" in self._call_params:
            return 1.0
        if "negative_prompt" in self._call_params and type(self._pipe).__name__.startswith(
            _GUIDES_FROM_ZERO
        ):
            return 0.0
        return 1.0

    def describe(self) -> dict[str, Any]:
        selected = current_settings(settings)
        refine_reason = self.refine_refusal(selected)
        info: dict[str, Any] = {
            "model_id": selected.model_id,
            "quantization": selected.quantization,
            "offload": selected.offload,
            "execution_diagnostics": self.execution_diagnostics(),
            "cfg_threshold": self.cfg_threshold(),
            "mu_supported": self._mu_supported(self._pipe) if self._pipe is not None else None,
            # None until loaded, like the threshold: the parameter list is the answer.
            "negative_prompt_supported": (
                "negative_prompt" in self._call_params if self._pipe is not None else None
            ),
            "true_cfg_supported": self._true_cfg_supported() if self._pipe is not None else None,
            "reference_supported": (
                self._reference_supported() if self._pipe is not None else None
            ),
            # The pipeline's class is the answer here: whether diffusers
            # ships an image-to-image sibling for it.
            "refine_supported": (self._refine_supported() if self._pipe is not None
                                 else False if refine_reason is not None else None),
            "refine_reason": refine_reason,
            # The inpaint class and the profile's decision together.
            "inpaint_supported": self._inpaint_supported() if self._pipe is not None else None,
            # And where its Strength box can start: the class's own default.
            "inpaint_strength": self.inpaint_strength(),
            # Never None: peft and the quantization mode decide this one, and
            # both are known before a single weight is downloaded.
            "lora_supported": self.lora_supported(),
        }
        # The one gate, never a profile or a setting. Open on this backend;
        # the envelope below still holds every loader the card never measured.
        qualified = self.instruction_edit_qualified() is True
        # The gate, the exact id (as bind_request compares the recipe's
        # identity) and the measured loader envelope, in that order.
        reason = self.instruction_edit_refusal(selected)
        info["instruction_edit_supported"] = reason is None
        info["instruction_edit_reason"] = reason
        if not defaults_for(selected.model_id)["text_to_image_supported"]:
            from ..instruction_edit import text_to_image_refusal

            # The gate's words, not the profile's pointer at a held editor.
            info["text_to_image_reason"] = text_to_image_refusal(
                selected.model_id, qualified=qualified, loader=self.instruction_edit_loader(selected),
            )
        try:
            # The card the weights are on, not GPU 0: with offload the
            # components live on `AURADREAM_DEVICE` between moves, and a status
            # line reporting another card's memory hides a dropped setting.
            index = self._peak_device()
            if index is not None:
                import torch

                free, total = torch.cuda.mem_get_info(index)
                info["device_name"] = torch.cuda.get_device_name(index)
                info["vram_total_mb"] = total // (1024 * 1024)
                info["vram_used_mb"] = (total - free) // (1024 * 1024)
        except Exception as exc:  # status must never raise
            log.debug("device status lookup failed: %s", exc)
        return info

