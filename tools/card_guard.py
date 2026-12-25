"""The card session's guard (`DEV#20`): whole card, shared GPU memory and RAM.

    uv run python tools/card_guard.py watch --watch-pid PID [--out rows.jsonl] [--need-ram-gib N]
    uv run python tools/card_guard.py plan --points "[[1.05, 9815], [2.07, 10247]]" --size 2048x2048

docs/maintainer/plans/plan-card-harness.md, "Card guard". Two halves:

- **The decision** (`decide`, `plan_rung`) is pure: no I/O, no clock, no
  subprocess, nothing from `backend`, torch or diffusers. An in-process
  harness imports it and answers its own `should_cancel` from it.
- **The sampler and the watcher** read nvidia-smi (one `--loop-ms` stream),
  the Windows GPU Adapter Memory and GPU Process Memory shared counters (one
  held PDH query; `typeperf` only as a fallback), free RAM (`psutil`) and
  commit headroom (`GetPerformanceInfo`) on a fixed schedule, write JSONL
  rows (the summary with the period achieved), and on a trip kill the
  watched process tree (children in reverse, then the root) and exit with
  `card4.py`'s code. The watcher never starts, loads or cancels anything
  through the app's API.

Exit codes: 0 ok, 2 refused input, 3 card or shared trip, 4 RAM or commit
trip, 5 refused rung or preflight, 7 the card busy before the start.

`LIMITS` below is the one place the defaults live; a session overrides any
of them with a flag or `--limits FILE.json`, and the limits in force head
the first row. The guard never lowers a limit by itself. Reading the
counters starts no GPU work, and a CPU or fake run of the guard is never a
card measurement.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal, Protocol, TextIO


# --- Limits in one block ----------------------------------------------------
# Every default the guard uses, and only here. Comparisons are strict, as the
# past guards' were: a reading equal to a limit does not trip.


@dataclass(frozen=True)
class Limits:
    # verified.md, "Behaviour" and "Inpaint" (the ERNIE, refine, WAI and
    # inpaint watchdogs): "a stop at card 15,500 MiB".
    card_mib: float = 15500.0
    # verified.md, "Checkpoints" (ERNIE's ladder): "projection (17,354 MiB
    # against a 15,200 limit)"; `ernie_card.py`'s line through the last two.
    project_mib: float = 15200.0
    # `ernie_card.py`: refuse a rung after an earlier one peaked at 15,000 MiB.
    refuse_at_peak_mib: float = 15000.0
    # verified.md, "RAM at the load, the fixed loader (2026-10-27)": "a 1 GiB
    # rise in shared GPU memory" (the adapter, over its baseline).
    adapter_shared_rise_mib: float = 1024.0
    # verified.md, "Peak per image and Then refine, WAI v17 (2026-10-25)":
    # "the server's shared memory +512".
    process_shared_rise_mib: float = 512.0
    # verified.md, "RAM at the load (2026-10-25)": "the harnesses' 4 GiB
    # free-RAM floor".
    ram_floor_gib: float = 4.0
    # `card4.py` / `card_refine.py`: 4 GiB of CommitLimit - CommitTotal.
    commit_floor_gib: float = 4.0
    # No default: a load run states its RAM cost (`--need-ram-gib`), which
    # depends on the checkpoint ("GPU OK is not RAM OK").
    need_ram_gib: float | None = None
    # No default: the whole-card reading at the start above which the card
    # counts as busy with something else (exit 7).
    busy_card_mib: float | None = None
    # Not from a verified.md row: after the first sample, how many samples in
    # a row may come back without a whole-card reading (nvidia-smi failing
    # or timing out) before the guard trips (exit 3). Watching blind under
    # pressure is when a spill is likely; one reading back resets the count.
    card_unread_samples: float = 3.0
    # Not limits: how near one a sample is written as a row whatever the
    # row period (MiB for the card and shared rises, GiB for RAM and commit).
    margin_mib: float = 500.0
    margin_gib: float = 1.0


LIMITS = Limits()

EXIT_OK = 0
EXIT_REFUSED = 2
EXIT_SPILL = 3
EXIT_RAM = 4
EXIT_PREFLIGHT = 5
EXIT_BUSY = 7


# --- The decision (pure) ----------------------------------------------------


@dataclass(frozen=True)
class Sample:
    """One reading of every counter; None where a counter was not read."""

    card_mib: float | None = None
    adapter_shared_mib: float | None = None
    process_shared_mib: float | None = None
    available_gib: float | None = None
    commit_headroom_gib: float | None = None
    tree_gib: float | None = None
    card_total_mib: float | None = None


@dataclass(frozen=True)
class Baseline:
    """The shared counters at the start; rises are measured from these."""

    adapter_shared_mib: float | None = None
    process_shared_mib: float | None = None


Verdict = Literal["ok", "trip", "refuse-projected"]
Why = Literal["card", "card_unread", "adapter_shared", "process_shared", "ram", "commit"]


@dataclass(frozen=True)
class Answer:
    verdict: Verdict
    why: Why | None = None
    reading: float | None = None
    limit: float | None = None
    projected_mib: int | None = None
    measured: list[list[float]] = field(default_factory=list)
    reason: str | None = None

    @property
    def exit_code(self) -> int:
        if self.verdict == "trip":
            return EXIT_RAM if self.why in ("ram", "commit") else EXIT_SPILL
        if self.verdict == "refuse-projected":
            return EXIT_PREFLIGHT
        return EXIT_OK


OK = Answer("ok")


def _rise(now: float | None, base: float | None) -> float | None:
    if now is None or base is None:
        return None
    return now - base


def rises(sample: Sample, baseline: Baseline) -> tuple[float | None, float | None]:
    """The adapter and process shared rises over the baseline, in MiB."""
    return (_rise(sample.adapter_shared_mib, baseline.adapter_shared_mib),
            _rise(sample.process_shared_mib, baseline.process_shared_mib))


def decide(sample: Sample, baseline: Baseline, limits: Limits = LIMITS) -> Answer:
    """`ok`, or `trip` with the first limit crossed: RAM, commit, card, shared."""
    if sample.available_gib is not None and sample.available_gib < limits.ram_floor_gib:
        return Answer("trip", "ram", sample.available_gib, limits.ram_floor_gib)
    if sample.commit_headroom_gib is not None and sample.commit_headroom_gib < limits.commit_floor_gib:
        return Answer("trip", "commit", sample.commit_headroom_gib, limits.commit_floor_gib)
    if sample.card_mib is not None and sample.card_mib > limits.card_mib:
        return Answer("trip", "card", sample.card_mib, limits.card_mib)
    adapter, process = rises(sample, baseline)
    if adapter is not None and adapter > limits.adapter_shared_rise_mib:
        return Answer("trip", "adapter_shared", adapter, limits.adapter_shared_rise_mib)
    if process is not None and process > limits.process_shared_rise_mib:
        return Answer("trip", "process_shared", process, limits.process_shared_rise_mib)
    return OK


def near(sample: Sample, baseline: Baseline, limits: Limits = LIMITS) -> bool:
    """Whether any reading is within the margin of its limit (rows only)."""
    adapter, process = rises(sample, baseline)
    mib = [(sample.card_mib, limits.card_mib), (adapter, limits.adapter_shared_rise_mib),
           (process, limits.process_shared_rise_mib)]
    gib = [(sample.available_gib, limits.ram_floor_gib),
           (sample.commit_headroom_gib, limits.commit_floor_gib)]
    return (any(v is not None and v > lim - limits.margin_mib for v, lim in mib)
            or any(v is not None and v < lim + limits.margin_gib for v, lim in gib))


def rung_x(width: int, height: int, batch: int = 1) -> float:
    """The projection's x-axis: megapixels times batch, to two places."""
    return round(width * height * batch / 1e6, 2)


