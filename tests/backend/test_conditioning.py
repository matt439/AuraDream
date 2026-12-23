"""Reference images and LoRA adapters: the two conditioning inputs.

Both are all-or-nothing - a pipeline that takes no `image`, or an adapter no
file backs, renders a plain text-to-image and *looks* like a success - so what
is covered here is the refusal, the drop that keeps the row honest when
something gets past it, and the resume key that has to tell the two apart.
"""
from __future__ import annotations

import dataclasses
import json

import pytest
from PIL import Image

from backend import grid, loras
from backend.backends import diffusers_backend as backend_module
from backend.backends.diffusers_backend import DiffusersBackend
from backend.schemas import GenerateRequest

# `tests/` has no __init__.py; pytest puts this directory on sys.path.
from tests.helpers.refine_test_helpers import KleinLikePipeline
from tests.helpers.backend_helpers import loaded_backend


class ReferencePipeline(KleinLikePipeline):
    """klein's shape: `image` first, and no negative prompt."""

    def __call__(self, image=None, prompt=None, width=None, height=None,
                 num_inference_steps=None, guidance_scale=None, num_images_per_prompt=1,
                 generator=None, callback_on_step_end=None, sigmas=None):
        self.calls.append(dict(prompt=prompt, image=image))
        out = Image.new("RGB", (width, height))
        return type("Result", (), {"images": [out] * num_images_per_prompt})()


@pytest.fixture
def lora_dir(tmp_path, monkeypatch):
    """An adapter directory with one file in it."""
    directory = tmp_path / "loras"
    directory.mkdir()
    (directory / "style.safetensors").write_bytes(b"weights")
    monkeypatch.setattr(
        loras, "settings", dataclasses.replace(loras.settings, loras_dir=directory)
    )
    return directory


# ------------------------------------------------------------------ dropping


def test_references_are_dropped_where_the_pipeline_takes_none():
    # The record has to describe the image that was made. A pipeline with no
    # `image` parameter renders the prompt alone, so a row claiming two
    # references would misdirect Reuse and split the resume key forever.
    backend = loaded_backend(KleinLikePipeline())
    assert backend.describe()["reference_supported"] is False
    assert backend.applied(GenerateRequest(prompt="a fox", reference=[3, 4])).reference == []


def test_references_reach_a_pipeline_that_takes_them(store, monkeypatch):
    record = store.save_image(
        Image.new("RGB", (64, 64)),
        GenerateRequest(prompt="seed image", width=256, height=256),
        seed=1, duration_ms=10, model_id="test/model",
    )
    pipe = ReferencePipeline()
    backend = loaded_backend(pipe)
    assert backend.describe()["reference_supported"] is True

    request = GenerateRequest(
        prompt="the same fox, running", width=256, height=256, steps=4, reference=[record.id]
    )
    assert backend.applied(request).reference == [record.id]
    backend.generate(request, seed=1)
    # Decoded and handed over in the order asked for; klein resizes each to
    # 1 MP and crops it to the VAE's grid itself.
    assert [image.size for image in pipe.calls[0]["image"]] == [(64, 64)]


def test_a_missing_reference_is_named_rather_than_guessed(store):
    with pytest.raises(ValueError, match="no gallery image with id 404"):
        store.reference_paths([404])
    record = store.save_image(
        Image.new("RGB", (64, 64)), GenerateRequest(prompt="x", width=256, height=256),
        seed=1, duration_ms=10, model_id="test/model",
    )
    (store.settings.outputs_dir / record.filename).unlink()
    with pytest.raises(ValueError, match="missing from the gallery directory"):
        store.reference_paths([record.id])


def test_an_adapter_is_refused_where_it_cannot_be_applied(lora_dir, monkeypatch):
    # A pipeline with no LoRA mixin says so by name; all three families here
    # have one, but the loader is model-agnostic and an arbitrary repo may not.
    assert "no LoRA loader" in loaded_backend(KleinLikePipeline()).lora_unavailable_reason()

    backend = loaded_backend(SwapPipeline())
    assert backend.lora_unavailable_reason() is None
    # Nunchaku's linears are 4-bit SVDQuant, not the layers PEFT wraps: refused
    # by name, up front, the way the Nunchaku preflight refuses.
    monkeypatch.setattr(
        backend_module,
        "settings",
        dataclasses.replace(backend_module.settings, quantization="nunchaku"),
    )
    assert "nunchaku" in backend.lora_unavailable_reason()
    assert backend.lora_supported() is False
    # And dropped from the row if anything gets past that refusal.
    ran = backend.applied(GenerateRequest(prompt="a fox", lora="style.safetensors", lora_scale=0.5))
    assert ran.lora is None
    # The weight goes back to the default with it: a scale with no adapter is
    # not a setting, and left alone it would split the resume key on a number
    # no pixel depends on.
    assert ran.lora_scale == 1.0


