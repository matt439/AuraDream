"""Synthetic diffusers pipeline and attention-selection fixtures (no GPU or tensors)."""
from __future__ import annotations

import contextlib
import gc
import sys
import weakref
from contextlib import contextmanager
from dataclasses import replace
from types import ModuleType, SimpleNamespace

import pytest

from backend.backends import attention_selection as selection
from backend.backends import diffusers_backend as module


@pytest.fixture
def synthetic_loader(monkeypatch):
    # The loader fixture owns fake frameworks, not a process dispatcher. Policy
    # tests restore the actual guard explicitly when testing that boundary.
    monkeypatch.setattr(module.attention_selection, "require_native_environment", lambda: None)
    monkeypatch.setattr(module.attention_selection, "require_native_dispatch", lambda: None)
    backend = module.DiffusersBackend()
    events = []
    control = SimpleNamespace(stage=None, error=RuntimeError("synthetic preparation failed"),
                              release_error=None, releases=0, pipe_ref=None, component_ref=None,
                              collect_at_release=False, overrides=False)
    selected = replace(module.settings, model_id="black-forest-labs/FLUX.1-Krea-dev",
                       device="cpu", offload="none", quantization="fp8")
    monkeypatch.setattr(module, "current_settings", lambda startup: selected)

    def stage(name):
        events.append(name)
        assert backend._pipe is None and backend._call_params == set()
        if control.stage == name:
            raise control.error

    @contextmanager
    def weights():
        stage("weights-enter")
        try:
            yield
        finally:
            stage("weights-exit")

    @contextmanager
    def shards(enabled):
        assert enabled is True
        stage("shards-enter")
        try:
            yield
        finally:
            stage("shards-exit")

    class Pipeline:
        def __call__(self, generator=None, callback_on_step_end=None):
            raise AssertionError("a synthetic ownership test invoked generation")

        def enable_vae_slicing(self):
            stage("slice")

        def enable_vae_tiling(self):
            stage("tile")

        def set_progress_bar_config(self, **kwargs):
            assert kwargs == {"disable": False}
            stage("console")

    class MissingCallback:
        def __call__(self, generator=None):
            raise AssertionError("an invalid synthetic pipeline was invoked")

    class Component:
        pass

    class Loader:
        @staticmethod
        def from_pretrained(model_id, **kwargs):
            assert model_id == selected.model_id
            assert kwargs["dtype"] is fake_torch.bfloat16
            assert kwargs["quantization_config"] is quant
            # Clear an injected override before the deliberate failure: this
            # stub must not retain it in its own exception frame.
            kwargs.clear()
            stage("pretrained")
            pipe = MissingCallback() if control.stage == "signature" else Pipeline()
            control.pipe_ref = weakref.ref(pipe)
            return pipe

    def overrides(*args, **kwargs):
        stage("overrides")
        if not control.overrides:
            return {}
        component = Component()
        control.component_ref = weakref.ref(component)
        return {"text_encoder": component}

    def release():
        assert not backend._lock.locked(), "release must run outside the backend lock"
        assert backend._pipe is None and backend._regional_registration is None
        assert backend._refine_pipe is None and backend._inpaint_pipe is None
        control.releases += 1
        events.append("release")
        if control.collect_at_release:
            gc.collect()
            assert control.pipe_ref is None or control.pipe_ref() is None
            assert control.component_ref is None or control.component_ref() is None
        if control.release_error is not None:
            raise control.release_error

    quant = object()
    fake_torch = ModuleType("torch")
    fake_torch.bfloat16 = object()
    fake_torch.device = lambda name: SimpleNamespace(type="cpu")
    fake_torch.cuda = SimpleNamespace(is_available=lambda: pytest.fail("synthetic load observed a device"))
    for name in ("diffusers", "diffusers.pipelines", "diffusers.pipelines.pipeline_utils"):
        stub = ModuleType(name)
        stub.__path__ = []
        stub.DiffusionPipeline = Loader
        monkeypatch.setitem(sys.modules, name, stub)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setattr(module.loading, "weights_loading", weights)
    monkeypatch.setattr(module.loading, "checkpoint_files_released", shards)
    monkeypatch.setattr(module.loading, "component_overrides", overrides)
    monkeypatch.setattr(module.loading, "resolve_model", lambda model_id, **kwargs: model_id)
    monkeypatch.setattr(module.loading, "quantization_config", lambda settings: quant)
    monkeypatch.setattr(module.loading, "unused_components", lambda model_id: (None, {}))
    monkeypatch.setattr(module.loading, "place_pipeline", lambda *args: stage("place"))
    for resolver in (module.anima_loading, module.netayume_loading, module.newbie_loading, module.single_file):
        monkeypatch.setattr(resolver, "resolve_model", lambda model_id, quantization: model_id)
    monkeypatch.setattr(module.anima_loading, "matches", lambda model_id: False)
    monkeypatch.setattr(module.schedule, "warn_about_post_processing", lambda *args: stage("post"))
    monkeypatch.setattr(backend, "_release", release)
    info = module.log.info

    def log_info(message, *args):
        if message.startswith("model ready:"):
            stage("ready-log")
        info(message, *args)

    monkeypatch.setattr(module.log, "info", log_info)
    return backend, control, events