def _number(value: float) -> str:
    return f"{value:g}" if value != int(value) else str(int(value))


def plan_rung(measured: list[list[float]], x: float, limits: Limits = LIMITS,
              tripped: bool = False) -> Answer:
    """Whether a rung at `x` may run, given the session's `[x, peak MiB]` points.

    `ernie_card.py`'s rule: refuse after any trip, when an earlier rung peaked
    at the refuse-at figure, or when the line through the last two points
    projects past the projection limit. Fewer than two points project nothing.
    """
    points = [[float(px), float(py)] for px, py in measured]
    if tripped:
        return Answer("refuse-projected", measured=points, reason="the session tripped")
    if points:
        peak = max(py for _, py in points)
        if peak >= limits.refuse_at_peak_mib:
            return Answer("refuse-projected", measured=points,
                          reason=f"an earlier rung peaked at {_number(peak)} MiB >= "
                                 f"{_number(limits.refuse_at_peak_mib)}")
    if len(points) < 2:
        return Answer("ok", measured=points)
    (x1, y1), (x2, y2) = points[-2], points[-1]
    if x1 == x2:
        raise ValueError(f"the last two points share x {_number(x1)}: no line")
    projected = round(y2 + (y2 - y1) / (x2 - x1) * (x - x2))
    if projected > limits.project_mib:
        return Answer("refuse-projected", projected_mib=projected, measured=points,
                      reason=f"projected {projected} MiB > {_number(limits.project_mib)}")
    return Answer("ok", projected_mib=projected, measured=points)


