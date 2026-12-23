"""What the command-line tests share: the local `cli` fixture, its execution
environment isolation, and the gallery images and masks the passes start from.

`test_cli.py`, `test_cli_passes.py` and `test_cli_via_server.py` import these
by name, the autouse fixture included, so each file keeps the same isolation.
"""
from __future__ import annotations

import dataclasses
import os
import signal

import pytest

import backend.backends as backends
from backend import config, generate

from tests.fakes import FakeBackend


@pytest.fixture(autouse=True)
def isolated_execution_environment(monkeypatch):
    # apply_env writes directly; record original absence before each test so
    # new explicit flags cannot leak into another local or remote invocation.
    for name in ("AURADREAM_COMPILATION", "AURADREAM_ATTENTION", "AURADREAM_LOADER_EXECUTION_ERROR"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def cli(store, monkeypatch):
    fake = FakeBackend()
    # _project() imports get_backend and settings at call time, so these are
    # what main() sees: the fake, and the throwaway gallery's paths rather than
    # the real auradream.db in the checkout.
    monkeypatch.setattr(backends, "get_backend", lambda name="diffusers": fake)
    monkeypatch.setattr(config, "settings", store.settings)
    # No server is probed: the developer's own may well be up on 7860, and a
    # suite that refuses to run beside it is a suite nobody runs.
    monkeypatch.setattr(generate, "_server_holds_gpu", lambda host, port, timeout=2.0: None)
    handler = signal.getsignal(signal.SIGINT)
    yield fake
    # main() installs a SIGINT handler and never removes it.
    signal.signal(signal.SIGINT, handler)


SIZE = ["--width", "256", "--height", "256"]


def project_claiming(module, model_id):
    """`_project()` with the settings claiming another checkpoint.

    The reference check reads the profile for `settings.model_id`, and the
    profile is what says whether the pipeline takes an `image` at all.
    """
    original = module._project

    def patched():
        project = original()
        project.settings = dataclasses.replace(project.settings, model_id=model_id)
        return project

    return patched


def to_refine(store):
    """A gallery image to refine: a 2:3 portrait at this checkpoint's id."""
    from PIL import Image

    from backend.schemas import GenerateRequest

    return store.save_image(
        Image.new("RGB", (256, 384)),
        GenerateRequest(prompt="a fox", width=256, height=384),
        seed=5, duration_ms=10, model_id=store.settings.model_id,
    )


ANIMAGINE = "cagliostrolab/animagine-xl-4.0"


def mask_file(tmp_path, size=(256, 384), box=(0, 0, 128, 64), name="mask.png"):
    from PIL import Image

    image = Image.new("L", size, 0)
    image.paste(255, box)
    path = tmp_path / name
    image.convert("RGB").save(path)  # any mode: kept as one channel
    return path, image


def rewrite_record(path, change) -> None:
    import json

    from PIL import Image, PngImagePlugin

    with Image.open(path) as image:
        image.load()
        meta = json.loads(image.info["auradream"])
        change(meta)
        info = PngImagePlugin.PngInfo()
        info.add_text("auradream", json.dumps(meta))
        image.save(path, format="PNG", pnginfo=info)


@pytest.fixture
def via_server(client, fake, monkeypatch):
    from types import SimpleNamespace

    from backend import generate_remote

    for name in ("AURADREAM_MODEL_ID", "AURADREAM_QUANT", "AURADREAM_OFFLOAD"):
        # Record the original absence too: apply_env may set a flag directly
        # during this invocation, after the fixture cleared its environment.
        monkeypatch.setenv(name, os.environ.get(name, ""))
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AURADREAM_HOST", "127.0.0.1")
    monkeypatch.setenv("AURADREAM_PORT", "7860")
    calls = []

    def request(base, path, *, body=None, data=None, headers=None, timeout=30):
        assert base == "http://127.0.0.1:7860"
        method = "POST" if body is not None or data is not None else "GET"
        calls.append((method, path, body, headers or {}))
        response = client.request(method, path, json=body, content=data, headers=headers)
        if response.status_code >= 400:
            raise generate_remote._ServerError(str(response.json()["detail"]), response.status_code)
        return response.json()

    def no_local_backend(*args):
        pytest.fail("--via-server tried to construct/probe a local generation backend")

    monkeypatch.setattr(generate_remote, "_server_json", request)
    monkeypatch.setattr(generate_remote, "_SERVER_POLL_SECONDS", 0.01)
    monkeypatch.setattr(generate, "_project", no_local_backend)
    monkeypatch.setattr(generate, "_server_holds_gpu", no_local_backend)
    return SimpleNamespace(client=client, backend=fake, calls=calls, request=request)
