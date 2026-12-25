"""Serve the web app on a fake backend against a throwaway gallery.

    uv run python tools/fake_server.py                 # http://127.0.0.1:7861
    uv run python tools/fake_server.py --step 0.3      # 0.3 s per denoising step
    uv run python tools/fake_server.py --fresh         # new retained scratch gallery
    uv run python tools/fake_server.py --critic-delay 2   # a slower prompt critic
    uv run python tools/fake_server.py --no-critic     # as a platform with no critic build

No GPU, no weights: the backend is the tests' FakeBackend with a drawing on
top, so every "image" is a gradient stamped with its seed and steps and the
cells of a grid can be told apart on a sheet. A cell whose prompt holds
`[fail]` raises before rendering; `[fail-after-preview]` raises at the final
step. These exercise skipped cells and the viewer's recovery. The fake's own test-only
knobs, never on the real server, are POSTs under `/api/fake/`: load, step,
expand, model, lora, bin-age, peak, refine, instruction-edit, detailer, disk-full,
model-cache, activity and
passcode; the comment
above each route states its body and its answer. The instruction-edit gate
is open on a fake claiming FLUX.1 Kontext [dev] alone - there an edit is
the source proved and prepared, tinted and stamped, and two more sources
are planted: a 3:2 one, which the recipe takes but the measured envelope
holds (only 1:1 is qualified), and a 2:1 one the recipe refuses. The fake
reports the envelope's own host (`FakeBackend.edit_host`), so its loader
answers follow the selection alone, on any machine. The prompt check reads the tests' word tokenizers - a token per word or mark, at
each encoder's real budget - and the critic is the tests' FakeCritic, whose
answer is built from the prompt. The default gallery lives under the system
temp directory. --fresh creates a new scratch directory, prints its path
and retains it after shutdown. Explicit --data selects and may reuse the
supplied directory, including its saved settings; use genuinely new scratch
data for isolated runs. Before importing the application, the fake installs
a fixed refusal for Windows backup credential access. Cached credential
metadata and platform facts remain unchanged; this does not isolate reused
data from other filesystem or backup operations. Before any backend import
the fake points `HF_HOME` and `HF_HUB_CACHE` at a scratch home under the
data directory, so the model-cache inventory (Models > On disk), a
checkpoint delete, the Models cache words and every converted target, lock
and work directory read that home, never this machine's caches. The
`model-cache` knob plants a delete's fixtures there (two Anima entries
sharing a base, a converted copy, ERNIE, FLUX.1 Krea [dev]'s files),
changes a repository between a plan and its confirm, or holds a file of a
shared repository open so a delete stops partway.
Everything else - the job queue, SSE, resume, the runs summary, pause, the
budget, the analyser's rules - is the real code, which is the point:
`tools/browser.mjs` drives a headless browser against this to check the UI.

Port 7861, so it can run beside the real server on 7860. Invalid ports and
negative/nonfinite CLI delays refuse before data or application preparation.
Port zero remains accepted.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, NoReturn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _port_argument(value: str) -> int:
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer from 0 to 65535") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("must be an integer from 0 to 65535")
    return port


def _seconds_argument(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be finite seconds at least zero") from None
    if not math.isfinite(seconds) or seconds < 0:
        raise argparse.ArgumentTypeError("must be finite seconds at least zero")
    return seconds


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1] if __doc__ else "Serve an isolated fake backend.")
    parser.add_argument("--port", type=_port_argument, default=7861, help="listen port, 0..65535 (default 7861)")
    parser.add_argument("--step", type=_seconds_argument, default=0.0, help="finite seconds per denoising step, at least zero")
    data_args = parser.add_mutually_exclusive_group()
    data_args.add_argument(
        "--data", default=None,
        help="use this gallery directory, preserving existing data (default: <temp>/auradream-fake)",
    )
    data_args.add_argument(
        "--fresh", action="store_true",
        help="create a new temporary gallery and retain its reported directory after shutdown",
    )
    parser.add_argument("--model", default="krea/Krea-2-Turbo", help="the checkpoint id to claim")
    parser.add_argument(
        "--critic-delay", type=_seconds_argument, default=0.4,
        help="finite seconds each prompt critique takes, at least zero (default 0.4)",
    )
    parser.add_argument(
        "--no-critic", action="store_true",
        help="answer as a server with no prompt critic: the page hides its section",
    )
    return parser.parse_args(argv)


def _data_directory(args: argparse.Namespace) -> Path:
    """Select existing data or allocate one new, retained fresh directory."""
    if args.fresh:
        return Path(tempfile.mkdtemp(prefix="auradream-fake-"))
    return Path(args.data) if args.data is not None else Path(tempfile.gettempdir()) / "auradream-fake"


def _refuse_credential_api() -> NoReturn:
    raise RuntimeError("Windows backup credentials are unavailable in the fake server.")


def _install_credential_refusal() -> None:
    """Keep the fake's credential factory refused for all later workers."""
    from backend.backups import credentials as backup_credentials

    backup_credentials._credential_api = _refuse_credential_api


