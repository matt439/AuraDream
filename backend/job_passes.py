"""Pass-stage, source/mask proof, full-disk hold and image-save mixin for
`JobManager` (`backend/jobs.py`).

Globals that tests patch on `backend.jobs` (`storage`, `current_settings`,
`_run_id`, `disk_full`, `DISK_FULL_PAUSE`, `plan_passes`, `time`, `log`) are
read through `_jobs()` at call time.
"""
from __future__ import annotations

import asyncio
import sqlite3
from typing import TYPE_CHECKING, Any

from . import gallery_lock
from .backends import Cancelled, GenerationBackend
from .error_text import generation_error
from .grid import Cell, progress_steps
from .job_state import Job
from .schemas import GenerateRequest, ThenRefine
from .seeds import wrap_seed


def _jobs():
    from . import jobs

    return jobs


class _JobPassesMixin:
    """Source/mask proof, Then refine pass stage, pause hold and save methods."""

    if TYPE_CHECKING:
        backend: GenerationBackend

        def _emit(self, loop: asyncio.AbstractEventLoop, job: Job, event: dict[str, Any]) -> None: ...
        def _relabel_queued(self, loop: asyncio.AbstractEventLoop) -> None: ...
        @staticmethod
        def _too_many_failures(consecutive: int, total: int, cells: int) -> bool: ...

    def _recheck_edit(self, request: GenerateRequest) -> None:
        """An edit cell's checks as it begins, before the backend is called.

        The gate and the measured envelope are the backend's answer and the
        selection now, not at submit; the source is proved again against the
        identity the cell carries, and its aspect must be a measured one.
        Raises a ValueError in words that fails this cell alone.
        """
        from . import instruction_edit_admission
        from .instruction_edit import StoredInstructionEdit, geometry_refusal, require_execution_available

        spec = request.validate_edit(require_bound=True)
        if not isinstance(spec, StoredInstructionEdit):
            raise ValueError("Bind and verify the instruction-edit source before running it.")
        require_execution_available(spec, qualified=self.backend.instruction_edit_qualified())
        reason = self.backend.instruction_edit_refusal(_jobs().current_settings(_jobs().settings))
        if reason is not None:
            raise ValueError(reason)
        try:
            _, resolved = instruction_edit_admission.bind_source(spec)
        except ValueError as exc:
            raise ValueError(
                f"the edit's source #{spec.source} is missing, in the recycle bin or "
                "changed since it was queued; submit the edit again"
            ) from exc
        reason = geometry_refusal(resolved)
        if reason is not None:
            raise ValueError(reason)

    @staticmethod
    def _prove_detailer_source(image_id: int, proof: Any) -> None:
        """A live source must still be the full RGB pixels the plan names."""
        from .gallery_source_proof import prove_gallery_source

        changed = ValueError(f"detailer source image #{image_id} changed; start a new detailer review")
        prove_gallery_source(
            image_id,
            noun="detailer source image",
            store=_jobs().storage,
            linked_message=f"detailer source image #{image_id} cannot be a linked file; start a new detailer review",
            decode_message=f"detailer source image #{image_id} cannot be decoded; start a new detailer review",
            dimensions_error=changed,
            check_provenance="handle",
            recorded=proof,
            recorded_error=changed,
            keep_rgb=False,
        )

    @staticmethod
    def _prove_detailer_mask(request: GenerateRequest) -> None:
        """A held name still has to contain the recorded full-size levels."""
        from PIL import Image

        from .record_fields import mask_hash

        if request.mask is None:
            raise ValueError("the detailer region has no mask; start a new review")
        path = _jobs().storage.mask_path(request.mask)
        with Image.open(path) as image:
            if (image.format != "PNG" or image.mode != "L"
                    or image.size != (request.width, request.height)
                    or mask_hash(image) != request.mask):
                raise ValueError("the detailer's stored mask changed; start a new detailer review")


    @staticmethod
    def _units(job: Job) -> int:
        """What the failure rule's share is of: the cells, under Then refine
        every image's pass beside them, and Finish run's missing passes."""
        return len(job.cells) + job.inline_passes + len(job.pass_sources)

    def _stops_before(self, job: Job, loop: asyncio.AbstractEventLoop, position: int) -> bool:
        """A unit's boundary, `position` its zero-based place in the job:
        True where the job ends here - a cancel, or the budget - after any
        pause has held."""
        if job.cancel_requested:
            return True
        if job.pause_requested:
            self._hold(job, loop, position)
            if job.cancel_requested:
                return True
        # The budget means "start no cell after": a cell in flight runs to
        # its end, and what was not reached is a resume, not a loss.
        if job.deadline is not None and _jobs().time.time() > job.deadline:
            job.stopped_by = "budget"
            _jobs().log.info("job %s: time budget reached before unit %d/%d", job.id, position + 1, job.total_runs)
            return True
        return False

    def _pass_failed(self, job: Job, label: str, seed: int | None, exc: Exception, streak: int) -> int:
        """A Then refine pass's failure: reported as `label`, counted in
        `failures` and the pass streak, never in `failed_indices` (they index
        the cells). Raises `exc` where the failure rule ends the job; else
        the streak."""
        streak += 1
        job.failures += 1
        job.error = generation_error(exc)
        job.failed_cells.append({"label": label, "seed": seed, "error": job.error})
        _jobs().log.error("job %s: %s failed: %s", job.id, label, exc)
        _jobs().log.debug("pass traceback", exc_info=exc)
        if self._too_many_failures(streak, job.failures, self._units(job)):
            job.stopped_by = "failures"
            raise exc
        return streak

    def _source_pass(
        self, job: Job, loop: asyncio.AbstractEventLoop, source: int, streak: int,
        on_progress: Any, should_cancel: Any, on_preview: Any,
    ) -> tuple[bool, int]:
        """One of Finish run's missing passes: its base re-read by id at its
        turn and passed through the stage every base's passes run through.
        A base binned or deleted since the check is a failed pass in those
        words, never a crash. (cancelled, streak)."""
        label = f"pass of #{source}"
        record = _jobs().storage.get_image(source, include_binned=True)
        if record is None or record.binned_at is not None:
            where = "deleted" if record is None else "moved to the recycle bin"
            planned = next((c for c in job.source_passes if c.request.refine == source), None)
            streak = self._pass_failed(
                job, label, planned.seed if planned is not None else None,
                ValueError(f"#{source} was {where} after Finish run was checked; its pass was not made"), streak,
            )
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
            return False, streak
        return self._passes(job, loop, [record], streak, on_progress, should_cancel, on_preview)

    @staticmethod
    def _plan_source_passes(sources: list[int], spec: ThenRefine) -> list[Cell]:
        """Finish run's missing passes as cells, read from the gallery at
        submit: what `planned_keys` counts until each unit runs. A source
        gone since the check plans nothing here; its unit reports it."""
        from .refine_batch import QUEUED

        records = _jobs().storage.get_images(sources)
        return [p.cell for p in _jobs().plan_passes(records, spec) if p.status == QUEUED]

    def _passes(
        self, job: Job, loop: asyncio.AbstractEventLoop, records: list[Any], streak: int,
        on_progress: Any, should_cancel: Any, on_preview: Any,
    ) -> tuple[bool, int]:
        """Then refine's stage: a pass of each record a cell just saved, run
        before the next cell, so a base and its passes are one unit - pause
        and the budget wait for both; a cancel stops inside a pass, the base
        kept. Each pass is Mass refine's of that record (`refine_batch.plan`)
        and saved under the pass run. A failed pass keeps its base and counts
        under the cells' failure rule - three passes in a row (`streak`,
        which a base made between them does not reset) or the share - but is
        no failed cell: the base cell did complete, and Finish reads
        `failed_indices` as cells. (cancelled, streak)."""
        from .then_refine import queued_cell

        assert job.then_refine is not None
        planned = _jobs().plan_passes(records, job.then_refine)
        job.pending_passes = [p.cell for p in planned if p.status == "queued"]
        try:
            for outcome in planned:
                label = f"pass of #{outcome.record.id}"
                if job.cancel_requested:
                    return True, streak
                try:
                    cell = queued_cell(outcome)
                    job.stage, job.step, job.label = "pass", 0, label
                    job.total_steps = progress_steps(cell.request)
                    self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
                    started = _jobs().time.perf_counter()
                    images = self.backend.generate(
                        cell.request, seed=cell.seed, on_progress=on_progress,
                        should_cancel=should_cancel, on_preview=on_preview,
                    )
                    elapsed_ms = int((_jobs().time.perf_counter() - started) * 1000)
                    self._save(
                        job, loop, cell, images, elapsed_ms, self.backend.last_peak(), run_id=job.pass_run_id,
                        mask_region=self.backend.last_mask_crop(),
                    )
                    job.completed_passes.append(outcome.record.id)
                except Cancelled:
                    _jobs().log.info("job %s cancelled during %s", job.id, label)
                    return True, streak
                except Exception as exc:  # a pass's failure, not the night's
                    streak = self._pass_failed(job, label, outcome.record.seed, exc, streak)
                    continue
                finally:
                    if outcome.cell in job.pending_passes:
                        job.pending_passes.remove(outcome.cell)
                streak = 0
            return False, streak
        finally:
            job.pending_passes = []
            job.stage = None

    def _hold(
        self, job: Job, loop: asyncio.AbstractEventLoop, index: int, reason: str | None = None,
    ) -> None:
        """Wait at a cell boundary until resumed or cancelled, the card handed back.

        With `reason` the pause is the worker's own, inside the unit - a
        full disk under `_save`, the render held - and the status says why
        for as long as it holds.

        Polled, not `Event.wait()`: a bare wait would deadlock `shutdown()`,
        which cancels and then joins this thread, and would make `cancel()` a
        no-op on a paused job. A quarter second is well inside what a resume
        click can feel.

        A paused job keeps the gate, so every job queued behind it is told -
        "paused", then "queue" again - on the event loop, which owns the job
        table this thread must not walk while a submission adds to it.
        """
        job.paused_at = _jobs().time.time()
        job.pause_reason = reason
        job.paused = True
        try:
            self.backend.free_cache()
        except Exception:  # a pause must not fail the night
            _jobs().log.debug("free_cache failed", exc_info=True)
        if reason is None:
            _jobs().log.info("job %s paused before unit %d/%d", job.id, index + 1, job.total_runs)
        else:
            _jobs().log.warning("job %s paused at unit %d/%d: %s", job.id, index + 1, job.total_runs, reason)
        self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
        loop.call_soon_threadsafe(self._relabel_queued, loop)
        held_from = _jobs().time.monotonic()
        while job.pause_requested and not job.cancel_requested:
            _jobs().time.sleep(0.25)
        # A time budget is working time: the pause moves the deadline on by
        # as long as it held. Left where it was, a grid paused past its
        # budget ended at the Resume with no cell run, "Time budget reached".
        # Before the resume's frame, which carries the new deadline to the
        # page's "left (budget)".
        if job.deadline is not None:
            job.deadline += _jobs().time.monotonic() - held_from
        job.paused = False
        job.paused_at = None
        job.pause_reason = None
        if not job.cancel_requested:
            _jobs().log.info("job %s resumed at unit %d/%d", job.id, index + 1, job.total_runs)
            self._emit(loop, job, {"type": "status", **job.snapshot(images=False)})
        loop.call_soon_threadsafe(self._relabel_queued, loop)

    def _save(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
        cell: Cell,
        images: list[Any],
        elapsed_ms: int,
        peak: tuple[int, int] | None = None,
        run_id: str | None = None,
        mask_region: Any = None,
    ) -> list[Any]:
        """Write a cell's images and publish each one as it lands; the
        records written. `run_id` is the run they join, the job's by default
        (Then refine's passes join theirs).

        `peak` is the call's, so every image of the batch gets it whole: a
        maximum does not divide as the duration does."""
        # Record what ran, not what was asked: a negative prompt the pipeline
        # dropped below its threshold, or a mu it had no way to take, must not
        # reach the row - resume compares against it.
        ran = self.backend.applied(cell.request)
        selected = _jobs().current_settings(_jobs().settings)
        seed = cell.seed
        written = []
        for offset, image in enumerate(images):
            # Each image in a batch gets its own reproducible seed. Wrapped
            # for the same reason the run seed is - and with the same helper
            # the generator uses, so the two cannot disagree.
            while True:
                try:
                    record = _jobs().storage.save_image(
                        image,
                        ran,
                        seed=wrap_seed(seed + offset),
                        duration_ms=elapsed_ms // max(len(images), 1),
                        model_id=selected.model_id,
                        job_id=job.id,
                        run_id=run_id or job.run_id,
                        quantization=selected.quantization,
                        variables=cell.variables,
                        batch=cell.request.num_images,
                        peak=peak,
                        mask_region=mask_region,
                    )
                    break
                except gallery_lock.GalleryBusy:
                    # Another process has held the gallery past one
                    # SESSION_WAIT (a CLI reindex, another server's export).
                    # The render is in memory: wait again rather than lose
                    # it, until a cancel says otherwise.
                    if job.cancel_requested:
                        raise Cancelled() from None
                    _jobs().log.warning("job %s: gallery busy in another process; still waiting to save", job.id)
                except (OSError, sqlite3.Error) as exc:
                    # No room for the PNG or its row. Space is the user's to
                    # free, and the render is in memory: pause with the
                    # reason and try this image again at Resume, rather than
                    # fail the cell and render two more into the same disk.
                    # `save_image` took its partial file back.
                    if not _jobs().disk_full(exc):
                        raise
                    if job.cancel_requested:
                        raise Cancelled() from None
                    _jobs().log.warning("job %s: the disk is full (%s); holding the image", job.id, exc)
                    job.pause_requested = True
                    self._hold(job, loop, max(job.run - 1, 0), _jobs().DISK_FULL_PAUSE)
                    if job.cancel_requested:
                        raise Cancelled() from None
            job.images.append(record.model_dump())
            written.append(record)
            # Publish it now: a long sweep should fill the page as it goes
            # rather than all at once at the end.
            self._emit(
                loop,
                job,
                {
                    "type": "image",
                    "image": record.model_dump(),
                    "run": job.run,
                    "total_runs": job.total_runs,
                },
            )
        return written

