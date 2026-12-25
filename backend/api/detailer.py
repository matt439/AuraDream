"""Explicit CPU region review and one-source serial detail inpaint admission."""
from __future__ import annotations

import asyncio
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from time import monotonic
from typing import Any, TypeVar

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .. import detailer, model_selection, storage, submission
from ..app_context import AppServices
from ..detailer.admission import load_source
from ..detailer.detectors import DetailerDetectorError, DetailerDetectors
from ..execution import require_configured_loader_available
from ..grid import Cell
from ..instruction_edit import InstructionEditSource
from ..jobs import BackendBusy
from ..model_defaults import inpaint_family
from ..model_selection import current_settings
from ..refusal_codes import DETAILER_RECEIPT, DETAILER_STALE
from ..refusals import Refused, refusal
from ..schemas.generate import GenerateSubmission, JobAccepted, error_detail
from ..seeds import MAX_SEED, random_seed, wrap_seed

T = TypeVar("T")
PREVIEW_TTL = 600.0
MAX_PREVIEWS = 16
THRESHOLD = 0.5
NMS_IOU = 0.5
PADDING = 16
FEATHER = 8


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Prepare(_Request):
    detector: str = Field(min_length=1, max_length=128)


class Preview(_Request):
    detector: str | None = Field(default=None, min_length=1, max_length=128)
    source: int = Field(ge=1)
    model_revision: int | None = Field(default=None, ge=0)


class Review(_Request):
    receipt: str = Field(min_length=1, max_length=128)
    region_id: str | None = Field(default=None, min_length=1, max_length=128)
    kind: detailer.Kind | None = None
    box: tuple[StrictInt, StrictInt, StrictInt, StrictInt] | None = None


class Recipe(_Request):
    prompt: str = Field(min_length=1, max_length=4000)
    negative_prompt: str | None = Field(default=None, max_length=4000)
    steps: int | None = Field(default=None, ge=1, le=100)
    guidance_scale: float | None = Field(default=None, ge=0, le=20)
    strength: float | None = None
    seed: int | None = Field(default=None, ge=0, le=MAX_SEED)
    lora: str | None = Field(default=None, max_length=200)
    lora_scale: float = Field(default=1, ge=0, le=2)


class Submit(_Request):
    receipt: str = Field(min_length=1, max_length=128)
    accepted: list[str] = Field(max_length=detailer.MAX_REGIONS)
    recipe: Recipe


@dataclass(frozen=True)
class _Preview:
    source_id: int
    source: InstructionEditSource
    revision: int
    candidates: Sequence[detailer.ReviewRegion]
    detectors: list[detailer.DetectorFacts]
    expires: float
    detector: str | None


def detectors_for(services: AppServices) -> DetailerDetectors:
    """Cold construction; the fake server replaces this seam, never downloads."""
    return DetailerDetectors(services.settings().db_path.parent / "auradream.detailer")


async def _reason(services: AppServices) -> str | None:
    if inpaint_family(services.model_id()) != "StableDiffusionXLPipeline":
        return "Detail faces and hands currently uses a supported SDXL checkpoint. Select one in Models."
    return await submission.inpaint_unavailable(services)


async def _idle(services: AppServices, work: Callable[[Callable[[], bool]], T]) -> T:
    """Keep CPU work admitted until its daemon has actually unwound."""
    cancelled = threading.Event()
    task = asyncio.create_task(services.jobs().run_when_idle(
        lambda: work(cancelled.is_set), holder="detailer", daemon=True,
    ))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        cancelled.set()
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except Exception:
                break
        if task.done() and not task.cancelled():
            task.exception()
        raise


def _mask_hashes(preview: _Preview, regions: list[detailer.ReviewRegion]) -> list[str]:
    hashes = []
    for region in regions:
        with detailer.region_mask(preview.source.width, preview.source.height, region, PADDING, FEATHER) as mask:
            digest, _ = storage.store_mask(mask)
            hashes.append(digest)
    return hashes


def _review_payload(token: str, preview: _Preview) -> dict[str, Any]:
    regions = preview.candidates
    width, height = preview.source.width, preview.source.height
    boxes = {region.id: detailer.mask_box(width, height, region, PADDING) for region in regions}
    return {
        "receipt": token, "source": preview.source_id, "width": width, "height": height,
        "detector": preview.detector, "expires_in": max(0.0, preview.expires - monotonic()),
        "regions": [{
            **region.model_dump(mode="json"),
            "mask_box": boxes[region.id],
            "overlaps": [other.id for other in regions if other.id != region.id and detailer.overlap(boxes[region.id], boxes[other.id]) > 0],
        } for region in regions],
    }


