"""Synthetic First Block Cache ownership stubs and fixtures (no real hooks or tensors)."""
from __future__ import annotations

import dataclasses
import sys
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

from backend.backends import attention_selection as attention
from backend.backends import diffusers_backend as module
from backend.backends import fbc_cache as fbc
from backend.execution import CompilerMetadata
from tests.helpers.pipeline_helpers import (
    Attention, Joint, Processor, Single, Transformer, backend_context, synthetic_loader,
)

HEAD, BLOCK = "fbc_leader_block_hook", "fbc_block_hook"
FACTS = CompilerMetadata("win32", (3, 13), "2.13.0+cu130", "0.40.0", "0.18.0", None, None)
NATIVE_DISPATCH = attention.require_native_dispatch


class Module:
    def __init__(self, world):
        self.world = world
        self._compiled_call_impl = None

    def forward(self, *args, **kwargs):
        raise AssertionError("class-defined forward must never execute in ownership tests")

    def named_modules(self):
        yield "", self


class ModuleList(list, Module):
    def __init__(self, world, blocks):
        list.__init__(self, blocks)
        Module.__init__(self, world)

    def named_modules(self):
        yield "", self
        for index, block in enumerate(self):
            yield str(index), block


class FluxTransformerBlock(Module):
    pass


class FluxSingleTransformerBlock(Module):
    pass


@dataclasses.dataclass(frozen=True)
class CacheContext:
    """diffusers 0.42's hooks.CacheContext, reduced to the name that keys state."""

    name: str


class Manager:
    def __init__(self):
        self._context = None
        self._state_cache = {}
        self.fail_reset = False

    def set_context(self, context):
        self._context = context

    def get_state(self):
        if self._context is None:
            raise ValueError("no context")
        return self._state_cache.setdefault(self._context.name, {})

    def reset(self):
        if self.fail_reset:
            raise RuntimeError("reset failed")
        self._state_cache.clear()
        self._context = None


class Hook:
    _is_stateful = False

    def __init__(self, manager=None):
        self.state_manager = manager


class HeadHook(Hook):
    _is_stateful = True

    def __init__(self, manager, threshold):
        super().__init__(manager)
        self.threshold = threshold


class BlockHook(Hook):
    def __init__(self, manager, is_tail=False):
        super().__init__(manager)
        self.is_tail = is_tail


class Registry:
    def __init__(self, module):
        self._module_ref = module
        self.hooks, self._hook_order, self._fn_refs = {}, [], []

    @classmethod
    def check_if_exists_or_initialize(cls, module):
        if not hasattr(module, "_diffusers_hook"):
            module._diffusers_hook = cls(module)
        return module._diffusers_hook

    def register_hook(self, hook, name):
        if name in self.hooks:
            raise ValueError("hook conflict")
        prior = self._module_ref.forward
        self._module_ref.forward = object()  # Opaque wrapper token, never invoked.
        if self._module_ref.world.break_bookkeeping:
            raise RuntimeError("registration failed after forward rewrite")
        self.hooks[name] = hook
        self._hook_order.append(name)
        self._fn_refs.append(SimpleNamespace(prior=prior))

    def get_hook(self, name):
        return self.hooks.get(name)

    def remove_hook(self, name, recurse=True):
        if name in self.hooks:
            index = self._hook_order.index(name)
            if self._module_ref.world.remove_failure:
                raise self._module_ref.world.remove_failure
            if index == len(self._hook_order) - 1:
                self._module_ref.forward = self._fn_refs[index].prior
            else:
                self._fn_refs[index + 1].prior = self._fn_refs[index].prior
            self._module_ref.world.removed.append(self.hooks.pop(name))
            self._hook_order.pop(index)
            self._fn_refs.pop(index)
        if recurse:
            for path, child_mod in self._module_ref.named_modules():
                if path and hasattr(child_mod, "_diffusers_hook"):
                    child_mod._diffusers_hook.remove_hook(name, recurse=False)

    def _get_child_registries(self):
        if not hasattr(self, "_child_registries_cache"):
            self._child_registries_cache = None
        if self._child_registries_cache is None:
            self._child_registries_cache = [child_mod._diffusers_hook for path, child_mod in self._module_ref.named_modules()
                                            if path and hasattr(child_mod, "_diffusers_hook")]
        return self._child_registries_cache

    def invalidate_child_registries_cache(self):
        for _, child_mod in self._module_ref.named_modules():
            if hasattr(child_mod, "_diffusers_hook"):
                child_mod._diffusers_hook._child_registries_cache = None