def plan_sampled_windows_rung(
    completed: list[tuple[float, list[Sample]]], x: float, *, current: Sample,
    baseline: Baseline, limits: Limits = LIMITS,
) -> Answer:
    """Project from complete, untripped Windows observations before a larger call.

    A controller supplies the sampled phases required by its protocol and a
    fresh reading. This function does not read counters or establish freshness.
    Equal areas share the higher observed peak, so orientations do not yield a
    zero-width slope. Admission needs at least two distinct areas.
    """
    if not math.isfinite(x) or x <= 0:
        return Answer("refuse-projected", reason="requested area is invalid")
    baseline_values = (baseline.adapter_shared_mib, baseline.process_shared_mib)
    if any(value is None or not math.isfinite(value) or value < 0 for value in baseline_values):
        return Answer("refuse-projected", reason="shared-memory baseline is incomplete")
    peaks: dict[float, float] = {}
    for area, samples in [(None, [current]), *completed]:
        if area is not None and (not math.isfinite(area) or area <= 0 or area >= x):
            return Answer("refuse-projected", reason="prior area is invalid for this progression")
        if not samples:
            return Answer("refuse-projected", reason="a prior call has no guard samples")
        for sample in samples:
            card_mib = sample.card_mib
            counters = (sample.adapter_shared_mib, sample.process_shared_mib,
                        sample.available_gib, sample.commit_headroom_gib)
            if (card_mib is None or not math.isfinite(card_mib) or card_mib < 0
                    or any(value is None or not math.isfinite(value) or value < 0 for value in counters)):
                return Answer("refuse-projected", reason="a guard sample is incomplete")
            decision = decide(sample, baseline, limits)
            if decision.verdict != "ok":
                return decision
            if area is not None:
                peaks[area] = max(peaks.get(area, 0.0), card_mib)
    if len(peaks) < 2:
        return Answer("refuse-projected", reason="projection needs two distinct measured areas")
    return plan_rung([[area, peak] for area, peak in sorted(peaks.items())], x, limits)


# --- Limits in force --------------------------------------------------------


_FIELDS = {f.name for f in dataclasses.fields(Limits)}


def resolve_limits(file_values: dict[str, Any] | None, flags: dict[str, float | None]) -> Limits:
    """The defaults, then a JSON file's values, then the command line's."""
    values: dict[str, Any] = {}
    for source in (file_values or {}, flags):
        for name, value in source.items():
            if name not in _FIELDS:
                raise ValueError(f"unknown limit {name!r}")
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"limit {name} must be a finite number, not {value!r}")
            values[name] = float(value)
    return dataclasses.replace(LIMITS, **values)


from pathlib import Path as _Path  # noqa: E402
if str(_Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))

from tools.card_counters import (  # noqa: E402, F401
    KillOnCloseJob as KillOnCloseJob,
    LineStream,
    PdhCounters,
    TYPEPERF_COUNTERS,
    _FIRST_READ_S,
    _MIN_LOOP_MS as _MIN_LOOP_MS,
    _STALE_SLACK_S,
    _guard_job as _guard_job,
    _run,
    _spawn_lines as _spawn_lines,
    _stop as _stop,
    commit_headroom_gib,
    nvidia_smi_stream,
    parse_nvidia_smi as parse_nvidia_smi,
    parse_typeperf,
    pdh_item_type as pdh_item_type,
    shared_usage,
)



