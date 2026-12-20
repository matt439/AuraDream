"""Platform memory and GPU counter readers for `tools/card_guard.py`.
"""
from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

# --- Counter readers (stubbed in tests) -------------------------------------


def parse_nvidia_smi(text: str) -> tuple[float, float] | None:
    """`memory.used, memory.total` of the first GPU, MiB."""
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2:
            try:
                return float(parts[0]), float(parts[1])
            except ValueError:
                return None
    return None


_ADAPTER = re.compile(r"\\GPU Adapter Memory\((luid_[^)]*)\)\\(Shared|Dedicated) Usage$", re.I)
_PROCESS = re.compile(r"\\GPU Process Memory\(pid_(\d+)_(luid_[^)]*)\)\\Shared Usage$", re.I)
_MIB = 1024 * 1024


def shared_usage(counters: dict[str, float], pids: list[int]) -> tuple[float | None, float | None]:
    """The adapter with the largest dedicated use: its shared MiB, and the shared
    MiB of `pids` on it (None with no pids). `counters` maps each counter's path
    (`\\GPU Adapter Memory(luid_...)\\Shared Usage`, a machine prefix allowed)
    to its value in bytes."""
    shared: dict[str, float] = {}
    dedicated: dict[str, float] = {}
    process: list[tuple[int, str, float]] = []
    for name, value in counters.items():
        if m := _ADAPTER.search(name):
            (shared if m.group(2).lower() == "shared" else dedicated)[m.group(1).lower()] = value
        elif m := _PROCESS.search(name):
            process.append((int(m.group(1)), m.group(2).lower(), value))
    if not dedicated:
        return None, None
    luid = max(dedicated, key=lambda k: dedicated[k])
    adapter = shared.get(luid)
    adapter_mib = None if adapter is None else adapter / _MIB
    if not pids:
        return adapter_mib, None
    wanted = set(pids)
    total = sum(v for pid, on, v in process if pid in wanted and on == luid)
    return adapter_mib, total / _MIB


def parse_typeperf(text: str, pids: list[int]) -> tuple[float | None, float | None]:
    """`shared_usage` of the last row of `typeperf`'s CSV."""
    rows = [r for r in csv.reader(io.StringIO(text)) if r]
    header = next((r for r in rows if r and r[0].startswith("(PDH-CSV")), None)
    data = [r for r in rows if r is not header and len(r) == len(header or [])]
    if header is None or not data:
        return None, None
    counters: dict[str, float] = {}
    for name, raw in zip(header[1:], data[-1][1:]):
        try:
            counters[name] = float(raw)
        except ValueError:
            continue
    return shared_usage(counters, pids)


TYPEPERF_COUNTERS = ["\\GPU Adapter Memory(*)\\Shared Usage", "\\GPU Adapter Memory(*)\\Dedicated Usage",
                     "\\GPU Process Memory(*)\\Shared Usage"]


