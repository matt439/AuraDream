"""Generate images from the terminal, directly or through the running server.

    uv run python -m backend.generate "a lighthouse in fog"
    uv run python -m backend.generate "..." --aspect 16:9 --mp 4 --runs 12
    uv run python -m backend.generate "..." --width 1024 --height 1024 --batch 4 --seed 42
    uv run python -m backend.generate "..." --model krea/Krea-2-Turbo --quant int8
    uv run python -m backend.generate --from-image outputs/x.png --refine 412 --scale 1.5
    uv run python -m backend.generate "a red scarf" --refine 412 --mask scarf-mask.png

This is the web app minus the web: the same backend, the same per-image seed
maths, the same PNG metadata and the same gallery database, so an image made
here is identical to the one the browser would have made from the same settings
and shows up in the gallery beside it.

Steps, CFG and mu default to the checkpoint's profile (`model_defaults.py`) the
same way the UI seeds its controls, so the only required argument is the prompt.

Ctrl-C stops at the end of the current step and keeps everything already
written - the same cooperative cancel the Cancel button uses. A second Ctrl-C
gives up on waiting for the step.

Running the file directly (`python backend/generate.py`, or an editor's Run
button) works too - see the sys.path bootstrap below.
"""
from __future__ import annotations

import argparse
import contextlib
import math
import os
from collections.abc import Callable
from typing import Any
import sys
import time
from pathlib import Path
from types import SimpleNamespace

# Executed as a plain script there is no parent package, so `from . import ...`
# raises ImportError. Put the project root on sys.path and import absolutely,
# which works under both invocations.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Imported up here rather than in _project(): none of these pulls in config, so
# all are safe before apply_env() has had its say about AURADREAM_* variables.
# The argument helpers are module globals here, by name, so patching
# `generate._image_settings` or `generate._mask_file` still reaches main().
from backend.generate_args import (  # noqa: E402
    _apply_image_settings,
    _build_parser,
    _cli_execution_intent,
    _image_settings,
    _image_variables,
    _mask_file,
    _outpaint_sides,
    _resolve_size,
    _then_refine_flags,
    _tiled_refine_flags,
)
from backend.generate_remote import _via_server  # noqa: E402
from backend.launch import apply_env, warn_legacy_env  # noqa: E402


def _check_carried_source(args: argparse.Namespace, p: SimpleNamespace, parser: argparse.ArgumentParser) -> bool:
    """`_carried_source_dropped`, then the refusal of a masked area the PNG
    records that this build cannot read - only where the mask or outpaint it
    crops is still carried: one dropped with its source runs as a plain
    generation, never refused for its crop. Answers whether it dropped."""
    dropped = _carried_source_dropped(args, p, parser)
    if not dropped and args.carried_mask_crop_malformed:
        parser.error(
            "--from-image: the PNG records a masked area this build cannot read; "
            "name one with --mask-crop PAD"
        )
    return dropped