def _set_cache_context(module, context):
    # diffusers 0.42's hooks._set_cache_context: the root and its cached children.
    registry = Registry.check_if_exists_or_initialize(module)
    for child in (registry, *registry._get_child_registries()):
        for hook in child.hooks.values():
            if hook._is_stateful:
                hook.state_manager.set_context(context)


@dataclasses.dataclass
class Config:
    threshold: float = 0.05


class FluxTransformer2DModel(Module):
    _cache_config = None

    def __init__(self, world):
        super().__init__(world)
        self.transformer_blocks = ModuleList(world, [FluxTransformerBlock(world), FluxTransformerBlock(world)])
        self.single_transformer_blocks = ModuleList(world, [FluxSingleTransformerBlock(world)])
        self.config = SimpleNamespace(num_layers=2, num_single_layers=1)
        self.extra = None

    def named_children(self):
        yield "transformer_blocks", self.transformer_blocks
        yield "single_transformer_blocks", self.single_transformer_blocks
        if self.extra is not None:
            yield "layers", self.extra

    def named_modules(self):
        yield "", self
        for name, child in self.named_children():
            for path, child_mod in child.named_modules():
                yield f"{name}.{path}".rstrip("."), child_mod

    @property
    def is_cache_enabled(self):
        return self._cache_config is not None

    def enable_cache(self, config):
        self.world.configs.append(config)
        manager = Manager()
        self.world.managers.append(manager)
        blocks = [*self.transformer_blocks, *self.single_transformer_blocks]
        for index, block in enumerate(blocks):
            if self.world.fail_before == index:
                raise self.world.setup_failure
            hook = HeadHook(manager, config.threshold) if index == 0 else BlockHook(manager, index == len(blocks) - 1)
            if index == 0 and self.world.unknown_head:
                hook = Hook(manager)
            Registry.check_if_exists_or_initialize(block).register_hook(hook, HEAD if index == 0 else BLOCK)
            if self.world.fail_after == index:
                raise self.world.setup_failure
        # 0.42 invalidates every registry's child list once the block hooks are in.
        Registry.check_if_exists_or_initialize(self).invalidate_child_registries_cache()
        self._cache_config = config  # Deliberately after sequential installation.

    def disable_cache(self):
        self.world.disable_calls += 1
        if self.world.disable_failure:
            raise self.world.disable_failure
        if self._cache_config is not None:
            registry = Registry.check_if_exists_or_initialize(self)
            registry.remove_hook(HEAD, recurse=True)
            registry.remove_hook(BLOCK, recurse=True)
            registry.invalidate_child_registries_cache()
            self._cache_config = None

    @contextmanager
    def cache_context(self, name):
        _set_cache_context(self, CacheContext(name))
        try:
            yield
        finally:  # 0.42 clears the context on every exit, as the installed generator does.
            _set_cache_context(self, None)


@pytest.fixture
def world(monkeypatch):
    state = SimpleNamespace(configs=[], managers=[], removed=[], fail_before=None, fail_after=None,
                            setup_failure=RuntimeError("partial installation"), break_bookkeeping=False,
                            remove_failure=None, disable_failure=None, disable_calls=0, bad_metadata=False,
                            unknown_head=False)

    def metadata(cls):
        return SimpleNamespace(return_hidden_states_index=0 if state.bad_metadata else 1,
                               return_encoder_hidden_states_index=0, hidden_states_argument_name="hidden_states", _cls=cls)

    monkeypatch.setattr(fbc, "_api", lambda: fbc._Api(
        FluxTransformer2DModel, (FluxTransformerBlock, FluxSingleTransformerBlock), ModuleList, Registry,
        Manager, HeadHook, BlockHook, Config, metadata,
        ("transformer_blocks", "single_transformer_blocks", "layers", "blocks"), (HEAD, BLOCK),
    ))
    return state


def assert_clean(model, owner):
    owner.assert_off()
    assert model._cache_config is None and not owner.active and not owner.invalidated
    for _, child_mod in model.named_modules():
        assert not hasattr(child_mod, "_diffusers_hook")
        assert "forward" not in vars(child_mod)  # Restore class-defined method ownership.