def test_the_integrations_that_take_no_adapter_are_refused_by_their_id(monkeypatch):
    # One function of the id, read by the real backend and by the fake
    # server the browser checks run on, so the two refuse the same ids with
    # the same sentence - the fake used to offer adapters on both.
    from backend.backends import anima_loading, loading, newbie_loading

    anima = loading.lora_refusal(anima_loading.MODEL_ID)
    aesthetic = loading.lora_refusal("circlestone-labs/Anima@aesthetic-v1.1")
    newbie = loading.lora_refusal(newbie_loading.MODEL_ID)
    assert anima == "User LoRAs are not supported by this Anima Turbo integration"
    assert aesthetic == "User LoRAs are not supported by this Anima Aesthetic integration"
    assert newbie == "User LoRAs are not supported by this NewBie integration"
    # Matched as the profiles are, whatever the case of the id typed.
    assert loading.lora_refusal(anima_loading.MODEL_ID.upper()) == anima
    assert loading.lora_refusal("CIRCLESTONE-LABS/ANIMA@AESTHETIC-V1.1") == aesthetic
    for other in ("black-forest-labs/FLUX.1-Krea-dev", "cagliostrolab/animagine-xl-4.0",
                  "circlestone-labs/Anima-Base-v1.0-Diffusers", "krea/Krea-2-Turbo"):
        assert loading.lora_refusal(other) is None, other
    # The backend asks it first: ahead of peft and the loaded pipeline, and
    # with the pipeline loaded too, since an id's refusal is the integration's.
    backend = loaded_backend(SwapPipeline())
    for model_id, reason in (
        (anima_loading.MODEL_ID, anima),
        ("circlestone-labs/Anima@aesthetic-v1.1", aesthetic),
        (newbie_loading.MODEL_ID, newbie),
    ):
        monkeypatch.setattr(
            backend_module, "settings",
            dataclasses.replace(backend_module.settings, model_id=model_id, quantization="fp8"),
        )
        assert backend.lora_unavailable_reason() == reason
        assert backend.lora_supported() is False


def test_the_fake_drops_a_mu_its_claimed_schedule_cannot_take():
    # tools/fake_server.py sets `mu_supported` from the claimed profile: a
    # Mu sent to an Anima or SDXL fake must not reach the row, as the real
    # backend's applied() keeps it off - with or without a threshold set.
    from tests.fakes import FakeBackend

    fake = FakeBackend()
    request = GenerateRequest(prompt="a fox", mu=0.8)
    assert fake.applied(request).mu == 0.8
    fake.mu_supported = False
    assert fake.applied(request).mu is None
    fake.cfg_threshold = 1.0
    assert fake.applied(request).mu is None
    fake.mu_supported = True
    assert fake.applied(request).mu == 0.8


# -------------------------------------------------------------------- the key


def test_the_resume_key_separates_conditioned_images_from_plain_ones():
    plain = grid.Cell(request=GenerateRequest(prompt="a fox", seed=1), seed=1)
    referenced = grid.Cell(request=GenerateRequest(prompt="a fox", seed=1, reference=[7]), seed=1)
    adapted = grid.Cell(
        request=GenerateRequest(prompt="a fox", seed=1, lora="style.safetensors", lora_scale=0.5),
        seed=1,
    )
    assert len({grid.cell_key(c) for c in (plain, referenced, adapted)}) == 3
    assert grid.cell_key(referenced)[6] == "7"
    assert grid.cell_key(adapted)[7] == "style.safetensors@0.5"


def test_a_grid_that_uses_neither_keeps_the_run_id_its_images_carry():
    # The id is a hash of the cell keys, so every element added to the key
    # would rename every run ever made - unless the name drops the trailing
    # optional elements while they are None, which is what this pins.
    cells = grid.expand(
        GenerateRequest(
            prompt="a {size} fox", negative_prompt="blurry", width=256, height=256, steps=8,
            guidance_scale=2.0, mu=1.15, seed=42,
        ),
        prompt="size = big | small", steps="6,8", seeds=2,
    )
    assert grid.run_id(cells, "krea/Krea-2-Turbo", "fp8") == "0ebe5101c492"


def test_conditioning_changes_the_run_id():
    def cells(**extra):
        return grid.expand(
            GenerateRequest(prompt="a fox", width=256, height=256, seed=1, **extra), steps="4,8"
        )

    plain = grid.run_id(cells(), "m", "fp8")
    assert grid.run_id(cells(lora="style.safetensors"), "m", "fp8") != plain
    assert grid.run_id(cells(reference=[3]), "m", "fp8") != plain


def test_the_mask_widens_the_key_without_renaming_a_run():
    # The mask is the fifth optional element, after refine: every run id
    # from before it - refine runs included - is the one its images carry.
    def cells(**extra):
        return grid.expand(
            GenerateRequest(prompt="a fox", width=256, height=256, seed=1, **extra), steps="4,8"
        )

    assert grid.run_id(cells(), "m", "fp8") == "490ea78ed76e"
    assert grid.run_id(cells(lora="style.safetensors"), "m", "fp8") == "c1a08e97e3e8"
    assert grid.run_id(cells(reference=[3]), "m", "fp8") == "a4f8d656dfb9"
    assert grid.run_id(cells(refine=7, strength=0.35), "m", "fp8") == "a088a16678a1"
    swept = grid.expand(
        GenerateRequest(prompt="a fox", width=256, height=256, seed=1, refine=7), strength="0.2,0.4"
    )
    assert grid.run_id(swept, "m", "fp8") == "46a20e850131"
    # Set, it is an element of the key and another run per mask.
    one, two = "ab" * 32, "cd" * 32
    masked = cells(refine=7, strength=0.35, mask=one)
    assert grid.cell_key(masked[0])[9] == one and grid.cell_key(cells(refine=7, strength=0.35)[0])[9] is None
    assert grid.cell_key(masked[0])[-1] == 1
    ids = {grid.run_id(cells(refine=7, strength=0.35, mask=m), "m", "fp8") for m in (one, two)}
    assert len(ids) == 2 and "a088a16678a1" not in ids
    # An inpaint's run keeps the name it had before outpainting.
    assert grid.run_id(cells(refine=7, strength=0.35, mask=one), "m", "fp8") == "59b069324f8d"


