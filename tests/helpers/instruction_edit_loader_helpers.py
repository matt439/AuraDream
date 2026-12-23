"""Diffusers-backed instruction-edit loader and call stubs shared by call/loader/release tests."""
from __future__ import annotations

import inspect
import json
import sys
import weakref
from dataclasses import replace
from types import MappingProxyType, SimpleNamespace

import diffusers
import pytest
import torch
from PIL import Image

from backend import instruction_edit, instruction_edit_preflight as preflight
from backend.backends import diffusers_backend as module
from backend.backends import loading
from backend.schemas import GenerateRequest
from tests.helpers.instruction_edit_helpers import _configs as _preflight_configs
from tests.helpers.pipeline_helpers import synthetic_loader
from tests.helpers.refine_test_helpers import RefinableMain

INSTALLED = inspect.signature(diffusers.FluxKontextPipeline.__call__)
RESOLVE = loading.resolve_model  # before the synthetic loader replaces it
MEASURED = instruction_edit.LoaderChoice(
    quantization=instruction_edit.QUALIFIED_ENVELOPE.quantization,
    offload=instruction_edit.QUALIFIED_ENVELOPE.offload, device="cuda",
    platform=instruction_edit.QUALIFIED_ENVELOPE.platform, loader_execution=None,
    diffusers_version=instruction_edit.QUALIFIED_ENVELOPE.diffusers_version,
)


class FluxKontextPipeline(RefinableMain):
    """The installed Kontext call's parameter names over a recording body."""

    def __init__(self, *, result=None, after=None):
        super().__init__()
        self.kwargs: list[dict] = []
        self.modes: list[tuple[bool, bool]] = []
        self.seen: list[Image.Image] = []
        self.pixels: list[tuple[str, tuple[int, int], bytes]] = []
        self.result = result
        self.after = after

    def __call__(self, **kwargs):
        self.kwargs.append(dict(kwargs))
        self.modes.append((torch.is_grad_enabled(), torch.is_inference_mode_enabled()))
        image = kwargs["image"]
        self.seen.append(image)
        self.pixels.append((image.mode, image.size, image.tobytes()))
        for step in range(kwargs["num_inference_steps"]):
            kwargs["callback_on_step_end"](self, step, None, {"latents": torch.zeros(1, 4, 8)})
        if self.after is not None:
            self.after()
        images = (self.result(kwargs) if self.result is not None
                  else [Image.new("RGB", (kwargs["width"], kwargs["height"]), (200, 10, 10))])
        return type("Result", (), {"images": images})()


FluxKontextPipeline.__call__.__signature__ = INSTALLED  # type: ignore[attr-defined]
KontextStub = FluxKontextPipeline


def _source(store, size=(768, 512)):
    width, height = size
    image = Image.new("RGB", size)
    image.putdata([((x * 7) % 256, (y * 5) % 256, (x + y) % 256) for y in range(height) for x in range(width)])
    return store.save_image(
        image, GenerateRequest(prompt="original", width=width, height=height, mu=None),
        seed=3, duration_ms=1, model_id="source/checkpoint", quantization="fp8",
    )


class Measured(module.DiffusersBackend):
    """An open gate reporting the loader facts the card measured.

    The synthetic selection itself stays on the CPU, so the load never asks
    for a device; only the envelope's answer is the card's.
    """

    loader_facts = MEASURED

    def instruction_edit_qualified(self) -> bool:
        return True

    def instruction_edit_loader(self, selected):
        return self.loader_facts


class PinnedEditor:
    """The installed Kontext call's names, the VAE scale and a load hook."""

    vae_scale_factor = 8

    def __call__(self, **kwargs):
        raise AssertionError("a loader test invoked generation")

    def enable_vae_slicing(self):
        pass


PinnedEditor.__name__ = PinnedEditor.__qualname__ = "FluxKontextPipeline"
PinnedEditor.__call__.__signature__ = INSTALLED  # type: ignore[attr-defined]


def _write(tree, configs):
    for path, value in configs.items():
        target = tree.joinpath(*path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, indent=2), encoding="utf-8")


def _pin(monkeypatch, configs):
    hashes = preflight.validate_configs(
        instruction_edit.KONTEXT_V1.model_id, instruction_edit.KONTEXT_V1.revision, configs,
    ).config_hashes
    monkeypatch.setattr(preflight, "QUALIFIED_CONFIG_HASHES", MappingProxyType(dict(hashes)))


@pytest.fixture
def kontext_hub(synthetic_loader, monkeypatch, tmp_path):
    """The pinned tree on a stubbed Hub, an editor selected on the CPU, and
    a measured stand-in sharing the synthetic loader's release hook."""
    import huggingface_hub

    fixture_backend, control, events = synthetic_loader
    selected = replace(module.settings, model_id=instruction_edit.KONTEXT_V1.model_id, device="cpu",
                       offload="none", quantization="fp8")
    monkeypatch.setattr(module, "current_settings", lambda startup: selected)
    monkeypatch.setattr(loading, "resolve_model", RESOLVE)
    tree = tmp_path / "snapshots" / instruction_edit.KONTEXT_V1.revision
    configs = _preflight_configs()
    _pin(monkeypatch, configs)
    hub = SimpleNamespace(configs=configs, served=configs, downloaded=None, tree=tree, calls=[], pipe=PinnedEditor)

    def snapshot(model_id, *, revision, allow_patterns):
        hub.calls.append(("configs", model_id, revision, tuple(allow_patterns)))
        events.append("configs")
        _write(tree, hub.served)
        return str(tree)

    class Editor:
        @classmethod
        def download(cls, model_id, **kwargs):
            hub.calls.append(("weights", model_id, kwargs))
            events.append("download")
            if hub.downloaded is not None:
                _write(tree, hub.downloaded)
            (tree / "transformer" / "diffusion_pytorch_model.safetensors").write_bytes(b"synthetic")
            return str(tree)

        @classmethod
        def from_pretrained(cls, model_id, **kwargs):
            assert model_id == str(tree)
            assert kwargs["quantization_config"] is not None
            kwargs.clear()
            events.append("pretrained")
            pipe = hub.pipe()
            control.pipe_ref = weakref.ref(pipe)
            return pipe

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot)
    monkeypatch.setattr(sys.modules["diffusers"], "FluxKontextPipeline", Editor, raising=False)
    backend = Measured()
    monkeypatch.setattr(backend, "_release", fixture_backend._release)
    return backend, control, events, hub
