"""Loading, pipeline-invocation, execution-policy and prompt-expansion mixin
for `DiffusersBackend` (`backend/backends/diffusers_backend.py`).

Globals and submodules that tests may patch on `diffusers_backend` are
looked up through `_db()` at call time.
"""
from __future__ import annotations

import inspect
import threading
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from .. import tiled_refine_contract
from ..execution import (
    CompilerMetadata,
    ExecutionSpec,
    canonical_execution,
)
from ..instruction_edit import KONTEXT_V1
from ..model_defaults import defaults_for
from .base import CancelFn, Cancelled, ExecutionDiagnosticsReader
from .pipeline_ownership import _CacheDisposal, _CallDisposal, _PipelineCandidate

if TYPE_CHECKING:
    from ..schemas import GenerateRequest
    from .. import compiler_cache
    from . import attention_selection, fbc_cache, regional_compile
    from .diffusers_backend import DiffusersBackend
    from .regional_compile import RegionalRegistration

def _db():
    from . import diffusers_backend

    return diffusers_backend


__all__ = ["_DiffusersLoadingMixin"]


class _DiffusersLoadingMixin:
    """Loading, invocation and prompt-expansion methods of `DiffusersBackend`."""

    if TYPE_CHECKING:
        _pipe: Any
        _lock: threading.Lock
        _call_params: set[str]
        _regional_registration: RegionalRegistration | None
        _regional_load_serial: int
        _attention_selection: attention_selection.AttentionSelection | None
        _cache_owner: fbc_cache.FirstBlockCacheOwner | None
        _cache_disposal: _CacheDisposal | None
        _pending_cache_disposal: _CacheDisposal | None
        _loaded_execution: ExecutionSpec | None
        _tiled_refine_candidate: Any
        _lora: tuple[str, float] | None
        _peak: tuple[int, int] | None
        _mask_crop: Any
        _denoiser_cache: tuple[str, Any] | None
        _denoiser_model_id: str | None
        _refine_class: tuple[type, type | None] | None
        _refine_pipe: Any
        _refine_params: set[str]
        _inpaint_class: tuple[type, type | None] | None
        _inpaint_pipe: Any
        _inpaint_params: set[str]
        _console_progress: bool

        def _apply_console_progress(self, pipe: Any) -> None: ...
        def is_ready(self) -> bool: ...
        def refine_host(self, *args: Any, **kwargs: Any) -> Any: ...
        def instruction_edit_loader(self, *args: Any, **kwargs: Any) -> Any: ...
        def instruction_edit_refusal(self, *args: Any, **kwargs: Any) -> str | None: ...
        def _tiled_refine_owner_refusal(self, *args: Any, **kwargs: Any) -> str | None: ...
        @staticmethod
        def _release() -> None: ...

    # ---------------------------------------------------------------- loading

    def _tiled_refine_loader_refusal(self, selected: Any, *, check_card: bool = True) -> str | None:
        recipe = tiled_refine_contract
        if not recipe.selection_matches(selected):
            return recipe.LOADER_REQUIRED
        if not recipe.host_matches(self.refine_host(), check_card=check_card):
            return recipe.LOADER_REQUIRED
        return None

    def _require_tiled_refine_loader(self, *, check_card: bool = True) -> None:
        reason = self._tiled_refine_loader_refusal(_db().current_settings(_db().settings), check_card=check_card)
        if reason is not None:
            raise ValueError(reason)

    def tiled_refine_refusal(self, selected: Any, *, check_hardware: bool = True) -> str | None:
        reason = self._tiled_refine_loader_refusal(selected, check_card=check_hardware)
        if reason is not None or self._pipe is None:
            return reason
        return self._tiled_refine_owner_refusal(self._pipe)

    def regional_prompts_refusal(self, selected: Any, *, check_hardware: bool = True) -> str | None:
        from ..spatial_conditioning import REGIONAL_LOADER_REQUIRED

        if self._tiled_refine_loader_refusal(selected, check_card=check_hardware) is not None:
            return REGIONAL_LOADER_REQUIRED
        if self._pipe is not None and self._tiled_refine_owner_refusal(self._pipe) is not None:
            return REGIONAL_LOADER_REQUIRED
        return None

    def controlnet_qualified(self, mode: str) -> bool:
        from ..controlnet_admission import QUALIFIED_MODES

        return mode in QUALIFIED_MODES

    def controlnet_owner_refusal(self) -> str | None:
        pipe = self._pipe
        if pipe is not None and pipe is not self._tiled_refine_candidate:
            return "Reload the pinned Animagine XL 4.0 checkpoint before using ControlNet."
        return None

    def _load_tiled_refine_candidate(self) -> None:
        """Load the pinned local candidate through the ordinary loader transaction."""
        self._require_tiled_refine_loader(check_card=False)
        _db().card_facts.probe(_db().current_settings(_db().settings).device)
        self._require_tiled_refine_loader()
        self._load_prepared(None, tiled_refine_snapshot=self._resolve_tiled_refine_snapshot(local_files_only=True))

    @staticmethod
    def _resolve_public_tiled_refine_snapshot() -> str:
        """Reuse a complete pin locally or fetch its configs before its weights."""
        from huggingface_hub import snapshot_download
        from huggingface_hub.constants import HF_HUB_CACHE

        recipe = tiled_refine_contract
        local = Path(HF_HUB_CACHE) / f"models--{recipe.MODEL_ID.replace('/', '--')}" / "snapshots" / recipe.REVISION
        if all((local / name).is_file() for name in _db()._TILED_RECIPE_FILES):
            return str(local)
        config = snapshot_download(recipe.MODEL_ID, revision=recipe.REVISION, allow_patterns=list(_db()._TILED_CONFIG_FILES))
        if not _db()._is_tiled_refine_snapshot(config) or _db().loading.unused_components(config)[0] != _db()._TILE_BASE_CLASS:
            raise ValueError("Tiled Refine needs the exact pinned Animagine SDXL configuration.")
        return snapshot_download(recipe.MODEL_ID, revision=recipe.REVISION, allow_patterns=list(_db()._TILED_RECIPE_FILES))

    @staticmethod
    def _resolve_tiled_refine_snapshot(*, local_files_only: bool) -> str:
        from huggingface_hub import snapshot_download

        recipe = tiled_refine_contract
        # The pinned repo also publishes monolithic weights. A complete
        # Diffusers cache needs only this pipeline and its component trees.
        return snapshot_download(
            recipe.MODEL_ID, revision=recipe.REVISION, local_files_only=local_files_only,
            allow_patterns=[
                "model_index.json", "scheduler/*", "text_encoder/*", "text_encoder_2/*",
                "tokenizer/*", "tokenizer_2/*", "unet/*", "vae/*",
            ],
        )

    def _load_prepared(self, execution: ExecutionSpec | None, *, tiled_refine_snapshot: str | None = None) -> None:
        """Private preparation path, also used by every ordinary eager load.

        A supplied recipe prepares ownership only; public generation continues
        to refuse every nonempty request and loaded execution specification.
        """
        from ..instruction_edit import require_model_available

        selected = _db().current_settings(_db().settings)
        require_model_available(
            selected.model_id, qualified=cast("DiffusersBackend", self).instruction_edit_qualified(),
            loader=self.instruction_edit_loader(selected),
        )
        execution = canonical_execution(execution)
        if execution is not None:
            _db().attention_selection.require_native_environment()
        # The candidate exits after the backend/weights locks, including a
        # failed placement or late preparation. Publication disowns it once.
        with _db()._PipelineCandidate(self._release, execution=execution) as candidate, self._lock, ExitStack() as held:
            if self._pending_cache_disposal is not None:
                raise RuntimeError("finish the pending cache disposal before loading")
            if self._pipe is not None:
                if tiled_refine_snapshot is not None and self._tiled_refine_candidate is not self._pipe:
                    raise RuntimeError("Unload the current pipeline before loading the private Tiled Refine candidate.")
                if canonical_execution(self._loaded_execution) != execution:
                    raise RuntimeError("unload the current pipeline before preparing another execution recipe")
                if execution is not None and execution.compilation is not None:
                    self._require_compiler_cache()
                if execution is not None:
                    _db().attention_selection.require_native_dispatch()
                return
            selected = _db().current_settings(_db().settings)
            checkpoint_id = selected.model_id
            if tiled_refine_snapshot is not None:
                self._require_tiled_refine_loader()
                if execution is not None or not _db()._is_tiled_refine_snapshot(tiled_refine_snapshot):
                    raise ValueError("Private Tiled Refine needs the exact pinned Animagine snapshot.")
            # The pinned editor: the exact Kontext id, this instance's literal
            # True and the measured envelope, Eager only. Every other editor
            # class or id keeps the holds below.
            editor = execution is None and self.instruction_edit_refusal(selected) is None
            if execution is not None:
                if _db().ATTENTION_ENVIRONMENT_WARNING is not None:
                    raise ValueError("Private execution preparation requires native attention without a nonnative external override.")
                check = (_db().cache_candidate_reason if execution.step_cache is not None else
                         _db().attention_candidate_reason if execution.attention_backend is not None else _db().regional_candidate_reason)
                facts = _db().compiler_metadata()
                reason = check(
                    execution, facts, model_id=checkpoint_id,
                    quantization=selected.quantization, offload=selected.offload, device=selected.device,
                )
                if reason is not None:
                    raise ValueError(reason)
                if execution.compilation is not None:
                    self._require_compiler_cache(facts)
                _db().attention_selection.require_native_dispatch()
            # No meta-device build beside the load (`loading.weights_loading`):
            # the adapter fit's patches every module's parameters process-wide.
            # The conversions below run inside the hold.
            held.enter_context(_db().loading.weights_loading())
            import torch
            from diffusers.pipelines.pipeline_utils import DiffusionPipeline

            # Offload resolves its own accelerator inside diffusers, so it needs
            # CUDA whatever AURADREAM_DEVICE says; the check has to see both, or
            # `AURADREAM_DEVICE=cpu` sailed past it and died after the download in
            # `enable_model_cpu_offload` with a message naming neither variable.
            needs_cuda = (
                selected.offload != "none" or torch.device(selected.device).type == "cuda"
            )
            if needs_cuda and not torch.cuda.is_available():
                raise RuntimeError(_db().cuda_unavailable_message(torch))

            # DiffusionPipeline resolves the concrete class from model_index.json,
            # so this works for Krea2Pipeline, FluxPipeline, and anything else.
            _db().log.info("loading %s (quant=%s)", checkpoint_id, selected.quantization)
            # Single-file catalogue entries are converted once on CPU. Keep
            # the official id in _db().settings, status and saved reproduction data.
            source_id = _db().anima_loading.resolve_model(checkpoint_id, selected.quantization)
            source_id = _db().netayume_loading.resolve_model(source_id, selected.quantization)
            source_id = _db().newbie_loading.resolve_model(source_id, selected.quantization)
            source_id = _db().single_file.resolve_model(source_id, selected.quantization)
            source_id = _db().z_anime_loading.resolve_model(source_id, selected.quantization)
            source_id = _db().moss_loading.resolve_model(source_id, selected.quantization)
            model_id = tiled_refine_snapshot or _db().loading.resolve_model(source_id, quantization=selected.quantization)
            load_settings = replace(selected, model_id=model_id)
            kwargs: dict[str, Any] = {"dtype": torch.bfloat16}
            if tiled_refine_snapshot is not None:
                kwargs["use_safetensors"] = True
            quant = _db().loading.quantization_config(load_settings)
            if quant is not None:
                kwargs["quantization_config"] = quant
            if not editor:
                # The pinned editor's identity is its configs pass's pin, not
                # an unpinned index read at the Hub's head.
                _db().loading.require_custom_pipeline_class(checkpoint_id)
            # What the pipeline lists but this backend never runs stays on the
            # Hub: `pe=None` is how diffusers is told, and the concrete class
            # prunes the folder from the download as well as from the load -
            # the base class, resolving the same name from the same index,
            # would download and load it (see loading.UNUSED_COMPONENTS).
            loader: Any = DiffusionPipeline
            if _db().anima_loading.matches(checkpoint_id):
                loader = _db().anima_loading.pipeline_class(checkpoint_id)
            elif checkpoint_id.lower() == _db().newbie_loading.MODEL_ID.lower():
                from .newbie_pipeline import NewbiePipeline

                loader = NewbiePipeline
            elif _db().moss_loading.matches(checkpoint_id):
                from .moss_pipeline import MossYumePipeline

                loader = MossYumePipeline
            elif _db().flux3_loading.matches(checkpoint_id):
                # No model_index.json: the app's pipeline loads each folder.
                loader = _db().flux3_loading.pipeline_class(checkpoint_id)
            elif editor:
                # The explicit class stage 3 loaded, never one resolved again.
                import diffusers

                loader = getattr(diffusers, KONTEXT_V1.pipeline_class)
            class_name, unused = _db().loading.unused_components(model_id)
            if tiled_refine_snapshot is not None and class_name != _db()._TILE_BASE_CLASS:
                raise ValueError("The private Tiled Refine snapshot needs the exact SDXL base pipeline class.")
            if class_name in _db().loading.INSTRUCTION_EDITOR_CLASSES and not (
                editor and class_name == KONTEXT_V1.pipeline_class
            ):
                from ..instruction_edit import editor_class_refusal

                raise ValueError(editor_class_refusal(class_name))
            if unused:
                import diffusers

                assert class_name is not None, "excluded components require their concrete pipeline class"
                loader = getattr(diffusers, class_name, None) or DiffusionPipeline
                _db().log.info("leaving out %s via %s", ", ".join(sorted(unused)), loader.__name__)
                kwargs.update(unused)

            # Pinned repos download only their component tree, after the
            # quantizer checks above have had a chance to refuse the pairing.
            model_id = tiled_refine_snapshot or _db().loading.resolve_model(source_id, weights=True)
            # An override can already own loaded weights before a complete
            # pipeline exists. Keep those references in the transaction too.
            candidate.related = tuple(_db().loading.component_overrides(checkpoint_id, quant, resolved_model_id=model_id).items())
            kwargs.update(candidate.related)
            try:
                with _db().loading.checkpoint_files_released(quant is not None):
                    candidate.pipe = loader.from_pretrained(model_id, **kwargs)
            finally:
                # Also covers a failure entering the shard-release context.
                # The candidate owns overrides, not a retained load frame.
                kwargs.clear()
            _db().log.info("resolved pipeline class: %s", type(candidate.pipe).__name__)
            if tiled_refine_snapshot is not None:
                if type(candidate.pipe).__name__ != _db()._TILE_BASE_CLASS or not _db()._is_tiled_refine_snapshot(
                    getattr(getattr(candidate.pipe, "config", None), "_name_or_path", None)
                ):
                    raise ValueError("The private Tiled Refine load did not retain the pinned SDXL owner.")

            _db().loading.place_pipeline(candidate.pipe, selected)

            # VAE decode at 2K is the other memory spike; slice and tile it. Most
            # pipelines expose the switches themselves; FLUX.2 klein's does not,
            # but its VAE has them, so fall through to the component.
            for opt, on_vae in (("enable_vae_slicing", "enable_slicing"), ("enable_vae_tiling", "enable_tiling")):
                try:
                    fn = getattr(candidate.pipe, opt, None) or getattr(getattr(candidate.pipe, "vae", None), on_vae, None)
                    if callable(fn):
                        try:
                            fn()
                        except Exception:  # purely opportunistic
                            _db().log.debug("%s unavailable", opt)
                finally:
                    fn = None  # no bound-method reference in a failed load frame

            params = set(inspect.signature(candidate.pipe.__call__).parameters)
            if editor:
                # The candidate is released, unpublished, on any miss.
                refusal = _db()._pinned_editor_refusal(candidate.pipe, params)
                if refusal is not None:
                    raise RuntimeError(refusal)
            elif type(candidate.pipe).__name__ in _db().loading.INSTRUCTION_EDITOR_CLASSES:
                from ..instruction_edit import editor_class_refusal

                raise ValueError(editor_class_refusal(type(candidate.pipe).__name__))
            missing = sorted(_db()._REQUIRED_PARAMS - params)
            if missing:
                raise RuntimeError(
                    f"{type(candidate.pipe).__name__}.__call__ takes no {' or '.join(missing)}; this "
                    "backend needs the current diffusers callback and generator API, or "
                    "seeds would reproduce nothing and Cancel could never land."
                )
            self._apply_console_progress(candidate.pipe)
            _db().schedule.warn_about_post_processing(candidate.pipe)
            candidate.params = params
            if execution is not None:
                try:
                    if execution.step_cache is not None:
                        _db().fbc_cache.require_native_attention(getattr(candidate.pipe, "transformer", None))
                        candidate.disposal = _db()._CacheDisposal(self)
                        candidate.cache = _db().fbc_cache.FirstBlockCacheOwner(
                            getattr(candidate.pipe, "transformer", None), discard_shared=candidate.disposal.detach,
                        )
                        candidate.disposal.bind(candidate.cache)
                        candidate.cache.require(getattr(candidate.pipe, "transformer", None))
                    elif execution.attention_backend is not None:
                        candidate.attention = _db().attention_selection.configure_attention(
                            getattr(candidate.pipe, "transformer", None), execution.attention_backend,
                        )
                        if type(candidate.attention) is not _db().attention_selection.AttentionSelection:
                            raise RuntimeError("attention preparation did not return its owned selection")
                        candidate.attention.require(getattr(candidate.pipe, "transformer", None))
                    else:
                        _db().attention_selection.require_native_attention(getattr(candidate.pipe, "transformer", None))
                        candidate.registration = _db().regional_compile.register_regions(
                            getattr(candidate.pipe, "transformer", None), discard_on_failure=candidate.invalidate,
                        )
                        if type(candidate.registration) is not _db().regional_compile.RegionalRegistration:
                            raise RuntimeError("regional preparation did not return its owned registration")
                        candidate.registration.require(getattr(candidate.pipe, "transformer", None))
                except BaseException:
                    candidate.invalidate()
                    raise
            # Publication is last, after the weights hold has exited too.
            held.close()
            _db().log.info("model ready: %s", type(candidate.pipe).__name__)
            self._publish_candidate_locked(candidate)
            if tiled_refine_snapshot is not None:
                self._tiled_refine_candidate = self._pipe

    def _publish_candidate_locked(self, candidate: _PipelineCandidate) -> None:
        """Transfer a fully prepared candidate without replacing working weights."""
        if candidate._invalid:
            raise RuntimeError("cannot publish an invalidated pipeline candidate")
        if (self._pipe is not None or self._regional_registration is not None
                or self._attention_selection is not None or self._cache_owner is not None
                or self._cache_disposal is not None or self._pending_cache_disposal is not None
                or self._loaded_execution is not None):
            raise RuntimeError("cannot publish a pipeline over working weights")
        if candidate.pipe is None:
            raise RuntimeError("cannot publish an empty pipeline candidate")
        execution = canonical_execution(candidate.execution)
        regional = execution is not None and execution.compilation is not None
        if regional != (candidate.registration is not None):
            raise ValueError("a regional pipeline and its registration must transfer together")
        if regional:
            if type(candidate.registration) is not _db().regional_compile.RegionalRegistration:
                raise ValueError("the regional candidate has no valid owned registration")
            candidate.registration.require(getattr(candidate.pipe, "transformer", None))
            self._require_compiler_cache()
            _db().attention_selection.require_native_attention(getattr(candidate.pipe, "transformer", None))
        attended = execution is not None and execution.attention_backend is not None
        if attended != (candidate.attention is not None):
            raise ValueError("an attention pipeline and its selection must transfer together")
        if candidate.attention is not None:
            if type(candidate.attention) is not _db().attention_selection.AttentionSelection:
                raise ValueError("the attention candidate has no valid owned selection")
            candidate.attention.require(getattr(candidate.pipe, "transformer", None))
        cached = execution is not None and execution.step_cache is not None
        if cached != (candidate.cache is not None) or cached != (candidate.disposal is not None):
            raise ValueError("a cached pipeline, owner and disposal must transfer together")
        if candidate.cache is not None:
            if type(candidate.cache) is not _db().fbc_cache.FirstBlockCacheOwner or type(candidate.disposal) is not _CacheDisposal:
                raise ValueError("the cache candidate has no valid exclusive owned state")
            candidate.cache.require(getattr(candidate.pipe, "transformer", None))
            candidate.disposal.require(self, candidate.cache)
            _db().fbc_cache.require_native_attention(getattr(candidate.pipe, "transformer", None))
        params = set(candidate.params)
        if candidate.registration is not None:
            self._regional_load_serial += 1
            candidate.registration.diagnostics.publish(self._regional_load_serial)
        self._regional_registration = candidate.registration
        self._attention_selection = candidate.attention
        self._cache_owner, self._cache_disposal = candidate.cache, candidate.disposal
        self._loaded_execution = execution
        self._call_params = params
        self._pipe = candidate.pipe
        candidate.disown()

    def _detach_pipeline_locked(self) -> _PipelineCandidate:
        """Drop every shared-pipeline reference together; retain compatibility caches."""
        if type(self._regional_registration) is _db().regional_compile.RegionalRegistration:
            # Pure bounded state only: backend -> diagnostic lock, never the
            # reverse. Old readers retire before detached cleanup/new loads.
            self._regional_registration.retire_diagnostics()
        candidate = _db()._PipelineCandidate(
            self._release, pipe=self._pipe, params=self._call_params, registration=self._regional_registration,
            execution=self._loaded_execution, attention=self._attention_selection,
            cache=self._cache_owner, disposal=self._cache_disposal,
            related=tuple(pipe for pipe in (self._refine_pipe, self._inpaint_pipe) if pipe is not None),
        )
        self._clear_pipeline_locked()
        return candidate

    def _clear_pipeline_locked(self) -> None:
        """Drop owned references under the backend lock, without cleanup I/O."""
        self._pipe, self._call_params = None, set()
        self._regional_registration, self._loaded_execution = None, None
        self._tiled_refine_candidate = None
        self._attention_selection = None
        self._cache_owner, self._cache_disposal = None, None
        self._lora = None
        self._refine_pipe, self._refine_params = None, set()
        self._inpaint_pipe, self._inpaint_params = None, set()

    def _invoke_pipeline(self, runner: Any, kwargs: dict[str, Any], *, disposal: _CallDisposal | None = None) -> Any:
        try:
            if self._pending_cache_disposal is not None:
                raise RuntimeError("finish the pending cache disposal before another forward")
            if disposal is None and self._cache_disposal is not None:
                with _db()._CallDisposal(self) as call:
                    try:
                        return self._invoke_pipeline_prepared(runner, kwargs, call)
                    finally:
                        runner = None  # drop the direct-call alias before draining
            return self._invoke_pipeline_prepared(runner, kwargs, disposal)
        finally:
            runner = None  # supplied request scopes may detach during close

    def _require_compiler_cache(self, facts: CompilerMetadata | None = None) -> compiler_cache.CacheBinding:
        selected = _db().current_settings(_db().settings)
        return _db().compiler_cache.require_binding(selected.db_path, selected.outputs_dir, selected.bundles_dir,
                                              _db().compiler_metadata() if facts is None else facts, web=selected.web_dir)

    def _require_request_cache_candidate(
        self, execution: ExecutionSpec, *, num_images: int, lora: str | None = None,
        refine: int | None = None, mask: str | None = None, outpaint: bool = False,
        reference: bool = False, true_cfg: float | None = None,
    ) -> None:
        """Private structural refusal before adapter/input/hook preparation."""
        _db().attention_selection.require_native_environment()
        selected = _db().current_settings(_db().settings)
        # `then_refine` is a job-level spec (`ThenRefine`), never a
        # `GenerateRequest` field: each follow-up pass arrives as its own
        # request with `refine=<id>`, which `cache_candidate_reason` refuses.
        # Job-level `then_refine` + `step_cache` refusal belongs at job admission.
        reason = _db().cache_candidate_reason(
            execution, _db().compiler_metadata(), model_id=selected.model_id,
            quantization=selected.quantization, offload=selected.offload, device=selected.device,
            num_images=num_images, lora=lora, refine=refine, mask=mask, outpaint=outpaint,
            true_cfg=true_cfg, external_attention_backend="override" if _db().ATTENTION_ENVIRONMENT_WARNING else None,
        )
        if reason is not None:
            raise ValueError(reason)
        if reference:
            raise ValueError("The first request cache recipe needs direct generation without reference images.")

    @staticmethod
    def _note_if_failed(error: BaseException, label: str, check: Callable[[], object]) -> None:
        try:
            check()
        except BaseException as secondary:
            error.add_note(f"{label}: {type(secondary).__name__}: {secondary}")

    def _require_private_base_call(
        self,
        runner: Any,
        kwargs: dict[str, Any],
        *,
        override_message: str,
        base_call_message: str,
        check_owner: Callable[[], None] | None = None,
    ) -> None:
        if _db().ATTENTION_ENVIRONMENT_WARNING is not None:
            raise ValueError(override_message)
        if check_owner is not None:
            check_owner()
        if runner is not self._pipe or self._lora is not None or kwargs.get("num_images_per_prompt") != 1:
            raise ValueError(base_call_message)

    def _prepare_cached_call(
        self,
        runner: Any,
        kwargs: dict[str, Any],
        execution: ExecutionSpec,
        disposal: _CallDisposal | None,
        registration: Any,
        attention: Any,
        cache: Any,
    ) -> Any:
        if execution.step_cache != "fbc-005-v1" or execution.compilation is not None or execution.attention_backend is not None:
            raise ValueError("this private cache call supports only the initial cache recipe")
        self._require_private_base_call(
            runner,
            kwargs,
            override_message="Private cached execution refuses a nonnative external override.",
            base_call_message="the first cached call needs its base pipeline, no LoRA and one image",
        )
        if kwargs.get("true_cfg_scale") not in (None, 1.0):
            raise ValueError("the first cached call needs ordinary guidance without true CFG")
        if type(disposal) is not _CallDisposal:
            raise RuntimeError("the cached call needs an explicit disposal lifetime")
        if registration is not None or attention is not None:
            raise RuntimeError("the cached pipeline has another execution owner")
        if disposal.request_supplied:
            self._require_request_cache_candidate(
                execution, num_images=kwargs["num_images_per_prompt"],
                true_cfg=kwargs.get("true_cfg_scale"),
            )
            _db().fbc_cache.require_native_attention(getattr(runner, "transformer", None))
            cache = disposal.prepare_cache(runner)
        if type(cache) is not _db().fbc_cache.FirstBlockCacheOwner:
            raise RuntimeError("the cached pipeline has no valid exclusive owned cache")
        disposal.require(self, self._cache_disposal)
        assert self._cache_disposal is not None
        self._cache_disposal.require(self, cache)
        cache.require(getattr(runner, "transformer", None))
        _db().fbc_cache.require_native_attention(getattr(runner, "transformer", None))
        return cache

    def _require_attention_call(
        self,
        runner: Any,
        kwargs: dict[str, Any],
        execution: ExecutionSpec,
        registration: Any,
        attention: Any,
    ) -> Any:
        if execution.attention_backend != "cudnn-v1" or execution.compilation is not None or execution.step_cache is not None:
            raise ValueError("this private attention call supports only the initial attention recipe")

        def _check_owner() -> None:
            if registration is not None or type(attention) is not _db().attention_selection.AttentionSelection:
                raise RuntimeError("the attention pipeline has no valid exclusive owned selection")

        self._require_private_base_call(
            runner,
            kwargs,
            override_message="Private attention execution refuses a nonnative external override.",
            base_call_message="the first attention call needs its base pipeline, no LoRA and one image",
            check_owner=_check_owner,
        )
        attention.require(getattr(runner, "transformer", None))
        return attention

    def _require_regional_call(
        self,
        runner: Any,
        kwargs: dict[str, Any],
        execution: ExecutionSpec,
        registration: Any,
        attention: Any,
    ) -> Any:
        if (execution.compilation != "regional-v1" or execution.attention_backend is not None
                or execution.step_cache is not None):
            raise ValueError("this private call boundary supports only the initial regional recipe")

        def _check_owner() -> None:
            if type(registration) is not _db().regional_compile.RegionalRegistration:
                raise RuntimeError("the regional pipeline has no valid owned registration")
            if attention is not None:
                raise RuntimeError("the initial regional recipe cannot own an attention selection")

        self._require_private_base_call(
            runner,
            kwargs,
            override_message="Regional execution requires native attention without a nonnative external override.",
            base_call_message="the first regional call needs its base pipeline, no LoRA and one image",
            check_owner=_check_owner,
        )
        registration.require(getattr(runner, "transformer", None))
        self._require_compiler_cache()
        _db().attention_selection.require_native_attention(getattr(runner, "transformer", None))
        return registration

    def _invoke_pipeline_prepared(self, runner: Any, kwargs: dict[str, Any], disposal: _CallDisposal | None) -> Any:
        """One actual call boundary; eager calls never import compiler policy."""
        try:
            execution = (disposal.execution_for(self) if type(disposal) is _CallDisposal
                         else canonical_execution(self._loaded_execution))
            if type(disposal) is _CallDisposal and disposal.request_supplied and self._pipe is None:
                raise RuntimeError("load the base pipeline before a request-owned call")
            registration = self._regional_registration
            attention = self._attention_selection
            cache = self._cache_owner
            if execution is None:
                if registration is not None:
                    raise RuntimeError("an unrecorded regional registration cannot execute as Eager")
                if attention is not None:
                    raise RuntimeError("an unrecorded attention selection cannot execute as Eager")
                if cache is not None or self._cache_disposal is not None:
                    raise RuntimeError("an unrecorded cache owner cannot execute as Eager")
                return runner(**kwargs)
            if execution.step_cache is not None:
                cache = self._prepare_cached_call(
                    runner, kwargs, execution, disposal, registration, attention, cache,
                )
                try:
                    with cache.cached_call():
                        try:
                            result = runner(**kwargs)
                        except BaseException as error:
                            self._note_if_failed(
                                error,
                                "Native attention verification also failed",
                                lambda: _db().fbc_cache.require_native_attention(getattr(runner, "transformer", None)),
                            )
                            raise
                        _db().fbc_cache.require_native_attention(getattr(runner, "transformer", None))
                        return result
                finally:
                    runner = None
            if cache is not None or self._cache_disposal is not None:
                raise RuntimeError("the initial uncached recipe cannot own a cache")
            if execution.attention_backend is not None:
                attention = self._require_attention_call(runner, kwargs, execution, registration, attention)
                try:
                    result = runner(**kwargs)
                except BaseException as error:
                    self._note_if_failed(
                        error,
                        "Attention ownership verification also failed",
                        lambda: attention.require(getattr(runner, "transformer", None)),
                    )
                    raise
                attention.require(getattr(runner, "transformer", None))
                return result
            registration = self._require_regional_call(runner, kwargs, execution, registration, attention)
            diagnostics = registration.diagnostics
            token: object | None = None
            stage: regional_compile.FailureStage = "forward"
            policy = _db().regional_compile.strict_compiler_policy()
            # Policy entry is preflight: no attempted forward, still pending.
            policy.__enter__()
            try:
                token = diagnostics.begin_first_call()
                result = runner(**kwargs)
                stage = "verification"
                registration.require(getattr(runner, "transformer", None))
                _db().attention_selection.require_native_attention(getattr(runner, "transformer", None))
                self._require_compiler_cache()
            except BaseException as error:
                if stage == "forward":
                    def _verify_regional_attention() -> None:
                        registration.require(getattr(runner, "transformer", None))
                        _db().attention_selection.require_native_attention(getattr(runner, "transformer", None))

                    self._note_if_failed(
                        error,
                        "Regional Native attention verification also failed",
                        _verify_regional_attention,
                    )
                    self._note_if_failed(
                        error,
                        "Regional compiler cache verification also failed",
                        self._require_compiler_cache,
                    )
                # Ignore any unexpected suppression. Bare re-raise below keeps
                # the primary's identity, traceback and original cause chain.
                outcome = "cancelled" if isinstance(error, Cancelled) else "failed"
                self._note_if_failed(
                    error,
                    "Regional compiler policy cleanup also failed",
                    lambda err=error: policy.__exit__(type(err), err, err.__traceback__),
                )
                self._note_if_failed(
                    error,
                    "Regional diagnostic update also failed",
                    lambda: diagnostics.finish_first_call(token, outcome, failure_stage=stage),
                )
                raise
            try:
                policy.__exit__(None, None, None)
            except BaseException as error:
                outcome = "cancelled" if isinstance(error, Cancelled) else "failed"
                self._note_if_failed(
                    error,
                    "Regional diagnostic update also failed",
                    lambda: diagnostics.finish_first_call(token, outcome, failure_stage="policy_exit"),
                )
                raise
            diagnostics.finish_first_call(token, "returned")
            return result
        finally:
            runner = None  # include refusal/preparation exception frames

    def execution_diagnostics_reader(self) -> ExecutionDiagnosticsReader | None:
        """Bind only the weight-free state, never this backend/registration."""
        registration = self._regional_registration
        pipe = self._pipe
        if pipe is None or type(registration) is not _db().regional_compile.RegionalRegistration:
            return None
        try:
            registration.require(getattr(pipe, "transformer", None))
            execution = canonical_execution(self._loaded_execution)
        except (TypeError, ValueError, RuntimeError):
            return None
        if (execution is None or execution.compilation != "regional-v1"
                or execution.attention_backend is not None or execution.step_cache is not None):
            return None
        owner = registration.diagnostics
        if (type(owner) is not _db().regional_compile.RegionalDiagnosticOwner or owner.snapshot() is None
                or pipe is not self._pipe or registration is not self._regional_registration):
            return None
        return owner.snapshot

    def execution_diagnostics(self) -> regional_compile.RegionalDiagnostics | None:
        registration = self._regional_registration
        reader = self.execution_diagnostics_reader()
        value = None if reader is None else reader()
        # A same-checkpoint unload/reload need not change selection revision.
        # Never relabel a copied old snapshot as the replacement load's state.
        return value if registration is self._regional_registration else None

    def _require_execution(self, request: GenerateRequest) -> GenerateRequest:
        from ..instruction_edit import require_execution_available, require_model_available, text_to_image_refusal

        qualified = cast("DiffusersBackend", self).instruction_edit_qualified()
        if getattr(request, "edit", None) is not None:
            # validate_edit also refuses an edit's LoRA, references, refine,
            # mask, outpaint and upscaler.
            require_execution_available(request.validate_edit(), qualified=qualified)
        selected = _db().current_settings(_db().settings)
        loader = self.instruction_edit_loader(selected)
        require_model_available(selected.model_id, qualified=qualified, loader=loader)
        if getattr(request, "edit", None) is None and not defaults_for(selected.model_id)["text_to_image_supported"]:
            # Here as well as at submit (`submission.unusable_input`): the
            # command line, Mass refine and Then refine reach this call too.
            raise ValueError(text_to_image_refusal(selected.model_id, qualified=qualified is True, loader=loader))
        _db().require_default_execution(request.execution)
        _db().require_configured_loader_available(selected)
        # Private prepared state cannot make an ordinary Eager request run
        # compiled code, even if it bypassed the closed selection surface.
        _db().require_default_execution(self._loaded_execution)
        if self._pending_cache_disposal is not None:
            raise ValueError("Cached pipeline disposal is pending; wait for the call to finish.")
        if self._regional_registration is not None:
            raise ValueError("Regional execution is not available in this build; unload this pipeline.")
        if self._attention_selection is not None:
            raise ValueError("Attention execution is not available in this build; unload this pipeline.")
        if self._cache_owner is not None or self._cache_disposal is not None:
            raise ValueError("Cached execution is not available in this build; unload this pipeline.")
        request = request.with_execution(selected.loader_execution)
        _db().require_default_execution(request.execution)
        return request

    def _upsamples(self) -> bool:
        """Whether Expand is FLUX 3's prompt upsampler: the loaded pipeline's
        `upsample_prompt`, or before a load the id's."""
        pipe = self._pipe
        if pipe is None:
            return _db().flux3_loading.matches(_db().current_model_id(_db().settings))
        return callable(getattr(pipe, "upsample_prompt", None))

    def prompt_expansion_supported(self) -> bool:
        pipe = self._pipe
        if pipe is None:
            # Enough to expose the button before a load. Once loaded, the
            # method and call signature are the authoritative answer.
            return _db().loading.prompt_expander_by_id(_db().current_model_id(_db().settings))
        if self._upsamples():
            return True
        return callable(getattr(pipe, "_enhance_prompt_with_pe", None)) and "use_pe" in self._call_params

    def prompt_expansion_refusal(self) -> str | None:
        """FLUX 3's upsampler is held without offload (`flux3_upsampler.refusal`)."""
        if self.prompt_expansion_supported() and self._upsamples():
            return _db().flux3_upsampler.refusal(_db().current_settings(_db().settings))
        return None

    def prompt_expander_status(self) -> dict[str, Any] | None:
        """Whether the expander is registered on the live pipeline, and what a
        first Expand downloads where its weights are not on disk: ERNIE's 7.7
        GB rewriter or FLUX 3's 18.8 GB upsampler, which the page should name
        before the press that starts it. Only ERNIE's is translated after."""
        if not self.prompt_expansion_supported():
            return None
        pipe = self._pipe
        fetch = []
        if self._upsamples():
            loaded = pipe is not None and getattr(pipe, _db().flux3_upsampler.COMPONENT, None) is not None
            if not loaded and not _db().flux3_upsampler.cached():
                fetch.append((_db().flux3_upsampler.NAME, _db().flux3_upsampler.BYTES))
            return {"loaded": loaded, "fetch": fetch, "name": _db().flux3_upsampler.NAME, "translate": False}
        loaded = pipe is not None and getattr(pipe, "pe", None) is not None
        if not loaded and not _db().loading.prompt_expander_cached(_db().current_model_id(_db().settings)):
            fetch.append(("ERNIE's prompt rewriter", _db().loading.PROMPT_EXPANDER_BYTES))
        return {"loaded": loaded, "fetch": fetch, "name": "ERNIE's prompt rewriter", "translate": True}

    @staticmethod
    def _register_and_place(pipe: Any, components: dict[str, Any], current: Any) -> None:
        previous_internal = dict(getattr(pipe, "_internal_dict", {}) or {})
        previous_attrs = {name: (hasattr(pipe, name), getattr(pipe, name, None)) for name in components}
        pipe.register_modules(**components)
        try:
            _db().loading.place_pipeline(pipe, current)
        except BaseException:
            if hasattr(pipe, "_internal_dict"):
                internal = pipe._internal_dict
                if type(internal) is dict:
                    internal.clear()
                    internal.update(previous_internal)
                else:
                    pipe._internal_dict = type(internal)(previous_internal)
            for name, (existed, old_value) in previous_attrs.items():
                if existed:
                    setattr(pipe, name, old_value)
                elif hasattr(pipe, name):
                    delattr(pipe, name)
            try:
                _db().loading.place_pipeline(pipe, current)
            except Exception:
                _db().log.warning("could not restore pipeline placement after helper registration failed", exc_info=True)
            raise

    def expand_prompt(
        self, prompt: str, width: int, height: int, should_cancel: CancelFn | None = None,
    ) -> str:
        """Run ERNIE's rewriter once and return the text the image will record."""
        def check() -> None:
            if should_cancel is not None and should_cancel():
                raise Cancelled("prompt expansion stopped")

        with self._lock:
            check()
            pipe = self._pipe
            if pipe is None:
                raise RuntimeError("the image model is not loaded")
            if self._upsamples():
                return self._upsample(pipe, prompt, check, should_cancel)
            enhance = getattr(pipe, "_enhance_prompt_with_pe", None)
            if not callable(enhance) or "use_pe" not in self._call_params:
                raise RuntimeError(f"{type(pipe).__name__} has no prompt expander")
            if getattr(pipe, "pe", None) is None or getattr(pipe, "pe_tokenizer", None) is None:
                components = _db().loading.prompt_expander_components(_db().current_model_id(_db().settings))
                # The synchronous download/load may finish into the cache;
                # an abandoned request must not start the GPU rewrite after it.
                check()
                # The offload chain was built while PE was absent. Rebuild it
                # so invoking pe.generate moves that model to the chosen card
                # and back just like the image pipeline's other components.
                self._register_and_place(pipe, components, _db().current_settings(_db().settings))
            try:
                check()
                expanded = enhance(prompt, pipe._execution_device, width=width, height=height)
            finally:
                free_hooks = getattr(pipe, "maybe_free_model_hooks", None)
                if callable(free_hooks):
                    free_hooks()
            check()
            return str(expanded).strip()

    def _upsample(self, pipe: Any, prompt: str, check: Callable[[], None], should_cancel: CancelFn | None) -> str:
        """FLUX 3's upsampler once, under `expand_prompt`'s lock: loaded and
        joined to the offload chain on first use, as ERNIE's rewriter is.
        Its caption is the prompt written into the box; no size is sent,
        as BFL's own `flux3/pup.py` sends none."""
        current = _db().current_settings(_db().settings)
        refusal = _db().flux3_upsampler.refusal(current)
        if refusal is not None:
            raise RuntimeError(refusal)
        if getattr(pipe, _db().flux3_upsampler.COMPONENT, None) is None:
            components = _db().flux3_upsampler.load(current, should_cancel)
            # The synchronous download/load may finish into the cache;
            # an abandoned request must not start the GPU work after it.
            check()
            # Rebuilt so the upsampler is the offload chain's first model:
            # moved to the card for its own call and off it after.
            self._register_and_place(pipe, components, current)
        try:
            check()
            expanded = pipe.upsample_prompt(prompt, should_cancel)
        finally:
            free_hooks = getattr(pipe, "maybe_free_model_hooks", None)
            if callable(free_hooks):
                free_hooks()
        check()
        return str(expanded).strip()