OUTPAINT = {"left": 32, "right": 16, "band": 16}


def _outpaint_cells(outpaint=OUTPAINT, **extra):
    width = 256 + outpaint.get("left", 0) + outpaint.get("right", 0)
    height = 256 + outpaint.get("top", 0) + outpaint.get("bottom", 0)
    return grid.expand(
        GenerateRequest(
            prompt="a fox", width=width, height=height, seed=1, refine=7, strength=0.35, outpaint=outpaint, **extra,
        ),
        steps="4,8",
    )


def test_an_outpaint_is_the_mask_element_by_its_spec_with_its_fill():
    assert grid.mask_key(None) is None and grid.mask_key("ab" * 32) == "ab" * 32
    assert grid.mask_key("ab" * 32, "edge-box3-r16:32,0,16,0@16") == "outpaint:edge-box3-r16:32,0,16,0@16"
    cells = _outpaint_cells()
    assert grid.cell_key(cells[0])[9] == "outpaint:edge-box3-r16:32,0,16,0@16"
    assert grid.run_id(cells, "m", "fp8") == "7a8f443e44e1"
    # Another fill over the same padding is another run.
    other = _outpaint_cells({**OUTPAINT, "fill": "edge-box5-r8"})
    assert grid.cell_key(other[0])[9] == "outpaint:edge-box5-r8:32,0,16,0@16"
    assert grid.run_id(other, "m", "fp8") != "7a8f443e44e1"


def test_stamped_and_unstamped_cells_are_one_run(store):
    cells = _outpaint_cells()
    stamped = store.stamp_outpaints(cells)
    assert {cell.request.mask for cell in stamped} == {store.outpaint_mask_hash(304, 256, cells[0].request.outpaint)}
    assert all(cell.request.mask is None for cell in cells)
    assert grid.run_id(stamped, "m", "fp8") == grid.run_id(cells, "m", "fp8")
    assert [grid.cell_key(c) for c in stamped] == [grid.cell_key(c) for c in cells]
    # A stamped request keeps both - which no client may send together.
    assert stamped[0].request.outpaint == cells[0].request.outpaint


def test_two_paddings_bands_or_fills_over_one_source_are_two_pictures():
    from tests.fakes import FakeBackend

    applied = FakeBackend().applied
    cells = [
        *_outpaint_cells(),
        *_outpaint_cells({**OUTPAINT, "band": 24}),
        *_outpaint_cells({**OUTPAINT, "fill": "edge-box5-r8"}),
        *_outpaint_cells({"left": 32, "right": 32, "band": 16}),
    ]
    assert grid.duplicate_count(cells, applied) == 0
    assert grid.duplicate_count(cells + _outpaint_cells(), applied) == 2


def test_more_seeds_keys_an_outpaint_row_as_resume_does(store):
    from backend import more_seeds

    (cell, *_) = store.stamp_outpaints(_outpaint_cells())
    store.save_image(Image.new("RGB", (64, 64)), GenerateRequest(prompt="src", width=256, height=256),
                     seed=9, duration_ms=1, model_id="m")
    record = store.save_image(
        Image.new("RGB", (304, 256)), cell.request, seed=1, duration_ms=1, model_id="m",
    )
    assert record.outpaint.key() == "edge-box3-r16:32,0,16,0@16"
    (key,) = store.completed_cells(["a fox"], 304, 256, "m")
    assert more_seeds.settings_key(record) == key[:-1]
    assert key == grid.cell_key(grid.Cell(request=cell.request, seed=1))


# ------------------------------------------------- only the masked area (INP#9)

CROP = {"pad": 32}


def _masked_cells(mask="ab" * 32, **extra):
    return grid.expand(
        GenerateRequest(prompt="a fox", width=256, height=256, seed=1, refine=7, strength=0.35, mask=mask, **extra),
        steps="4,8",
    )


def test_only_the_masked_area_widens_the_mask_element_and_nothing_else():
    one = "ab" * 32
    # Without a crop the element is exactly what it was, every caller's.
    assert grid.mask_key(one, None, None) == one
    assert grid.mask_key(None, "edge-box3-r16:32,0,16,0@16", None) == "outpaint:edge-box3-r16:32,0,16,0@16"
    assert grid.mask_key(None, None, "bbox16:32@1") is None
    assert grid.mask_key(one, None, "bbox16:32@1") == f"{one}+bbox16:32@1"
    assert grid.mask_key(one, "edge-box3-r16:32,0,16,0@16", "bbox16:0@1") == (
        "outpaint:edge-box3-r16:32,0,16,0@16+bbox16:0@1"
    )
    # The run ids pinned above are untouched, the inpaint's included.
    assert grid.run_id(_masked_cells(), "m", "fp8") == "59b069324f8d"
    assert grid.run_id(_outpaint_cells(), "m", "fp8") == "7a8f443e44e1"
    cropped = _masked_cells(mask_crop=CROP)
    # No new slot: the key keeps its length, the crop rides in the element.
    assert len(grid.cell_key(cropped[0])) == len(grid.cell_key(_masked_cells()[0]))
    assert grid.cell_key(cropped[0])[9] == f"{one}+bbox16:32@1"
    assert grid.run_id(cropped, "m", "fp8") == "b515db0d1304"
    assert grid.cell_key(_outpaint_cells(mask_crop={"pad": 64})[0])[9] == (
        "outpaint:edge-box3-r16:32,0,16,0@16+bbox16:64@1"
    )