from tools.fake_server_fixtures import _plant_delete_fixtures, _scratch_hf_home, install_fake_environment  # noqa: E402


def _configure_fake_environment(args: argparse.Namespace, data: Path) -> tuple[Path, Path]:
    """Set AURADREAM_* env vars, scratch HF cache and dummy LoRAs before backend imports."""
    os.environ["AURADREAM_DB_PATH"] = str(data / "auradream.db")
    os.environ["AURADREAM_OUTPUTS_DIR"] = str(data / "outputs")
    os.environ["AURADREAM_BUNDLES_DIR"] = str(data / "bundles")
    os.environ["AURADREAM_PORT"] = str(args.port)
    os.environ["AURADREAM_MODEL_ID"] = args.model
    # Before any backend import: huggingface_hub reads these at its import.
    _scratch_hf_home(data)
    # A fake does no work worth keeping a PC awake for, and a smoke run on a
    # Linux desktop must not take a real systemd-inhibit hold.
    os.environ["AURADREAM_KEEP_AWAKE"] = "false"
    loras = data / "loras"
    loras.mkdir(exist_ok=True)
    demo = loras / "demo-style.safetensors"
    if not demo.exists():
        demo.write_bytes(b"not a real adapter; the fake backend never loads it")
    stranger = loras / "other-family.safetensors"
    if not stranger.exists():
        stranger.write_bytes(b"not a real adapter; addressed to another denoiser")
    os.environ["AURADREAM_LORAS_DIR"] = str(loras)
    return loras, stranger


