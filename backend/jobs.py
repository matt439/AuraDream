"""Single-worker job queue.

The GPU can only usefully run one generation at a time, so every request is
funnelled through one worker thread. Progress hops back to the event loop via
`call_soon_threadsafe` and leaves as SSE.
"""
from __future__ import annotations

import asyncio
import errno
import logging
import sqlite3
import threading
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from typing import Any

from . import gallery_lock, gallery_reports, storage, submission_rules, tiled_refine_admission
from .backends import Cancelled, GenerationBackend
from .model_selection import current_settings
from .config import settings
from .error_text import generation_error, short_error as short_error
from .detailer import DetailerPlan
from .detached import detached
from .execution import require_configured_loader_available, require_default_execution, resolve_execution
from .grid import Cell, CellKey, cell_keys, progress_steps, run_id as _run_id, split_tiled_batches
from .job_state import _TERMINAL, Job
from .latent_preview import data_url
from .more_seeds_intents import IntentLedger
from .schemas import GenerateRequest, ThenRefine
from .seeds import random_seed, wrap_seed
from .then_refine import execution_units, pass_run_id, plan_passes as plan_passes, stand_in
from .tiled_refine_contract import HELD as TILED_REFINE_HELD, StoredTiledRefine

log = logging.getLogger(__name__)


class BackendBusy(RuntimeError):
    """An interactive backend operation would cut ahead of an image job."""


class MaskGone(ValueError):
    """An inpaint's mask went between the submit's check and its hold: the
    job is not queued, and the route answers 422 with these words."""


class OutpaintStampFailed(RuntimeError):
    """An outpaint's mask could not be stored as its job was submitted -
    the disk, or the gallery reserved by another operation: the job is not
    queued, and the route answers 503 with these words."""


class RunPersistenceFailed(RuntimeError):
    """Resolved cells could not be recorded, so the job was not queued."""


