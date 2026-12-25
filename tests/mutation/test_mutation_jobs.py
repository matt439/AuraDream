"""Targeted mutation-killing tests for backend/jobs.py (lines 75-490)."""
from __future__ import annotations

import asyncio
import errno
import sqlite3
from types import SimpleNamespace

import pytest
from PIL import Image

from backend import jobs as jobs_mod
from backend import storage
from backend.detailer import StoredDetailer
from backend.grid import Cell
from backend.jobs import (
    Job,
    JobManager,
    _EventSubscriber,
    _SubmitOptions,
    _build_run_definition,
    _cell_masks,
    _validate_detailer_cells,
    disk_full,
)
from backend.schemas import GenerateRequest, ThenRefine
from backend.seeds import wrap_seed
from tests.fakes import FakeBackend
from tests.helpers.detailer_helpers import plan_for


def _make_source(store, *, width=256, height=256, prompt="a cat"):
    return store.save_image(
        Image.new("RGB", (width, height), (40, 80, 120)),
        GenerateRequest(prompt=prompt, width=width, height=height, steps=1),
        seed=1,
        duration_ms=10,
        model_id="test/model",
        quantization="fp8",
        run_id="src-run",
        batch=1,
    )


def _detailer_cells(plan):
    return [
        Cell(
            request=GenerateRequest(
                prompt=plan.recipe["prompt"],
                width=plan.source.width,
                height=plan.source.height,
                steps=plan.recipe["steps"],
                guidance_scale=plan.recipe["guidance_scale"],
                refine=plan.source_id,
                strength=plan.recipe["strength"],
                mask=plan.masks[i],
                detailer=StoredDetailer(plan=plan, pass_index=i),
            ),
            seed=wrap_seed(plan.base_seed + i),
        )
        for i in range(len(plan.accepted))
    ]


def _options(**overrides) -> _SubmitOptions:
    defaults = dict(
        run_id=None,
        budget_minutes=None,
        grid=False,
        prompt_template=None,
        comparison=False,
        swap=None,
        refine_batch=None,
        more_seeds=None,
        then_refine=None,
        pass_sources=None,
        detailer=None,
        then_refine_cells=None,
    )
    defaults.update(overrides)
    return _SubmitOptions(**defaults)


# --- L87, L91: disk_full -----------------------------------------------------


def test_disk_full_sqlite_errorcode_without_message():
    err = sqlite3.OperationalError("write failed")
    err.sqlite_errorcode = sqlite3.SQLITE_FULL
    assert "disk is full" not in str(err)
    assert disk_full(err) is True


def test_disk_full_sqlite_message_and_non_full():
    msg_err = sqlite3.OperationalError("database or disk is full")
    msg_err.sqlite_errorcode = sqlite3.SQLITE_IOERR
    assert disk_full(msg_err) is True

    other_err = sqlite3.OperationalError("database is locked")
    other_err.sqlite_errorcode = sqlite3.SQLITE_BUSY
    assert disk_full(other_err) is False


def test_disk_full_oserror_enospc_vs_eacces():
    enospc = OSError(errno.ENOSPC, "no space left")
    assert getattr(enospc, "winerror", None) is None
    assert disk_full(enospc) is True

    eacces = OSError(errno.EACCES, "permission denied")
    assert getattr(eacces, "winerror", None) is None
    assert disk_full(eacces) is False


def test_disk_full_non_storage_error_is_false():
    assert disk_full(RuntimeError("database or disk is full")) is False


# --- L105: _cell_masks -------------------------------------------------------


def test_cell_masks_requires_both_refine_and_mask(store):
    source = _make_source(store)
    plan = plan_for(source, regions=2)
    mask_a = "a" * 64
    mask_b = "b" * 64

    cells = [
        Cell(request=GenerateRequest.model_construct(refine=1, mask=mask_a, detailer=None), seed=1),
        Cell(request=GenerateRequest.model_construct(refine=1, mask=None, detailer=None), seed=2),
        Cell(request=GenerateRequest.model_construct(refine=None, mask=mask_b, detailer=None), seed=3),
    ]
    assert _cell_masks(cells) == {mask_a}

    detailer_cell = Cell(
        request=GenerateRequest.model_construct(
            refine=source.id,
            mask=plan.masks[0],
            detailer=StoredDetailer(plan=plan, pass_index=0),
        ),
        seed=plan.base_seed,
    )
    assert _cell_masks([detailer_cell]) == set(plan.masks)


