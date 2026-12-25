"""Then refine: a refine pass of every image a job makes, right after it.

The pure parts. The pass itself is Mass refine's (`refine_batch.plan`),
built in the worker from each record once it is saved, so its source is a
gallery id like any pass's; what is here is what the submit checks and
prices before there is a record - a stand-in pass of a cell's request -
and the run the passes are saved under.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from .grid import Cell, CellKey, cell_from_record, cell_key
from .refine import scaled
from .refine_batch import plan, too_big
from .config import settings
from . import refine_qualification
from .model_selection import current_model_id
from .schemas.generate import GenerateRequest, ThenRefine, default_strength
from .schemas.gallery import ImageRecord


def resolved(spec: ThenRefine) -> ThenRefine:
    """`spec` with its strength filled as the running checkpoint's own where
    it names none: what the job runs, the run id names and the page says."""
    if spec.strength is not None:
        return spec
    return spec.model_copy(update={"strength": default_strength()})


def stand_in(request: GenerateRequest, spec: ThenRefine) -> GenerateRequest:
    """The pass a cell of `request` would get, before any image exists: the
    pass's size, strength and steps, one image, a placeholder source. For
    the checks and the estimates only - never queued, never saved; the real
    pass is `refine_batch.plan` of the saved record, which makes the same
    request with the record's own id."""
    if request.edit is not None:
        raise ValueError("Then refine cannot follow an instruction edit")
    if request.spatial_conditioning is not None:
        raise ValueError("Refine the saved image separately when using spatial conditioning.")
    width, height = scaled(request.width, request.height, spec.scale)
    return request.model_copy(update={
        "width": width, "height": height, "num_images": 1, "runs": 1,
        "refine": 1, "strength": spec.strength, "steps": spec.steps or request.steps,
        "reference": [], "mask": None, "outpaint": None, "mask_crop": None, "upscaler": None, "detailer": None,
        "crop_anchor": "center",
    })


def execution_units(
    cells: list[Cell], spec: ThenRefine | None, selected: frozenset[int] | None = None,
) -> list[Cell]:
    """The calls a job of `cells` makes, in run order: each cell and, with
    Then refine, a stand-in pass per image after it. What the grid preview,
    the CLI and the queue's stored estimate price, so the expansion is
    written once."""
    units = []
    for index, cell in enumerate(cells):
        units.append(cell)
        if spec is not None and (selected is None or index in selected):
            units.extend([Cell(request=stand_in(cell.request, spec), seed=cell.seed)] * cell.request.num_images)
    return units


def refusal(
    requests: list[GenerateRequest], spec: ThenRefine, unavailable: str | None,
    *, model_id: str | None = None,
) -> str | None:
    """Why these cells cannot each be followed by a pass, in words, or None.
    `unavailable` is `submission.refine_unavailable`'s answer."""
    if unavailable is not None:
        return unavailable
    model_id = model_id if model_id is not None else current_model_id(settings)
    seen = set()
    for request in requests:
        if request.edit is not None:
            return "Then refine cannot follow an instruction edit"
        if request.spatial_conditioning is not None:
            return "Refine the saved image separately when using spatial conditioning."
        if request.refine is not None:
            what = (
                "an outpaint" if request.outpaint is not None
                else "an inpaint" if request.mask is not None else "a refine pass"
            )
            return f"Then refine follows a direct render; this is already {what} of #{request.refine}"
        if refine_qualification.applies(model_id):
            # Validate every base, including later CFG/strength cells sharing
            # one size. The stand-in id is never opened as a gallery source.
            probe = stand_in(request, spec)
            bounded = (refine_qualification.request_refusal(model_id, probe)
                       or refine_qualification.source_refusal(model_id, (request.width, request.height)))
            if bounded is not None:
                return bounded
        key = request.width, request.height, request.steps
        if key in seen:
            continue
        seen.add(key)
        width, height = scaled(request.width, request.height, spec.scale)
        if too_big(width, height):
            return (
                f"{request.width}×{request.height} at {spec.scale:g}× is {width}×{height}, past the "
                f"{settings.refine_max_side}-pixel side and "
                f"{settings.refine_max_pixels / 1e6:.1f} MP a refine pass takes"
            )
        probe = stand_in(request, spec)
        try:
            probe.check_budget()
        except ValueError as exc:
            return str(exc)
        try:
            probe.check_refine_steps()
        except ValueError:
            return (
                f"strength {spec.strength:g} of {probe.steps} steps leaves no step; "
                "set the pass's Steps or raise the strength"
            )
    return None


def plan_passes(records: list[ImageRecord], spec: ThenRefine) -> list[Any]:
    """Each record's pass, as Mass refine plans it (`refine_batch.plan`) on
    the running checkpoint, a `Planned` each: the one place a Then refine
    pass is built - by the worker after a base's save, and by Finish run for
    a base saved without its pass."""
    from .model_defaults import defaults_for
    from .model_selection import current_model_id

    strength = resolved(spec).strength
    assert strength is not None, "a resolved spec names its strength"
    running = current_model_id(settings)
    return [
        plan(
            record, running=running, profile=defaults_for(running), scale=spec.scale,
            strength=strength, steps=spec.steps, include_foreign=False, skip_passes=False,
        )
        for record in records
    ]


def retained(metadata: dict[str, Any]) -> ThenRefine | None:
    """A retained job's Then refine (`storage.retained_run_metadata`), without
    the pass run id beside it, or None for a job that carried none: what
    Finish run and More seeds read a run's spec from."""
    saved = metadata.get("then_refine")
    if not isinstance(saved, dict):
        return None
    return ThenRefine.model_validate({k: v for k, v in saved.items() if k != "pass_run_id"})


def matches_source(record: ImageRecord, intended: set[CellKey]) -> bool:
    """Whether a saved base was one of a mixed job's selected images."""
    try:
        return cell_key(cell_from_record(record)) in intended
    except ValueError:
        return False


def spec_key(spec: ThenRefine | None) -> tuple[tuple[str, Any], ...] | None:
    """`spec` as a hashable key: More seeds' jobs keep one spec each."""
    return None if spec is None else tuple(sorted(spec.model_dump().items()))


def words(spec: ThenRefine) -> str:
    """The spec as the page says it: "1.5× at 0.4", its steps where set."""
    steps = f", {spec.steps} steps" if spec.steps else ""
    return f"{spec.scale:g}× at {spec.strength:g}{steps}"


def queued_cell(outcome: Any) -> Cell:
    """Return a planned pass cell, raising its refusal words if it cannot run."""
    from .refine_batch import QUEUED

    if outcome.status != QUEUED:
        raise ValueError(outcome.detail or outcome.status)
    return outcome.cell


def pass_run_id(base_run_id: str, spec: ThenRefine) -> str:
    """The run the passes are saved under, separate from their bases and
    the same for every job that continues the base run, so a
    Resume or a Finish of it joins the passes already made."""
    definition = {
        "then_refine_of": base_run_id, "scale": spec.scale,
        "strength": spec.strength, "steps": spec.steps,
    }
    return hashlib.sha1(json.dumps(definition, sort_keys=True).encode()).hexdigest()[:12]
