"""Gallery bundle export and its read-ahead pipeline.

Patchable hooks (`_directory`, `bundle_path`, `_inventory`, `_check_space`,
`_verify_archive`, `_backup`, `_claim`, `_remove_file`, `_install`, `datetime`,
etc.) are read from `backend.bundles` at call time so existing test patches
continue to intercept them.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone
from pathlib import Path, PurePosixPath

from ..backups import receipts as backup_receipts
from . import capacity as bundle_capacity, crypto as bundle_crypto, images as bundle_images
from .. import gallery_lock, storage
from .archive import _DATABASE, _FORMAT, _MANIFEST, _READ_AHEAD_MAX
from .common import _CHUNK, _WORKERS, BundleChanged, BundleError, Progress, _mask_rows, _quiet
from ..controlnet_contract import ControlNetSpec
from ..metadata import detailer_from_json, edit_from_json


def _bundles():
    from .. import bundles

    return bundles


def _read_whole(path: Path) -> tuple[bytes, str] | None:
    with path.open("rb") as source:
        data = source.read(_READ_AHEAD_MAX + 1)
    if len(data) > _READ_AHEAD_MAX:
        return None
    return data, hashlib.sha256(data).hexdigest()


class _ReadAhead:
    """Reads export's source files, in order, a few ahead of the archive writer.

    Opening each file is most of the cost on Windows, where it waits for
    on-access scanning; the pool overlaps that and the SHA-256 with the
    writing. Each result is the file's bytes and digest, or None for one over
    `_READ_AHEAD_MAX`, which the writer streams itself.
    """

    def __init__(self, paths: list[Path]):
        self._paths = iter(paths)
        self._queue = collections.deque()
        self._executor = ThreadPoolExecutor(_WORKERS, thread_name_prefix="bundle-read")

    def next(self) -> tuple[bytes, str] | None:
        while len(self._queue) < 2 * _WORKERS and (path := next(self._paths, None)) is not None:
            self._queue.append(self._executor.submit(_read_whole, path))
        return self._queue.popleft().result()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)
        self._queue.clear()


def _unchanged(path: Path, saved: dict) -> bool:
    return path.stat().st_size == saved["size"] and _bundles()._hash(path) == saved["sha256"]


def _chosen(ids: list[int]) -> tuple[list[dict], list[tuple[str, Path]]]:
    """The rows of `ids` a bundle of a selection carries, and their files.

    Each row's PNG and its thumbnail where it has one (in thumbnails/, or an
    old one beside the PNG), and an inpaint's mask where its file is here;
    never an unindexed image or another row's. A chosen row whose PNG is
    missing refuses as the whole gallery's preview does; a row the selection
    leaves out does not stop it. A mask whose file is gone is not carried,
    and the import counts the row (`masks_missing`).
    """
    settings = _bundles()._settings()
    if settings.db_path.exists():
        storage.settle_partials()
    wanted = set(ids)
    rows = [row for row in _bundles()._rows(settings.db_path) if row["id"] in wanted]
    found = dict(_bundles()._inventory())
    files = []
    for row in rows:
        member = "images/" + row["filename"]
        if member not in found:
            raise _bundles().MissingImage(row, settings.outputs_dir)
        files.append((member, found[member]))
        stem = Path(row["filename"]).stem
        files += [(name, found[name]) for name in (f"images/thumbnails/{stem}.webp", f"images/{stem}.webp")
                  if name in found]
    mask_names = {row["mask"] for row in rows if row.get("mask")}
    for row in rows:
        stored = detailer_from_json(row.get("detailer"))
        if stored is not None:
            mask_names.update(stored.plan.masks)
    masks = sorted({f"masks/{digest}.png" for digest in mask_names} & set(found))
    files += [(name, found[name]) for name in masks]
    return rows, files


def _remove_run_recovery(snapshot: Path, *, compact: bool) -> None:
    """Remove local job definitions from an export's private database only.

    `_backup` is also used by import staging and replacement: stripping it
    there would discard this gallery's recovery state during an import.
    VACUUM removes freed cells, including prompts no exported image has.
    A chosen export already vacuums its restricted copy below.
    """
    conn = sqlite3.connect(snapshot)
    try:
        held = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'run_jobs'"
        ).fetchone()
        had_cells = held and conn.execute("SELECT 1 FROM run_jobs LIMIT 1").fetchone()
        conn.execute("DROP TABLE IF EXISTS run_jobs")
        conn.commit()
        if compact and had_cells:
            conn.execute("VACUUM")
    finally:
        conn.close()


def _restrict(snapshot: Path, keep: set[int]) -> None:
    """Leave only the chosen rows in export's private copy of the database.

    FTS5 keeps a deleted row's tokens in its segments until they merge and
    SQLite keeps freed pages, so the index is rebuilt and the copy vacuumed:
    a bundle of ten images given to someone carries no other prompt.
    """
    conn = sqlite3.connect(snapshot)
    try:
        conn.execute("CREATE TEMP TABLE chosen (id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO chosen VALUES (?)", [(i,) for i in keep])
        conn.execute("DELETE FROM images WHERE id NOT IN (SELECT id FROM chosen)")
        # And the masks no chosen row names: a mask is a picture painted over
        # an image the bundle need not hold.
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'masks'").fetchone():
            held = {row[0] for row in conn.execute("SELECT mask FROM images WHERE mask IS NOT NULL")}
            if "detailer" in {row[1] for row in conn.execute("PRAGMA table_info(images)")}:
                for row in conn.execute("SELECT detailer FROM images WHERE detailer IS NOT NULL"):
                    stored = detailer_from_json(row[0])
                    if stored is not None:
                        held.update(stored.plan.masks)
            conn.execute("CREATE TEMP TABLE kept_masks (hash TEXT PRIMARY KEY)")
            conn.executemany("INSERT INTO kept_masks VALUES (?)", [(digest,) for digest in held])
            conn.execute("DELETE FROM masks WHERE hash NOT IN (SELECT hash FROM kept_masks)")
        conn.execute("INSERT INTO images_fts(images_fts) VALUES('rebuild')")
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()


def _links_outside(rows: list[dict]) -> int:
    """References and refine sources naming an image the bundle does not hold.

    An import clears and counts each one (`unresolved_references`); export
    says so first, since a bundle of picked images leaves their sources out
    unless they were picked too.
    """
    held = {row["id"] for row in rows}
    return sum(source not in held for row in rows for _, source in bundle_images._image_links(row))


def _cyclic_proven_sources(rows: dict[int, dict]) -> set[int]:
    """Imported dependency cycles never become usable numeric links."""
    cyclic: set[int] = set()
    finished: set[int] = set()
    for image_id in rows:
        path: list[int] = []
        seen: set[int] = set()
        current: int | None = image_id
        while current is not None and current in rows and current not in finished:
            if current in seen:
                cyclic.update(path[path.index(current):])
                break
            seen.add(current)
            path.append(current)
            edit = edit_from_json(rows[current].get("edit"))
            condition = bundle_images._conditioning(rows[current])
            current = edit.source if edit is not None else condition.source if isinstance(condition, ControlNetSpec) else None
        finished.update(path)
    return cyclic


def export_bundle(expected: int | None = None, password: str | None = None, progress: Progress = _quiet, *,
                  keep_gallery: bool = False, ids: list[int] | None = None,
                  managed: backup_receipts.ManagedIdentity | None = None) -> dict:
    """Write and verify a bundle; then, unless `keep_gallery`, clear the gallery.

    `expected` is the record count typed into the dialog, held to the
    gallery only when it is to be cleared. A backup (`keep_gallery`) keeps
    the one verifying read-back and skips only the second inventory and the
    cleanup. `ids` bundles just those rows, with their PNGs and thumbnails,
    and is always a backup: a part of the gallery is never cleared.
    """
    if ids is not None and not keep_gallery:
        raise BundleError("only a bundle of the whole gallery can clear it; a selection is backed up and kept")
    if managed is not None:
        if not keep_gallery or ids is not None:
            raise BundleError("managed exports must keep the whole gallery")
        if not isinstance(managed, backup_receipts.ManagedIdentity):
            raise BundleError("invalid managed export identity")
        managed = backup_receipts.read_marker(managed.marker())
    settings = _bundles()._settings()
    with gallery_lock.hold(settings.db_path):
        chosen: list[dict] = []
        if ids is None:
            before = _bundles().preview()  # which settles stale partials first
            if not keep_gallery and before["records"] != expected:
                raise BundleChanged("the gallery changed; review its new count before creating a bundle")
            files = _bundles()._inventory()
        else:
            chosen, files = _chosen(ids)
            if not chosen:
                raise BundleError("none of the chosen images is in the gallery any more; nothing was archived")
            before = {"images": len(chosen), "binned": sum(bool(r.get("binned_at")) for r in chosen)}
        directory = _bundles()._directory()
        directory.mkdir(parents=True, exist_ok=True)
        # The archive holds every file whole, and the snapshot is a full copy
        # of the database - its write-ahead log folded in. Removing retained
        # cells or an unchosen selection needs VACUUM's second copy: refuse
        # here rather than fill the disk partway through.
        wal = settings.db_path.with_name(settings.db_path.name + "-wal")
        database = sum(p.stat().st_size for p in (settings.db_path, wal) if p.exists())
        with storage._session() as conn:
            retained_cells = conn.execute("SELECT 1 FROM run_jobs LIMIT 1").fetchone() is not None
        if managed is None:
            _bundles()._check_space([(directory, database + sum(p.stat().st_size for _, p in files), "write the bundle"),
                          (settings.db_path.parent, database * (2 if ids is not None or retained_cells else 1),
                           "copy the gallery database for the bundle")])
        else:
            # Early DB+WAL heuristic only. A VACUUM can need two additional
            # copies while the snapshot already exists; reserve three here.
            # Final archive sizing below uses the actual compacted snapshot.
            _bundles()._check_space([(directory, database + sum(p.stat().st_size for _, p in files), "write the bundle"),
                          (settings.db_path.parent, database * (3 if retained_cells else 1),
                           "copy the gallery database for the managed bundle"),
                          (settings.db_path.parent, bundle_capacity.JOURNAL_TEMP_BYTES,
                           "record the managed bundle receipt")])
        # The name is for the person saving it, on their own machine: local
        # wall-clock time. Nothing reads a time back out of the name.
        name = f"auradream-{_bundles().datetime.now().astimezone():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}"
        name += bundle_crypto.SUFFIX if password else ".zip"
        final = _bundles().bundle_path(name)
        partial = final.with_name(final.name + ".part")
        with tempfile.TemporaryDirectory(prefix=".bundle-", dir=settings.db_path.parent) as work:
            work = Path(work)
            snapshot = work / _DATABASE
            _bundles()._backup(settings.db_path, snapshot)
            _remove_run_recovery(snapshot, compact=ids is None)
            if ids is not None:
                _restrict(snapshot, {row["id"] for row in chosen})
            rows = _bundles()._rows(snapshot)
            if ids is not None and rows != chosen:
                raise BundleChanged("the gallery changed while its bundle was prepared; try again")
            version = 1
            if any(bundle_images._conditioning(row) is not None for row in rows):
                version = 4
            elif any(bundle_images._tiled_refine(row) is not None for row in rows):
                version = 3
            elif any(bundle_images._edit(row) is not None for row in rows):
                version = 2
            manifest = {"format": _FORMAT, "version": version, "records": len(rows), "files": {}}
            if managed is not None:
                manifest[backup_receipts.MARKER] = managed.marker()
            members = [(_DATABASE, snapshot), *files]
            if managed is not None:
                try:
                    capacity = bundle_capacity.managed_capacity(
                        [(member, path.stat().st_size) for member, path in members], manifest,
                        manifest_name=_MANIFEST, encrypted=bool(password),
                    )
                except (ValueError, TypeError, OverflowError) as exc:
                    raise BundleError("the managed bundle capacity could not be estimated") from exc
                # Snapshot/VACUUM space is already consumed. Check remaining
                # archive + full atomic journal temporary per actual volume;
                # encryption is streamed, never another plaintext copy.
                _bundles()._check_space([(directory, capacity.archive_bytes, "write the managed bundle"),
                              (settings.db_path.parent, capacity.receipt_bytes,
                               "record the managed bundle receipt")])
            proof: backup_receipts.DigestWriter | None = None
            written: backup_receipts.FileStamp | None = None
            owned: tuple[int, int] | None = None
            cipher: bundle_crypto.EncryptingWriter | None = None
            write_failure: BaseException | None = None
            try:
                with partial.open("xb") as stream:
                    if managed is not None:
                        opened = os.fstat(stream.fileno())
                        owned = (opened.st_dev, opened.st_ino)
                    # A password streams the ZIP through the cipher; no
                    # plaintext copy of the archive is ever written.
                    proof = backup_receipts.DigestWriter(stream) if managed is not None else None
                    outer = proof if proof is not None else stream
                    cipher = bundle_crypto.EncryptingWriter(outer, password) if password else None
                    sink = cipher if cipher is not None else outer
                    with (zipfile.ZipFile(sink, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive,
                          _ReadAhead([path for _, path in members]) as ahead):
                        for done, (member, path) in enumerate(members, 1):
                            read = ahead.next()
                            with archive.open(member, "w", force_zip64=True) as dest:
                                if read is not None:
                                    data, sha256 = read
                                    dest.write(data)
                                    entry = {"size": len(data), "sha256": sha256}
                                else:
                                    digest = hashlib.sha256()
                                    size = 0
                                    with path.open("rb") as source:
                                        while chunk := source.read(_CHUNK):
                                            digest.update(chunk)
                                            size += len(chunk)
                                            dest.write(chunk)
                                    entry = {"size": size, "sha256": digest.hexdigest()}
                            # The manifest describes the very bytes written.
                            manifest["files"][member] = entry
                            read = data = None
                            progress("writing", done, len(members))
                        archive.writestr(_MANIFEST, json.dumps(manifest, ensure_ascii=True))
                    if cipher is not None:
                        cipher.finish()
                    stream.flush()
                    os.fsync(stream.fileno())
                if managed is not None:
                    # Windows finalizes write timestamps when its last writable
                    # handle closes; snapshot after close, before read-back.
                    written = backup_receipts.FileStamp.of(partial.lstat())
                    if (written.device, written.inode) != owned:
                        raise BundleError("the managed archive changed after writing")
                # The one read-back checks every member (and, with a password,
                # every chunk's tag) and decodes the archived originals from
                # the bytes it read, so a damaged tracked PNG can never be
                # cleared into an unusable import.
                _bundles()._verify_archive(partial, password=password, rows=rows, progress=progress,
                                derived=cipher.derived if cipher is not None else None, masks=_mask_rows(snapshot),
                                managed=managed)
                if managed is None:
                    partial.rename(final)
                else:
                    if backup_receipts.FileStamp.of(partial.lstat()) != written:
                        raise BundleError("the managed archive changed during verification")
                    # Unlike replace/rename on POSIX, claim never overwrites an
                    # existing archive. Both paths remain in the same directory.
                    _bundles()._claim(partial, final)
                    _bundles()._remove_owned_partial(partial, owned)
            except BaseException as error:
                write_failure = error
                if managed is None:
                    partial.unlink(missing_ok=True)
                else:
                    _bundles()._remove_owned_partial(partial, owned)
                raise
            finally:
                if cipher is not None:
                    try:
                        cipher.close()
                    except BaseException:
                        if write_failure is None:
                            raise
                        write_failure.add_note("Closing the encrypted writer also failed; its terminal crypto references were released.")

            result = {
                "name": name, "path": str(final), "images": before["images"],
                "records": len(rows), "binned": before["binned"], "bytes": final.stat().st_size,
                "cleared": False, "retained": [], "deleted_ids": [], "kept": keep_gallery,
                # Chosen ids that had gone by the time the gallery was reserved.
                "left_out": sorted(set(ids) - {row["id"] for row in rows}) if ids is not None else [],
                "links_outside": _links_outside(rows),
                "masks": sum(member.startswith("masks/") for member, _ in files),
            }
            if keep_gallery:
                if managed is not None:
                    result["managed"] = False
                    try:
                        assert proof is not None
                        stamp = backup_receipts.FileStamp.of(final.lstat())
                        if (written is None or stamp.size != proof.count
                                or (stamp.device, stamp.inode, stamp.modified_ns) !=
                                (written.device, written.inode, written.modified_ns)):
                            raise backup_receipts.ReceiptError("published archive size changed")
                        receipt = backup_receipts.Receipt(
                            managed, str(directory.resolve()), name, proof.sha256, stamp,
                            _bundles().datetime.now(timezone.utc), "encrypted" if password else "unencrypted",
                            len(rows), before["images"],
                        )
                        backup_receipts.append(settings.db_path, receipt)
                        result["managed"] = True
                    except (OSError, ValueError, TypeError):
                        # Publication already succeeded. Never remove the copy
                        # or advance ownership on an uncertain journal update:
                        # `managed` stays False, which the coordinator records.
                        pass
                # A backup ends at the verified read-back: nothing is cleared,
                # so there is nothing for the second inventory to protect.
                return result
            try:
                current_files = _bundles()._inventory()
                if ({name for name, _ in current_files} != {name for name, _ in files}
                        or _bundles()._rows(settings.db_path) != rows):
                    raise BundleError("the gallery changed outside the app while its bundle was written; nothing was cleared")
                progress("checking", 0, len(current_files))
                with ThreadPoolExecutor(_WORKERS, thread_name_prefix="bundle-hash") as pool:
                    same = list(pool.map(lambda item: _unchanged(item[1], manifest["files"][item[0]]), current_files))
                for (_, source), unchanged in zip(current_files, same):
                    if not unchanged:
                        raise BundleError(f"{source.name} changed while its bundle was written; nothing was cleared")
                progress("clearing", 0, len(files))
                with storage._session() as conn:
                    # The write lock first: a database another program holds
                    # refuses here, before any file is removed. Rows are
                    # deleted only for files that really went, and reported
                    # only once that commits; a crash in between leaves rows
                    # whose files a re-import of this bundle restores.
                    conn.execute("BEGIN IMMEDIATE")
                    for _, source in files:
                        try:
                            _bundles()._remove_file(source)
                        except OSError:
                            result["retained"].append(str(source.resolve()))
                    remaining = {p.name for member, p in files
                                 if member.startswith("images/") and p.suffix.lower() == ".png" and p.exists()}
                    deleted = [r["id"] for r in rows if r["filename"] not in remaining]
                    conn.executemany("DELETE FROM images WHERE id = ?", [(i,) for i in deleted])
                    # A mask's row goes with its file, as an image's does.
                    conn.executemany("DELETE FROM masks WHERE hash = ?", [
                        (PurePosixPath(member).stem,) for member, p in files
                        if member.startswith("masks/") and not p.exists()
                    ])
                    if not result["retained"]:
                        # A successful bundle-and-clear ends every retained
                        # run, including jobs that never wrote an image.
                        conn.execute("DELETE FROM run_jobs")
                # The surviving rows remain accurate even if Windows refuses
                # the subsequent replacement of the original database file.
                result["deleted_ids"] = deleted
                replacement = work / "empty.sqlite3"
                _bundles()._backup(settings.db_path, replacement)
                conn = sqlite3.connect(replacement)
                try:
                    conn.execute("VACUUM")
                finally:
                    conn.close()
                _bundles()._replace_database(replacement)
                result["cleared"] = not result["retained"]
            except Exception as exc:
                result["cleanup_error"] = str(exc)
                # The archive is already durable: always return its location,
                # even when external edits or a filesystem error prevent cleanup.
                try:
                    survivors = _bundles()._inventory()
                except Exception:
                    survivors = files
                result["retained"] = list(dict.fromkeys([
                    *result["retained"], *(str(p.resolve()) for _, p in survivors if p.exists()),
                    str(settings.db_path.resolve()),
                ]))
            return result