class Host(Protocol):
    """What the watcher reads and kills; tests hand it a stub."""

    def tree(self, root: int) -> list[int] | None: ...
    def sample(self, pids: list[int]) -> Sample: ...
    def kill(self, root: int) -> None: ...


class LocalHost:
    """The real counters. psutil comes with accelerate (uv.lock); not declared.

    The whole card comes from one `nvidia-smi --loop-ms` stream and the shared
    counters from one held PDH query (Windows), so a sample costs milliseconds
    and the watcher holds `--period` (`DEV#20`). Without PDH it falls back to a
    `typeperf -sc 1` spawn per sample, about a second each; `sources` says
    which the session used and the baseline row records it."""

    def __init__(self, period: float, *, card: LineStream | None = None,
                 open_shared: Callable[[], PdhCounters | None] = PdhCounters.open,
                 typeperf: Callable[[], str | None] | None = None, windows: bool = sys.platform == "win32") -> None:
        self.period = period
        self.card = card or nvidia_smi_stream(period)
        self.shared = open_shared() if windows else None
        self._typeperf = typeperf or (lambda: _run(["typeperf", "-sc", "1", *TYPEPERF_COUNTERS], 30))
        self._first = True
        self.sources = {"card": "nvidia-smi --loop-ms",
                        "shared": "pdh" if self.shared is not None else ("typeperf -sc 1" if windows else None)}

    def tree(self, root: int) -> list[int] | None:
        import psutil
        try:
            proc = psutil.Process(root)
            return [root] + [c.pid for c in proc.children(recursive=True)]
        except psutil.Error:
            return None

    def _shared(self, pids: list[int]) -> tuple[float | None, float | None]:
        if self.shared is not None:
            counters = self.shared.read()
            return (None, None) if counters is None else shared_usage(counters, pids)
        if self.sources["shared"] is None:
            return None, None
        perf = self._typeperf()
        return parse_typeperf(perf, pids) if perf else (None, None)

    def sample(self, pids: list[int]) -> Sample:
        import psutil
        card = self.card.latest(2 * self.period + _STALE_SLACK_S, wait=_FIRST_READ_S if self._first else 0.0)
        self._first = False
        adapter, process = self._shared(pids)
        tree = None
        if pids:
            rss = 0
            for pid in pids:
                try:
                    rss += psutil.Process(pid).memory_info().rss
                except psutil.Error:
                    pass
            tree = rss / 2**30
        return Sample(card_mib=None if card is None else card[0], card_total_mib=None if card is None else card[1],
                      adapter_shared_mib=adapter, process_shared_mib=process,
                      available_gib=psutil.virtual_memory().available / 2**30,
                      commit_headroom_gib=commit_headroom_gib(), tree_gib=tree)

    def kill(self, root: int) -> None:
        import psutil
        try:
            proc = psutil.Process(root)
            children = proc.children(recursive=True)
        except psutil.Error:
            return
        victims = [*reversed(children), proc]
        for victim in victims:
            try:
                victim.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(victims, timeout=10)

    def close(self) -> None:
        self.card.close()
        if self.shared is not None:
            self.shared.close()


# --- Rows and the watcher ---------------------------------------------------


def _round(value: float | None, places: int) -> float | None:
    return None if value is None else round(value, places)


def sample_fields(sample: Sample, baseline: Baseline) -> dict[str, Any]:
    adapter, process = rises(sample, baseline)
    return {"card_mib": _round(sample.card_mib, 1), "adapter_shared_mib": _round(sample.adapter_shared_mib, 1),
            "adapter_rise_mib": _round(adapter, 1), "process_shared_mib": _round(sample.process_shared_mib, 1),
            "process_rise_mib": _round(process, 1), "available_gib": _round(sample.available_gib, 2),
            "commit_headroom_gib": _round(sample.commit_headroom_gib, 2), "tree_gib": _round(sample.tree_gib, 2)}


class Rows:
    """JSONL, one object per line, each with its wall time first."""

    def __init__(self, out: TextIO, wall: Callable[[], str]) -> None:
        self.out = out
        self.wall = wall

    def write(self, event: str, **fields: Any) -> None:
        self.out.write(json.dumps({"time": self.wall(), "event": event, **fields}) + "\n")
        self.out.flush()