# --- L161-L173: _validate_detailer_cells -------------------------------------


def test_validate_detailer_cells_accepts_valid_plan(store):
    source = _make_source(store)
    plan = plan_for(source, regions=2)
    cells = _detailer_cells(plan)

    validated, group_id, is_grid = _validate_detailer_cells(cells, plan, [], None, None)
    assert validated == plan
    assert group_id == plan.group_id
    assert is_grid is False

    validated2, group_id2, is_grid2 = _validate_detailer_cells(cells, plan, [], None, plan.group_id)
    assert validated2 == plan
    assert group_id2 == plan.group_id
    assert is_grid2 is False


@pytest.mark.parametrize(
    "case",
    [
        "sources",
        "then_refine",
        "empty_cells",
        "wrong_len",
        "source_id_none",
        "wrong_run_id",
        "wrong_refine",
        "wrong_mask",
        "wrong_width",
        "wrong_height",
        "wrong_seed",
        "num_images",
        "runs",
        "edit_set",
        "outpaint_set",
        "mask_crop_set",
        "detailer_none",
        "wrong_plan",
        "wrong_pass_index",
    ],
)
def test_validate_detailer_cells_guards(store, case):
    source = _make_source(store)
    plan = plan_for(source, regions=2)
    cells = _detailer_cells(plan)
    sources: list[int] = []
    then_refine: ThenRefine | None = None
    run_id: str | None = plan.group_id

    if case == "sources":
        sources = [source.id]
    elif case == "then_refine":
        then_refine = ThenRefine()
    elif case == "empty_cells":
        cells = []
    elif case == "wrong_len":
        cells = cells[:1]
    elif case == "source_id_none":
        plan = plan.model_copy(update={"source_id": None})
    elif case == "wrong_run_id":
        run_id = "different-run-id"
    elif case == "wrong_refine":
        cells[0] = Cell(cells[0].request.model_copy(update={"refine": source.id + 99}), cells[0].seed)
    elif case == "wrong_mask":
        cells[0] = Cell(cells[0].request.model_copy(update={"mask": plan.masks[1]}), cells[0].seed)
    elif case == "wrong_width":
        cells[0] = Cell(cells[0].request.model_copy(update={"width": plan.source.width + 64}), cells[0].seed)
    elif case == "wrong_height":
        cells[0] = Cell(cells[0].request.model_copy(update={"height": plan.source.height + 64}), cells[0].seed)
    elif case == "wrong_seed":
        cells[0] = Cell(cells[0].request, wrap_seed(plan.base_seed + 99))
    elif case == "num_images":
        cells[0] = Cell(cells[0].request.model_copy(update={"num_images": 2}), cells[0].seed)
    elif case == "runs":
        cells[0] = Cell(cells[0].request.model_copy(update={"runs": 2}), cells[0].seed)
    elif case == "edit_set":
        cells[0] = Cell(cells[0].request.model_copy(update={"edit": object()}), cells[0].seed)
    elif case == "outpaint_set":
        cells[0] = Cell(cells[0].request.model_copy(update={"outpaint": object()}), cells[0].seed)
    elif case == "mask_crop_set":
        cells[0] = Cell(cells[0].request.model_copy(update={"mask_crop": object()}), cells[0].seed)
    elif case == "detailer_none":
        cells[0] = Cell(cells[0].request.model_copy(update={"detailer": None}), cells[0].seed)
    elif case == "wrong_plan":
        other_plan = plan.model_copy(update={"padding": plan.padding + 1})
        cells[0] = Cell(
            cells[0].request.model_copy(
                update={"detailer": StoredDetailer(plan=other_plan, pass_index=0)}
            ),
            cells[0].seed,
        )
    elif case == "wrong_pass_index":
        cells[0] = Cell(
            cells[0].request.model_copy(
                update={"detailer": StoredDetailer(plan=plan, pass_index=1)}
            ),
            cells[0].seed,
        )

    if case in ("sources", "then_refine", "empty_cells", "wrong_len", "source_id_none"):
        expected = "one complete accepted plan"
    elif case == "wrong_run_id":
        expected = "run id must match"
    else:
        expected = "must match its frozen source, mask and region"

    with pytest.raises(ValueError, match=expected):
        _validate_detailer_cells(cells, plan, sources, then_refine, run_id)