def _carried_source_dropped(args: argparse.Namespace, p: SimpleNamespace, parser: argparse.ArgumentParser) -> bool:
    """Drop a refine source --from-image carried that is not, in this
    gallery, the picture the PNG was made from; answers whether it did.

    The id is the gallery's that wrote the PNG - another one's, for a file
    from WSL's gallery or a backup - so it can name any picture here, and a
    same-size one passes every later check. An inpaint composites that
    source's own pixels back, so the result would visibly be someone else's
    picture. Held as Load settings from PNG holds references
    (`api_png._verified_references`): the record's `refine_source` hash and
    size against the row's. A record without one (older files) carries as
    before, and so does a row with no hash of its pixels to compare; a
    source the command line names is the user's own choice.
    """
    known = args.carried_source
    if known is None or args.refine is None:
        return False
    record = (
        p.storage.get_image(args.refine, include_binned=True) if p.settings.db_path.exists() else None
    )
    if record is None or not record.content_hash or (
        (record.content_hash, record.width, record.height)
        == (known.get("hash"), known.get("width"), known.get("height"))
    ):
        # No row under the id is refused in words below, as it always was.
        return False
    said = "is not the image"
    if getattr(args, "carried_detailer", None) is not None:
        parser.error(
            f"--from-image: detailer source image {args.refine} is not the PNG's recorded direct source; "
            "restore the original source or start a new detailer review"
        )
    what = (
        "an outpaint" if args.carried_outpaint
        else "an inpaint" if args.mask_hash is not None else "a refine pass"
    )
    named_outpaint = args.outpaint_given or args.band_given
    if (
        (args.strength is not None and not args.carried_strength) or args.scale is not None
        or args.mask is not None or named_outpaint or args.mask_crop_given
        or (args.upscaler is not None and not args.carried_upscaler)
        or (args.crop_anchor not in (None, "center") and not args.carried_crop_anchor)
    ):
        parser.error(
            f"--from-image: source image {args.refine} {said} the PNG was made from, so it cannot "
            f"be run again as {what}; name the source with --refine"
        )
    print(
        f"note: source image {args.refine} {said} the PNG was made from; "
        f"running as a plain generation instead of {what}",
        file=sys.stderr,
    )
    args.refine = None
    args.crop_anchor = None
    args.mask_hash = None
    # Only the masked area goes with the mask or outpaint it cropped.
    args.mask_crop = None
    args.carried_mask_crop = None
    args.carried_mask_crop_region = None
    args.carried_mask_crop_malformed = False
    args.carried_detailer = None
    # An outpaint goes with its source, or the run would be a plain render
    # at the canvas's size.
    if args.carried_outpaint:
        args.outpaint = None
        args.outpaint_fill = None
        args.carried_outpaint = False
        args.carried_outpaint_mask = None
        args.band = None
    if args.carried_strength:
        args.strength = None
    if args.carried_upscaler:
        args.upscaler = None
    return True


def _mask_from_record(path: str, digest: str):
    """The mask a --from-image PNG carries in its own `auradream-mask`
    chunk (or Local Diffusion's legacy one), where it is the one its record
    names, else None."""
    import base64
    import binascii
    import io

    from PIL import Image

    from backend.metadata import embedded_mask
    from backend.storage import mask_hash

    try:
        with Image.open(path) as image:
            raw = embedded_mask(image.info)
        if raw is None:
            return None
        with Image.open(io.BytesIO(base64.b64decode(raw, validate=True))) as embedded:
            embedded.load()
            if embedded.mode != "L" or mask_hash(embedded) != digest:
                return None
            return embedded.copy()
    except (OSError, ValueError, binascii.Error):
        return None


def _server_holds_gpu(host: str, port: int, timeout: float = 5.0) -> str | None:
    """The checkpoint a running server has on the GPU, or None when none does.

    The CLI builds its own backend and loads a second copy of the weights into
    the same card, with nothing to say a server already has ~8 GB of them
    resident - so a sweep started beside one spent minutes loading and OOMed at
    the first step. Probing `/api/status` rather than the port: the model is
    deliberately not loaded at start-up, so a listener alone is the ordinary
    harmless state. Refuses only when the state is ready or loading; a timeout
    is a server too busy to answer, which is the case to refuse. Advisory:
    one-directional, and blind across the WSL/Windows boundary.

    Windows can take just over two seconds to refuse a closed loopback
    port; allow five per request so that refusal is not mistaken for a
    listening server's timeout. An actual timeout still refuses the load.

    A server that asks for a passcode is asked again with this environment's
    `AURADREAM_PASSCODE`; one whose gate still refuses raises
    `server_probe.PasscodeRefused`, since what it holds could not be asked.
    """
    import urllib.error

    from backend import server_probe

    url = server_probe.page_url(host, port, secure=bool(os.getenv("AURADREAM_SSL_CERTFILE", "").strip())) + "api/status"
    try:
        status = server_probe.status_json(url, server_probe.environment_passcode(), timeout)
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            return None  # no server at all
        return "a server that did not answer in time"
    except server_probe.PasscodeRefused:
        raise
    except ValueError as exc:
        if server_probe.PASSCODE_VARIABLE in str(exc):
            raise
        return "a server that did not answer in time"
    except OSError:
        return "a server that did not answer in time"
    if not isinstance(status, dict):
        return "a server that did not answer in time"
    if status.get("state") in ("ready", "loading"):
        return f"{status.get('model_id', 'a checkpoint')} ({status['state']})"
    return None


