"""What every bundle layer shares: errors, progress, and reading a gallery database.

The error types, the progress callback type, the read chunk and worker-count
constants, safe basenames, and reading any gallery database (live or
unpacked from a bundle) read-only with its integrity and safety checks.
"""
from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

from .file_lock import safe_basename


class BundleError(ValueError):
    pass


class BrowseUnavailable(BundleError):
    """A fixed, user-facing refusal safe to display for a private bundle view."""


from ..error_text import sentence as sentence


class BundleChanged(BundleError):
    pass


_CHUNK = 1024 * 1024
# Decoding every tracked PNG dominates both directions; it runs on a small
# pool while the archive is read. Admission is bounded by the decoded size
# the PNG header announces, so a few huge images cannot multiply memory.
_WORKERS = max(1, min(8, (os.cpu_count() or 2) - 1))

Progress = Callable[[str, int, int], None]


def _quiet(phase: str, done: int, total: int) -> None:
    pass


def _basename(name: str) -> bool:
    return safe_basename(name)


# The original schema's required columns. Newer reproduction columns are read
# when present and become NULL when importing an older gallery.
_DB_REQUIRED = {
    "id", "filename", "prompt", "negative_prompt", "width", "height",
    "steps", "guidance_scale", "mu", "seed", "model_id", "duration_ms",
    "favorite", "created_at",
}

_SQLITE_MAX_LENGTH = 16 * 1024 * 1024
_SQLITE_PROGRESS_STEPS = 10_000
_SQLITE_MAX_PROGRESS_CALLS = 5_000


def _harden_connection(conn: sqlite3.Connection) -> None:
    """Restrict SQLite evaluation on untrusted gallery database inputs."""
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA query_only=ON")
    if hasattr(conn, "setlimit") and hasattr(sqlite3, "SQLITE_LIMIT_LENGTH"):
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _SQLITE_MAX_LENGTH)
    calls = 0

    def _progress() -> int:
        nonlocal calls
        calls += 1
        return 1 if calls > _SQLITE_MAX_PROGRESS_CALLS else 0

    conn.set_progress_handler(_progress, _SQLITE_PROGRESS_STEPS)


def _require_plain_table(conn: sqlite3.Connection, table: str, *, required: bool) -> bool:
    """Ensure `main.<table>` is a real table with no generated/hidden columns."""
    tables = {(row[0], row[1]): row[2] for row in conn.execute("PRAGMA table_list")}
    table_type = tables.get(("main", table))
    if table_type is None:
        if required:
            raise BundleError(f"the bundle has no usable AuraDream {table} table")
        return False
    if table_type != "table":
        raise BundleError(f"the bundle {table} entry is not a plain table")
    info = conn.execute(f'PRAGMA table_xinfo("{table}")').fetchall()
    if any(row[6] != 0 for row in info):
        raise BundleError(f"the bundle {table} table contains generated or hidden columns")
    return True


def _connect_read(path: Path):
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        conn.row_factory = sqlite3.Row
        _harden_connection(conn)
        return conn
    except BaseException:
        conn.close()
        raise


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(_connect_read(path)) as conn:
        return _image_rows(conn)


def _image_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    from .. import storage

    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BundleError("the gallery database failed its integrity check")
        _require_plain_table(conn, "images", required=True)
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(images)")}
        if _DB_REQUIRED - columns:
            raise BundleError("the bundle has no usable AuraDream images table")
        selected = [name for name in ("id", *storage._COLUMNS) if name in columns]
        column_sql = ", ".join(f'"{name}"' for name in selected)
        rows = [dict(r) for r in conn.execute(f"SELECT {column_sql} FROM images ORDER BY id")]
        for row in rows:
            if (not _basename(row["filename"]) or Path(row["filename"]).suffix.lower() != ".png"
                    or not isinstance(row["id"], int) or row["id"] <= 0):
                raise BundleError("the database contains an unsafe image filename or id")
        return rows
    except sqlite3.Error as exc:
        raise BundleError(f"cannot read the gallery database: {exc}") from exc


# A mask's name in a bundle and in `masks/`: its whole hash (`storage.mask_hash`).
MASK_HASH = re.compile(r"[0-9a-f]{64}")


def _mask_rows(path: Path) -> dict[str, dict[str, Any]]:
    """A gallery database's `masks` table by hash, read-only: empty for a
    database from before inpainting, which has none. A row that is not one
    this app writes - a hash of another shape, a size that is no size -
    refuses the whole database, as an unsafe filename does."""
    if not path.exists():
        return {}
    with closing(_connect_read(path)) as conn:
        return _read_masks(conn)


def _read_masks(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    try:
        if not _require_plain_table(conn, "masks", required=False):
            return {}
        found = {}
        for row in conn.execute("SELECT hash, width, height, created_at FROM masks"):
            if (not isinstance(row["hash"], str) or not MASK_HASH.fullmatch(row["hash"])
                    or any(type(row[key]) is not int or row[key] <= 0 for key in ("width", "height"))):
                raise BundleError("the database contains an invalid inpaint mask record")
            found[row["hash"]] = dict(row)
        return found
    except sqlite3.Error as exc:
        raise BundleError(f"cannot read the gallery database's masks: {exc}") from exc