@dataclass
class _Peaks:
    card_mib: float | None = None
    adapter_shared_mib: float | None = None
    process_shared_mib: float | None = None
    adapter_rise_mib: float | None = None
    process_rise_mib: float | None = None
    tree_gib: float | None = None
    min_available_gib: float | None = None
    min_commit_headroom_gib: float | None = None
    samples: int = 0

    def add(self, sample: Sample, baseline: Baseline) -> None:
        adapter, process = rises(sample, baseline)
        for name, value in (("card_mib", sample.card_mib), ("adapter_shared_mib", sample.adapter_shared_mib),
                            ("process_shared_mib", sample.process_shared_mib), ("adapter_rise_mib", adapter),
                            ("process_rise_mib", process), ("tree_gib", sample.tree_gib)):
            if value is not None:
                held = getattr(self, name)
                setattr(self, name, value if held is None else max(held, value))
        for name, value in (("min_available_gib", sample.available_gib),
                            ("min_commit_headroom_gib", sample.commit_headroom_gib)):
            if value is not None:
                held = getattr(self, name)
                setattr(self, name, value if held is None else min(held, value))
        self.samples += 1

    def fields(self) -> dict[str, Any]:
        places = {"tree_gib": 2, "min_available_gib": 2, "min_commit_headroom_gib": 2}
        out: dict[str, Any] = {name: _round(getattr(self, name), places.get(name, 1))
                               for name in ("card_mib", "adapter_shared_mib", "process_shared_mib",
                                            "tree_gib", "min_available_gib", "min_commit_headroom_gib")}
        out["peaks"] = {"card_mib": out.pop("card_mib"), "adapter_shared_mib": out.pop("adapter_shared_mib"),
                        "process_shared_mib": out.pop("process_shared_mib"), "tree_gib": out.pop("tree_gib")}
        out["largest_shared_rise_mib"] = {"adapter": _round(self.adapter_rise_mib, 1),
                                          "process": _round(self.process_rise_mib, 1)}
        out["samples"] = self.samples
        return out


@dataclass
class _Pace:
    """When each sample finished, for the period the session achieved."""

    start: float
    first: float | None = None
    last: float | None = None
    count: int = 0
    longest: float | None = None

    def add(self, now: float) -> None:
        if self.last is not None:
            gap = now - self.last
            self.longest = gap if self.longest is None else max(self.longest, gap)
        if self.first is None:
            self.first = now
        self.last = now
        self.count += 1

    def fields(self) -> dict[str, Any]:
        """`achieved_period_s`: the mean time between the watch loop's samples
        (None with fewer than two); `longest_gap_s`: the longest of them."""
        achieved = None
        if self.count >= 2 and self.first is not None and self.last is not None:
            achieved = round((self.last - self.first) / (self.count - 1), 3)
        return {"achieved_period_s": achieved, "longest_gap_s": _round(self.longest, 3)}


def watch(host: Host, limits: Limits, rows: Rows, *, sleep: Callable[[float], None],
          clock: Callable[[], float], watch_pid: int | None = None, period: float = 1.0,
          row_every: float = 5.0, duration: float | None = None) -> int:
    """Sample until the watched tree exits, `duration` passes or a limit trips;
    the host's `close` (its streams and query), when it has one, at the end."""
    try:
        return _watch(host, limits, rows, sleep=sleep, clock=clock, watch_pid=watch_pid, period=period,
                      row_every=row_every, duration=duration)
    finally:
        close = getattr(host, "close", None)
        if close is not None:
            close()