def test_two_paddings_over_one_mask_are_two_pictures():
    from tests.fakes import FakeBackend

    applied = FakeBackend().applied
    runs = [_masked_cells(), _masked_cells(mask_crop=CROP), _masked_cells(mask_crop={"pad": 64})]
    cells = [cell for run in runs for cell in run]
    assert grid.duplicate_count(cells, applied) == 0
    assert len({grid.run_id(run, "m", "fp8") for run in runs}) == 3
    again = _masked_cells(mask_crop={"rule": "bbox16", "pad": 32, "tier": 1})
    assert grid.duplicate_count(cells + again, applied) == 2


def test_only_the_masked_area_needs_a_source_and_a_mask():
    from pydantic import ValidationError

    from backend.schemas.mask_crop import MASK_CROP_NEEDS_A_MASK, MASK_CROP_WITH_EDIT
    from tests.helpers.instruction_edit_helpers import request as edit_request

    for extra in ({}, {"refine": 7}):
        with pytest.raises(ValidationError, match=MASK_CROP_NEEDS_A_MASK):
            GenerateRequest(prompt="a fox", width=256, height=256, mask_crop=CROP, **extra)
    # A mask, or an outpaint whose mask the server builds.
    assert GenerateRequest(prompt="a fox", width=256, height=256, refine=7, mask="ab" * 32, mask_crop=CROP).mask_crop
    assert _outpaint_cells(mask_crop=CROP)[0].request.mask_crop.key() == "bbox16:32@1"
    with pytest.raises(ValidationError, match=MASK_CROP_WITH_EDIT):
        edit_request(mask_crop=CROP)
    # Its own fields keep their own refusals.
    with pytest.raises(ValidationError, match="multiple"):
        GenerateRequest(prompt="a fox", width=256, height=256, refine=7, mask="ab" * 32, mask_crop={"pad": 12})
    with pytest.raises(ValidationError):
        GenerateRequest(prompt="a fox", width=256, height=256, refine=7, mask="ab" * 32, mask_crop={"box": [0, 0]})


def test_applied_drops_only_the_masked_area_with_its_mask():
    request = GenerateRequest(prompt="a fox", width=256, height=256, refine=7, mask="ab" * 32, mask_crop=CROP)
    kept = request.applied(
        negative_prompt_supported=True, cfg_threshold=1.0, refine_supported=True, inpaint_supported=True,
    )
    assert kept.mask_crop == request.mask_crop
    dropped = request.applied(negative_prompt_supported=True, cfg_threshold=1.0, refine_supported=True)
    assert (dropped.refine, dropped.mask, dropped.mask_crop) == (None, None, None)
    outpaint = _outpaint_cells(mask_crop=CROP)[0].request
    assert outpaint.applied(negative_prompt_supported=True, cfg_threshold=1.0).mask_crop is None
    assert outpaint.applied(
        negative_prompt_supported=True, cfg_threshold=1.0, inpaint_supported=True,
    ).mask_crop == outpaint.mask_crop


def test_the_denoise_size_is_the_requests_own_unless_cropped():
    plain = GenerateRequest(prompt="a fox", width=256, height=384, refine=7, mask="ab" * 32)
    assert plain.denoise_size() == (256, 384)
    with pytest.raises(ValueError, match="only the masked area's"):
        plain.denoise_size((512, 768))
    cropped = GenerateRequest(**{**plain.model_dump(), "mask_crop": CROP})
    assert cropped.denoise_size((1024, 1024)) == (1024, 1024)
    with pytest.raises(ValueError, match="working size comes from its mask's region"):
        cropped.denoise_size()
    # The output and every key stay at the request's own size.
    assert grid.cell_key(grid.Cell(request=cropped, seed=1))[-2] == "256x384@center"


