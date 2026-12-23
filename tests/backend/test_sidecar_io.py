"""GAL#28: the sidecars' reads and atomic replaces ride out a Windows
sharing violation instead of refusing the read or the save."""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import pytest

from backend import gallery_lock, model_list, sidecar_io

ROOT = Path(__file__).resolve().parents[2]
SIDECARS = (
    "model_list", "snippets", "presets", "saved_searches",
    "startup_preferences", "tag_snapshot", "backups/settings", "backups/receipts",
)


def sharing_violation(winerror: int = 32) -> PermissionError:
    error = PermissionError(13, "The process cannot access the file")
    error.winerror = winerror  # type: ignore[misc]
    return error


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    """The retry is Windows behaviour; these tests claim it everywhere."""
    monkeypatch.setattr(sidecar_io, "WINDOWS", True)


@pytest.fixture
def no_sleep(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(sidecar_io.time, "sleep", slept.append)
    return slept


def open_refusal() -> PermissionError:
    """What `open` raises on Windows during a replace: EACCES, no winerror."""
    return PermissionError(13, "Permission denied")


@pytest.mark.parametrize("refusal", [open_refusal, sharing_violation])
def test_a_read_retries_a_sharing_violation(tmp_path, monkeypatch, no_sleep, refusal):
    path = tmp_path / "side.json"
    path.write_bytes(b"{}")
    original = Path.open
    failures = [refusal(), refusal()]

    def flaky(self, *args, **kwargs):
        if self == path and failures:
            raise failures.pop()
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", flaky)
    with sidecar_io.open_read(path) as stream:
        assert stream.read() == b"{}"
    assert len(no_sleep) == 2


def test_a_replace_retries_a_sharing_violation(tmp_path, monkeypatch, no_sleep):
    source, target = tmp_path / "new.tmp", tmp_path / "side.json"
    source.write_bytes(b"new")
    target.write_bytes(b"old")
    original = os.replace
    failures = [sharing_violation()]

    def flaky(src, dst):
        if failures:
            raise failures.pop()
        original(src, dst)

    monkeypatch.setattr(sidecar_io.os, "replace", flaky)
    sidecar_io.replace(source, target)
    assert target.read_bytes() == b"new" and not source.exists()
    assert len(no_sleep) == 1


def test_a_held_file_gives_up_after_a_bounded_wait(tmp_path, monkeypatch, no_sleep):
    def held(*_args):
        raise sharing_violation()

    monkeypatch.setattr(sidecar_io.os, "replace", held)
    with pytest.raises(PermissionError):
        sidecar_io.replace(tmp_path / "a", tmp_path / "b")
    assert no_sleep == list(sidecar_io.RETRY_DELAYS)
    assert sum(sidecar_io.RETRY_DELAYS) < 1


@pytest.mark.parametrize("error", [
    PermissionError("read-only"),  # no errno: a refusal a wait does not clear
    sharing_violation(winerror=13),
    OSError("disk"),
])
def test_other_errors_are_raised_at_once(tmp_path, monkeypatch, no_sleep, error):
    def refuse(*_args):
        raise error

    monkeypatch.setattr(sidecar_io.os, "replace", refuse)
    with pytest.raises(type(error)):
        sidecar_io.replace(tmp_path / "a", tmp_path / "b")
    assert no_sleep == []


def test_nothing_is_retried_off_windows(tmp_path, monkeypatch, no_sleep):
    monkeypatch.setattr(sidecar_io, "WINDOWS", False)

    def refuse(*_args):
        raise open_refusal()

    monkeypatch.setattr(sidecar_io.os, "replace", refuse)
    with pytest.raises(PermissionError):
        sidecar_io.replace(tmp_path / "a", tmp_path / "b")
    assert no_sleep == []


@pytest.mark.parametrize("module", SIDECARS)
def test_every_sidecar_reads_and_publishes_through_the_helper(module):
    source = (ROOT / "backend" / f"{module}.py").read_text(encoding="utf-8")
    assert "sidecar_io.open_read(" in source or "sidecar_io.read_json(" in source
    assert (
        "sidecar_io.replace(" in source
        or "sidecar_io.write_json(" in source
        or "sidecar_io.write_bytes(" in source
    )
    assert "sidecar_io.reserved_read(" in source
    assert not re.search(r"\bos\.replace\(", source), module
    assert not re.search(r"\.open\(\s*\"rb\"", source), module
    if module == "startup_preferences":
        assert "sidecar_io.unlink_missing(" in source


def test_read_json_enforces_bounds_and_rejects_duplicate_keys(tmp_path):
    path = tmp_path / "side.json"
    path.write_bytes(b'{"a": 1, "b": 2}')
    assert sidecar_io.read_json(path, max_bytes=64) == {"a": 1, "b": 2}
    with pytest.raises(ValueError, match="too large"):
        sidecar_io.read_json(path, max_bytes=4)
    path.write_bytes(b'{"a": 1, "a": 2}')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        sidecar_io.read_json(path, max_bytes=64)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_write_json_rejects_nonfinite_numbers(tmp_path, bad):
    path = tmp_path / "side.json"
    with pytest.raises(ValueError):
        sidecar_io.write_json(
            path, {"v": bad}, max_bytes=1024, prefix=".test.",
            too_large=lambda: ValueError("too large"),
        )
    assert not path.exists()


def test_unlink_missing_retries_sharing_violations_and_ignores_missing(tmp_path, monkeypatch, no_sleep):
    target = tmp_path / "gone.json"
    sidecar_io.unlink_missing(target)
    target.write_bytes(b"{}")
    calls = 0
    real_unlink = Path.unlink

    def flaky(self, missing_ok=False):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sharing_violation(winerror=32)
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", flaky)
    sidecar_io.unlink_missing(target)
    assert calls == 2 and not target.exists() and len(no_sleep) == 1


def test_write_bytes_and_canonical_nonzero_uuid(tmp_path):
    target = tmp_path / "nested" / "side.bin"
    sidecar_io.write_bytes(target, b"abc", prefix=".test.")
    assert target.read_bytes() == b"abc"
    assert not list(target.parent.glob(".test.*"))

    good = "12345678-1234-5678-abcd-567812345678"
    assert sidecar_io.canonical_nonzero_uuid(good) == good
    for bad in (
        "00000000-0000-0000-0000-000000000000",
        good.upper(),
        good.replace("-", ""),
        "not-a-uuid",
        None,
    ):
        assert sidecar_io.canonical_nonzero_uuid(bad) is None


def test_write_json_retries_replace_and_cleans_temp_on_failure(tmp_path, monkeypatch, no_sleep):
    path = tmp_path / "side.json"
    sidecar_io.write_json(
        path, {"a": 1}, max_bytes=1024, prefix=".test.",
        too_large=lambda: ValueError("too large"),
    )
    original = os.replace
    failures = [sharing_violation()]

    def flaky(src, dst):
        if failures:
            raise failures.pop()
        original(src, dst)

    monkeypatch.setattr(sidecar_io.os, "replace", flaky)
    sidecar_io.write_json(
        path, {"a": 2}, max_bytes=1024, prefix=".test.",
        too_large=lambda: ValueError("too large"),
    )
    assert sidecar_io.read_json(path, max_bytes=1024) == {"a": 2}
    assert len(no_sleep) == 1

    def refuse(*_args):
        raise PermissionError("denied")

    monkeypatch.setattr(sidecar_io.os, "replace", refuse)
    with pytest.raises(PermissionError):
        sidecar_io.write_json(
            path, {"a": 3}, max_bytes=1024, prefix=".test.",
            too_large=lambda: ValueError("too large"),
        )
    assert sidecar_io.read_json(path, max_bytes=1024) == {"a": 2}
    assert list(tmp_path.glob(".test.*.tmp")) == []


def test_a_read_waits_for_this_process_save_and_creates_no_file(tmp_path):
    database = tmp_path / "gallery.db"
    path = model_list.path_for(database)
    saving, done = threading.Event(), threading.Event()
    answers: list[object] = []

    def read():
        saving.wait(30)
        answers.append(model_list.read(database))
        done.set()

    reader = threading.Thread(target=read)
    reader.start()
    with gallery_lock.hold(path, create=False, wait=30):
        saving.set()
        assert not done.wait(0.3)  # held behind the save's reservation
    assert done.wait(30)
    reader.join(30)
    assert answers == [([], 0, False)]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ["startup_preferences", "tag_snapshot", "backup_settings", "backup_receipts"])