def _watch(host: Host, limits: Limits, rows: Rows, *, sleep: Callable[[float], None],
           clock: Callable[[], float], watch_pid: int | None, period: float,
           row_every: float, duration: float | None) -> int:
    pids: list[int] = []
    if watch_pid is not None:
        found = host.tree(watch_pid)
        if found is None:
            print(f"card_guard: no process {watch_pid} to watch", file=sys.stderr)
            return EXIT_REFUSED
        pids = found
    first = host.sample(pids)
    if first.card_mib is None:
        print("card_guard: nvidia-smi gave no whole-card reading; refusing to watch blind", file=sys.stderr)
        return EXIT_REFUSED
    baseline = Baseline(first.adapter_shared_mib, first.process_shared_mib)
    sources = getattr(host, "sources", None)
    rows.write("baseline", limits=dataclasses.asdict(limits), watch_pid=watch_pid, pids=pids,
               period_s=period, card_total_mib=first.card_total_mib,
               **({"sources": sources} if sources is not None else {}), **sample_fields(first, baseline))
    peaks = _Peaks()
    peaks.add(first, baseline)
    start = clock()
    pace = _Pace(start)

    def finish(code: int, stopped: str) -> int:
        rows.write("summary", exit=code, stopped=stopped, seconds=round(clock() - start, 1), period_s=period,
                   **pace.fields(), **peaks.fields())
        return code

    def trip(answer: Answer, sample: Sample) -> int:
        reading = _round(answer.reading, 2)
        if answer.why in ("ram", "commit"):
            rows.write("ram_guard", why=answer.why, reading=reading, limit=answer.limit,
                       available_gib=_round(sample.available_gib, 2),
                       commit_headroom_gib=_round(sample.commit_headroom_gib, 2), tree_gib=_round(sample.tree_gib, 2))
        else:
            rows.write("TRIP", why=answer.why, reading=reading, limit=answer.limit, **sample_fields(sample, baseline))
        if watch_pid is not None:
            host.kill(watch_pid)
        return finish(answer.exit_code, answer.why or "trip")

    answer = decide(first, baseline, limits)
    if answer.verdict == "trip":
        return trip(answer, first)
    if limits.busy_card_mib is not None and first.card_mib > limits.busy_card_mib:
        rows.write("rung_refused", reason=f"card busy: {_number(first.card_mib)} MiB > "
                                          f"{_number(limits.busy_card_mib)}", measured=[])
        return finish(EXIT_BUSY, "busy")
    if (limits.need_ram_gib is not None and first.available_gib is not None
            and first.available_gib < limits.need_ram_gib):
        rows.write("rung_refused", reason=f"preflight: {first.available_gib:.2f} GiB available < "
                                          f"{_number(limits.need_ram_gib)} needed", measured=[])
        return finish(EXIT_PREFLIGHT, "preflight")
    last_row = start
    unread = 0
    # Samples are due on a fixed schedule from the start, so the time a
    # sample takes comes out of the next sleep instead of adding to the
    # period; a sample later than its slot is followed by the next at once,
    # and the schedule restarts from there rather than catching up in a burst.
    due = start
    try:
        while True:
            if duration is not None and clock() - start >= duration:
                return finish(EXIT_OK, "duration")
            due += period
            wait = due - clock()
            if wait > 0:
                sleep(wait)
            else:
                due = clock()
            if watch_pid is not None:
                found = host.tree(watch_pid)
                if found is None:
                    return finish(EXIT_OK, "watched process exited")
                pids = found
            sample = host.sample(pids)
            pace.add(clock())
            peaks.add(sample, baseline)
            answer = decide(sample, baseline, limits)
            if answer.verdict == "trip":
                return trip(answer, sample)
            if sample.card_mib is None:
                unread += 1
                if unread == 1:
                    rows.write("card_unread", **sample_fields(sample, baseline))
                if unread >= limits.card_unread_samples:
                    return trip(Answer("trip", "card_unread", unread, limits.card_unread_samples), sample)
            else:
                unread = 0
            now = clock()
            if now - last_row >= row_every or near(sample, baseline, limits):
                rows.write("sample", **sample_fields(sample, baseline))
                last_row = now
    except KeyboardInterrupt:
        return finish(EXIT_OK, "interrupted")


# --- Command line -----------------------------------------------------------


_LIMIT_FLAGS = {
    "card_mib": "--card-mib", "project_mib": "--project-mib", "refuse_at_peak_mib": "--refuse-at-mib",
    "adapter_shared_rise_mib": "--adapter-shared-mib", "process_shared_rise_mib": "--process-shared-mib",
    "ram_floor_gib": "--ram-floor-gib", "commit_floor_gib": "--commit-floor-gib",
    "need_ram_gib": "--need-ram-gib", "busy_card_mib": "--busy-card-mib",
    "card_unread_samples": "--card-unread-samples",
    "margin_mib": "--margin-mib", "margin_gib": "--margin-gib",
}