def test_resume_more_seeds_and_reruns_key_a_cropped_row_alike(store):
    from backend import more_seeds
    from backend.schemas import ImageRecord

    source = store.save_image(Image.new("RGB", (256, 256)), GenerateRequest(prompt="src", width=256, height=256),
                              seed=9, duration_ms=1, model_id="m")
    mask = "ab" * 32
    plain = GenerateRequest(prompt="a fox", width=256, height=256, steps=8, refine=source.id, strength=0.5, mask=mask)
    cropped = GenerateRequest(**{**plain.model_dump(), "mask_crop": CROP})
    one = store.save_image(Image.new("RGB", (256, 256)), plain, seed=1, duration_ms=1, model_id="m")
    two = store.save_image(Image.new("RGB", (256, 256)), cropped, seed=2, duration_ms=1, model_id="m")
    with store._session() as conn:
        assert conn.execute("SELECT mask_crop FROM images WHERE id = ?", (two.id,)).fetchone()[0] == "bbox16:32@1"
    one, two = store.get_image(one.id), store.get_image(two.id)
    assert two.mask_crop is not None and two.mask_crop.key() == "bbox16:32@1"
    assert one.mask_crop is None
    done = store.completed_cells(["a fox"], 256, 256, "m")
    assert grid.cell_key(grid.Cell(request=plain, seed=1)) in done
    assert grid.cell_key(grid.Cell(request=cropped, seed=2)) in done
    assert grid.cell_key(grid.Cell(request=cropped, seed=1)) not in done
    assert grid.cell_key(grid.Cell(request=plain, seed=2)) not in done
    for record in (one, two):
        (key,) = [k for k in done if k[-1] == record.seed]
        assert more_seeds.settings_key(record) == key[:-1]
        # Re-render, Swap tags and More seeds build their cells here.
        rerun = grid.cell_from_record(record)
        assert rerun.request.mask_crop == record.mask_crop
        assert grid.cell_key(rerun) == key
    # A plain pass of the same source leaves no crop behind it.
    assert grid.cell_from_record(two, mask=None, mask_crop=None).request.mask_crop is None
    # A record never carries the crop without its source and mask.
    with pytest.raises(ValueError, match="beside its source and mask"):
        ImageRecord(**{**two.model_dump(), "mask": None})


def test_a_weight_axis_needs_an_adapter_to_be_an_axis():
    # Without one the weight does nothing, so the axis must collapse rather
    # than multiply the night by a number no pixel depends on.
    base = GenerateRequest(prompt="a fox", width=256, height=256, seed=1)
    assert len(grid.expand(base, lora_scale="0,0.5,1")) == 1
    cells = grid.expand(base.model_copy(update={"lora": "style.safetensors"}), lora_scale="0-1x0.5")
    assert [cell.request.lora_scale for cell in cells] == [0.0, 0.5, 1.0]
    assert "LoRA 0.5" in cells[1].label


# ------------------------------------------------------------------- the swap


class SwapPipeline(KleinLikePipeline):
    """Records what `load_lora_weights`/`set_adapters`/`unload` were asked for."""

    def __init__(self, fail: bool = False, fail_set_on: int | None = None):
        super().__init__()
        self.loaded: list[str] = []
        self.weights: list[list[float]] = []
        self.unloads = 0
        self.fail = fail
        # The n-th `set_adapters` (from 1) raises: a re-weighting that fails.
        self.fail_set_on = fail_set_on

    def load_lora_weights(self, path, adapter_name=None):
        if self.fail:
            raise RuntimeError("bad adapter")
        self.loaded.append(path)

    def set_adapters(self, names, weights):
        if len(self.weights) + 1 == self.fail_set_on:
            self.weights.append([])
            raise RuntimeError("bad weight")
        self.weights.append(list(weights))

    def unload_lora_weights(self):
        self.unloads += 1


def test_a_weight_change_costs_a_reweighting_not_a_reload(lora_dir):
    backend = loaded_backend(SwapPipeline())
    pipe = backend._pipe
    for weight in (0.25, 0.5, 0.5, 1.0):
        backend._apply_lora(
            pipe, GenerateRequest(prompt="x", lora="style.safetensors", lora_scale=weight)
        )
    # Loaded once; re-weighted for each new value and not for the repeat, which
    # is what makes `0-1x0.25` an ordinary sweep rather than five reloads.
    assert len(pipe.loaded) == 1
    assert pipe.weights == [[0.25], [0.5], [1.0]]
    # Clearing it takes the adapter off the live pipeline.
    backend._apply_lora(pipe, GenerateRequest(prompt="x"))
    assert pipe.unloads == 1 and backend._lora is None


def test_a_failed_injection_leaves_no_half_applied_adapter(lora_dir):
    backend = loaded_backend(SwapPipeline(fail=True))
    with pytest.raises(RuntimeError):
        backend._apply_lora(backend._pipe, GenerateRequest(prompt="x", lora="style.safetensors"))
    # The cell fails either way; what must not happen is every cell after it
    # running under an adapter nothing recorded.
    assert backend._lora is None and backend._pipe.unloads == 1


def test_a_failed_reweighting_forgets_the_adapter_it_had(lora_dir):
    # An adapter already attached at 0.5; the move to 0.8 fails, which takes
    # it off. The next cell asking for 0.5 again must load it afresh - were
    # the record left at 0.5 it would match, skip, and render with no adapter
    # under a row that names one.
    backend = loaded_backend(SwapPipeline(fail_set_on=2))
    pipe = backend._pipe

    def ask(weight):
        backend._apply_lora(
            pipe, GenerateRequest(prompt="x", lora="style.safetensors", lora_scale=weight)
        )

    ask(0.5)
    with pytest.raises(RuntimeError, match="bad weight"):
        ask(0.8)
    assert backend._lora is None and pipe.unloads == 1
    ask(0.5)
    assert len(pipe.loaded) == 2
    assert backend._lora == ("style.safetensors", 0.5)
    assert pipe.weights[-1] == [0.5]


def test_an_adapter_name_never_leaves_its_directory(lora_dir):
    assert loras.path_for("style.safetensors").name == "style.safetensors"
    assert [entry["name"] for entry in loras.available()] == ["style.safetensors"]
    with pytest.raises(ValueError, match="no LoRA named"):
        loras.path_for("missing.safetensors")
    # A path is refused by the schema, before it can reach the directory at all.
    for bad in ("../keys.safetensors", "sub/style.safetensors", "C:\\keys.safetensors"):
        with pytest.raises(ValueError):
            GenerateRequest(prompt="x", lora=bad)