def test_sidecar_readers_wait_for_in_process_local_lock_without_creating_files(tmp_path, kind):
    from backend import startup_preferences, tag_snapshot
    from backend.backups import preferences as backup_preferences, receipts as backup_receipts, settings as backup_settings

    database = tmp_path / "gallery.db"
    if kind == "startup_preferences":
        sidecar = startup_preferences.path_for(database)
        reader_call = lambda: startup_preferences.load_result(database).preferences
        expected = None
    elif kind == "tag_snapshot":
        sidecar = tag_snapshot.path_for(database)
        reader_call = lambda: tag_snapshot.status(database).snapshot_date
        expected = None
    elif kind == "backup_settings":
        sidecar = backup_preferences.path_for(database)
        reader_call = lambda: backup_settings.load(database).revision
        expected = "missing"
    else:
        sidecar = backup_receipts.path_for(database)
        reader_call = lambda: backup_receipts.counted_archives(database, tmp_path)
        expected = frozenset()

    saving, done = threading.Event(), threading.Event()
    answers: list[object] = []

    def read():
        saving.wait(30)
        answers.append(reader_call())
        done.set()

    reader = threading.Thread(target=read)
    reader.start()
    with gallery_lock.local(sidecar, wait=30):
        saving.set()
        assert not done.wait(0.2)
    assert done.wait(30)
    reader.join(30)
    assert answers == [expected]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(os.name != "nt", reason="the sharing violation is Windows behaviour")