def _limit_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("limits (defaults in card_guard.LIMITS; one session only)")
    for name, flag in _LIMIT_FLAGS.items():
        group.add_argument(flag, dest=name, type=float, default=None,
                           help=f"default {getattr(LIMITS, name)}")
    group.add_argument("--limits", dest="limits_file", help="a JSON object of Limits field names to values")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="card_guard", description=__doc__.splitlines()[0] if __doc__ else None)
    sub = top.add_subparsers(dest="command", required=True)
    w = sub.add_parser("watch", help="sample the counters; on a trip kill the watched tree")
    w.add_argument("--watch-pid", type=int, default=None, help="the process tree to watch and kill on a trip")
    w.add_argument("--out", help="append rows to this JSONL file (default stdout)")
    w.add_argument("--period", type=float, default=1.0, help="seconds between samples (default 1)")
    w.add_argument("--row-every", type=float, default=5.0, help="seconds between sample rows (default 5)")
    w.add_argument("--duration", type=float, default=None, help="stop after this many seconds")
    _limit_args(w)
    p = sub.add_parser("plan", help="whether the next rung may run")
    p.add_argument("--points", required=True, help="JSON [[x, peak MiB], ...] of the rungs already run")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--x", type=float, help="the rung's megapixels times batch")
    where.add_argument("--size", help="WxH, with --batch")
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--tripped", action="store_true", help="the session already tripped")
    p.add_argument("--out", help="append the rung_refused row to this JSONL file (default stdout)")
    _limit_args(p)
    return top


def _wall() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _limits_from(args: argparse.Namespace) -> Limits:
    file_values = None
    if args.limits_file:
        with open(args.limits_file, encoding="utf-8") as fh:
            file_values = json.load(fh)
        if not isinstance(file_values, dict):
            raise ValueError("--limits must hold a JSON object")
    return resolve_limits(file_values, {name: getattr(args, name) for name in _LIMIT_FLAGS})


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _plan(args: argparse.Namespace, limits: Limits, rows: Rows) -> int:
    points = json.loads(args.points)
    if not isinstance(points, list) or not all(
            isinstance(p, list) and len(p) == 2 and all(_finite(v) for v in p) for p in points):
        raise ValueError("--points must be a JSON list of [x, peak MiB] pairs of finite numbers")
    if args.size:
        m = re.fullmatch(r"(\d+)x(\d+)", args.size)
        if not m:
            raise ValueError(f"--size {args.size!r} is not WxH")
        x = rung_x(int(m.group(1)), int(m.group(2)), args.batch)
    else:
        x = args.x
    if not _finite(x):
        raise ValueError(f"--x {x!r} is not a finite number")
    answer = plan_rung(points, x, limits, args.tripped)
    if answer.verdict == "ok":
        print(json.dumps({"verdict": "ok", "x": x, "projected_mib": answer.projected_mib,
                          "measured": answer.measured}))
    else:
        rows.write("rung_refused", x=x, reason=answer.reason, projected_mib=answer.projected_mib,
                   measured=answer.measured, limits=dataclasses.asdict(limits))
    return answer.exit_code


def main(argv: list[str] | None = None, host: Host | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        limits = _limits_from(args)
    except (OSError, ValueError) as exc:
        print(f"card_guard: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    if args.command == "watch" and not (_finite(args.period) and args.period > 0):
        print(f"card_guard: --period {args.period!r} is not a positive number of seconds", file=sys.stderr)
        return EXIT_REFUSED
    out: TextIO = open(args.out, "a", encoding="utf-8") if args.out else sys.stdout
    try:
        rows = Rows(out, _wall)
        if args.command == "plan":
            try:
                return _plan(args, limits, rows)
            except ValueError as exc:
                print(f"card_guard: {exc}", file=sys.stderr)
                return EXIT_REFUSED
        return watch(host or LocalHost(args.period), limits, rows, sleep=time.sleep, clock=time.monotonic,
                     watch_pid=args.watch_pid, period=args.period, row_every=args.row_every,
                     duration=args.duration)
    finally:
        if out is not sys.stdout:
            out.close()


if __name__ == "__main__":
    sys.exit(main())