@pytest.fixture
def cache_loader(synthetic_loader, world, monkeypatch):
    backend, control, events = synthetic_loader
    selected = replace(module.settings, model_id="black-forest-labs/FLUX.1-Krea-dev",
                       quantization="fp8", offload="model", device="cuda")
    monkeypatch.setattr(module, "current_settings", lambda _: selected)
    monkeypatch.setattr(module, "compiler_metadata", lambda: FACTS)
    monkeypatch.setattr(module, "ATTENTION_ENVIRONMENT_WARNING", None)
    sys.modules["torch"].cuda.is_available = lambda: True  # Fixture ModuleType only.
    control.root = FluxTransformer2DModel(world)
    control.native = True
    control.grad = control.sigma = False
    control.release_observations = []
    placement = module.loading.place_pipeline

    def place(pipe, settings):
        placement(pipe, settings)
        pipe.transformer = control.root

    def native(root):
        events.append("native-check")
        if root is not control.root or not control.native:
            raise ValueError("synthetic nonnative attention")

    release = backend._release

    def released():
        control.release_observations.append((backend._lock.locked(), control.grad, control.sigma,
                                             backend._cache_owner, backend._refine_pipe, backend._inpaint_pipe))
        release()

    monkeypatch.setattr(module.loading, "place_pipeline", place)
    monkeypatch.setattr(fbc, "require_native_attention", native)
    monkeypatch.setattr(backend, "_release", released)
    return backend, control, events, world


@pytest.fixture
def native_world(monkeypatch):
    # This fixture isolates the live registry/processor contract; environment
    # and frozen-import observations have separate synthetic policy coverage.
    monkeypatch.setattr(attention, "require_native_environment", lambda: None)
    monkeypatch.setattr(attention, "require_native_dispatch", NATIVE_DISPATCH)
    state = SimpleNamespace(active="native", function=lambda: None)
    bindings = attention._Bindings(Transformer, Joint, Single, Attention, Processor, backend_context, "_native_cudnn")
    api = attention._NativeAttentionApi("native", lambda: (state.active, state.function), bindings, state.function)
    monkeypatch.setattr(attention, "_native_attention_api", lambda: api)
    return Transformer(), state


@pytest.fixture
def request_runtime(cache_loader, monkeypatch):
    backend, control, events, state = cache_loader
    backend.load()  # Ordinary Eager load, not the private load-owned cache path.
    runtime = SimpleNamespace(backend=backend, control=control, events=events, state=state,
                              pipe=backend._pipe, root=control.root, owners=[], calls=[],
                              failure=None, fail_reset=False, during_forward=None)
    initialize = fbc.FirstBlockCacheOwner.__init__

    def owner_init(owner, *args, **kwargs):
        initialize(owner, *args, **kwargs)
        runtime.owners.append(owner)

    def forward(pipe, generator=None, callback_on_step_end=None, **kwargs):
        # Keep the loader's required callable contract visible on recovery.
        kwargs.update(generator=generator, callback_on_step_end=callback_on_step_end)
        assert pipe is runtime.pipe and pipe.transformer is runtime.root
        assert backend._loaded_execution is None
        cached = runtime.root._cache_config is not None
        owner = backend._cache_owner
        if cached:
            assert owner is runtime.owners[-1] and owner.active
            assert runtime.root._cache_config.threshold == 0.05
            manager = state.managers[-1]
            assert manager._state_cache == {} and manager._context is None
            with runtime.root.cache_context("cond"):
                manager.get_state()["residual"] = object()
            with runtime.root.cache_context("uncond"):
                assert manager.get_state() == {}
                manager.get_state()["residual"] = object()
            manager.fail_reset = runtime.fail_reset
        else:
            assert owner is None and backend._cache_disposal is None
        runtime.calls.append((cached, dict(kwargs)))
        if runtime.during_forward is not None:
            runtime.during_forward(kwargs)
        if runtime.failure is not None:
            raise runtime.failure
        return SimpleNamespace(images=["synthetic image"])

    monkeypatch.setattr(fbc.FirstBlockCacheOwner, "__init__", owner_init)
    monkeypatch.setattr(type(runtime.pipe), "__call__", forward)
    yield runtime
    if backend.is_ready():
        backend.unload()


def _call(runtime, execution, **kwargs):
    arguments = {"num_images_per_prompt": 1, "generator": [object()],
                 "callback_on_step_end": object()}
    arguments.update(kwargs)
    with module._CallDisposal(runtime.backend, request_execution=execution) as call:
        result = runtime.backend._invoke_pipeline(runtime.pipe, arguments, disposal=call)
    return result, call