# --- L188: _build_run_definition origin for more_seeds -----------------------


def test_build_run_definition_origin_more_seeds():
    job = Job("j1", GenerateRequest(prompt="p", width=256, height=256, steps=1))
    selected = SimpleNamespace(model_id="test/model", quantization="fp8")

    # Falsy 0 is still not None, so origin must be "more_seeds".
    defn_zero = _build_run_definition(job, selected, _options(more_seeds=0, refine_batch=0.5), [])
    assert defn_zero["origin"] == "more_seeds"

    defn_pos = _build_run_definition(job, selected, _options(more_seeds=5, refine_batch=0.5), [])
    assert defn_pos["origin"] == "more_seeds"

    defn_none = _build_run_definition(job, selected, _options(more_seeds=None, refine_batch=0.5), [])
    assert defn_none["origin"] == "refine_batch"


# --- L239: _EventSubscriber.empty --------------------------------------------


def test_event_subscriber_empty_checks_every_slot():
    sub = _EventSubscriber()
    assert sub.empty() is True

    sub_durable = _EventSubscriber()
    sub_durable.push({"type": "status", "status": "running"})
    assert sub_durable.empty() is False

    sub_progress = _EventSubscriber()
    sub_progress.push({"type": "progress", "step": 1})
    assert sub_progress.empty() is False

    sub_preview = _EventSubscriber()
    sub_preview.push({"type": "preview", "url": "data:image/png;base64,"})
    assert sub_preview.empty() is False


# --- L409: restore_images_async empty candidates fast-return -----------------