def _review_regions(request: Review, preview: _Preview) -> list[detailer.ReviewRegion]:
    by_id = {region.id: region for region in preview.candidates}
    box = request.box
    if box is not None and not detailer.in_source(box, preview.source.width, preview.source.height):
        raise ValueError("Choose a nonempty box inside the source pixels.")
    if request.region_id is None:
        if request.kind is None or box is None:
            raise ValueError("Choose Face or Hand and give its pixel bounds.")
        if sum(isinstance(region, detailer.DrawnRegion) for region in by_id.values()) >= detailer.MAX_REGIONS:
            raise ValueError("Remove a drawn region before adding another.")
        region_id = next(f"drawn-{number}" for number in range(1, len(by_id) + 2) if f"drawn-{number}" not in by_id)
        by_id[region_id] = detailer.DrawnRegion(id=region_id, kind=request.kind, box=box, origin="drawn")
    else:
        original = by_id.get(request.region_id)
        if original is None or request.kind is not None:
            raise ValueError("Choose a region from the current review.")
        if isinstance(original, detailer.DrawnRegion):
            if box is None:
                del by_id[original.id]
            else:
                by_id[original.id] = original.model_copy(update={"box": box})
        else:
            detected_box = original.detected_box if isinstance(original, detailer.CorrectedRegion) else original.box
            if box is None or box == detected_box:
                by_id[original.id] = detailer.Region(
                    id=original.id, kind=original.kind, confidence=original.confidence,
                    detector=original.detector, box=detected_box,
                )
            else:
                by_id[original.id] = detailer.CorrectedRegion(
                    id=original.id, kind=original.kind, confidence=original.confidence,
                    detector=original.detector, box=box, detected_box=detected_box, origin="corrected",
                )
    return sorted(by_id.values(), key=detailer.region_order)