# Seconds between tries of a save the disk had no room for (`_save_held`).
DISK_FULL_POLL = 5.0


def _save_held(
    p: SimpleNamespace, should_cancel: Callable[[], bool], what: str,
    image: Any, ran: Any, **fields: Any,
) -> Any:
    """`storage.save_image`'s record, the rendered image held in memory for
    as long as the gallery is busy in another process or the disk has no
    room (`jobs.disk_full`, the server worker's own reading). None when a Ctrl-C
    ended a full disk's wait, said with the reason; `what` says there which
    image was not saved and whether --resume makes it again. Any other error
    is the caller's, as before."""
    busy = full = False
    while True:
        try:
            return p.storage.save_image(image, ran, **fields)
        except p.gallery_lock.GalleryBusy:
            # Another process has held the gallery past one SESSION_WAIT (a
            # browser bundle export, a reindex). Wait again rather than lose
            # the render and every cell after it, as the server's job worker
            # does. A second Ctrl-C still ends it.
            if not busy:
                print("  gallery busy in another process; still waiting to save",
                      file=sys.stderr, flush=True)
                busy = True
        except (OSError, p.sqlite3.Error) as exc:
            # No room for the PNG or its row. The server's job pauses for a
            # Resume; here nobody may be watching, so the save is tried again
            # every DISK_FULL_POLL seconds until space is freed. `save_image`
            # took its partial file back.
            if not p.jobs.disk_full(exc):
                raise
            if not full:
                print(
                    "  the disk is full: this image is held in memory. Free some space "
                    "and it is saved; Ctrl-C stops without it",
                    file=sys.stderr, flush=True,
                )
                full = True
            # Slept in slices: the first Ctrl-C only sets the flag this reads.
            waited = 0.0
            while waited < DISK_FULL_POLL and not should_cancel():
                time.sleep(min(0.25, DISK_FULL_POLL - waited))
                waited += 0.25
            if should_cancel():
                print(
                    f"  stopped with the disk full: {what}",
                    file=sys.stderr, flush=True,
                )
                return None


def _then_refine_passes(
    p: SimpleNamespace, backend: Any, records: list[Any], spec: Any, pass_run: Any,
    job_id: str, on_progress: Any, should_cancel: Callable[[], bool], streak: int,
    *, quiet: bool, live: bool, total_failed: int = 0, total_units: int | None = None,
) -> tuple[list[Any], int, int]:
    """A pass of each record a cell just saved, as the server's worker runs
    them (`JobManager._passes`): Mass refine's of that record, saved under
    the pass run; a failure keeps its base, and three in a row end the run.
    (records made, passes failed, streak)."""
    from backend.refine_batch import plan
    from backend.then_refine import queued_cell

    made, failed = [], 0
    for record in records:
        if should_cancel():
            break
        outcome = plan(
            record, running=p.settings.model_id, profile=p.defaults_for(p.settings.model_id),
            scale=spec.scale, strength=spec.strength, steps=spec.steps, include_foreign=False,
            skip_passes=False,
        )
        if not quiet and not live:
            print(f"  pass of #{record.id}", flush=True)
        started = time.perf_counter()
        try:
            cell = queued_cell(outcome)
            images = backend.generate(
                cell.request, seed=cell.seed, on_progress=on_progress, should_cancel=should_cancel,
            )
        except p.Cancelled:
            break
        except Exception as exc:  # one pass's failure, not the night's
            failed += 1
            streak += 1
            if live:
                print("\r" + " " * 40 + "\r", end="")
            print(f"  pass of #{record.id} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            if p.jobs.JobManager._too_many_failures(
                streak, total_failed + failed, total_units if total_units is not None else len(records),
            ):
                raise
            continue
        streak = 0
        if live:
            print("\r" + " " * 40 + "\r", end="")
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        ran = backend.applied(cell.request)
        peak = backend.last_peak()
        for image in images:
            saved = _save_held(
                # --resume skips a cell whose base image is saved, so it is not
                # promised here.
                p, should_cancel,
                f"the pass of #{record.id} was not saved; refine that image to make it",
                image, ran, seed=cell.seed, duration_ms=elapsed_ms // max(len(images), 1),
                model_id=p.settings.model_id, job_id=job_id, run_id=pass_run,
                quantization=p.settings.quantization, variables=cell.variables, batch=1, peak=peak,
                mask_region=backend.last_mask_crop(),
            )
            if saved is None:
                # Stopped on a full disk: `should_cancel` ends the run above.
                return made, failed, streak
            made.append(saved)
            print(f"{p.settings.outputs_dir / saved.filename}  seed {saved.seed}  pass of #{record.id}", flush=True)
    return made, failed, streak