# ----------------------------------------------------------------- the record


def test_the_row_and_the_png_carry_both(store, lora_dir):
    request = GenerateRequest(
        prompt="a fox", width=256, height=256, reference=[4, 9],
        lora="style.safetensors", lora_scale=0.75,
    )
    record = store.save_image(
        Image.new("RGB", (256, 256)), request, seed=3, duration_ms=10, model_id="test/model"
    )
    assert (record.reference, record.lora, record.lora_scale) == ([4, 9], "style.safetensors", 0.75)
    with Image.open(store.settings.outputs_dir / record.filename) as png:
        meta = json.loads(png.info["auradream"])
        assert meta["reference"] == [4, 9]
        assert (meta["lora"], meta["lora_scale"]) == ("style.safetensors", 0.75)
        assert "LoRA: style.safetensors:0.75" in png.info["parameters"]
        assert "Reference: 4,9" in png.info["parameters"]
    # The key built from the row is the key built from the cell, or a resumed
    # night would render every conditioned cell twice.
    done = store.completed_cells(["a fox"], 256, 256, "test/model")
    assert grid.cell_keys(grid.Cell(request=request, seed=3))[0] in done


# ------------------------------------------------------------------- the fit


# A FLUX.1-shaped transformer small enough to build with real weights: one
# double block, one single block, two heads of eight. Its `to_q` is 16 wide.
TINY_FLUX = {
    "_class_name": "FluxTransformer2DModel", "patch_size": 1, "in_channels": 4,
    "num_layers": 1, "num_single_layers": 1, "attention_head_dim": 8,
    "num_attention_heads": 2, "joint_attention_dim": 8, "pooled_projection_dim": 8,
    "guidance_embeds": False, "axes_dims_rope": [2, 3, 3],
}


def _adapter(path, modules, rank=2, prefix="transformer"):
    """A real safetensors file addressing `modules` as {name: (in, out)}."""
    import torch
    from safetensors.torch import save_file

    tensors = {}
    for name, (width_in, width_out) in modules.items():
        tensors[f"{prefix}.{name}.lora_A.weight"] = torch.zeros(rank, width_in)
        tensors[f"{prefix}.{name}.lora_B.weight"] = torch.zeros(width_out, rank)
    save_file(tensors, str(path))


@pytest.fixture
def tiny_flux(tmp_path, monkeypatch):
    """A checkpoint tree of configs alone, the way the fit reads one ahead of
    the load, and `hub_file` answering from it."""
    from backend.backends import loading

    tree = tmp_path / "checkpoint"
    (tree / "transformer").mkdir(parents=True)
    (tree / "model_index.json").write_text(json.dumps({
        "_class_name": "FluxPipeline", "transformer": ["diffusers", "FluxTransformer2DModel"],
        "vae": ["diffusers", "AutoencoderKL"],
    }))
    (tree / "transformer" / "config.json").write_text(json.dumps(TINY_FLUX))
    monkeypatch.setattr(loading, "hub_file", lambda model_id, filename: str(tree / filename))
    return tree


def test_the_fit_is_the_denoisers_own_module_list(lora_dir, tiny_flux):
    from diffusers import FluxPipeline

    from backend.backends import loading

    denoiser = loading.denoiser("any/id")
    # Built on the meta device from the config: the names and widths of the
    # real thing, and nothing a load would have cost.
    assert denoiser.pipeline is FluxPipeline and denoiser.component == "transformer"
    assert denoiser.class_name == "FluxTransformer2DModel"
    assert denoiser.layers["transformer_blocks.0.attn.to_q"] == (16, 16)
    assert denoiser.layers["single_transformer_blocks.0.attn.to_k"] == (16, 16)

    fits = {"transformer_blocks.0.attn.to_q": (16, 16), "single_transformer_blocks.0.attn.to_k": (16, 16)}
    _adapter(lora_dir / "style.safetensors", fits)
    assert loras.mismatch("style.safetensors", denoiser) is None

    # Z-Image's blocks are `layers.N.attention`: FLUX.1's names are not there.
    z_image = loras.Denoiser(FluxPipeline, "transformer", "ZImageTransformer2DModel",
                             {"layers.0.attention.to_q": (16, 16)})
    reason = loras.mismatch("style.safetensors", z_image)
    assert "2 modules ZImageTransformer2DModel has not got" in reason
    assert reason.endswith("such as single_transformer_blocks.0.attn.to_k")
    # Krea 2 has FLUX.1's block names at twice the width: the name matches
    # and the injection would fail on the shape, so the fit fails on it here.
    krea = loras.Denoiser(FluxPipeline, "transformer", "Krea2Transformer2DModel",
                          {name: (32, 32) for name in fits})
    assert "is 16->16 and Krea2Transformer2DModel's is 32->32" in loras.mismatch("style.safetensors", krea)
    # SDXL has no transformer to attach to at all.
    sdxl = loras.Denoiser(FluxPipeline, "unet", "UNet2DConditionModel", {"conv_in": (4, 320)})
    assert "attaches to transformer; FluxPipeline's denoiser is its unet" in loras.mismatch("style.safetensors", sdxl)
    # And a file that is not a LoRA says so rather than fitting by accident.
    (lora_dir / "style.safetensors").write_bytes(b"weights")
    assert "could not be read" in loras.mismatch("style.safetensors", denoiser)