def create_router(services: AppServices) -> APIRouter:
    router = APIRouter()
    previews: OrderedDict[str, _Preview] = OrderedDict()
    admitting: set[str] = set()

    def take(token: str) -> _Preview:
        preview = previews.get(token)
        if preview is None or preview.expires < monotonic() or token in admitting:
            raise Refused(409, "This region review changed, expired, or was already queued; start a new review.", DETAILER_RECEIPT)
        if preview.revision != model_selection.revision():
            raise Refused(409, "The checkpoint changed; start a new region review before queuing.", DETAILER_STALE)
        return preview

    @router.get("/api/detailer/status")
    async def status() -> dict[str, Any]:
        reason = await _reason(services)
        return {
            "supported": reason is None, "reason": reason,
            "detectors": detectors_for(services).status(),
            "padding": PADDING, "feather": FEATHER,
            "max_regions": detailer.MAX_REGIONS,
            "note": "Detection proposes regions, not anatomy corrections. Review every region; improvement is not guaranteed.",
        }

    @router.post("/api/detailer/prepare")
    async def prepare(request: Prepare) -> dict[str, Any]:
        try:
            await _idle(services, lambda cancel: detectors_for(services).prepare(request.detector, cancel))
        except BackendBusy as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        except (OSError, DetailerDetectorError) as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        return await status()

    @router.post("/api/detailer/preview")
    async def preview(request: Preview) -> dict[str, Any]:
        reason = await _reason(services)
        if reason is not None:
            raise HTTPException(422, detail=reason)
        revision = model_selection.revision()
        if request.model_revision is not None and request.model_revision != revision:
            raise Refused(409, "The checkpoint changed; detect regions again.", DETAILER_STALE)

        def detect(cancel: Callable[[], bool]) -> tuple[InstructionEditSource, list[detailer.Region], list[detailer.DetectorFacts]]:
            _, proof, image = load_source(request.source)
            try:
                if request.detector is None:
                    return proof, [], []
                regions, facts = detectors_for(services).detect(request.detector, image, cancel)
                normalized = detailer.normalize_regions(regions, image.width, image.height, threshold=THRESHOLD, nms_iou=NMS_IOU)
                return proof, normalized, facts
            finally:
                image.close()

        try:
            proof, regions, facts = await _idle(services, detect)
        except BackendBusy as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        except (ValueError, OSError, DetailerDetectorError) as exc:
            raise refusal(422, error_detail(exc) if isinstance(exc, ValueError) else str(exc), exc) from exc
        token = uuid.uuid4().hex
        now = monotonic()
        for old in [key for key, value in previews.items() if value.expires < now]:
            del previews[old]
        while len(previews) >= MAX_PREVIEWS:
            previews.popitem(last=False)
        reviewed = _Preview(request.source, proof, revision, regions, facts, now + PREVIEW_TTL, request.detector)
        previews[token] = reviewed
        return _review_payload(token, reviewed)

    @router.post("/api/detailer/review")
    async def review(request: Review) -> dict[str, Any]:
        current = take(request.receipt)
        try:
            regions = _review_regions(request, current)
        except ValueError as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        # Replacing the receipt ensures a concurrent queue cannot choose
        # IDs from a review whose displayed geometry has just changed.
        token = uuid.uuid4().hex
        reviewed = replace(current, candidates=regions)
        del previews[request.receipt]
        previews[token] = reviewed
        return _review_payload(token, reviewed)

    @router.post("/api/detailer", response_model=JobAccepted)
    async def submit(request: Submit) -> JobAccepted:
        # Reserve before any await. A corrected recipe may retry a failed
        # admission, but simultaneous presses can never queue the same review.
        reviewed = take(request.receipt)
        admitting.add(request.receipt)
        try:
            answer = await submit_review(request, reviewed)
            previews.pop(request.receipt, None)
            return answer
        finally:
            admitting.discard(request.receipt)

    async def submit_review(request: Submit, reviewed: _Preview) -> JobAccepted:
        selected_ids = set(request.accepted)
        if not selected_ids or len(selected_ids) != len(request.accepted):
            raise HTTPException(422, detail="Choose at least one distinct region; no detail passes were queued.")
        if not selected_ids <= {region.id for region in reviewed.candidates}:
            previews.pop(request.receipt, None)
            raise Refused(409, "The chosen regions do not match this review; detect regions again.", DETAILER_RECEIPT)
        regions = [region for region in reviewed.candidates if region.id in selected_ids]
        reason = await _reason(services)
        if reason is not None:
            raise HTTPException(422, detail=reason)
        try:
            selected = current_settings(services.settings())
            require_configured_loader_available(selected)
            # Prove pixels again before writing masks. No detector runs on Queue.
            def reprove() -> None:
                _, _, image = load_source(reviewed.source_id, reviewed.source)
                image.close()
            from ..detached import detached
            await detached(reprove, "detailer-source")
            base_seed = request.recipe.seed if request.recipe.seed is not None else random_seed()
            fields = request.recipe.model_dump()
            fields.update(width=reviewed.source.width, height=reviewed.source.height,
                          refine=reviewed.source_id, mask="0" * 64, seed=base_seed)
            base = GenerateSubmission.model_validate(fields).base(selected.loader_execution)
            base.check_budget()
            base.check_refine_steps()
            applied = services.backend().applied(base)
            refine_refusal = services.backend().refine_refusal(selected, base)
            if refine_refusal is not None:
                raise ValueError(refine_refusal)
            if base.lora is not None:
                lora_reason = services.backend().lora_unavailable_reason()
                if lora_reason is not None:
                    raise ValueError(lora_reason)
                from .. import loras
                loras.path_for(base.lora)
                mismatch = services.backend().lora_mismatch(base.lora)
                if mismatch is not None:
                    raise ValueError(mismatch)
            recipe = applied.model_dump(mode="json", exclude={"refine", "mask", "detailer", "seed"})
            recipe.update(model_id=services.model_id(), quantization=selected.quantization,
                          offload=selected.offload)
            hashes = await detached(lambda: _mask_hashes(reviewed, regions), "detailer-masks")
            edited = any(isinstance(region, (detailer.DrawnRegion, detailer.CorrectedRegion)) for region in reviewed.candidates)
            plan = detailer.DetailerPlan(
                version="detailer-v2" if edited else "detailer-v1",
                source_id=reviewed.source_id, source=reviewed.source, detectors=reviewed.detectors,
                candidates=list(reviewed.candidates), accepted=[region.id for region in regions], masks=hashes,
                padding=PADDING, feather=FEATHER, threshold=THRESHOLD, nms_iou=NMS_IOU,
                base_seed=base_seed, recipe=recipe,
            )
            cells = []
            for index, (region, mask) in enumerate(zip(regions, hashes)):
                seed = wrap_seed(base_seed + index)
                value = base.model_copy(update={
                    "mask": mask, "seed": seed,
                    "detailer": detailer.StoredDetailer(plan=plan, pass_index=index),
                })
                if index == 0:
                    await submission.refuse_unusable_inputs(services, value)
                else:
                    await asyncio.to_thread(storage.mask_path, mask)
                    reason = await asyncio.to_thread(submission.mask_unusable, value)
                    if reason is not None:
                        raise ValueError(reason)
                cells.append(Cell(value, seed, label=f"{region.kind} {index + 1}/{len(regions)}"))
            job = await services.jobs().submit_detailer(cells, detailer=plan)
        except (ValueError, OSError) as exc:
            status_code = 409 if getattr(exc, "code", None) == DETAILER_STALE else 422
            raise refusal(status_code, error_detail(exc) if isinstance(exc, ValueError) else str(exc), exc) from exc
        return JobAccepted.of(job)

    return router