def test_a_list_write_and_a_read_overlapping_on_windows_both_succeed(tmp_path, monkeypatch):
    """Real list-write/read overlap, not a throughput target for a loaded runner.

    Pause each real replace while the writer owns its production reservation,
    then start a read. It must wait, and observe the complete new revision
    after publication. Every round changes the list, so each exercises fsync
    and replace; a fast no-op writer cannot satisfy this proof.
    """
    database = tmp_path / "gallery.db"
    model_list.change(database, "a/one", True)
    original_replace = sidecar_io.replace
    original_read = sidecar_io.reserved_read
    rounds = 24

    def overlap(index):
        saving, reading = threading.Event(), threading.Event()
        publish, read_done = threading.Event(), threading.Event()
        errors: list[BaseException] = []
        written: list[object] = []
        observed: list[object] = []
        listed = index % 2 == 0

        def held_replace(source, target):
            saving.set()
            assert publish.wait(30), "test did not release the real sidecar replace"
            original_replace(source, target)

        def entering_read(path, read):
            reading.set()
            return original_read(path, read)

        monkeypatch.setattr(sidecar_io, "replace", held_replace)
        monkeypatch.setattr(sidecar_io, "reserved_read", entering_read)

        def toggle():
            try:
                written.append(model_list.change(database, "a/two", listed))
            except BaseException as exc:  # noqa: BLE001 - the test reports them
                errors.append(exc)

        def read():
            try:
                observed.append(model_list.read(database))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                read_done.set()

        writer = threading.Thread(target=toggle, daemon=True)
        reader = threading.Thread(target=read, daemon=True)
        writer.start()
        reader_started = False
        try:
            assert saving.wait(30), "list write did not reach its real replace"
            reader.start()
            reader_started = True
            assert reading.wait(30), "read did not enter its production reservation"
            assert not read_done.wait(0.02), "read escaped the in-flight save's reservation"
        finally:
            publish.set()
            writer.join(30)
            if reader_started:
                reader.join(30)
        assert not writer.is_alive() and not reader.is_alive()
        assert errors == []
        expected = (["a/one", "a/two"] if listed else ["a/one"], index + 2, True)
        assert written == observed == [expected]

    for index in range(rounds):
        overlap(index)
    assert model_list.read(database) == (["a/one"], rounds + 1, True)