def test_restore_images_async_empty_candidates_skips_to_thread(monkeypatch):
    manager = JobManager(FakeBackend())
    job = Job("j-refine", GenerateRequest(prompt="p", width=256, height=256, steps=1))
    job.deleted.add(10)
    job.images.append({"id": 11, "refine": 10, "refine_missing": True, "refine_binned": True})
    manager._jobs[job.id] = job

    calls = 0

    async def forbid_to_thread(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("to_thread must not be called when candidates is empty")

    monkeypatch.setattr(jobs_mod.asyncio, "to_thread", forbid_to_thread)
    asyncio.run(manager.restore_images_async([10]))

    assert calls == 0
    assert 10 not in job.deleted
    assert job.images[0]["refine_missing"] is False
    assert job.images[0]["refine_binned"] is False


# --- L427-L449: forget_images, restore_images_async, restore_images ----------


def test_forget_images_marks_deleted_and_sources():
    manager = JobManager(FakeBackend())
    job = Job("j-forget", GenerateRequest(prompt="p", width=256, height=256, steps=1))
    job.images.extend([
        {"id": 1, "edit": {"source": 100}},
        {"id": 2, "tiled_refine": {"source": 100}},
        {"id": 3, "refine": 100},
        {"id": 4, "edit": {"source": 200}, "tiled_refine": {"source": 200}, "refine": 200},
    ])
    manager._jobs[job.id] = job

    manager.forget_images([100, 1], binned=True)
    assert job.deleted == {1}
    assert job.images[0]["edit_missing"] is True
    assert job.images[0]["edit_binned"] is True
    assert job.images[1]["tiled_refine_missing"] is True
    assert job.images[1]["tiled_refine_binned"] is True
    assert job.images[2]["refine_missing"] is True
    assert job.images[2]["refine_binned"] is True
    assert "edit_missing" not in job.images[3]
    assert "tiled_refine_missing" not in job.images[3]
    assert "refine_missing" not in job.images[3]

    manager.forget_images([200], binned=False)
    assert job.images[3]["edit_missing"] is True
    assert job.images[3]["edit_binned"] is False
    assert job.images[3]["tiled_refine_missing"] is True
    assert job.images[3]["tiled_refine_binned"] is False
    assert job.images[3]["refine_missing"] is True
    assert job.images[3]["refine_binned"] is False


@pytest.mark.parametrize(
    ("record_value", "exp_edit_missing", "exp_edit_binned", "exp_tiled_missing", "exp_tiled_binned"),
    [
        (None, True, False, True, False),
        (SimpleNamespace(edit_missing=False, edit_binned=False, tiled_refine_missing=False, tiled_refine_binned=False), False, False, False, False),
        (SimpleNamespace(edit_missing=True, edit_binned=False, tiled_refine_missing=True, tiled_refine_binned=False), True, False, True, False),
        (SimpleNamespace(edit_missing=False, edit_binned=True, tiled_refine_missing=False, tiled_refine_binned=True), False, True, False, True),
        (SimpleNamespace(edit_missing=True, edit_binned=True, tiled_refine_missing=True, tiled_refine_binned=True), True, True, True, True),
    ],
)
def test_restore_images_and_async_truth_table(
    monkeypatch,
    record_value,
    exp_edit_missing,
    exp_edit_binned,
    exp_tiled_missing,
    exp_tiled_binned,
):
    for use_async in (False, True):
        manager = JobManager(FakeBackend())
        job = Job("j-restore", GenerateRequest(prompt="p", width=256, height=256, steps=1))
        job.deleted.add(50)
        job.images.extend([
            {
                "id": 10,
                "edit": {"source": 50},
                "edit_missing": not exp_edit_missing,
                "edit_binned": not exp_edit_binned,
            },
            {
                "id": 20,
                "tiled_refine": {"source": 50},
                "tiled_refine_missing": not exp_tiled_missing,
                "tiled_refine_binned": not exp_tiled_binned,
            },
            {
                "id": 30,
                "refine": 50,
                "refine_missing": True,
                "refine_binned": True,
            },
            {
                "id": 40,
                "edit": {"source": 999},
                "edit_missing": True,
                "edit_binned": True,
                "tiled_refine": {"source": 999},
                "tiled_refine_missing": True,
                "tiled_refine_binned": True,
            },
        ])
        manager._jobs[job.id] = job
        monkeypatch.setattr(storage, "get_image", lambda image_id: record_value)

        if use_async:
            asyncio.run(manager.restore_images_async([50]))
        else:
            manager.restore_images([50])

        assert 50 not in job.deleted
        assert job.images[0]["edit_missing"] is exp_edit_missing
        assert job.images[0]["edit_binned"] is exp_edit_binned
        assert job.images[1]["tiled_refine_missing"] is exp_tiled_missing
        assert job.images[1]["tiled_refine_binned"] is exp_tiled_binned
        assert job.images[2]["refine_missing"] is False
        assert job.images[2]["refine_binned"] is False
        assert job.images[3]["edit_missing"] is True
        assert job.images[3]["edit_binned"] is True
        assert job.images[3]["tiled_refine_missing"] is True
        assert job.images[3]["tiled_refine_binned"] is True


def test_restore_images_async_handles_storage_error(monkeypatch):
    manager = JobManager(FakeBackend())
    job = Job("j-err", GenerateRequest(prompt="p", width=256, height=256, steps=1))
    job.images.extend([
        {"id": 10, "edit": {"source": 50}, "edit_missing": False, "edit_binned": True},
        {"id": 20, "tiled_refine": {"source": 50}, "tiled_refine_missing": False, "tiled_refine_binned": True},
    ])
    manager._jobs[job.id] = job

    def boom(image_id):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(storage, "get_image", boom)
    asyncio.run(manager.restore_images_async([50]))

    assert job.images[0]["edit_missing"] is True
    assert job.images[0]["edit_binned"] is False
    assert job.images[1]["tiled_refine_missing"] is True
    assert job.images[1]["tiled_refine_binned"] is False


# --- L464-L478: planned_keys gating ------------------------------------------


@pytest.mark.parametrize(
    ("editable", "tileable"),
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_planned_keys_gates_edit_and_tiled_refine(monkeypatch, editable, tileable):
    backend = FakeBackend()
    monkeypatch.setattr(backend, "instruction_edit_refusal", lambda selected: None if editable else "no edit")
    monkeypatch.setattr(backend, "tiled_refine_refusal", lambda selected: None if tileable else "no tiled")
    monkeypatch.setattr(backend, "applied", lambda req: req)

    manager = JobManager(backend)

    plain_cell = Cell(
        request=GenerateRequest.model_construct(
            prompt="plain", width=256, height=256, steps=1, edit=None, tiled_refine=None,
        ),
        seed=1,
    )
    edit_cell = Cell(
        request=GenerateRequest.model_construct(
            prompt="edit", width=256, height=256, steps=1, edit=object(), tiled_refine=None,
        ),
        seed=2,
    )
    tiled_cell = Cell(
        request=GenerateRequest.model_construct(
            prompt="tiled", width=256, height=256, steps=1, edit=None, tiled_refine=object(),
        ),
        seed=3,
    )

    monkeypatch.setattr(jobs_mod, "cell_keys", lambda cell: {(cell.request.prompt, cell.seed)})

    job = Job("j-plan", GenerateRequest(prompt="p", width=256, height=256, steps=1), status="queued")
    job.cells = [plain_cell, edit_cell, tiled_cell]
    manager._jobs[job.id] = job
    manager._pending.append(job.id)

    planned = manager.planned_keys()
    keys = planned.get((256, 256), set())

    expected = {("plain", 1)}
    if editable:
        expected.add(("edit", 2))
    if tileable:
        expected.add(("tiled", 3))
    assert keys == expected


def test_planned_keys_detailer_concrete_selection(monkeypatch):
    backend = FakeBackend()
    monkeypatch.setattr(backend, "instruction_edit_refusal", lambda selected: None)
    monkeypatch.setattr(backend, "tiled_refine_refusal", lambda selected: None)
    monkeypatch.setattr(backend, "applied", lambda req: req)
    monkeypatch.setattr(jobs_mod, "cell_keys", lambda cell: {(cell.request.prompt, cell.seed)})

    c0 = Cell(GenerateRequest.model_construct(prompt="c0", width=256, height=256, edit=None, tiled_refine=None), 10)
    c1 = Cell(GenerateRequest.model_construct(prompt="c1", width=256, height=256, edit=None, tiled_refine=None), 11)
    live = Cell(GenerateRequest.model_construct(prompt="live", width=256, height=256, edit=None, tiled_refine=None), 12)

    # Case 1: queued detailer with no detailer_cell -> first cell only
    m1 = JobManager(backend)
    j1 = Job("d1", GenerateRequest(prompt="p", width=256, height=256, steps=1), status="queued")
    j1.detailer = object()
    j1.detailer_cell = None
    j1.cells = [c0, c1]
    m1._jobs[j1.id] = j1
    m1._pending.append(j1.id)
    assert m1.planned_keys() == {(256, 256): {("c0", 10)}}

    # Case 2: detailer with explicit detailer_cell -> detailer_cell only
    m2 = JobManager(backend)
    j2 = Job("d2", GenerateRequest(prompt="p", width=256, height=256, steps=1), status="running")
    j2.detailer = object()
    j2.detailer_cell = live
    j2.cells = [c0, c1]
    m2._jobs[j2.id] = j2
    assert m2.planned_keys() == {(256, 256): {("live", 12)}}

    # Case 3: running detailer with no detailer_cell -> none
    m3 = JobManager(backend)
    j3 = Job("d3", GenerateRequest(prompt="p", width=256, height=256, steps=1), status="running")
    j3.detailer = object()
    j3.detailer_cell = None
    j3.cells = [c0, c1]
    m3._jobs[j3.id] = j3
    assert m3.planned_keys() == {}