def main() -> int:
    args = _parse_args()
    data = _data_directory(args)
    if args.fresh:
        print(f"fresh fake gallery retained: {data}", flush=True)
    data.mkdir(parents=True, exist_ok=True)
    loras, stranger = _configure_fake_environment(args, data)


    # Match the tests' factory boundary before app startup can create workers.
    from PIL import Image as Image, ImageDraw as ImageDraw  # noqa: F401 - check Pillow before app imports

    _install_credential_refusal()
    from backend import main as app_main
    from backend import storage
    fake, detailer_fixture, claimed_card, critic, translator = install_fake_environment(app_main, data, args, stranger.name)

    # The fake's own knob for the load, which no flag can reach once the
    # smokes' runner has started the server: how long the loads after it take,
    # and whether they fail as a gated repo does, or are held until the next
    # call.
    from fastapi import Body

    # Deterministic detailer boxes, failures, setup and latency. Each call
    # sets every fixture; an omitted flag resets to its ordinary value.
    # `fail_pass` is the zero-based serial render to fail after earlier saves.
    @app_main.app.post("/api/fake/detailer", include_in_schema=False)
    async def fake_detailer(
        empty: bool = Body(False), fail: bool = Body(False), prepared: bool = Body(True),
        seconds: float = Body(0.0), fail_pass: int | None = Body(None),
    ) -> dict[str, Any]:
        detailer_fixture.update({
            "empty": empty, "fail": fail, "prepared": prepared,
            "seconds": min(5.0, max(0.0, seconds)) if math.isfinite(seconds) else 0.0,
            "fail_pass": fail_pass,
        })
        return dict(detailer_fixture)

    load_gate = threading.Event()
    fake.load_gate = load_gate
    load_gate.set()

    @app_main.app.post("/api/fake/load", include_in_schema=False)
    async def fake_load(
        seconds: float = Body(0.0), fail: str | None = Body(None), hold: bool = Body(False)
    ) -> dict[str, Any]:
        fake.load_seconds, fake.load_failure = seconds, fail
        if hold:
            load_gate.clear()
        else:
            load_gate.set()
        return {"seconds": seconds, "fail": fail, "hold": hold}

    # And the steps' pace, for a smoke step that needs a job to outlast its
    # own round trips - a cancel landing before the grid ends, a stream
    # attaching before the pass is done - at any speed the server was started
    # with. Answers the pace it replaces, for the step to put back.
    @app_main.app.post("/api/fake/step", include_in_schema=False)
    async def fake_step(seconds: float = Body(0.0, embed=True)) -> dict[str, Any]:
        previous, fake.step_seconds = fake.step_seconds, max(0.0, seconds)
        return {"seconds": fake.step_seconds, "previous": previous}

    # Expand (ERNIE's rewriter, FLUX 3's upsampler): the seconds each
    # expansion takes on the server, inside
    # the generation gate as the real one's are, and an error the expansions
    # after it raise (None for none) - "RuntimeError" for the class name the
    # route strips. `hold` keeps the expansions after it waiting until a
    # call without it (any call: each sets every knob); `fresh` puts the
    # rewriter and the translator back off disk, so a first use's line shows
    # again on a server a smoke has already run against. Answers what it set.
    expand_gate = threading.Event()
    fake.expand_gate = expand_gate
    expand_gate.set()

    @app_main.app.post("/api/fake/expand", include_in_schema=False)
    async def fake_expand(
        seconds: float = Body(0.0),
        fail: str | None = Body(None),
        hold: bool = Body(False),
        fresh: bool = Body(False),
    ) -> dict[str, Any]:
        fake.expand_seconds = max(0.0, seconds)
        fake.expand_error = RuntimeError(fail) if fail else None
        if hold:
            expand_gate.clear()
        else:
            expand_gate.set()
        if fresh:
            fake.expander_cached = fake.expander_loaded = False
            translator.downloaded = False
        return {"seconds": fake.expand_seconds, "fail": fail, "hold": hold, "fresh": fresh}

    # The Models picker's server facts no page can cause: which saved choices
    # this start's flags or environment override (`overrides`, as
    # launch.configure records them, e.g. {"model_id": "--model"}), a
    # critic that will not stop (`stuck_critic`), so a switch stops before
    # selecting its checkpoint, and the Hub's answer to a switch's access
    # check (`access`: None lets every switch through; "gated" or
    # "not_found" refuses it in hub_access's own words). Each call sets all
    # three; answers what it set.
    from backend import hub_access
    from backend.critic import CriticError

    critic_unload = critic.unload

    def stuck_unload():
        raise CriticError("the fake critic will not stop")

    # The fake never asks the Hub: the real check would reach it for any
    # catalogue id not cached on this machine.
    fake_access: dict[str, str | None] = {"kind": None}

    def fake_check(model_id: str):
        kind = fake_access["kind"]
        if kind is None:
            return None
        found = hub_access.sources(model_id) or [hub_access.Source(model_id, None, None)]
        return hub_access._refusal(model_id, found[0], kind)

    hub_access.check = fake_check

    @app_main.app.post("/api/fake/model", include_in_schema=False)
    async def fake_model(
        overrides: dict[str, str] = Body({}), stuck_critic: bool = Body(False),
        access: str | None = Body(None),
    ) -> dict[str, Any]:
        app_main._startup_overrides = overrides
        critic.unload = stuck_unload if stuck_critic else critic_unload
        fake_access["kind"] = access if access in ("gated", "not_found") else None
        return {"overrides": overrides, "stuck_critic": stuck_critic, "access": fake_access["kind"]}

    # A fresh visit's sign-in facts, which a fake never reads from this
    # machine: whether a Hugging Face token is present (`token`; the fake
    # starts signed in, so no picker preselects by itself), and whether this
    # start's checkpoint came from nothing (`unsourced`: as a plain start
    # with no saved choice, AURADREAM_MODEL_ID or --model, which the fake's
    # own --model always sets; true also forgets a save made since). The
    # status then names the open checkpoint, or not, as the real one does.
    # Each call sets both; answers what it set.
    fake_sign_in = {"token": True}
    app_main._hf_token_present = lambda: fake_sign_in["token"]
    app_main._model_unsourced = False

    @app_main.app.post("/api/fake/sign-in", include_in_schema=False)
    async def fake_sign_in_route(token: bool = Body(True), unsourced: bool = Body(False)) -> dict[str, Any]:
        fake_sign_in["token"] = token is True
        app_main._model_unsourced = unsourced is True
        if app_main._model_unsourced:
            app_main._model_choice_saved = False
        return {"token": fake_sign_in["token"], "unsourced": app_main._model_unsourced}

    # An adapter taken out of the directory while a page holds it, and put
    # back (`present`): moved aside under a name the listing skips, as a
    # rename or a delete by hand would leave it. Answers whether it is there.
    @app_main.app.post("/api/fake/lora", include_in_schema=False)
    async def fake_lora(name: str = Body(...), present: bool = Body(True)) -> dict[str, Any]:
        path = loras / Path(name).name
        aside = path.with_name(path.name + ".aside")
        if present and aside.exists():
            aside.replace(path)
        elif not present and path.exists():
            path.replace(aside)
        return {"name": path.name, "present": path.exists()}

    # The instruction-edit gate, as a backend instance answers it: `available`
    # true opens it (the edit route queues, the dialog's Run is live where
    # FLUX.1 Kontext [dev] is selected), false closes it with the real
    # server's reason. Answers what it set and what it replaced.
    @app_main.app.post("/api/fake/instruction-edit", include_in_schema=False)
    async def fake_instruction_edit(available: bool = Body(..., embed=True)) -> dict[str, Any]:
        previous, fake.edit_qualified = fake.edit_qualified is True, available is True
        return {"available": fake.edit_qualified, "previous": previous}

    @app_main.app.post("/api/fake/regional-prompts", include_in_schema=False)
    async def fake_regional_prompts(available: bool = Body(..., embed=True)) -> dict[str, Any]:
        fake.regional_prompts_qualified = available is True
        return {"available": fake.regional_prompts_qualified}

    @app_main.app.post("/api/fake/controlnet", include_in_schema=False)
    async def fake_controlnet(available: bool = Body(..., embed=True)) -> dict[str, Any]:
        fake.controlnet_available = available is True
        return {"available": fake.controlnet_available}

    # A refine pass the claimed checkpoint lacks, as a loaded pipeline with
    # no image-to-image sibling answers: `supported` false makes status and
    # every route that asks `submission.refine_unavailable` say this
    # checkpoint has no pass (More seeds' held tick and its bases-only
    # note); true gives it back. Answers what it set and what it replaced.
    @app_main.app.post("/api/fake/refine", include_in_schema=False)
    async def fake_refine(supported: bool = Body(..., embed=True)) -> dict[str, Any]:
        previous, fake.refine_supported = fake.refine_supported, supported is True
        return {"supported": fake.refine_supported, "previous": previous}

    # A measured peak, which a fake never has: the (allocated, reserved)
    # bytes the jobs after it save, or null for none again. Answers it.
    @app_main.app.post("/api/fake/peak", include_in_schema=False)
    async def fake_peak(allocated: int | None = Body(None), reserved: int | None = Body(None)) -> dict[str, Any]:
        fake.peak = (allocated, reserved) if allocated is not None and reserved is not None else None
        return {"peak": fake.peak}

    # A card of this size and capability for the server's card facts (the
    # Models panel's fit badge, the Nunchaku format); an empty body is no card.
    @app_main.app.post("/api/fake/card", include_in_schema=False)
    async def fake_card(total_memory: int | None = Body(None), capability: list[int] | None = Body(None)) -> dict[str, Any]:
        claimed_card[0] = (
            app_main.card_facts.Card(total_memory, (capability[0], capability[1]))
            if total_memory is not None and capability is not None and len(capability) == 2 else None
        )
        return {"card": claimed_card[0]}

    # Time in the recycle bin, which no page can make: these binned images
    # backdated to `days` ago, for Empty recycle bin's age scope. Live rows
    # are left live. Answers the ids it moved.
    @app_main.app.post("/api/fake/bin-age", include_in_schema=False)
    async def fake_bin_age(ids: list[int] = Body(...), days: float = Body(...)) -> dict[str, Any]:
        from datetime import datetime, timedelta, timezone

        stamp = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with storage._write_lock, storage._session() as conn:
            moved = [
                row[0] for row in conn.execute(
                    f"UPDATE images SET binned_at = ? WHERE binned_at IS NOT NULL"
                    f" AND id IN ({','.join('?' * len(ids))}) RETURNING id",
                    (stamp, *ids),
                )
            ] if ids else []
        return {"ids": sorted(moved), "binned_at": stamp}

    # A server that does not answer, as a PC asleep on Wi-Fi: while on, every
    # request but these knobs is held unanswered (released when it goes off,
    # or after HOLD_LIMIT), which sw.js's navigation timeout and
    # offline.html's probe take for silence. Answers the state.
    hold_limit = 120.0
    silent = {"on": False}

    class HoldWhileUnreachable:
        def __init__(self, app: Any) -> None:
            self.app = app

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope.get("type") == "http" and silent["on"] and not scope.get("path", "").startswith("/api/fake/"):
                end = time.monotonic() + hold_limit
                while silent["on"] and time.monotonic() < end:
                    await asyncio.sleep(0.05)
            await self.app(scope, receive, send)

    app_main.app.add_middleware(HoldWhileUnreachable)

    @app_main.app.post("/api/fake/unreachable", include_in_schema=False)
    async def fake_unreachable(on: bool = Body(..., embed=True)) -> dict[str, Any]:
        silent["on"] = on
        return {"on": on}

    # What would count as someone using AuraDream, which the fake cannot
    # show by itself: it runs with keep-awake off, so no controller notes
    # anything. Every request but these knobs is recorded as `METHOD path`
    # with whether `keep_awake.scope_counts_as_activity` - the real
    # middleware's own rule, its poll marker read - counts it (the last
    # RECORD_LIMIT). Answers the record since the last `reset` (true clears
    # it after answering).
    from backend import keep_awake as keep_awake_rules

    record_limit = 5000
    activity: list[dict[str, Any]] = []

    class RecordActivity:
        def __init__(self, app: Any) -> None:
            self.app = app

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope.get("type") == "http" and not scope.get("path", "").startswith("/api/fake/"):
                activity.append({"request": f"{scope.get('method', '')} {scope.get('path', '')}",
                                 "counted": keep_awake_rules.scope_counts_as_activity(scope)})
                del activity[:-record_limit]
            await self.app(scope, receive, send)

    app_main.app.add_middleware(RecordActivity)

    @app_main.app.post("/api/fake/activity", include_in_schema=False)
    async def fake_activity(reset: bool = Body(False, embed=True)) -> dict[str, Any]:
        seen = list(activity)
        if reset:
            activity.clear()
        return {"requests": seen, "counted": [entry["request"] for entry in seen if entry["counted"]]}

    # The passcode's gate (backend/passcode.py), which a fake never has by
    # itself: it binds 127.0.0.1, and starts with none whatever this
    # machine's environment holds. `passcode`: a string turns the gate on
    # with that passcode (a new one ends every session, as a changed
    # passcode and a restart do), null turns it off; a body without the key
    # leaves it. `reset`: true clears the limiter's count and lock. These
    # knobs stay open while it is on (`open_prefixes`), as they stay
    # answered while unreachable. Answers whether it is on, never the value.
    from fastapi import HTTPException

    from backend import passcode as passcode_gate

    app_main._passcode_gate = None

    @app_main.app.post("/api/fake/passcode", include_in_schema=False)
    async def fake_passcode(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
        if "passcode" in body:
            value = body["passcode"]
            if value is not None and not (isinstance(value, str) and value.strip()):
                raise HTTPException(422, "passcode is a non-empty string, or null for none")
            app_main._passcode_gate = None if value is None else passcode_gate.Gate(
                value, port=args.port, open_prefixes=("/api/fake/",),
            )
        gate = app_main._passcode_gate
        if body.get("reset") is True and gate is not None:
            gate.limiter.reset()
        return {"on": gate is not None}

    # A disk with no room, which no page can make: while on, every image
    # save raises ENOSPC as the PNG's write would, so the job pauses with
    # its reason, the render held (`jobs.disk_full`). Answers the state.
    real_save = storage.save_image
    full = {"on": False}

    def save_unless_full(*save_args: Any, **save_kwargs: Any) -> Any:
        if full["on"]:
            import errno

            raise OSError(errno.ENOSPC, "No space left on device")
        return real_save(*save_args, **save_kwargs)

    storage.save_image = save_unless_full

    # A file open in a shared repository, which no page can make: while
    # `opened` names one (the `model-cache` knob's `hold_open`), the
    # delete's file-level step unlinks `after` files in it and is then
    # refused there, as Windows refuses an open file
    # (`model_cache_delete._unlink`'s stop), so a delete answers with what
    # stayed.
    from backend import model_cache_delete

    real_unlink = model_cache_delete._unlink
    opened: dict[str, Any] = {"repo": None, "after": 0}

    def unlink_unless_open(path: Path, part: Any, done: Any, outcome: Any, *, blob: bool = False) -> None:
        if opened["repo"] is not None and part.repo == opened["repo"]:
            if opened["after"] <= 0:
                raise model_cache_delete._Stopped(part, blob)
            opened["after"] -= 1
        real_unlink(path, part, done, outcome, blob=blob)

    model_cache_delete._unlink = unlink_unless_open

    # The scratch model cache (`_scratch_hf_home`) for a checkpoint delete's
    # smoke: `plant` adds `_DELETE_FIXTURES`; `touch` (a repository id)
    # writes one new file in its first cached revision, so a plan read
    # before no longer holds; `hold_open` (a repository id) holds a file in
    # it open after `after` unlinks there (`unlink_unless_open`), and
    # `close` lets go. Answers what it planted, touched or holds open; the Models
    # cache facts are read again.
    @app_main.app.post("/api/fake/model-cache", include_in_schema=False)
    async def fake_model_cache(plant: bool = Body(False), touch: str | None = Body(None),
                               hold_open: str | None = Body(None), after: int = Body(1),
                               close: bool = Body(False)) -> dict[str, Any]:
        from huggingface_hub.constants import HF_HUB_CACHE

        if close:
            opened.update(repo=None, after=0)
        if hold_open is not None:
            opened.update(repo=hold_open, after=after)
        hub = Path(HF_HUB_CACHE)
        planted = _plant_delete_fixtures(hub) if plant else []
        touched = None
        if touch is not None:
            snapshots = hub / ("models--" + touch.replace("/", "--")) / "snapshots"
            revisions = sorted(snapshots.iterdir()) if snapshots.is_dir() else []
            if revisions:
                (revisions[0] / f"added-{time.monotonic_ns()}.json").write_text("{}", encoding="utf-8")
                touched = touch
        app_main.invalidate_cache_facts()
        return {"planted": planted, "touched": touched, "open": opened["repo"]}

    @app_main.app.post("/api/fake/disk-full", include_in_schema=False)
    async def fake_disk_full(on: bool = Body(..., embed=True)) -> dict[str, Any]:
        full["on"] = on
        return {"on": on}

    # A gallery bundle operation that outlasts a smoke's steps: while `hold`
    # is on, each export, backup or import worker waits (HOLD_LIMIT at most)
    # before it starts its real work, so `GalleryAdmission` refuses every
    # counted route meanwhile, as a long import does. These knobs pass that
    # admission (they are not gallery reads), so a call with `hold: false`
    # lets the held operation finish. Answers the state.
    from starlette.middleware import Middleware

    from backend.api import bundles as api_bundles
    from backend import bundles

    bundle_gate = threading.Event()
    bundle_gate.set()

    def held_bundle(real: Any) -> Any:
        def run(*run_args: Any, **run_kwargs: Any) -> Any:
            bundle_gate.wait(hold_limit)
            return real(*run_args, **run_kwargs)
        return run

    for name in ("export_bundle", "import_bundle", "_import_uploaded_bundle"):
        setattr(bundles, name, held_bundle(getattr(bundles, name)))

    class FakeKnobsPastAdmission(api_bundles.GalleryAdmission):
        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope.get("type") == "http" and scope.get("path", "").startswith("/api/fake/"):
                return await self.app(scope, receive, send)
            return await super().__call__(scope, receive, send)

    app_main.app.user_middleware = [
        Middleware(FakeKnobsPastAdmission, get_manager=lambda: app_main.bundle_manager)
        if entry.cls is api_bundles.GalleryAdmission else entry
        for entry in app_main.app.user_middleware
    ]

    @app_main.app.post("/api/fake/bundle", include_in_schema=False)
    async def fake_bundle(hold: bool = Body(..., embed=True)) -> dict[str, Any]:
        if hold:
            bundle_gate.clear()
        else:
            bundle_gate.set()
        return {"hold": hold}

    import uvicorn

    print(f"fake server on http://127.0.0.1:{args.port}  gallery: {data}", flush=True)
    uvicorn.run(app_main.app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