def test_a_kohya_layout_is_read_the_way_the_injection_reads_it(lora_dir):
    # SDXL's kohya conversion stops at the old attention-processor spelling
    # and the adapter loader finishes it; the fit must compare the finished
    # names, or every kohya SDXL LoRA would look like a stranger.
    import torch
    from diffusers import StableDiffusionXLPipeline
    from safetensors.torch import save_file

    stem = "lora_unet_down_blocks_1_attentions_0_transformer_blocks_0_attn1_to_q"
    save_file({
        f"{stem}.lora_down.weight": torch.zeros(4, 640), f"{stem}.lora_up.weight": torch.zeros(640, 4),
        f"{stem}.alpha": torch.tensor(4.0),
        "lora_te1_text_model_encoder_layers_0_self_attn_q_proj.lora_down.weight": torch.zeros(4, 768),
        "lora_te1_text_model_encoder_layers_0_self_attn_q_proj.lora_up.weight": torch.zeros(768, 4),
    }, str(lora_dir / "style.safetensors"))
    found = loras.targets(lora_dir / "style.safetensors", StableDiffusionXLPipeline)
    assert found["unet"] == {"down_blocks.1.attentions.0.transformer_blocks.0.attn1.to_q": (640, 640)}
    assert "text_encoder" in found
    # The text encoder half is not the denoiser's business: the unet fits.
    unet = loras.Denoiser(StableDiffusionXLPipeline, "unet", "UNet2DConditionModel",
                          {"down_blocks.1.attentions.0.transformer_blocks.0.attn1.to_q": (640, 640)})
    assert loras.mismatch("style.safetensors", unet) is None


class FitPipeline(SwapPipeline):
    """A loaded pipeline with a real (tiny) FLUX transformer to match against."""

    transformer_name = "transformer"

    def __init__(self):
        super().__init__()
        from diffusers import FluxTransformer2DModel

        self.transformer = FluxTransformer2DModel.from_config(TINY_FLUX)

    @classmethod
    def lora_state_dict(cls, path, **kwargs):
        from diffusers import FluxPipeline

        return FluxPipeline.lora_state_dict(path, **kwargs)


def test_the_live_denoiser_answers_once_there_is_one(lora_dir):
    import torch

    backend = loaded_backend(FitPipeline())
    _adapter(lora_dir / "style.safetensors", {"transformer_blocks.0.attn.to_q": (16, 16)})
    assert backend.lora_mismatch("style.safetensors") is None
    _adapter(lora_dir / "other.safetensors", {"transformer_blocks.7.attn.to_q": (16, 16)})
    assert "FluxTransformer2DModel has not got" in backend.lora_mismatch("other.safetensors")

    # An adapter already attached wraps its target the way PEFT does - the
    # Linear moves to `to_q.base_layer` beside `to_q.lora_A.default` - and
    # the next adapter still addresses `to_q`.
    attn = backend._pipe.transformer.transformer_blocks[0].attn
    wrapped = torch.nn.Module()
    wrapped.base_layer = attn.to_q
    wrapped.lora_A = torch.nn.ModuleDict({"default": torch.nn.Linear(16, 2)})
    attn.to_q = wrapped
    backend._denoiser_cache = None
    denoiser = backend._denoiser()
    assert denoiser.layers["transformer_blocks.0.attn.to_q"] == (16, 16)
    assert not any("lora_A" in name for name in denoiser.layers)
    assert backend.lora_mismatch("style.safetensors") is None


def test_the_fit_goes_unchecked_where_no_config_can_be_read(lora_dir, monkeypatch):
    from backend.backends import single_file

    # Nothing loaded and the Hub out of reach (the conftest refuses it): an
    # unanswered question, not a refusal - the load will say what is wrong.
    backend = DiffusersBackend()
    assert backend.lora_mismatch("style.safetensors") is None
    # Asked again next time rather than remembered as unknown.
    assert backend._denoiser_cache == ("configs", None)
    # And never through the one path that would start a 7 GB conversion.
    def convert(*args, **kwargs):
        raise AssertionError("a listing must not convert a checkpoint")
    monkeypatch.setattr(single_file, "resolve_model", convert)
    assert backend.lora_mismatch("style.safetensors") is None


@pytest.fixture
def cpu_settings(monkeypatch):
    """A load the tests can run: no quantization, no offload, the CPU."""
    monkeypatch.setattr(
        backend_module, "settings",
        dataclasses.replace(backend_module.settings, quantization="none", offload="none", device="cpu"),
    )


def _held_build(monkeypatch):
    """The fit's meta-device build held open inside accelerate's patch until
    `release` is set; `entered` says it is in there."""
    import threading

    from diffusers import FluxTransformer2DModel

    entered, release = threading.Event(), threading.Event()
    build = FluxTransformer2DModel.from_config

    def held(cls, config, **kwargs):
        entered.set()
        assert release.wait(10)
        return build(config, **kwargs)

    monkeypatch.setattr(FluxTransformer2DModel, "from_config", classmethod(held))
    return entered, release