def _project() -> SimpleNamespace:
    """Import the project, reporting the wrong interpreter clearly."""
    try:
        import sqlite3

        from backend import (
            gallery_lock, gallery_reports, grid, jobs, loras, mask_crop, outpaint, refine, storage,
            submission_rules,
        )
        from backend.backends import Cancelled, get_backend
        from backend.config import settings
        from backend.model_defaults import defaults_for
        from backend.schemas import GenerateRequest, MaskCropSpec, Outpaint, PromptVariant, error_detail
    except ModuleNotFoundError as exc:  # pragma: no cover - startup guard
        # Almost always `py generate.py` or a bare `python generate.py`, which
        # picks the system interpreter rather than the project's .venv.
        sys.exit(
            f"Missing dependency: {exc.name}\n\n"
            f"Running under: {sys.executable}\n"
            "That interpreter is not the project environment. Use:\n\n"
            '    uv run python -m backend.generate "your prompt"\n'
        )
    return SimpleNamespace(
        gallery_lock=gallery_lock,
        gallery_reports=gallery_reports,
        grid=grid,
        jobs=jobs,
        loras=loras,
        mask_crop=mask_crop,
        outpaint=outpaint,
        refine=refine,
        sqlite3=sqlite3,
        storage=storage,
        submission_rules=submission_rules,
        Cancelled=Cancelled,
        get_backend=get_backend,
        settings=settings,
        defaults_for=defaults_for,
        GenerateRequest=GenerateRequest,
        MaskCropSpec=MaskCropSpec,
        Outpaint=Outpaint,
        PromptVariant=PromptVariant,
        error_detail=error_detail,
    )


def _mask_unusable(p: SimpleNamespace, request: Any, mask_image: Any, *, store: bool) -> str | None:
    """Why the inpaint's mask cannot run over its source, or None - the
    server's submit check (`submission_rules.mask_unusable`), after keeping the
    mask where this run has its picture (--mask, or the PNG's own copy) and
    is no dry run. A dry run holds the picture's size to the source and the
    request instead, and writes nothing."""
    if mask_image is not None and not store:
        source = p.storage.get_image(request.refine)
        if source is not None and mask_image.size != (source.width, source.height):
            return (
                f"mask {request.mask[:16]} is {mask_image.width}x{mask_image.height}, but source image "
                f"{request.refine} is {source.width}x{source.height}; paint the mask on that image again"
            )
        if mask_image.size != (request.width, request.height):
            return (
                f"an inpaint runs at its source's size: the mask is {mask_image.width}x"
                f"{mask_image.height}, not {request.width}x{request.height}"
            )
        return None
    if mask_image is not None:
        p.storage.store_mask(mask_image)
    elif not store:
        # A dry run of a recorded mask found nowhere: the real run says so.
        try:
            p.storage.mask_path(request.mask)
        except ValueError as exc:
            return str(exc)
        return None
    from backend.submission_rules import mask_unusable

    return mask_unusable(request)


