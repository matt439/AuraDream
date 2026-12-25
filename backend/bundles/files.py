"""Listing and deleting saved gallery bundle archives (`GAL#26`).

Patchable hooks (`_directory`, `bundle_path`, `_is_link`, `_settings`) are read
from `backend.bundles` at call time so existing test patches continue to
intercept them.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from ..backups import receipts as backup_receipts
import backend.bundles.crypto as bundle_crypto
import backend.bundles.leases as bundle_leases
from .. import refusal_codes
from .common import BundleError, sentence

log = logging.getLogger(__name__)


def _bundles():
    from .. import bundles

    return bundles


_UNREADABLE_RECEIPTS = ("the automatic backup's receipts could not be read, so no saved bundle "
                        "is deleted by hand")
_MANAGED_COPY = "this is a copy the automatic backup keeps; its retention removes it, not a delete by hand"


def _delete_holds(directory: Path) -> tuple[frozenset[str], str | None]:
    """The names whose Delete the backup journal holds, or one reason for
    every name when the journal cannot be read (GAL#26)."""
    try:
        return backup_receipts.counted_archives(_bundles()._settings().db_path, directory), None
    except backup_receipts.ReceiptError:
        return frozenset(), _UNREADABLE_RECEIPTS


def list_bundles() -> list[dict[str, Any]]:
    """The saved bundles, each with `delete_hold`: why its Delete is refused
    (the automatic backup's journal counts it, or cannot be read), or None."""
    directory = _bundles()._directory()
    if not directory.exists():
        return []
    managed, unreadable = _delete_holds(directory)
    found = []
    for p in directory.iterdir():
        if p.suffix.lower() not in _bundles()._SUFFIXES or not p.is_file() or _bundles()._is_link(p):
            continue
        # Acquisition and release remain outside the availability catch: an
        # installed-mode/native failure must not silently hide an archive. A
        # transient LeaseBusy during concurrent delete or lock contention skips
        # that entry instead of turning the whole listing into HTTP 500.
        try:
            read_ctx = bundle_leases.reading(p)
        except bundle_leases.LeaseBusy:
            continue
        with read_ctx as read_owner:
            try:
                encrypted = bundle_crypto._is_encrypted(p, read_owner)
                info = p.stat()
            except OSError:
                continue
            hold = unreadable or (_MANAGED_COPY if p.name.casefold() in managed else None)
            found.append({"name": p.name, "bytes": info.st_size, "created_at": info.st_mtime,
                          "encrypted": encrypted, "delete_hold": sentence(hold) if hold else None})
    # Newest first by the file's last-modified time (an export's write; a
    # copied-in file usually keeps its source's), the name breaking a tie: a
    # renamed or copied-in archive's name says nothing about its age.
    return sorted(found, key=lambda b: (b["created_at"], b["name"]), reverse=True)


class ManagedBundle(BundleError):
    """A saved bundle the automatic backup's journal still counts."""


class CannotDelete(BundleError):
    """An unlink the operating system refuses for good (not a sharing hold)."""


_SHARING_VIOLATION = 32  # Windows' ERROR_SHARING_VIOLATION


def delete_saved_bundle(name: str) -> dict[str, Any]:
    """Remove one saved bundle the person chose and confirmed (GAL#26).

    Never automatic or bulk: one named file a press asked for. Refused, with
    `bundle_in_use`, while a download or an import reads it (the archive's
    exclusive lease, which waits for no reader) or while another process
    holds it open; with `bundle_gone` when it is not there. An archive the
    automatic backup's journal counts as a copy is refused: its retention
    owns it, and a copy gone by hand would still be counted as a backup.
    The caller refuses while a bundle operation holds the gallery.
    """
    path = _bundles().bundle_path(name)
    gone = refusal_codes.CodedLookupError(
        f"{name} is no longer among the saved bundles; nothing was deleted.", refusal_codes.BUNDLE_GONE)
    busy = refusal_codes.CodedError(
        f"{name} is in use by a reader; nothing was deleted. Close any open view or wait for the reader to finish.",
        refusal_codes.BUNDLE_IN_USE)
    if not path.is_file():
        raise gone
    managed, unreadable = _delete_holds(path.parent)
    if unreadable:
        raise ManagedBundle(f"{unreadable}; nothing was deleted")
    if path.name.casefold() in managed:
        raise ManagedBundle(f"{name} is a copy the automatic backup keeps; its retention removes it, "
                            "not a delete by hand. Nothing was deleted")
    try:
        lease = bundle_leases.downloads.exclusive(path)
    except bundle_leases.LeaseBusy:
        raise busy from None
    with lease:
        try:
            size = path.lstat().st_size
            if _bundles()._is_link(path) or not path.is_file():
                raise gone
            path.unlink()
        except FileNotFoundError:
            raise gone from None
        except PermissionError as exc:
            # Windows' sharing violation (winerror 32): another process (an
            # Explorer copy, another server) has the file open without
            # sharing its delete, which passes. Anything else - Linux never
            # refuses an unlink for an open file - is a permission that
            # waiting does not change, said in its own words.
            if getattr(exc, "winerror", None) == _SHARING_VIOLATION:
                raise busy from None
            raise CannotDelete(f"the server cannot delete {name} ({exc.strerror or 'permission denied'}); "
                               "nothing was deleted") from None
    log.info("deleted saved bundle %s (%d bytes)", path.name, size)
    return {"name": path.name, "bytes": size}