def test_a_load_waits_for_the_fits_meta_build_and_never_runs_under_its_patch(
    lora_dir, tiny_flux, cpu_settings, monkeypatch,
):
    # accelerate's init_empty_weights replaces Module.register_parameter for
    # every thread while the fit's skeleton is built: a load beside it had
    # torchao's fp8 weights moved to meta as it registered them, and failed
    # (`Float8Tensor.__new__() got multiple values for argument 'qdata'`).
    import threading

    import diffusers
    import torch

    original = torch.nn.Module.register_parameter
    entered, release = _held_build(monkeypatch)
    reached = threading.Event()
    seen = {}

    def from_pretrained(*args, **kwargs):
        reached.set()
        seen["patched"] = torch.nn.Module.register_parameter is not original
        seen["device"] = torch.nn.Linear(2, 2).weight.device.type
        return KleinLikePipeline()

    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", from_pretrained)
    listing = threading.Thread(target=lambda: seen.setdefault("fit", loading_denoiser()))
    listing.start()
    assert entered.wait(10)
    backend = DiffusersBackend()
    load = threading.Thread(target=backend.load)
    load.start()
    # The build is short; the load waits it out rather than start under it.
    assert not reached.wait(0.5)
    release.set()
    listing.join(10)
    load.join(10)
    assert reached.is_set() and backend.is_ready()
    assert seen["patched"] is False and seen["device"] == "cpu"
    assert seen["fit"].layers["transformer_blocks.0.attn.to_q"] == (16, 16)
    assert torch.nn.Module.register_parameter is original


def loading_denoiser():
    from backend.backends import loading

    return loading.denoiser("any/id")


def test_a_fit_asked_during_a_load_goes_unchecked_rather_than_wait(
    lora_dir, tiny_flux, cpu_settings, monkeypatch,
):
    # The other way round, the load is minutes: the listing does not wait it
    # out, and builds nothing under it - the adapter is listed unchecked, as
    # for a config out of reach, and the live denoiser answers after.
    import threading
    import time

    import diffusers
    import torch

    original = torch.nn.Module.register_parameter
    started, finish = threading.Event(), threading.Event()
    seen = {}
    pipe = FitPipeline()

    def from_pretrained(*args, **kwargs):
        started.set()
        assert finish.wait(10)
        seen["patched"] = torch.nn.Module.register_parameter is not original
        return pipe

    monkeypatch.setattr(diffusers.DiffusionPipeline, "from_pretrained", from_pretrained)
    built = []
    monkeypatch.setattr(
        diffusers.FluxTransformer2DModel, "from_config",
        classmethod(lambda cls, config, **kwargs: built.append(config)),
    )
    _adapter(lora_dir / "other.safetensors", {"transformer_blocks.7.attn.to_q": (16, 16)})
    backend = DiffusersBackend()
    load = threading.Thread(target=backend.load)
    load.start()
    assert started.wait(10)
    began = time.monotonic()
    assert backend.lora_mismatch("other.safetensors") is None
    assert time.monotonic() - began < 2
    assert built == [] and backend._denoiser_cache == ("configs", None)
    finish.set()
    load.join(10)
    assert backend.is_ready() and seen["patched"] is False
    # Asked again once loaded: the live denoiser has no block 7.
    assert "FluxTransformer2DModel has not got" in backend.lora_mismatch("other.safetensors")
    assert built == []


def test_two_meta_builds_never_overlap(lora_dir, tiny_flux):
    # Each build puts back what it found on entry: overlapping, the one that
    # left last restored the other's patch, and every parameter registered
    # in the process from then on - the next load's - went to meta.
    import threading

    import torch
    from diffusers import FluxTransformer2DModel

    original = torch.nn.Module.register_parameter
    calls = []
    entered, release = threading.Event(), threading.Event()
    build = FluxTransformer2DModel.from_config

    def held(cls, config, **kwargs):
        calls.append(threading.current_thread().name)
        if len(calls) == 1:
            entered.set()
            assert release.wait(10)
        return build(config, **kwargs)

    mp = pytest.MonkeyPatch()
    mp.setattr(FluxTransformer2DModel, "from_config", classmethod(held))
    try:
        first = threading.Thread(target=loading_denoiser, name="first")
        second = threading.Thread(target=loading_denoiser, name="second")
        first.start()
        assert entered.wait(10)
        second.start()
        second.join(0.5)
        # Waiting its turn, not building inside the first one's patch.
        assert second.is_alive() and calls == ["first"]
        release.set()
        first.join(10)
        second.join(10)
    finally:
        mp.undo()
    assert calls == ["first", "second"]
    assert torch.nn.Module.register_parameter is original


def test_a_single_file_checkpoint_is_read_from_its_cached_conversion(tmp_path, monkeypatch):
    from backend.backends import single_file

    monkeypatch.setattr(single_file, "cache_root", lambda: tmp_path)
    assert single_file.converted_tree(single_file.ILLUSTRIOUS_ID) is None
    assert single_file.converted_tree("black-forest-labs/FLUX.1-dev") is None
    target, marker, recipe = single_file._target()
    target.mkdir()
    (target / "model_index.json").write_text("{}")
    marker.write_text(recipe, encoding="utf-8")
    assert single_file.converted_tree(single_file.ILLUSTRIOUS_ID) == str(target)
    # A tree from another recipe is not this one.
    marker.write_text(recipe + "x", encoding="utf-8")
    assert single_file.converted_tree(single_file.ILLUSTRIOUS_ID) is None