def _duration(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m"
    return f"{minutes}m{secs:02d}s" if minutes else f"{secs}s"


def _resolved_cli_execution(args: argparse.Namespace, selected_loader: object, source: dict[str, Any] | None) -> Any:
    """Bind composer/replay identity before sources or grid identities."""
    from backend.execution import resolve_execution

    cache = getattr(args, "step_cache", None)
    if getattr(args, "execution_explicit", False):
        resolve_execution(selected_loader, getattr(args, "execution_recipe", None))
    if source is not None:
        recorded = source.get("execution")
        if cache is not None:
            return resolve_execution(selected_loader, recorded, step_cache=None if cache == "off" else cache)
        return resolve_execution(selected_loader, recorded)
    if cache is not None:
        return resolve_execution(selected_loader, step_cache=None if cache == "off" else cache)
    return resolve_execution(selected_loader)


def main(argv: list[str] | None = None) -> int:
    # The PC is held awake from the load to the last cell (`_main` enters
    # it), and let go however the run ends.
    with contextlib.ExitStack() as awake:
        return _main(argv, awake)


def _main(argv: list[str] | None, awake: contextlib.ExitStack) -> int:
    # Redirected to an overnight log, stdout on Windows encodes with the
    # locale's code page, where a CJK or emoji prompt was a UnicodeEncodeError
    # at the header, before anything ran. So does `> NUL`, which answers
    # isatty(); the Windows console is UTF-8 already. Elsewhere a terminal
    # keeps its own encoding. A StringIO has none to change, and under pythonw
    # there is no stdout.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfigure) and (sys.platform == "win32" or not sys.stdout.isatty()):
        reconfigure(encoding="utf-8", errors="backslashreplace")
    warn_legacy_env()  # a pre-rename variable left in a shell: named, not read
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        args.execution_explicit = _cli_execution_intent(args)
    except ValueError as exc:
        parser.error(str(exc))
    args.reference_given = bool(args.reference)
    # A mask hash carried from --from-image's record, where --mask names none;
    # the record's refine source's identity, and whether its strength carried.
    args.mask_hash = None
    args.carried_source = None
    args.carried_detailer = None
    args.carried_strength = False
    args.carried_upscaler = False
    args.carried_crop_anchor = False
    # An outpaint the command line names, or one --from-image carried: its
    # fill (this build's for one named here), and the record's mask hash,
    # kept aside to hold the rebuilt mask to.
    args.outpaint_given = args.outpaint is not None
    args.band_given = args.band is not None
    args.outpaint_fill = None
    args.carried_outpaint = False
    args.carried_outpaint_mask = None
    # Only the masked area the command line names, or one --from-image
    # carried beside its mask or outpaint: its spec's fields, its recorded
    # region (held to the one this build decides) and whether the PNG
    # recorded one this build cannot read.
    args.mask_crop_given = args.mask_crop is not None
    args.carried_mask_crop = None
    args.carried_mask_crop_region = None
    args.carried_mask_crop_malformed = False
    # Whether the command line itself names a size, before a PNG fills one in:
    # --scale is an alternative to these, but not to the size of --from-image.
    size_flags = any(v is not None for v in (args.width, args.height, args.aspect, args.mp))
    # The PNG first, so its checkpoint can reach AURADREAM_MODEL_ID before the
    # settings freeze on import.
    source = _image_settings(args.from_image, parser) if args.from_image else None
    if source is not None:
        try:
            _apply_image_settings(args, source)
        except ValueError as exc:
            parser.error(f"--from-image: {exc}")
    args.spatial_conditioning = (source or {}).get("spatial_conditioning")
    args.tiled_refine_spec = _tiled_refine_flags(args, parser, source)
    if not args.prompt:
        parser.error("a prompt is required (or --from-image with a gallery PNG)")
    if args.refine is None and args.tiled_refine_spec is None:
        # Neither is a setting without a source, and a run that quietly
        # ignored one would be a plain render under a refine's flags.
        if args.strength is not None:
            parser.error("--strength needs --refine: there is no source to re-denoise")
        if args.scale is not None:
            parser.error("--scale needs --refine: it multiplies the source's size")
        if args.mask is not None:
            parser.error("--mask needs --refine: a mask covers the image it was painted on")
        if args.upscaler is not None:
            parser.error("--upscaler needs --refine: there is no source to upscale")
        if args.crop_anchor not in (None, "center"):
            parser.error("--crop-anchor needs --refine: there is no source to crop")
    if args.outpaint is None and args.band is not None:
        parser.error("--band needs --outpaint: the band is how far an outpaint's mask reaches into the original")
    outpaint_sides = None
    if args.outpaint is not None:
        if args.refine is None:
            parser.error("--outpaint needs --refine: an outpaint extends a gallery image")
        if args.mask is not None:
            parser.error("--outpaint and --mask are alternatives: an outpaint builds its own mask")
        if args.scale is not None:
            parser.error("--outpaint and --scale are alternatives: an outpaint runs at its source's size plus its padding")
        # The user's own size flags, never the ones a PNG filled in: the
        # canvas is always the source's size plus the padding.
        if size_flags:
            parser.error(
                "--outpaint and --width/--height/--aspect/--mp are alternatives: an outpaint runs at "
                "its source's size plus its padding"
            )
        outpaint_sides = _outpaint_sides(args.outpaint, parser)
    inpainting = args.mask is not None or args.mask_hash is not None
    if args.mask_crop is not None:
        from backend.schemas.mask_crop import MASK_CROP_NEEDS_A_MASK

        if not inpainting and outpaint_sides is None:
            parser.error(f"--mask-crop needs --mask or --outpaint: {MASK_CROP_NEEDS_A_MASK}")
        if not 0 <= args.mask_crop <= 256 or args.mask_crop % 8:
            # A carried padding is the PNG's, not a flag's: said as its.
            named = "--mask-crop" if args.mask_crop_given else "--from-image: the PNG's masked area"
            parser.error(f"{named}: a masked-area padding is 0 to 256 in steps of 8, not {args.mask_crop}")
    # A carried masked area this build cannot read is refused once the
    # carried source is checked (`_check_carried_source`): one that drops
    # with its source never stops a plain generation.
    if args.crop_anchor not in (None, "center") and (inpainting or outpaint_sides is not None):
        parser.error("--crop-anchor is for an ordinary --refine pass, without --mask or --outpaint")
    if inpainting and args.scale is not None:
        parser.error("--scale and --mask are alternatives: an inpaint runs at its source's own size")
    if args.scale is not None:
        if size_flags:
            parser.error("--scale and --width/--height/--aspect/--mp are alternatives; pick one")
        if not math.isfinite(args.scale) or args.scale <= 0:
            parser.error("--scale must be finite and above zero")
    # A size from the flags or from the PNG; a refine pass with neither takes
    # the source's own, scaled, once the gallery can be read.
    sized = any(v is not None for v in (args.width, args.height, args.aspect, args.mp))
    carried = _image_variables(args, source) if source is not None else None
    mask_image = _mask_file(args.mask, parser) if args.mask is not None else None
    width, height = _resolve_size(args, parser)
    args.then_refine = _then_refine_flags(args, parser)
    apply_env(args)
    if args.via_server:
        return _via_server(
            args, parser, source, carried, mask_image, width, height, sized, outpaint_sides,
            check_carried_source=_check_carried_source, mask_from_record=_mask_from_record,
            resolved_execution=_resolved_cli_execution,
        )
    from backend.generate_local import run_local

    return run_local(
        args, parser, source, carried, mask_image, width, height,
        sized, outpaint_sides, inpainting, awake,
    )



if __name__ == "__main__":
    raise SystemExit(main())