class LoadFailed(RuntimeError):
    """The image model's load failed. `detail` is the sentence the status
    gives for it (`main.ensure_loaded`), what to do included, so a job that
    ended at the load says what the topbar and the viewer say - not the
    library's six lines - and the cause is the exception it was raised from."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


# What a job paused on a full disk says (`Job.pause_reason`), after the
# page's "Paused at image 2/5 · ".
DISK_FULL_PAUSE = "the disk is full: this image is held in memory. Free some space, then Resume"

# Windows' ERROR_HANDLE_DISK_FULL and ERROR_DISK_FULL, for an OSError whose
# errno the C runtime did not map.
_DISK_FULL_WINERRORS = (39, 112)


def disk_full(exc: BaseException) -> bool:
    """Whether a save's error is the disk having no room: `ENOSPC` from the
    PNG or thumbnail write, or SQLite's "database or disk is full" from the
    row. Freeing space cures it, so the render is worth holding."""
    if isinstance(exc, sqlite3.Error):
        return (
            getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL
            or "database or disk is full" in str(exc)
        )
    if isinstance(exc, OSError):
        return exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _DISK_FULL_WINERRORS
    return False


def _cell_masks(cells: list[Cell]) -> set[str]:
    """Every mask a queued cell reads or retains in its saved provenance.

    An individual detailer replay is an ordinary inpaint, yet its result
    carries the full frozen plan. Hold those other region masks too, even
    if the original result row is deleted while this replay waits.
    """
    masks: set[str] = set()
    for cell in cells:
        request = cell.request
        if request.refine is not None and request.mask is not None:
            masks.add(request.mask)
        if request.detailer is not None:
            masks.update(request.detailer.plan.masks)
    return masks


def _release_masks(job_id: str) -> None:
    try:
        storage.release_masks(job_id)
    except Exception:  # a stale hold only spares a mask until the next start
        log.warning("could not release the masks of job %s", job_id, exc_info=True)


def _retain_outcome(job_id: str, outcome: dict[str, Any], database: Any) -> None:
    try:
        storage.finish_run_job(job_id, outcome, database=database)
    except Exception:  # NULL falls back to held-versus-missing cells
        log.warning("could not record the outcome of job %s", job_id, exc_info=True)


from .job_passes import _JobPassesMixin  # noqa: E402

@dataclass(frozen=True)
class _SubmitOptions:
    run_id: str | None
    budget_minutes: float | None
    grid: bool
    prompt_template: str | None
    comparison: bool
    swap: str | None
    refine_batch: float | None
    more_seeds: int | None
    then_refine: ThenRefine | None
    pass_sources: list[int] | None
    detailer: DetailerPlan | None
    then_refine_cells: frozenset[int] | None


def _require_cells_execution(cells: Iterable[Cell]) -> None:
    """Reject non-default execution or unresolved composer step cache before admission."""
    for cell in cells:
        require_default_execution(cell.request.execution)
        if "step_cache" in cell.request.model_fields_set:
            raise ValueError("Resolve composer step cache before submitting expanded cells.")


def _validate_detailer_cells(
    cells: list[Cell],
    detailer: DetailerPlan,
    sources: list[int],
    then_refine: ThenRefine | None,
    run_id: str | None,
) -> tuple[DetailerPlan, str, bool]:
    """Validate that a detailer job matches its complete frozen plan."""
    validated = DetailerPlan.model_validate(detailer)
    if (sources or then_refine is not None or not cells
            or len(cells) != len(validated.accepted) or validated.source_id is None):
        raise ValueError("a detailer queues one complete accepted plan without other passes")
    if run_id is not None and run_id != validated.group_id:
        raise ValueError("a detailer's run id must match its frozen plan")
    for index, cell in enumerate(cells):
        req = cell.request
        if (req.refine != validated.source_id or req.mask != validated.masks[index]
                or (req.width, req.height) != (validated.source.width, validated.source.height)
                or cell.seed != wrap_seed(validated.base_seed + index)
                or req.num_images != 1 or req.runs != 1 or req.edit is not None
                or req.outpaint is not None or req.mask_crop is not None
                or req.detailer is None or req.detailer.plan != validated
                or req.detailer.pass_index != index):
            raise ValueError("a detailer cell must match its frozen source, mask and region")
    return validated, validated.group_id, False


def _build_run_definition(
    job: Job,
    selected: Any,
    options: _SubmitOptions,
    sources: list[int],
) -> dict[str, Any]:
    """Build the retained `run_jobs` metadata payload for a queued job."""
    origin = (
        "detailer" if options.detailer is not None else
        "more_seeds" if options.more_seeds is not None else
        "refine_batch" if options.refine_batch is not None else
        "swap" if options.swap is not None else
        "comparison" if options.comparison else
        "grid" if options.prompt_template is not None else
        "generate" if not options.grid else "cells"
    )
    return {
        "job_id": job.id, "run_id": job.run_id, "created_at": job.created_at,
        "origin": origin, "model_id": selected.model_id, "quantization": selected.quantization,
        "width": job.request.width, "height": job.request.height,
        "batch": job.request.num_images, "comparison": options.comparison,
        "metadata": {
            "grid": options.grid, "prompt_template": options.prompt_template, "swap": options.swap,
            "refine_batch": options.refine_batch, "more_seeds": options.more_seeds,
            "budget_minutes": options.budget_minutes,
            "then_refine": None if options.then_refine is None else {
                **options.then_refine.model_dump(), "pass_run_id": job.pass_run_id,
            },
            **({"then_refine_cells": sorted(options.then_refine_cells)} if options.then_refine_cells is not None else {}),
            **({"pass_sources": sources} if sources else {}),
            **({"detailer": options.detailer.model_dump(mode="json")} if options.detailer is not None else {}),
        },
    }


def _check_loaded_refine_support(backend: GenerationBackend, job: Job) -> None:
    """Confirm the loaded pipeline supports every queued cell, source pass, and inline pass."""
    for cell in [*job.cells, *job.source_passes]:
        backend.check_refine_supported(cell.request)
    if job.then_refine is not None:
        for index, cell in enumerate(job.cells):
            if job.refines_cell(index):
                backend.check_refine_supported(stand_in(cell.request, job.then_refine))
                break


_SSE_DURABLE_LIMIT = 256


class _EventSubscriber:
    """Bounded SSE subscriber: durable events in a deque, replaceable frames in slots."""

    def __init__(self, durable_limit: int = _SSE_DURABLE_LIMIT) -> None:
        self._durable: deque[dict[str, Any]] = deque()
        self._durable_limit = durable_limit
        self._progress: dict[str, Any] | None = None
        self._preview: dict[str, Any] | None = None
        self._wake = asyncio.Event()

    def empty(self) -> bool:
        return not self._durable and self._progress is None and self._preview is None

    def push(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "progress":
            self._progress = event
        elif kind == "preview":
            self._preview = event
        else:
            if len(self._durable) >= self._durable_limit and kind != "done":
                self._durable.popleft()
            self._durable.append(event)
        self._wake.set()

    async def get(self) -> dict[str, Any]:
        while True:
            if self._durable:
                return self._durable.popleft()
            if self._progress is not None:
                event, self._progress = self._progress, None
                return event
            if self._preview is not None:
                event, self._preview = self._preview, None
                return event
            self._wake.clear()
            if self._durable or self._progress is not None or self._preview is not None:
                continue
            await self._wake.wait()


class JobManager(_JobPassesMixin):
    def __init__(
        self,
        backend: GenerationBackend,
        ensure_loaded: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.backend = backend
        self._ensure_loaded = ensure_loaded
        self._jobs: dict[str, Job] = {}
        # The event loop holds only a weak reference to a task: each job's
        # runner is kept here until it finishes, or it could be collected
        # mid-run.
        self._runners: set[asyncio.Task[Any]] = set()
        # Admission is ours, rather than asyncio.Lock's FIFO waiters. A moved
        # head is checked again inside the gate before it may generate.
        self._pending: list[str] = []
        self._order_changed = asyncio.Event()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gen")
        self._gate = asyncio.Lock()
        # Opt-in admission for reruns and continuations that subtract live cells: hold from
        # the queue snapshot through gallery reads and every submit_cells
        # await (outpaint stamping and mask holds included). Ordinary
        # Generate and deliberate repeats do not take it.
        self.rerun_admission = asyncio.Lock()
        self.more_seeds_intents = IntentLedger()
        # Who holds the gate: a job's id, or the editor action `run_when_idle`
        # was given ("critic", "expand"), None while it is free. What a job
        # queued behind it waits on is read off this (`_waiting_label`).
        self._holder: str | None = None
        # The ticket the editor action holding the gate was sent with, if any
        # (`run_when_idle`): a page whose Expand is waiting tells its own from
        # another tab's, which holds the card while this one waits for it.
        self._ticket: str | None = None
        # Jobs past their load and waiting for the gate: the ones whose
        # `waiting_on` follows the holder. A job still awaiting the load keeps
        # saying so, whatever holds the gate.
        self._at_gate: set[str] = set()
        # The loop the jobs run on, taken at the first submission: `stop_all`
        # is called on a signal's thread and finishes queued jobs on it.
        self._loop: asyncio.AbstractEventLoop | None = None

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def active(self) -> list[Job]:
        """The running job first, followed by the manager's admission order."""
        running = [job for job in self._jobs.values() if job.status == "running"]
        queued = [self._jobs[job_id] for job_id in self._pending
                  if self._jobs[job_id].status == "queued"]
        return running + queued

    def _wake_order(self) -> None:
        changed, self._order_changed = self._order_changed, asyncio.Event()
        changed.set()

    def move_front(self, job_id: str) -> Job | None:
        """Put one still-queued job next; never interrupt the current holder."""
        job = self.get(job_id)
        if job is None:
            return None
        if job.status != "queued" or job_id not in self._pending:
            raise ValueError("Only a queued job can move to the front")
        self._pending.remove(job_id)
        self._pending.insert(0, job_id)
        self._wake_order()
        return job

    def skip(self, job_id: str, call: int) -> Job | None:
        """Request Skip for an exact active cell, atomically with its token."""
        job = self.get(job_id)
        if job is None:
            return None
        with job._call_lock:
            if (job.status != "running" or job.paused or job.stage == "pass"
                    or job.detailer is not None or job.cancel_requested):
                # Do not call skip_state while holding its non-reentrant lock.
                refused = True
            else:
                refused = False
                if job._current_call != call:
                    raise ValueError("That cell has already finished; no other cell was skipped")
                job._skip_call = call
        if refused:
            raise ValueError(job.skip_state()[2])
        self._emit(asyncio.get_running_loop(), job, {"type": "status", **job.snapshot(images=False)})
        return job

    def finished(self) -> list[Job]:
        """Jobs that have ended, the most recently finished first.

        In memory only, so it answers "what happened to last night's run" for
        as long as this server process is up - the gallery's rows answer "how
        many and when" for good, but never "why".
        """
        done = [job for job in self._jobs.values() if job.status in _TERMINAL]
        return sorted(done, key=lambda job: job.finished_at or 0.0, reverse=True)

    def forget_images(self, ids: Iterable[int], binned: bool = False) -> None:
        """Note gallery images gone - deleted, or moved to the recycle bin
        (`binned`) - on every job that made one of them.

        Called by the delete and bin routes once storage has committed. Live
        and finished jobs alike: a reload after the run has ended reads the
        finished job's snapshot as much as a reattach reads a running one's.
        Event-loop thread; the worker only ever appends to `images`, which a
        list survives being read across.
        """
        gone = set(ids)
        for job in self._jobs.values():
            job.deleted |= gone & {image["id"] for image in job.images}
            # And a pass made from one of them cannot be made again: its
            # record says so in a replay, as the gallery's does - until a
            # Restore, where the source was only binned.
            for image in job.images:
                if (image.get("edit") or {}).get("source") in gone:
                    image["edit_missing"] = True
                    image["edit_binned"] = binned
                if (image.get("tiled_refine") or {}).get("source") in gone:
                    image["tiled_refine_missing"] = True
                    image["tiled_refine_binned"] = binned
                if image.get("refine") in gone:
                    image["refine_missing"] = True
                    image["refine_binned"] = binned

    async def restore_images_async(self, ids: Iterable[int]) -> None:
        """Undo `forget_images(binned=True)` without running PNG proofs on the event loop."""
        back = set(ids)
        if not back:
            return
        candidates: set[int] = set()
        for job in self._jobs.values():
            job.deleted -= back
            for image in job.images:
                if (image.get("edit") or {}).get("source") in back:
                    candidates.add(image["id"])
                if (image.get("tiled_refine") or {}).get("source") in back:
                    candidates.add(image["id"])
                if image.get("refine") in back:
                    image["refine_missing"] = False
                    image["refine_binned"] = False
        if not candidates:
            return

        def _load_records() -> dict[int, Any]:
            loaded: dict[int, Any] = {}
            for image_id in candidates:
                try:
                    loaded[image_id] = storage.get_image(image_id)
                except (sqlite3.Error, OSError):
                    loaded[image_id] = None
            return loaded

        records = await asyncio.to_thread(_load_records)
        for job in self._jobs.values():
            for image in job.images:
                if (image.get("edit") or {}).get("source") in back:
                    record = records.get(image["id"])
                    image["edit_missing"] = record is None or record.edit_missing
                    image["edit_binned"] = record is not None and record.edit_binned
                if (image.get("tiled_refine") or {}).get("source") in back:
                    record = records.get(image["id"])
                    image["tiled_refine_missing"] = record is None or record.tiled_refine_missing
                    image["tiled_refine_binned"] = record is not None and record.tiled_refine_binned

    def restore_images(self, ids: Iterable[int]) -> None:
        """Undo `forget_images(binned=True)` for images restored from the
        recycle bin: replayed again, counted again, and a pass made from one
        of them usable again. Event-loop thread, like `forget_images`."""
        back = set(ids)
        for job in self._jobs.values():
            job.deleted -= back
            for image in job.images:
                if (image.get("edit") or {}).get("source") in back:
                    # Availability requires fresh pixel proof; restoration alone
                    # cannot make an archived source link trustworthy again.
                    record = storage.get_image(image["id"])
                    image["edit_missing"] = record is None or record.edit_missing
                    image["edit_binned"] = record is not None and record.edit_binned
                if (image.get("tiled_refine") or {}).get("source") in back:
                    record = storage.get_image(image["id"])
                    image["tiled_refine_missing"] = record is None or record.tiled_refine_missing
                    image["tiled_refine_binned"] = record is not None and record.tiled_refine_binned
                if image.get("refine") in back:
                    image["refine_missing"] = False
                    image["refine_binned"] = False

    def planned_keys(self) -> dict[tuple[int, int], set[CellKey]]:
        """What the live jobs will write, by size: every image's resume key
        as `applied()` runs its cell. More seeds counts these as made, so a
        second press while the first is still queued continues past it
        rather than rendering the same seeds again. Event-loop thread; a
        job's cells are fixed when it is made."""
        planned: dict[tuple[int, int], set[CellKey]] = {}
        selected = current_settings(settings)
        editable = self.backend.instruction_edit_refusal(selected) is None
        tileable = self.backend.tiled_refine_refusal(selected) is None
        for job in self.active():
            # Later detailer sources do not exist until their predecessor
            # saves. Do not report guessed original-source keys as planned.
            concrete = (
                [job.detailer_cell] if job.detailer_cell is not None else
                job.cells[:1] if job.status == "queued" else []
            ) if job.detailer is not None else job.cells
            for cell in [*concrete, *list(job.pending_passes), *list(job.source_passes)]:
                if cell.request.edit is not None and not editable:
                    # Its backend has closed the gate since, or the selection
                    # left the measured envelope: the cell fails as it begins
                    # (`_recheck_edit`) and writes nothing.
                    continue
                if cell.request.tiled_refine is not None and not tileable:
                    continue
                ran = Cell(request=self.backend.applied(cell.request), seed=cell.seed)
                planned.setdefault((cell.request.width, cell.request.height), set()).update(cell_keys(ran))
        return planned

    def masks_in_flight(self) -> set[str]:
        """The inpaint masks the live jobs' cells will read: what a mask sweep
        (`gallery_delete.sweep_masks`) spares beside the rows, since a queued
        cell's mask is in no row yet. Called from the sweep's thread, so the
        jobs and cells are copied before they are walked; a job's cells are
        fixed when it is made."""
        masks: set[str] = set()
        for job in list(self._jobs.values()):
            if job.status in _TERMINAL:
                continue
            masks.update(_cell_masks(list(job.cells)))
        return masks

    def busy(self) -> bool:
        """True while work is queued, running or settling an owned admission.

        Wider than `self._gate.locked()` on purpose: a job still waiting its turn
        starts on its own, so acting in front of it is the same mistake one step
        later.
        """
        return bool(self.active()) or self.more_seeds_intents.pending

    async def run_when_idle(
        self, fn: Callable[[], Any], holder: str = "editor", ticket: str | None = None,
        *, daemon: bool = False,
    ) -> Any:
        """Run a synchronous backend operation without racing the job queue.

        Prompt expansion and the prompt critic use the same accelerator as
        image generation - ERNIE's rewriter through the pipeline, the critic
        through a llama-server holding ~5 GB - but are interactive rather than
        jobs. Refuse when work is already promised; once admitted, hold the
        generation gate so a newly submitted job waits behind it instead of
        running both models together. The check is made again inside the
        gate: a job queued while this waited for it came first. `holder`
        names the operation ("critic", "expand") to a job queued behind it,
        whose `waiting_on` says so: "waiting for the job ahead…" named a job
        that did not exist. `ticket` is the caller's own name for this call,
        answered by `card()` while it holds the gate.
        """
        if self.busy():
            raise BackendBusy("an image job is queued or running")
        async with self._gate:
            if self.busy():
                raise BackendBusy("an image job was queued first")
            self._holder = holder
            self._ticket = ticket
            try:
                loop = asyncio.get_running_loop()
                # Bounded CPU detector/download work is admitted exactly as
                # accelerator work, but its thread must not be joined at
                # interpreter exit. Request cancellation still holds the
                # gate until that admitted worker has unwound.
                worker = (
                    asyncio.create_task(detached(fn, name=holder)) if daemon else
                    loop.run_in_executor(self._pool, fn)
                )
                try:
                    return await asyncio.shield(worker)
                except asyncio.CancelledError:
                    # A disconnected editor request cannot stop synchronous
                    # GPU work. Keep its gate and ownership until the worker
                    # has actually unwound, even after repeated cancellation.
                    while not worker.done():
                        try:
                            await asyncio.shield(worker)
                        except asyncio.CancelledError:
                            continue
                        except Exception:
                            break
                    if worker.done() and not worker.cancelled():
                        worker.exception()  # observe a failure after disconnect
                    raise
            finally:
                self._holder = None
                self._ticket = None

    def card(self) -> tuple[str | None, str | None]:
        """What holds the generation gate, for the status: "job", or the
        editor action's name ("critic", "expand"), with the ticket it was
        sent with; (None, None) while the gate is free. A page whose Expand
        is waiting says it waits for the card, and for whose: Expand's
        running line said "Expanding…" for the whole of another tab's
        critique, which held the card."""
        holder = self._holder
        if holder is None:
            return None, None
        if holder in self._jobs:
            return "job", None
        return holder, self._ticket

    def _waiting_label(self) -> str:
        """What a job waiting for the gate is behind: the editor action that
        holds it, a job ahead that is paused - it keeps the gate until it is
        resumed or cancelled, where it was started - or a job ahead."""
        holder = self._holder
        if holder is None:
            return "queue"
        ahead = self._jobs.get(holder)
        if ahead is None:
            return holder
        return "paused" if ahead.paused else "queue"

    def _wait_on(self, job: Job, label: str | None) -> None:
        """Set what `job` waits behind, and since when the job ahead has
        been paused where that is what it waits on."""
        job.waiting_on = label
        ahead = self._jobs.get(self._holder) if label == "paused" and self._holder else None
        job.ahead_paused_at = None if ahead is None else ahead.paused_at

    def _relabel_queued(self, loop: asyncio.AbstractEventLoop) -> None:
        """Say again what each job waiting for the gate is behind, to its
        streams: when the gate changes hands, and after the job holding it
        pauses or resumes. Behind the critic, "critic" outlived the critic's
        answer: the second of two jobs queued during a critique said so for
        the whole of the first's run. A job still waiting on the load is
        left to say so."""
        label = self._waiting_label()
        for job in self.active():
            if job.id in self._at_gate and job.status == "queued" and job.waiting_on != label:
                self._wait_on(job, label)
                self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})

    def stop_all(self, reason: str = "shutdown") -> None:
        """Ask every live job to stop, saying why (`stopped_by`): the server
        is going, which a page must not report as a Cancel pressed in some
        other tab. The cancel itself is the button's, cooperative.

        A job still queued is finished here, as `cancel()` finishes one: one
        waiting on the load otherwise held its stream open until the load
        ended, and uvicorn drains streams before the lifespan runs - a
        Ctrl-C during a first load waited out the 30 s graceful timeout, and
        the stream was cut with no `done`. Called on the signal's thread, so
        the finish goes to the loop the jobs run on; `_run` then returns
        quietly behind `_finish`'s guard, wherever the load leaves it.
        """
        loop = self._loop
        for job in self.active():
            job.stopped_by = job.stopped_by or reason
            job.cancel_requested = True
            if job.status == "queued" and loop is not None:
                try:
                    loop.call_soon_threadsafe(self._finish_queued, loop, job)
                except RuntimeError:  # the loop has closed: nothing listens
                    pass

    def _finish_queued(self, loop: asyncio.AbstractEventLoop, job: Job) -> None:
        """`stop_all`'s finish, on the loop: still queued by the time it runs
        - a job that took its turn meanwhile stops at its next step."""
        if job.status == "queued":
            self._finish(loop, job, "cancelled")

    async def wait_for_gate(self) -> None:
        """Return once nothing holds the generation gate, without keeping it.

        For the image model's load, which moves the weights onto the card but
        runs outside the gate: a queued job awaits the load before it takes its
        turn. Without this a job submitted during a critique started loading
        13 GB beside the critic's server. Nothing that holds the gate ever
        awaits the load lock - `_run` loads before it enters, and
        `run_when_idle`'s operations are synchronous and never await
        `ensure_loaded` (Expand's first use does load ERNIE's rewriter inside
        the gate, but through the backend, not the lock) - so this cannot
        deadlock.
        """
        async with self._gate:
            pass

    async def shutdown(self) -> None:
        """Stop every live job and wait for the worker thread to drain.

        uvicorn does not wait for a generation thread, so without this a Ctrl-C
        mid-sweep either hangs on an open SSE stream or has the weights pulled
        out from under a running denoise. The cancel is the same cooperative one
        the button uses, so it lands within a step and keeps what it finished.
        """
        # Admission owns its task across a disconnected HTTP caller. Settle it
        # before stopping jobs, so no task can enqueue into a closed executor.
        await self.more_seeds_intents.close()
        self.stop_all("shutdown")
        await asyncio.to_thread(self._pool.shutdown, True)

    @staticmethod
    async def _price(
        job_id: str, cells: list[Cell], then_refine: ThenRefine | None, model_id: str,
        source_passes: list[Cell] | None = None,
        then_refine_cells: frozenset[int] | None = None,
    ) -> float | None:
        """The job's time from matching history, off the loop and without a
        PNG stat: Finish run's missing passes, then the cells as the worker
        runs them, each followed by Then refine's stand-in passes, as the
        grid preview prices them. Never a reason to refuse the job - a busy
        gallery or any error is None."""
        try:
            return await asyncio.to_thread(
                gallery_reports.job_seconds,
                [*(source_passes or []), *execution_units(cells, then_refine, then_refine_cells)],
                model_id,
            )
        except Exception as exc:
            log.warning("job %s: no time estimate (%s)", job_id, exc)
            return None

    async def submit(self, request: GenerateRequest, then_refine: ThenRefine | None = None) -> Job:
        """An ordinary request: `runs` passes of one setting, seed stepped.

        Each pass steps the seed past the whole of the previous batch, so every
        image in a sweep keeps a seed that reproduces it on its own. Wrapped
        rather than allowed to overflow the signed 64-bit seed column.
        """
        require_default_execution(request.execution)
        selected = current_settings(settings)
        require_configured_loader_available(selected)
        request = request.with_execution(selected.loader_execution)
        require_default_execution(request.execution)
        base = request.seed if request.seed is not None else random_seed()
        return await self.submit_cells(
            [
                Cell(request=request, seed=wrap_seed(base + index * request.num_images))
                for index in range(request.runs)
            ],
            grid=False,
            then_refine=then_refine,
        )

    async def submit_detailer(self, cells: list[Cell], *, detailer: DetailerPlan) -> Job:
        """Admit one frozen dependent inpaint chain, with every mask held.

        The per-region cells name the original source until their turn.
        Once a result commits the next call uses its id; this operation
        cannot be resumed as a list of independent original-source cells.
        """
        return await self.submit_cells(
            cells, run_id=detailer.group_id, grid=False, detailer=detailer,
        )

    async def _submit_tiled_refine_candidate(self, cells: list[Cell], *, run_id: str | None = None) -> Job:
        """Queue an owned, already-loaded qualification run, one composite per cell."""
        from .backends.diffusers_backend import DiffusersBackend
        selected = current_settings(settings)
        if not isinstance(self.backend, DiffusersBackend) or not self.backend.is_ready():
            raise ValueError(TILED_REFINE_HELD)
        reason = self.backend.tiled_refine_refusal(selected)
        if reason is not None:
            raise ValueError(reason)
        self.backend._require_tiled_refine_owner()
        if any(cell.request.tiled_refine is None or cell.request.num_images != 1 or cell.request.runs != 1
               for cell in cells):
            raise ValueError("Each private Tiled Refine cell must request one composite.")
        return await self.submit_cells(cells, run_id=run_id, grid=False)

    async def _bind_tiled_cells(self, cells: list[Cell]) -> list[Cell]:
        """Revalidate each copied request and bind each distinct original once."""
        await asyncio.to_thread(tiled_refine_admission.require_loader, self.backend, current_settings(settings))
        sources: dict[str, StoredTiledRefine] = {}
        bound = []
        for cell in cells:
            spec = cell.request.validate_tiled_refine()
            if spec is None:
                bound.append(cell)
                continue
            cell.request.check_budget()
            key = spec.model_dump_json()
            if key not in sources:
                sources[key] = await asyncio.to_thread(tiled_refine_admission.bind_source, spec)
            bound.append(replace(cell, request=cell.request.model_copy(update={"tiled_refine": sources[key]})))
        return split_tiled_batches(bound)

    async def _validate_submission_admission(
        self,
        cells: list[Cell],
        source_passes: list[Cell],
        options: _SubmitOptions,
    ) -> tuple[list[Cell], Any]:
        """Run cold admission checks on expanded cells and source passes before queueing."""
        from . import refine_admission, refine_qualification

        selected = current_settings(settings)
        require_configured_loader_available(selected)
        if any(cell.request.tiled_refine is not None for cell in cells):
            if options.then_refine is not None or options.detailer is not None or source_passes:
                raise ValueError("Tiled Refine cannot queue together with another image pass.")
            cells = await self._bind_tiled_cells(cells)
        conditioned = [cell.request for cell in cells if cell.request.spatial_conditioning is not None]
        if conditioned:
            from .spatial_admission import require_available as require_spatial_available

            if options.then_refine is not None or options.detailer is not None or source_passes:
                raise ValueError("Spatial conditioning cannot be queued with another image pass.")
            for request in dict((item.spatial_conditioning, item) for item in conditioned).values():
                await asyncio.to_thread(require_spatial_available, self.backend, selected, request)
        for cell in [*cells, *source_passes]:
            reason = self.backend.refine_refusal(selected, cell.request)
            if refine_qualification.applies(selected.model_id) and cell.request.inpainting:
                reason = reason or refine_qualification.request_refusal(selected.model_id, cell.request)
            if reason is not None:
                raise ValueError(reason)
        if options.then_refine is not None and refine_qualification.applies(selected.model_id):
            for index, cell in enumerate(cells):
                if options.then_refine_cells is not None and index not in options.then_refine_cells:
                    continue
                probe = stand_in(cell.request, options.then_refine)
                reason = (
                    self.backend.refine_refusal(selected, probe)
                    or refine_qualification.source_refusal(selected.model_id, (cell.request.width, cell.request.height))
                )
                if reason is not None:
                    raise ValueError(reason)
        for cell in [*cells, *source_passes]:
            if cell.request.refine is not None and refine_qualification.applies(selected.model_id):
                await asyncio.to_thread(refine_admission.check_source, cell.request, selected.model_id)
        for cell in cells:
            if cell.request.edit is not None:
                from .instruction_edit import bound_geometry_refusal, require_execution_available

                bound = cell.request.validate_edit(require_bound=True)
                require_execution_available(bound, qualified=self.backend.instruction_edit_qualified())
                reason = self.backend.instruction_edit_refusal(current_settings(settings)) or (
                    bound_geometry_refusal(bound)
                )
                if reason is not None:
                    raise ValueError(reason)
        selected = current_settings(settings)
        require_configured_loader_available(selected)
        cells = [replace(cell, request=cell.request.model_copy(update={
            "execution": resolve_execution(selected.loader_execution, cell.request.execution),
        })) for cell in cells]
        return cells, selected

    @staticmethod
    async def _stamp_outpaint_cells(cells: list[Cell]) -> list[Cell]:
        if not any(cell.request.outpaint is not None for cell in cells):
            return cells
        try:
            return await asyncio.to_thread(storage.stamp_outpaints, cells)
        except gallery_lock.GalleryBusy as exc:
            raise OutpaintStampFailed(
                "the gallery is busy with another operation; submit the outpaint again"
            ) from exc
        except OSError as exc:
            raise OutpaintStampFailed(
                f"the outpaint's mask could not be written: {exc.strerror or exc}"
            ) from exc

    @staticmethod
    async def _hold_cell_masks(job: Job, cells: list[Cell]) -> None:
        masks = _cell_masks(cells)
        if not masks:
            return
        gone = await asyncio.to_thread(storage.hold_masks, job.id, masks)
        if gone:
            await asyncio.to_thread(storage.release_masks, job.id)
            built = any(
                cell.request.mask == gone[0] and cell.request.outpaint is not None for cell in cells
            )
            raise MaskGone(
                f"mask {gone[0][:16]} has just gone from this gallery; "
                + ("submit it again" if built else "paint it again")
            )
        job.holds_masks = True

    @staticmethod
    async def _retain_job_cells(job: Job, definition: dict[str, Any], raw_cells: list[Cell]) -> None:
        try:
            while True:
                try:
                    await asyncio.to_thread(storage.retain_run_job, definition, raw_cells)
                    break
                except gallery_lock.GalleryBusy:
                    log.warning("job %s: gallery busy; still waiting to record its cells", job.id)
        except BaseException as exc:
            if job.holds_masks:
                await asyncio.to_thread(_release_masks, job.id)
            if isinstance(exc, (OSError, sqlite3.Error)):
                detail = getattr(exc, "strerror", None) or str(exc)
                raise RunPersistenceFailed(
                    f"the job's cells could not be recorded; nothing was queued: {detail}"
                ) from exc
            raise

    async def submit_cells(
        self,
        cells: list[Cell],
        run_id: str | None = None,
        budget_minutes: float | None = None,
        grid: bool = True,
        prompt_template: str | None = None,
        comparison: bool = False,
        swap: str | None = None,
        refine_batch: float | None = None,
        more_seeds: int | None = None,
        then_refine: ThenRefine | None = None,
        pass_sources: list[int] | None = None,
        detailer: DetailerPlan | None = None,
        then_refine_cells: frozenset[int] | None = None,
    ) -> Job:
        """Queue an already-expanded list of pipeline calls - a grid, usually."""
        if then_refine_cells is not None and (
            then_refine is None or any(type(index) is not int or not 0 <= index < len(cells)
                                       for index in then_refine_cells)
        ):
            raise ValueError("Then refine cells must select indices in a job with a pass specification")
        _require_cells_execution(cells)
        sources = list(dict.fromkeys(pass_sources or []))
        if detailer is not None:
            detailer, run_id, grid = _validate_detailer_cells(cells, detailer, sources, then_refine, run_id)
        if sources and (then_refine is None or run_id is None):
            raise ValueError("missing passes need their run's Then refine and run id")
        source_passes = (
            await asyncio.to_thread(self._plan_source_passes, sources, then_refine)
            if sources and then_refine is not None else []
        )
        if not cells and not source_passes:
            raise ValueError("nothing to queue: every base whose pass was missing has gone since the check")
        _require_cells_execution(source_passes)
        options = _SubmitOptions(
            run_id=run_id,
            budget_minutes=budget_minutes,
            grid=grid,
            prompt_template=prompt_template,
            comparison=comparison,
            swap=swap,
            refine_batch=refine_batch,
            more_seeds=more_seeds,
            then_refine=then_refine,
            pass_sources=pass_sources,
            detailer=detailer,
            then_refine_cells=then_refine_cells,
        )
        cells, selected = await self._validate_submission_admission(cells, source_passes, options)
        self._loop = asyncio.get_running_loop()
        raw_cells = list(cells)
        cells = await self._stamp_outpaint_cells(cells)
        resolved_run_id = run_id or _run_id(cells, selected.model_id, selected.quantization)
        first = (cells or source_passes)[0]
        job = Job(
            id=uuid.uuid4().hex[:12],
            request=first.request,
            cells=cells,
            seed=first.seed,
            run_id=resolved_run_id,
            total_steps=progress_steps(first.request),
            total_runs=len(sources) + len(cells),
            pass_sources=sources,
            source_passes=source_passes,
            deadline=time.time() + budget_minutes * 60 if budget_minutes else None,
            grid=grid,
            prompt_template=prompt_template,
            comparison=comparison,
            swap=swap,
            refine_batch=refine_batch,
            more_seeds=more_seeds,
            then_refine=then_refine,
            then_refine_cells=then_refine_cells,
            detailer=detailer,
        )
        if then_refine is not None:
            job.pass_run_id = pass_run_id(resolved_run_id, then_refine)
        job.estimate_seconds = await self._price(
            job.id, cells, then_refine, selected.model_id, source_passes, then_refine_cells,
        )
        await self._hold_cell_masks(job, cells)
        definition = _build_run_definition(job, selected, options, sources)
        await self._retain_job_cells(job, definition, raw_cells)
        self._jobs[job.id] = job
        self._pending.append(job.id)
        self._wake_order()
        log.info(
            "job %s queued: %d cell(s)%s, run %s, seed %s, %dx%d",
            job.id, len(cells), f" and {len(sources)} missing pass(es)" if sources else "",
            job.run_id, job.seed, job.request.width, job.request.height,
        )
        if len(self._jobs) > 200:
            for stale in list(self._jobs)[:-100]:
                if self._jobs[stale].status in _TERMINAL:
                    self._jobs.pop(stale, None)
        runner = asyncio.create_task(self._run(job))
        self._runners.add(runner)
        runner.add_done_callback(self._runners.discard)
        return job

    def cancel(self, job_id: str) -> Job | None:
        """Ask a job to stop. Returns None only for an unknown id.

        A running job unwinds at its next step boundary and keeps the images it
        has already written. A job still waiting its turn is finished off right
        here, so cancelling it does not first require the job ahead of it to end.
        """
        job = self._jobs.get(job_id)
        if job is None or job.status in _TERMINAL:
            return job
        job.cancel_requested = True
        loop = asyncio.get_running_loop()
        if job.status == "queued":
            self._finish(loop, job, "cancelled")
        else:
            # Said at once to every stream, not at the next boundary: another
            # tab watching it holds its Cancel as stopping too.
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
        return job

    def pause(self, job_id: str, paused: bool) -> Job | None:
        """Ask a job to hold at its next cell boundary, or to carry on.

        The hold lands between cells, where `backend.generate()` has returned
        and the card holds little but allocator reserve, which the worker then
        hands back. A queued job keeps the request and holds before its first
        cell once its turn comes - keeping the gate, as any pause does - which
        is the boundary a job not yet started has; a finished one is left
        alone.
        """
        job = self._jobs.get(job_id)
        if job is None or job.status in _TERMINAL or job.pause_requested == paused:
            return job
        job.pause_requested = paused
        # The request changes immediately, while the worker acknowledges a
        # hold or resume separately. Leave the current step on the page.
        if (loop := self._loop) is not None:
            self._emit(loop, job, {"type": "pause", "pause_requested": paused})
        return job

    def _emit(self, loop: asyncio.AbstractEventLoop, job: Job, event: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(job.publish, event)

    def _finish(
        self,
        loop: asyncio.AbstractEventLoop,
        job: Job,
        status: str,
        error: str | None = None,
    ) -> None:
        """Move the job to its terminal state and emit the event, exactly once.

        Cancellation gives two paths to the end - the endpoint for a queued job,
        `_run` for everything else - and the SSE stream stops at the first done.
        The *state* is written here too, behind the same guard: a job the
        endpoint had already cancelled used to be rewritten to `error` when the
        load it was still parked on then failed, with the event suppressed and
        the REST snapshot contradicting the stream.
        """
        if job.done_sent:
            return
        job.freeze_execution_diagnostics()
        if job.id in self._pending:
            self._pending.remove(job.id)
        self._wake_order()
        if job.holds_masks:
            # Off the loop and never awaited: a hold left by a release that
            # fails is dropped at the next start, and only spares a mask.
            threading.Thread(
                target=_release_masks, args=(job.id,), daemon=True, name="mask-release"
            ).start()
        job.status = status
        if error is not None:
            job.error = error
        job.done_sent = True
        job.finished_at = time.time()
        # This transition is synchronous on the loop. The daemon's
        # best-effort UPDATE cannot delay SSE or interpreter exit; a failed
        # or interrupted write deliberately leaves outcome NULL.
        outcome = {
            "status": status, "reached": job.run, "failed_indices": list(job.failed_indices),
            "completed_indices": list(job.completed_indices),
            "skipped_indices": list(job.skipped_indices),
            **({"completed_passes": list(job.completed_passes)} if job.completed_passes else {}),
            "stopped_by": job.stopped_by, "finished_at": job.finished_at,
        }
        threading.Thread(
            target=_retain_outcome, args=(job.id, outcome, storage.settings.db_path),
            daemon=True, name="run-outcome",
        ).start()
        since = job.started_at or job.created_at
        log.info(
            "job %s %s: %d image(s) in %.0fs%s",
            job.id, status, len(job.images), job.finished_at - since,
            f", {job.failures} cell(s) failed" if job.failures else "",
        )
        self._emit(loop, job, {"type": "done", **job.snapshot()})

    async def _run(self, job: Job) -> None:
        loop = asyncio.get_running_loop()
        # Retained/internal jobs cannot bypass the public unavailable boundary:
        # an edit job runs only while the backend still answers qualified and
        # the selection is still inside the measured envelope.
        if any(cell.request.edit is not None for cell in job.cells):
            reason = self.backend.instruction_edit_refusal(current_settings(settings))
            if reason is not None:
                self._finish(loop, job, "error", reason)
                return
        # Wait for the shared load rather than letting the worker thread start a
        # second one. Failing here keeps the error to a single report.
        if self._ensure_loaded is not None:
            # Only a load that is actually needed gets the label: a job that
            # is genuinely queued behind another must not read "loading" -
            # nor one with nothing ahead of it "the job ahead".
            self._wait_on(job, (
                "load" if not self.backend.is_ready()
                else self._waiting_label() if self._gate.locked() else None
            ))
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
            try:
                await self._ensure_loaded()
            except Exception as exc:  # surfaced to the client
                detail = exc.detail if isinstance(exc, LoadFailed) else generation_error(exc, loading=True)
                self._finish(loop, job, "error", detail)
                return
        # One generation at a time; queued jobs simply wait their turn here. A
        # cancel that landed during the load or the wait ends the job untouched.
        # Waiting, it says what it waits behind - a label the load's frame
        # could not know, or one the gate's holder has changed since - and
        # the page hears it rather than "loading weights" for the wait.
        waiting = self._waiting_label() if self._gate.locked() else None
        if waiting is not None and waiting != job.waiting_on:
            self._wait_on(job, waiting)
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
        self._wait_on(job, waiting)
        self._at_gate.add(job.id)
        try:
            while job.status not in _TERMINAL:
                changed = self._order_changed
                if not self._pending or self._pending[0] != job.id:
                    await changed.wait()
                    continue
                async with self._gate:
                    # A Move to front may land while this coroutine waits on
                    # the gate. Its waiter position must not overrule the move.
                    if job.status in _TERMINAL:
                        return
                    if not self._pending or self._pending[0] != job.id:
                        continue
                    self._pending.pop(0)
                    self._at_gate.discard(job.id)
                    self._holder = job.id
                    self._relabel_queued(loop)
                    try:
                        await self._run_holding(job, loop)
                    finally:
                        self._holder = None
                        self._wake_order()
                    return
        finally:
            self._at_gate.discard(job.id)

    async def _run_holding(self, job: Job, loop: asyncio.AbstractEventLoop) -> None:
        """The job's turn, the gate held."""
        if job.cancel_requested:
            self._finish(loop, job, "cancelled")
            return
        job.status = "running"
        self._wait_on(job, None)
        job.started_at = time.time()
        self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
        try:
            stopped = await loop.run_in_executor(self._pool, self._generate, job, loop)
        except Exception as exc:  # surfaced to the client
            # Keep the original library message here, even when the banner
            # gives plain recovery advice for a known memory failure.
            log.error("job %s failed: %s", job.id, exc)
            log.debug("job traceback", exc_info=True)
            error = generation_error(exc)
            if job.stopped_by == "detailer_failure":
                kept = len(job.images)
                error = (
                    f"Detailer stopped at region {job.run} of {job.total_runs}; "
                    f"{kept} completed pass{'' if kept == 1 else 'es'} kept. "
                    "Start a new detailer review to try again. "
                    f"Last: {error}"
                )
            elif job.stopped_by == "failures":
                # The failure rule ended it, which is three in a row or a
                # third of the grid - not one bad cell, which the last
                # exception alone made it read as. Where, how many and
                # what was kept come first; Resume runs the rest.
                kept = len(job.images)
                error = (
                    f"Stopped at {job.unit} {job.run} of {job.total_runs} after {job.units(job.failures)} "
                    f"failed; {kept} image{'' if kept == 1 else 's'} kept. Last: {error}"
                )
            self._finish(loop, job, "error", error)
            return
        # Cancelled only if the loop actually stopped early. A cancel that
        # lands after the last step - during the decode or the encode -
        # changes nothing, and used to relabel a complete run anyway.
        if job.failures and not stopped:
            were = "was" if job.failures == 1 else "were"
            job.error = f"{job.units(job.failures)} failed and {were} skipped; last: {job.error}"
        self._finish(loop, job, "cancelled" if stopped else "done")

    # A cell that raises is skipped and the next one runs - up to this many in a
    # row, or this share of the grid in total, after which the failure is taken
    # as the night's and the job ends. One bad cell should cost one image; a
    # marginal failure hitting every third cell should not limp until morning.
    MAX_CONSECUTIVE_FAILURES = 3

    @staticmethod
    def _too_many_failures(consecutive: int, total: int, cells: int) -> bool:
        return consecutive >= JobManager.MAX_CONSECUTIVE_FAILURES or total > max(3, cells // 3)


    def _make_job_callbacks(self, job: Job, loop: asyncio.AbstractEventLoop):
        def should_cancel() -> bool:
            return job.cancel_requested

        def on_progress(step: int, total: int) -> None:
            job.step, job.total_steps = step, total
            job.last_progress_at = time.time()
            self._emit(
                loop,
                job,
                {
                    "type": "progress",
                    "step": step,
                    "total_steps": total,
                    "run": job.run,
                    "total_runs": job.total_runs,
                    "label": job.label,
                    "elapsed": time.time() - (job.started_at or job.created_at),
                    **({"execution_diagnostics": asdict(value)}
                       if (value := job.execution_diagnostics()) is not None else {}),
                },
            )

        def on_preview(jpeg: bytes, step: int, total: int) -> None:
            if not job.subscribers:
                return
            self._emit(
                loop,
                job,
                {
                    "type": "preview",
                    "step": step,
                    "total_steps": total,
                    "run": job.run,
                    "total_runs": job.total_runs,
                    "image": data_url(jpeg),
                },
            )

        return should_cancel, on_progress, on_preview

    def _prepare_cell_for_run(
        self, job: Job, req: GenerateRequest, direct_source: int | None, direct_proof: Any,
    ) -> None:
        if req.refine is not None:
            from . import refine_admission, refine_qualification

            selected = current_settings(settings)
            if refine_qualification.applies(selected.model_id):
                self.backend.check_refine_supported(req)
                refine_admission.check_source(req, selected.model_id)
        if job.detailer is not None:
            if direct_source is None or direct_proof is None:
                raise ValueError("the detailer's source has not been resolved; start a new review")
            self._prove_detailer_source(direct_source, direct_proof)
            self.backend.check_refine_supported(req)
        if req.detailer is not None:
            self._prove_detailer_mask(req)
        submission_rules.require_cell_mask(req, store=storage)
        if req.edit is not None:
            self._recheck_edit(req)

    def _run_backend_cell(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
        req: GenerateRequest,
        seed: int,
        call: int,
        on_progress: Callable[[int, int], None],
        should_cancel: Callable[[], bool],
        on_preview: Callable[[bytes, int, int], None],
    ):
        try:
            try:
                reader = self.backend.execution_diagnostics_reader()
            except Exception:  # optional cold observation
                reader = None
            if job.bind_execution_diagnostics(reader):
                self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})

            def cancelled_at_step(call: int = call) -> bool:
                return should_cancel() or job.skips_call(call)

            return self.backend.generate(
                req, seed=seed, on_progress=on_progress,
                should_cancel=cancelled_at_step, on_preview=on_preview,
            )
        finally:
            job.freeze_execution_diagnostics()
            job.end_call(call)
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})

    def _generate(self, job: Job, loop: asyncio.AbstractEventLoop) -> bool:
        """Run the job's cells back to back, publishing images as they land."""
        _check_loaded_refine_support(self.backend, job)
        should_cancel, on_progress, on_preview = self._make_job_callbacks(job, loop)

        consecutive = 0
        pass_streak = 0
        for position, source in enumerate(job.pass_sources):
            if self._stops_before(job, loop, position):
                return True
            job.run, job.step, job.label = position + 1, 0, f"pass of #{source}"
            try:
                cancelled, pass_streak = self._source_pass(
                    job, loop, source, pass_streak, on_progress, should_cancel, on_preview,
                )
            finally:
                job.source_passes = [c for c in job.source_passes if c.request.refine != source]
            if cancelled:
                return True
        offset = len(job.pass_sources)
        direct_source = job.detailer.source_id if job.detailer is not None else None
        direct_proof = job.detailer.source if job.detailer is not None else None
        for index, cell in enumerate(job.cells):
            if self._stops_before(job, loop, offset + index):
                return True
            if job.detailer is not None:
                cell = replace(cell, request=cell.request.model_copy(update={"refine": direct_source}))
                job.detailer_cell = cell
                job.stage = "detailer"
            req, seed = cell.request, cell.seed
            job.run, job.step, job.label = offset + index + 1, 0, cell.label
            job.total_steps = progress_steps(req)
            call = job.begin_call()
            log.info(
                "job %s: cell %d/%d seed %d%s",
                job.id, offset + index + 1, job.total_runs, seed, f"  {cell.label}" if cell.label else "",
            )
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})

            started = time.perf_counter()
            try:
                self._prepare_cell_for_run(job, req, direct_source, direct_proof)
                images = self._run_backend_cell(
                    job, loop, req, seed, call, on_progress, should_cancel, on_preview,
                )
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                try:
                    records = self._save(
                        job, loop, cell, images, elapsed_ms, self.backend.last_peak(),
                        mask_region=self.backend.last_mask_crop(),
                    )
                finally:
                    if req.tiled_refine is not None:
                        for image in images:
                            image.close()
                if job.detailer is not None:
                    if len(records) != 1 or len(images) != 1:
                        raise ValueError("a detailer region must save exactly one result")
                    from .instruction_edit import descriptor_from_image

                    direct_source = records[0].id
                    direct_proof = descriptor_from_image(records[0].filename, images[0])
                    job.detailer_last_image = direct_source
                if len(images) == req.num_images:
                    job.completed_indices.append(index)
            except Cancelled:
                if not job.cancel_requested and job.skips_call(call):
                    job.skipped_indices.append(index)
                    job.skipped_cells.append({"label": cell.label, "seed": seed, "error": "Skipped by user"})
                    consecutive = 0
                    log.info("job %s skipped cell %d/%d", job.id, index + 1, len(job.cells))
                    self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
                    continue
                log.info(
                    "job %s cancelled during run %d/%d", job.id, index + 1, len(job.cells)
                )
                return True
            except Exception as exc:  # a cell's failure, not the night's
                consecutive += 1
                job.failures += 1
                job.failed_indices.append(index)
                job.error = generation_error(exc)
                job.failed_cells.append({"label": cell.label, "seed": seed, "error": job.error})
                log.error(
                    "job %s: cell %d/%d failed: %s", job.id, index + 1, len(job.cells), exc
                )
                log.debug("cell traceback", exc_info=True)
                if job.detailer is not None:
                    job.stopped_by = "detailer_failure"
                    raise
                if self._too_many_failures(consecutive, job.failures, self._units(job)):
                    job.stopped_by = "failures"
                    raise
                continue
            finally:
                job.end_call(call, clear_skip=True)
                if job.detailer is not None:
                    job.detailer_cell = None
            consecutive = 0
            if job.refines_cell(index):
                cancelled, pass_streak = self._passes(
                    job, loop, records, pass_streak, on_progress, should_cancel, on_preview,
                )
                if cancelled:
                    return True
        return False


    async def events(self, job: Job):
        """Yield SSE payloads until the job finishes.

        Subscribing before the snapshot rather than after it: an event emitted
        in between would otherwise fall down the gap. Replaceable `progress` and
        `preview` frames are coalesced into latest-value slots so a stalled
        client cannot grow server memory without bound; durable events stay
        ordered in a bounded deque.
        """
        subscriber = _EventSubscriber()
        job.subscribers.append(subscriber)
        try:
            done = job.status in _TERMINAL
            yield {"type": "done" if done else "status", **job.snapshot()}
            if done:
                return
            while True:
                event = await subscriber.get()
                yield event
                if event.get("type") == "done":
                    return
        finally:
            if subscriber in job.subscribers:
                job.subscribers.remove(subscriber)

