"""The converted-tree cache contract shared by Anima, NetaYume, NewBie and single-file loaders.

Each converts its pinned checkpoint once into an atomic, recipe-marked tree
under `cache_root()`. These tests hold all six cached checkpoints to the same
sweep, lock, failure and refusal behaviour; each loader's own conversion, reuse
and pipeline tests stay in its `test_<name>_loading.py` or `test_single_file.py`.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.backends import anima_loading, netayume_loading, newbie_loading, single_file
from tests.helpers.backend_helpers import patch_conversion_cache

CACHES = [
    (anima_loading, anima_loading.MODEL_ID, "SeeSee21/Z-Anime", lambda: anima_loading._target()),
    (netayume_loading, netayume_loading.MODEL_ID, "Alpha-VLLM/Lumina-Image-2.0", lambda: netayume_loading._target()),
    (newbie_loading, newbie_loading.MODEL_ID, "Alpha-VLLM/Lumina-Image-2.0", lambda: newbie_loading._target()),
    (single_file, single_file.ILLUSTRIOUS_ID, "cagliostrolab/animagine-xl-4.0", lambda: single_file._target(single_file.ILLUSTRIOUS_ID)),
    (single_file, single_file.WAI_ID, "cagliostrolab/animagine-xl-4.0", lambda: single_file._target(single_file.WAI_ID)),
    (single_file, single_file.ROUWEI_ID, "cagliostrolab/animagine-xl-4.0", lambda: single_file._target(single_file.ROUWEI_ID)),
]


@pytest.fixture(
    params=CACHES,
    ids=lambda case: f"{case[0].__name__.rsplit('.', 1)[-1]}:{case[1].rsplit('/', 1)[-1]}",
)
def cache_case(request):
    return request.param


@pytest.fixture
def conversion(cache_case, monkeypatch, tmp_path):
    module, _, _, _ = cache_case
    return patch_conversion_cache(module, monkeypatch, tmp_path)


def test_other_models_pass_through_and_nunchaku_refuses_before_conversion(cache_case, conversion):
    module, model_id, other, _ = cache_case
    assert module.resolve_model(other, "fp8") == other
    assert module.converted_tree(other) is None
    with pytest.raises(RuntimeError, match="not a Nunchaku Lite"):
        module.resolve_model(model_id, "nunchaku")
    assert not conversion


def test_failed_conversion_leaves_no_published_tree_and_retry_works(cache_case, monkeypatch, conversion, tmp_path):
    module, model_id, _, _ = cache_case
    convert = module._convert

    def fail(path, *args):
        convert(path, *args)
        raise RuntimeError("disk full")

    monkeypatch.setattr(module, "_convert", fail)
    with pytest.raises(RuntimeError, match="disk full"):
        module.resolve_model(model_id, "none")
    assert module.converted_tree(model_id) is None
    assert not list(tmp_path.glob("*/model_index.json"))
    monkeypatch.setattr(module, "_convert", convert)
    assert Path(module.resolve_model(model_id, "none"), "model_index.json").is_file()
    assert len(conversion) == 2


def test_a_failed_conversion_reports_its_own_error_past_an_open_file(cache_case, monkeypatch, conversion, tmp_path):
    # On Windows a file still open stops the work directory's cleanup: the
    # caller still hears why the conversion failed, and the next load sweeps.
    module, model_id, _, _ = cache_case
    convert = module._convert
    held = []

    def fail(path, *args):
        convert(path, *args)
        held.append((path / "model_index.json").open("rb"))
        raise RuntimeError("disk full")

    monkeypatch.setattr(module, "_convert", fail)
    try:
        with pytest.raises(RuntimeError, match="disk full"):
            module.resolve_model(model_id, "none")
    finally:
        for handle in held:
            handle.close()
    monkeypatch.setattr(module, "_convert", convert)
    result = module.resolve_model(model_id, "none")
    assert [path.name for path in tmp_path.iterdir() if path.is_dir()] == [Path(result).name]
    assert len(conversion) == 2


def test_an_interrupted_conversions_work_directory_is_swept(cache_case, conversion, tmp_path):
    module, model_id, _, target_fn = cache_case
    target, _, _ = target_fn()
    stale = tmp_path / f"{target.name}-k3j9_0q1"
    (stale / "tree" / "transformer").mkdir(parents=True)
    # Named like one but not one: a longer or shorter suffix and a copy of a
    # published tree.
    longer = tmp_path / f"{target.name}-k3j9_0q1x"
    (longer / "tree").mkdir(parents=True)
    shorter = tmp_path / f"{target.name}-old"
    (shorter / "tree").mkdir(parents=True)
    copy = tmp_path / f"{target.name}-backup01"
    copy.mkdir()
    (copy / "model_index.json").write_text("{}")
    first = module.resolve_model(model_id, "fp8")
    assert not stale.exists()
    assert (longer / "tree").is_dir() and (shorter / "tree").is_dir() and (copy / "model_index.json").is_file()
    # Once converted, the next load still sweeps and converts nothing.
    (stale / "tree").mkdir(parents=True)
    assert module.resolve_model(model_id, "fp8") == first
    assert not stale.exists()
    assert len(conversion) == 1


def test_the_sweep_waits_for_a_conversion_holding_the_lock(cache_case, conversion, tmp_path):
    # Another process's conversion, mid-save: it holds the lock, and its work
    # directory is live until it lets go.
    import threading

    from huggingface_hub.utils import WeakFileLock

    module, model_id, _, target_fn = cache_case
    target, _, _ = target_fn()
    live = tmp_path / f"{target.name}-live0001"
    answer: list[str] = []
    with WeakFileLock(tmp_path / f"{target.name}.lock"):
        (live / "tree").mkdir(parents=True)
        worker = threading.Thread(target=lambda: answer.append(module.resolve_model(model_id, "fp8")))
        worker.start()
        worker.join(0.5)
        waited, kept = worker.is_alive(), live.is_dir()
    # Joined before any assert, so a failure never leaves it running into the next test.
    worker.join(10)
    assert waited and kept
    assert answer == [str(target)]
    assert not live.exists()


@pytest.mark.parametrize("marker_text", [None, "stale recipe"])
def test_incomplete_or_stale_cache_is_never_overwritten(cache_case, conversion, marker_text):
    module, model_id, _, target_fn = cache_case
    target, marker, _ = target_fn()
    target.mkdir()
    (target / "model_index.json").write_text("{}")
    if marker_text is not None:
        marker.write_text(marker_text)
    assert module.converted_tree(model_id) is None
    with pytest.raises(RuntimeError, match="Incomplete converted model cache"):
        module.resolve_model(model_id, "fp8")
    # Nothing is written into it: no marker appears and none is replaced.
    assert (marker.read_text() if marker.exists() else None) == marker_text
    assert not conversion
