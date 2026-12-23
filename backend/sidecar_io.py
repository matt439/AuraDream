"""Reading and publishing the small JSON sidecars beside the gallery
database on Windows (GAL#28).

Each sidecar reads with a plain open and no lock and publishes with
`os.replace`. On Windows a handle opened without FILE_SHARE_DELETE (every
Python `open`) makes a replace onto that file fail, and an open that lands
while the replace runs fails too. The replace raises `PermissionError` with
a sharing violation (WinError 32) or access denied (WinError 5, the file
pending deletion); `open` goes through the C runtime, which reports the
same thing as EACCES with no `winerror`. The overlap lasts milliseconds, so
both sides retry for a bounded time before the caller's own refusal. Any
other error, and every error off Windows, is raised at once.
"""

from __future__ import annotations

import errno
import json
import os
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO, Never, Protocol, TypeVar

from . import gallery_lock

T = TypeVar("T")
ItemT = TypeVar("ItemT", bound="_Revisioned")
FieldsT = TypeVar("FieldsT")
UpdateT = TypeVar("UpdateT")


class _Revisioned(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def revision(self) -> int: ...

WINDOWS = os.name == "nt"
SHARING_WINERRORS = frozenset({5, 32})
# About half a second in all; a writer waits under its sidecar's reservation.
RETRY_DELAYS = (0.01, 0.02, 0.04, 0.08, 0.15, 0.2)


def transient(exc: BaseException) -> bool:
    """True for a Windows sharing violation that a moment's wait clears."""
    if not WINDOWS or not isinstance(exc, PermissionError):
        return False
    winerror = getattr(exc, "winerror", None)
    if winerror is None:
        return exc.errno == errno.EACCES
    return winerror in SHARING_WINERRORS


def reserved_read(path: Path, read: Callable[[Path], T]) -> T:
    """`read(path)` under this process's part of the sidecar's reservation,
    which a save holds across its replace: in one process a read never
    overlaps a save. It never takes or creates the lock file, so another
    process's save is ridden out by the retries below rather than waited
    for. A busy reservation raises `gallery_lock.GalleryBusy` for the
    caller's own words."""
    with gallery_lock.local(path, wait=gallery_lock.SESSION_WAIT):
        return read(path)


def open_read(path: Path) -> BinaryIO:
    """`path.open("rb")`, retried while another handle's replace holds it."""
    for delay in (*RETRY_DELAYS, None):
        try:
            return path.open("rb")
        except PermissionError as exc:
            if delay is None or not transient(exc):
                raise
            time.sleep(delay)
    raise AssertionError("unreachable")


def replace(source: Path, target: Path) -> None:
    """`os.replace(source, target)`, retried while a reader holds the target."""
    for delay in (*RETRY_DELAYS, None):
        try:
            os.replace(source, target)
            return
        except PermissionError as exc:
            if delay is None or not transient(exc):
                raise
            time.sleep(delay)


def unlink_missing(path: Path) -> None:
    """`path.unlink(missing_ok=True)`, retried while a Windows handle holds it."""
    for delay in (*RETRY_DELAYS, None):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError as exc:
            if delay is None or not transient(exc):
                raise
            time.sleep(delay)


def unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """`object_pairs_hook` that rejects duplicate JSON object keys."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_json_constant(_value: str) -> Never:
    """`parse_constant` hook rejecting NaN/Infinity tokens."""
    raise ValueError("nonfinite JSON constant")


def canonical_nonzero_uuid(value: object) -> str | None:
    """Return ``value`` iff it is a canonical lowercase nonzero UUID string."""
    if not isinstance(value, str) or len(value) != 36:
        return None
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return None
    if not parsed.int or str(parsed) != value:
        return None
    return value


def read_json(
    path: Path,
    *,
    max_bytes: int,
    parse: Callable[[bytes], object] | None = None,
    decode_utf8: bool = True,
) -> object:
    """Read a bounded JSON sidecar through `open_read`, rejecting duplicate keys."""
    with open_read(path) as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError("file is too large")
    if parse is not None:
        return parse(raw)
    source: str | bytes = raw.decode("utf-8") if decode_utf8 else raw
    return json.loads(source, object_pairs_hook=unique_json_object)


def write_bytes(
    path: Path,
    data: bytes,
    *,
    prefix: str,
    suffix: str = ".tmp",
    mkdir: bool = True,
    cleanup_note: str | None = None,
) -> None:
    """Atomically write ``data`` to ``path`` with fsync, retry and owned cleanup."""
    temporary: Path | None = None
    owned: tuple[int, int] | None = None
    body_error: BaseException | None = None
    try:
        if mkdir:
            path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=prefix,
            suffix=suffix, delete=False,
        ) as stream:
            temporary = Path(stream.name)
            opened = os.fstat(stream.fileno())
            owned = opened.st_dev, opened.st_ino
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        replace(temporary, path)
        temporary = None  # Ownership moved; never clean a recreated old name.
    except BaseException as exc:
        body_error = exc
        raise
    finally:
        if temporary is not None:
            try:
                value = temporary.lstat()
                if owned is not None and owned[1] and (value.st_dev, value.st_ino) == owned:
                    temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_exc:
                if cleanup_note is not None:
                    if body_error is not None:
                        body_error.add_note(f"{cleanup_note}: {cleanup_exc}")
                    else:
                        raise


def write_json(
    path: Path,
    payload: object,
    *,
    max_bytes: int,
    prefix: str,
    too_large: Callable[[], Exception],
) -> None:
    """Atomically write finite UTF-8 JSON with fsync, retry and temp cleanup."""
    data = (json.dumps(
        payload, ensure_ascii=False, indent=2, allow_nan=False,
    ) + "\n").encode("utf-8")
    if len(data) > max_bytes:
        raise too_large()
    write_bytes(path, data, prefix=prefix)


def change_collection(
    path: Path,
    values: FieldsT | UpdateT | None,
    *,
    item_id: str | None = None,
    revision: int | None = None,
    read_items: Callable[[Path], list[ItemT]],
    write_items: Callable[[Path, list[ItemT]], None],
    build_item: Callable[[FieldsT | UpdateT, str, int], ItemT],
    extract_revision: Callable[[FieldsT | UpdateT | None, int | None], int | None],
    max_items: int,
    on_busy: Callable[[], Exception],
    on_os_error: Callable[[], Exception],
    on_missing: Callable[[], Exception],
    on_stale: Callable[[], Exception],
    on_full: Callable[[], Exception],
    before_save: Callable[[list[ItemT], ItemT, int | None], None] | None = None,
    redact_cause: bool = False,
) -> list[ItemT]:
    """Create, update or delete a revisioned item under the sidecar's reservation."""
    try:
        with gallery_lock.hold(path, wait=gallery_lock.SESSION_WAIT):
            items = read_items(path)
            if item_id is None:
                assert values is not None
                candidate = build_item(values, uuid.uuid4().hex, 1)
                if before_save is not None:
                    before_save(items, candidate, None)
                if len(items) >= max_items:
                    raise on_full()
                items.append(candidate)
            else:
                at = next((index for index, item in enumerate(items) if item.id == item_id), None)
                if at is None:
                    raise on_missing()
                expected = extract_revision(values, revision)
                if items[at].revision != expected:
                    raise on_stale()
                if values is None:
                    del items[at]
                else:
                    candidate = build_item(values, item_id, items[at].revision + 1)
                    if before_save is not None:
                        before_save(items, candidate, at)
                    items[at] = candidate
            write_items(path, items)
            return items
    except gallery_lock.GalleryBusy as exc:
        if redact_cause:
            raise on_busy() from None
        raise on_busy() from exc
    except OSError as exc:
        if redact_cause:
            raise on_os_error() from None
        raise on_os_error() from exc