class Processor:
    _attention_backend = None
    _parallel_config = None

    def __init__(self):
        self.fail_target = False
        self.fail_restore = False
        self.backend_writes = 0

    def __setattr__(self, name, value):
        if name == "_attention_backend":
            if self.fail_target and value == "_native_cudnn":
                raise RuntimeError("injected target failure")
            if self.fail_restore and value != "_native_cudnn":
                raise RuntimeError("injected restore failure")
            self.backend_writes += 1
        object.__setattr__(self, name, value)

    def __delattr__(self, name):
        if name == "_attention_backend":
            if self.fail_restore:
                raise RuntimeError("injected restore failure")
            self.backend_writes += 1
        object.__delattr__(self, name)


class Attention:
    def __init__(self, processor=None):
        self.processor = Processor() if processor is None else processor


class Joint:
    def __init__(self):
        self.attn = Attention()


class Single:
    def __init__(self):
        self.attn = Attention()


class Transformer:
    def __init__(self):
        self.config = {"num_layers": 2, "num_single_layers": 2}
        self.transformer_blocks = [Joint(), Joint()]
        self.single_transformer_blocks = [Single(), Single()]
        self.extra = {}
        self.missing = set()
        self.reported = {}
        self.calls = []
        self.after_set = None
        self.skip = None

    @property
    def attn_processors(self):
        result = {
            f"{name}.{index}.attn.processor": block.attn.processor
            for name, blocks in (("transformer_blocks", self.transformer_blocks),
                                 ("single_transformer_blocks", self.single_transformer_blocks))
            for index, block in enumerate(blocks)
        }
        result.update(self.extra)
        result.update(self.reported)
        return {name: processor for name, processor in result.items() if name not in self.missing}

    def modules(self):
        return [block.attn for block in [*self.transformer_blocks, *self.single_transformer_blocks]]

    def set_attention_backend(self, backend):
        self.calls.append(backend)
        for index, attention in enumerate(self.modules()):
            if index != self.skip:
                attention.processor._attention_backend = backend
        Registry.active = backend
        if self.after_set is not None:
            self.after_set()


class Registry:
    active = "unrelated-default"

    @classmethod
    def set_active_backend(cls, backend):
        cls.active = backend


@contextlib.contextmanager
def backend_context(backend):
    before = Registry.active
    Registry.active = backend
    try:
        yield
    finally:
        Registry.active = before


@pytest.fixture
def bindings(monkeypatch):
    # These layout/context tests supply no imported dispatcher implementation.
    # The separate policy suite exercises the real guard over synthetic modules.
    monkeypatch.setattr(selection, "require_native_dispatch", lambda: None)
    monkeypatch.setattr(Registry, "active", "unrelated-default")
    value = selection._Bindings(Transformer, Joint, Single, Attention, Processor, backend_context, "_native_cudnn")
    monkeypatch.setattr(selection, "_load_bindings", lambda: value)
    return value


def _processors(model):
    return [attention.processor for attention in model.modules()]


def _before(model):
    return [(processor, processor._attention_backend, "_attention_backend" in vars(processor))
            for processor in _processors(model)]


def _unchanged(before):
    assert all(processor._attention_backend == value
               and ("_attention_backend" in vars(processor)) == owned for processor, value, owned in before)