def _run(argv: list[str], timeout: float) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def commit_headroom_gib() -> float | None:
    """CommitLimit - CommitTotal through `GetPerformanceInfo`; None off Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class PerformanceInformation(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t),
                    ("CommitLimit", ctypes.c_size_t), ("CommitPeak", ctypes.c_size_t),
                    ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t),
                    ("SystemCache", ctypes.c_size_t), ("KernelTotal", ctypes.c_size_t),
                    ("KernelPaged", ctypes.c_size_t), ("KernelNonpaged", ctypes.c_size_t),
                    ("PageSize", ctypes.c_size_t), ("HandleCount", wintypes.DWORD),
                    ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]

    info = PerformanceInformation()
    info.cb = ctypes.sizeof(info)
    try:
        psapi = ctypes.WinDLL("psapi")
        if not psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
            return None
    except OSError:
        return None
    return (info.CommitLimit - info.CommitTotal) * info.PageSize / 2**30


_PDH_ITEM: Any = None


def pdh_item_type() -> Any:
    """`PDH_FMT_COUNTERVALUE_ITEM_W`, built once on first use (tests build
    records with it on any platform)."""
    global _PDH_ITEM
    if _PDH_ITEM is None:
        import ctypes
        from ctypes import wintypes

        class Union(ctypes.Union):
            _fields_ = [("longValue", ctypes.c_long), ("doubleValue", ctypes.c_double),
                        ("largeValue", ctypes.c_longlong)]

        class Value(ctypes.Structure):
            _anonymous_ = ("u",)
            _fields_ = [("CStatus", wintypes.DWORD), ("u", Union)]

        class Item(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", Value)]

        _PDH_ITEM = Item
    return _PDH_ITEM


class PdhCounters:
    """The three GPU memory counters through PDH, one query held open for the
    session (`DEV#20`): a collection takes well under a millisecond where a
    `typeperf -sc 1` spawn took about a second, and a wildcard counter in a
    held query picks up processes that appear later (a `typeperf -si` stream
    fixes its instances at its header, so it would miss the watched server's).
    English counter names, so a localized Windows reads the same. `open()`
    answers None where PDH or the counters are missing."""

    _FMT_DOUBLE_NOCAP = 0x00000200 | 0x00008000  # PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
    _MORE_DATA = 0x800007D2
    _ATTEMPTS = 4

    def __init__(self, pdh: Any, query: Any, counters: list[tuple[str, Any]]) -> None:
        self._pdh = pdh
        self._query = query
        self._counters = counters

    @classmethod
    def open(cls) -> PdhCounters | None:
        if sys.platform != "win32":
            return None
        import ctypes
        try:
            pdh = ctypes.WinDLL("pdh")
        except OSError:
            return None
        query = ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(query)) != 0:
            return None
        counters: list[tuple[str, Any]] = []
        for path in TYPEPERF_COUNTERS:
            handle = ctypes.c_void_p()
            if pdh.PdhAddEnglishCounterW(query, ctypes.c_wchar_p(path), 0, ctypes.byref(handle)) != 0:
                pdh.PdhCloseQuery(query)
                return None
            counters.append((path, handle))
        return cls(pdh, query, counters)

    def read(self) -> dict[str, float] | None:
        """Every instance's value, keyed by its counter path; None on a failed collection."""
        import ctypes
        from ctypes import wintypes

        item_type = pdh_item_type()
        if self._pdh.PdhCollectQueryData(self._query) != 0:
            return None
        out: dict[str, float] = {}
        for path, handle in self._counters:
            done = False
            # The size probe and the fill are two calls: a process that
            # starts between them grows the array and the fill answers
            # MORE_DATA, so probe again rather than drop the collection.
            for _ in range(self._ATTEMPTS):
                size = wintypes.DWORD(0)
                count = wintypes.DWORD(0)
                status = self._pdh.PdhGetFormattedCounterArrayW(
                    handle, self._FMT_DOUBLE_NOCAP, ctypes.byref(size), ctypes.byref(count), None) & 0xFFFFFFFF
                if status == 0 and count.value == 0:
                    done = True
                    break
                if status != self._MORE_DATA:
                    return None
                buf = ctypes.create_string_buffer(size.value)
                status = self._pdh.PdhGetFormattedCounterArrayW(
                    handle, self._FMT_DOUBLE_NOCAP, ctypes.byref(size), ctypes.byref(count), buf) & 0xFFFFFFFF
                if status == self._MORE_DATA:
                    continue
                if status != 0:
                    return None
                items = ctypes.cast(buf, ctypes.POINTER(item_type))
                for i in range(count.value):
                    item = items[i]
                    if item.FmtValue.CStatus in (0, 1):  # PDH_CSTATUS_VALID_DATA / NEW_DATA
                        out[path.replace("(*)", f"({item.szName})")] = float(item.FmtValue.doubleValue)
                done = True
                break
            if not done:
                return None
        return out

    def close(self) -> None:
        if self._query is not None:
            self._pdh.PdhCloseQuery(self._query)
            self._query = None


class LineStream:
    """One long-lived process read line by line on a daemon thread, keeping the
    newest line `parse` accepts and when it came (`DEV#20`: `nvidia-smi
    --loop-ms` rather than a spawn per sample). A process that has exited is
    started again on the next `latest`. `spawn` and `clock` are injected in
    tests."""

    def __init__(self, argv: list[str], parse: Callable[[str], Any], *,
                 spawn: Callable[[list[str]], Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.argv = argv
        self.parse = parse
        self.clock = clock
        self._spawn = spawn or _spawn_lines
        self._lock = threading.Condition()
        self._value: Any = None
        self._at: float | None = None
        self._proc: Any = None
        self._thread: threading.Thread | None = None
        self.starts = 0

    def _start(self) -> None:
        # The pump can end while its process still runs (an undecodable
        # line); stop that one first, or it lives on with nobody reading it.
        old, self._proc = self._proc, None
        if old is not None:
            _stop(old)
        try:
            proc = self._spawn(self.argv)
        except OSError:
            return
        self._proc = proc
        self.starts += 1
        self._thread = threading.Thread(target=self._pump, args=(proc,), daemon=True,
                                        name=f"card_guard {self.argv[0]}")
        self._thread.start()

    def _pump(self, proc: Any) -> None:
        try:
            for line in proc.stdout:
                value = self.parse(line)
                if value is None:
                    continue
                with self._lock:
                    self._value, self._at = value, self.clock()
                    self._lock.notify_all()
        except (OSError, ValueError):
            pass
        with self._lock:
            self._lock.notify_all()

    def _alive(self) -> bool:
        return self._proc is not None and self._thread is not None and self._thread.is_alive()

    def latest(self, max_age: float, wait: float = 0.0) -> Any:
        """The newest value if it came within `max_age` seconds (by `clock`),
        else None. With `wait`, up to that many real seconds for a fresh value
        (the session's start)."""
        if not self._alive():
            self._start()
        deadline = time.monotonic() + wait
        with self._lock:
            while True:
                if self._at is not None and self.clock() - self._at <= max_age:
                    return self._value
                left = deadline - time.monotonic()
                if left <= 0 or not self._alive():
                    return None
                self._lock.wait(min(left, 0.1))

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        _stop(proc)
        if self._thread is not None:
            self._thread.join(timeout=5)


def _stop(proc: Any) -> None:
    try:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


class KillOnCloseJob:
    """A Windows job object that kills its processes when its last handle
    closes: at the guard's exit, however it ends (a forced Stop-Process runs
    no `finally`). Each stream's process joins the guard's one job, so a
    killed guard leaves no `nvidia-smi --loop-ms` behind. `open()` answers
    None off Windows or where the job cannot be made; the stream then runs
    unbound, and only `close()` stops it."""

    _KILL_ON_JOB_CLOSE = 0x2000
    _EXTENDED_LIMIT_INFORMATION = 9
    _SET_QUOTA_TERMINATE = 0x0100 | 0x0001

    def __init__(self, kernel32: Any, handle: Any) -> None:
        self._kernel32 = kernel32
        self.handle = handle

    @classmethod
    def open(cls) -> KillOnCloseJob | None:
        if sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", ctypes.c_uint64 * 6),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        except OSError:
            return None
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                     wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateJobObjectW(None, None)
        if not handle:
            return None
        info = Extended()
        info.BasicLimitInformation.LimitFlags = cls._KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(handle, cls._EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                                ctypes.sizeof(info)):
            kernel32.CloseHandle(handle)
            return None
        return cls(kernel32, handle)

    def assign(self, pid: int) -> bool:
        if self.handle is None:
            return False
        proc = self._kernel32.OpenProcess(self._SET_QUOTA_TERMINATE, False, pid)
        if not proc:
            return False
        try:
            return bool(self._kernel32.AssignProcessToJobObject(self.handle, proc))
        finally:
            self._kernel32.CloseHandle(proc)

    def close(self) -> None:
        handle, self.handle = self.handle, None
        if handle is not None:
            self._kernel32.CloseHandle(handle)


# The guard's one job, opened at the first stream and never closed by hand:
# the process's exit closes it, which is the point.
_JOB: KillOnCloseJob | None = None
_JOB_TRIED = False


def _guard_job() -> KillOnCloseJob | None:
    global _JOB, _JOB_TRIED
    if not _JOB_TRIED:
        _JOB_TRIED = True
        _JOB = KillOnCloseJob.open()
    return _JOB


def _spawn_lines(argv: list[str]) -> subprocess.Popen[str]:
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                            text=True, bufsize=1)
    job = _guard_job()
    if job is not None:
        job.assign(proc.pid)
    return proc


def nvidia_smi_stream(period: float, **kw: Any) -> LineStream:
    """GPU 0's `memory.used, memory.total` every `period`, the first GPU as before."""
    loop_ms = max(_MIN_LOOP_MS, round(period * 1000))
    return LineStream(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits",
                       "-i", "0", f"--loop-ms={loop_ms}"], parse_nvidia_smi, **kw)


# How much older than two periods a whole-card line may be and still count as
# read; a stream silent longer than that is an unread sample (`card_unread`).
_STALE_SLACK_S = 2.0
# How long the first sample waits for nvidia-smi's first line (the old spawn's
# timeout); and the shortest loop nvidia-smi is asked for.
_FIRST_READ_S = 15.0
_MIN_LOOP_MS = 100
