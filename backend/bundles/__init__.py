"""Verified, portable gallery archives and staged, non-destructive imports."""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import sqlite3
import struct
import tempfile
import time
import zipfile
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from PIL import Image

from . import crypto as bundle_crypto, images as bundle_images, leases as bundle_leases
from .. import deleted_files, gallery_lock, png_settings, storage
from .. import mask_crop as mask_crop_rule
from .archive import ArchiveSelection, _DATABASE, _check_space, _verify_archive  # noqa: F401
from .common import _CHUNK, MASK_HASH, BundleChanged, BundleError, Progress, _basename, _connect_read, _mask_rows, _quiet, _rows  # noqa: F401
from .files import CannotDelete, ManagedBundle, delete_saved_bundle, list_bundles  # noqa: F401
from .recovery import _embedded_member, _mask_crop, _rebuilt_member, _recovered_outpaint
from .images import _critical_digest, _inspect_source, _metadata, _references, _rewrite_all, _validate_row
from ..metadata import require_header_metadata
from ..instruction_edit import StoredInstructionEdit, edit_key
from ..detailer import StoredDetailer, iter_rebuilt_masks, stored_json as detailer_json
from ..metadata import detailer_from_json, edit_from_json, tiled_refine_from_json
from ..controlnet_contract import ControlNetSpec
from ..spatial_conditioning import conditioning_json
from ..tiled_refine_contract import tiled_refine_key

_SUFFIXES = (".zip", bundle_crypto.SUFFIX)


def _settings():
    return storage.settings


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _directory() -> Path:
    return storage.bundle_directory()


def bundle_path(name: str) -> Path:
    if not _basename(name) or Path(name).suffix.lower() not in _SUFFIXES:
        raise BundleError(f"choose a bundle filename ending in .zip or {bundle_crypto.SUFFIX}")
    path = _directory() / name
    if _is_link(path):
        raise BundleError("a bundle must be a regular file")
    return path





class MissingImage(BundleError):
    """A gallery row whose PNG is not on disk, which no bundle can carry.

    Named by its id, which the gallery's `id:` search finds (a filename is
    no search key), with the two ways out: the file back, or the row gone -
    and only Delete permanently removes a row, from the recycle bin. Its
    thumbnail can outlive the PNG, so the card looks whole. `image_id` and
    `binned` travel in the 422 beside `detail` (main's handler), for the
    dialog's Show it.
    """

    def __init__(self, row: dict, outputs: Path):
        self.image_id = row["id"]
        self.binned = bool(row.get("binned_at"))
        way = ("delete it permanently from the recycle bin" if self.binned
               else "move it to the recycle bin and delete it permanently there")
        super().__init__(
            f"image #{self.image_id} ({row['filename']}) has no file in {outputs}; {way}, "
            "or put the file back; nothing was archived"
        )


def _partial_refusal(path: Path) -> str:
    """Why a `.part` beside the images stops a bundle, and what to do.

    `storage.settle_partials` has run first, so one still here is an encode
    in flight or one it could not move: a stale one is finished (a committed
    image's) or discarded an hour after it was written, and only a file
    another program holds open outlives that.
    """
    try:
        settled = path.stat().st_mtime < time.time() - storage.PARTIAL_SETTLE_SECONDS
    except OSError:
        settled = False
    if settled:
        return (f"The interrupted image write {path.name} in {path.parent} could not be "
                "finished or removed; close any program that has it open and try again")
    return (f"The image write {path.name} in {path.parent} is still in progress; try again when "
            "the render finishes (one a crash left behind is settled an hour after it began)")


log = logging.getLogger(__name__)


def _carried_mask(path: Path) -> bool:
    """Whether a file in the masks directory is a mask a bundle can carry:
    named by all 64 lowercase digits of its hash, `.png`, and a whole `L`
    PNG whose levels hash to that name - what the verifying read-back
    (`bundles.archive._verify_archive`) accepts. Anything else there - a
    user's own `scarf-mask.png`, a sync tool's `<hash> (1).png`, a file cut
    short or edited - no row can be using as the mask it names, and is left
    where it is, as `reindex` leaves it, rather than failing the export
    after the whole archive is written."""
    if path.suffix != ".png" or MASK_HASH.fullmatch(path.stem) is None:
        return False
    return storage._whole_mask(path, path.stem)


def _inventory(skipped: list[str] | None = None) -> list[tuple[str, Path]]:
    """Every file a whole-gallery bundle carries, as (member, path). A file
    in the masks directory that is no carried mask (`_carried_mask`) is left
    out and its name added to `skipped`, where a list is given. A deleted
    image's file that was held open is removed first, once released, and
    left out while it is still held (`deleted_files`), so no bundle carries
    an image the user deleted and two inventories of one operation agree."""
    deleted_files.sweep()
    held = set(deleted_files.pending())
    outputs = _settings().outputs_dir
    found = []
    for directory, prefix, suffixes in (
        (outputs, "images/", {".png", ".webp"}),
        (outputs / "thumbnails", "images/thumbnails/", {".webp"}),
        # The inpaint masks, under their own prefix: not gallery images, and
        # named by their hash, which a merge never renumbers.
        (outputs / storage.MASKS_DIR, "masks/", {".png"}),
    ):
        if not directory.exists():
            continue
        if _is_link(directory):
            raise BundleError("image directories must not be symbolic links during a bundle operation")
        for path in sorted(directory.iterdir()):
            if path.name.lower().endswith(".part"):
                raise BundleError(_partial_refusal(path))
            if path.suffix.lower() not in suffixes:
                continue
            if path in held:
                continue
            if _is_link(path) or not path.is_file() or not _basename(path.name):
                raise BundleError(f"unsafe image file: {path.name}")
            if prefix == "masks/" and not _carried_mask(path):
                log.warning("bundle: leaving out %s, which is no stored mask", path)
                if skipped is not None:
                    skipped.append(path.name)
                continue
            found.append((prefix + path.name, path))
    names = [name.casefold() for name, _ in found]
    if len(set(names)) != len(names):
        raise BundleError("image filenames differ only by letter case")
    return found


def preview() -> dict:
    settings = _settings()
    with gallery_lock.hold(settings.db_path, create=False):
        # A stale partial refused every count until something swept it, and
        # nothing in the page could: a killed save's committed image is
        # finished here, debris discarded, and only a write in flight remains.
        if settings.db_path.exists():
            storage.settle_partials()
        rows = _rows(settings.db_path)
        skipped: list[str] = []
        files = _inventory(skipped)
        names = {name for name, _ in files}
        for row in rows:
            if "images/" + row["filename"] not in names:
                raise MissingImage(row, settings.outputs_dir)
        return {
            # Every row, the recycle bin's included, which the export carries
            # and clears with the rest; `binned` says how many of them are.
            "records": len(rows),
            "binned": sum(bool(r.get("binned_at")) for r in rows),
            # The live starred images, every checkpoint's: what a bundle of
            # the starred takes (`submission.resolve_selection`'s filter).
            "starred": sum(bool(r["favorite"]) and not r.get("binned_at") for r in rows),
            "images": sum(name.startswith("images/") and p.suffix.lower() == ".png" for name, p in files),
            "thumbnails": sum(p.suffix.lower() == ".webp" for _, p in files),
            "masks": sum(name.startswith("masks/") for name, _ in files),
            # Files in the masks directory that are no stored mask, which the
            # bundle leaves where they are (`_carried_mask`).
            "masks_left_out": sorted(skipped),
            "bytes": sum(p.stat().st_size for _, p in files)
                + (settings.db_path.stat().st_size if settings.db_path.exists() else 0),
        }


def _backup(source: Path, target: Path) -> None:
    dest = sqlite3.connect(target)
    try:
        if source.exists():
            origin = _connect_read(source)
            try:
                origin.backup(dest)
            finally:
                origin.close()
        else:
            dest.executescript(storage._SCHEMA)
        dest.execute("PRAGMA journal_mode=DELETE")
        dest.commit()
    finally:
        dest.close()
    _rows(target)


def _merge_masks(conn: sqlite3.Connection, bundle: dict[str, dict], members: dict[str, tuple[int, int]]) -> set[str]:
    """Merge a bundle's inpaint masks into the staged database, by hash, and
    answer every mask hash this gallery holds once the import lands.

    `bundle` is its `masks` table, `members` the size each `masks/` member
    decoded at (`_inspect_mask` held it to its name and its row). A mask is
    content-addressed, so a row this gallery has already is the same mask -
    unless it records another size, which a hash that covers the size never
    can, and is refused. Only a mask whose file the bundle carries gains a
    row; a bundle row without one would name a file nobody has. A member
    with no row of its own is given one from its pixels, as
    `storage.store_mask` gives a lost row back.
    """
    conn.execute(storage._MASKS_SCHEMA)
    here = {row["hash"]: (row["width"], row["height"])
            for row in conn.execute("SELECT hash, width, height FROM masks")}
    for digest, row in bundle.items():
        if digest in here and here[digest] != (row["width"], row["height"]):
            raise BundleError(f"inpaint mask {digest[:16]} has another size in this gallery")
    now = datetime.now(timezone.utc).isoformat()
    for digest, size in members.items():
        if digest in here:
            if here[digest] != tuple(size):
                raise BundleError(f"inpaint mask {digest[:16]} has another size in this gallery")
            continue
        created = bundle.get(digest, {}).get("created_at")
        conn.execute("INSERT INTO masks (hash, width, height, created_at) VALUES (?, ?, ?, ?)",
                     (digest, size[0], size[1], created if isinstance(created, str) else now))
    directory = _settings().outputs_dir / storage.MASKS_DIR
    return {digest for digest in here if (directory / f"{digest}.png").is_file()} | set(members)


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _checkpoint() -> None:
    path = _settings().db_path
    if not path.exists():
        return
    conn = sqlite3.connect(path)
    try:
        result = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if result and result[0]:
            raise BundleError("another program has the gallery database open; close it and try again")
    finally:
        conn.close()


def _replace_database(staged: Path) -> None:
    path = _settings().db_path
    _checkpoint()
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    staged.replace(path)


def _remove_file(path: Path) -> None:
    path.unlink()



def _claim(source: Path, target: Path) -> None:
    if os.name == "nt":
        os.rename(source, target)  # refuses an existing target on Windows
    else:
        os.link(source, target)  # rename would replace one on POSIX


def _remove_owned_partial(path: Path, owned: tuple[int, int] | None) -> None:
    """A claimed name may already have been reused by an unrelated writer."""
    if owned is None:
        return
    try:
        current = path.lstat()
        if (current.st_dev, current.st_ino) == owned:
            path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass


def _install(source: Path, target: Path, installed: list[Path]) -> None:
    """Move a synced staged file into place, never replacing an existing file."""
    try:
        _claim(source, target)
        installed.append(target)
        return
    except FileExistsError:
        raise
    except OSError:
        pass  # another volume, or no hard links: copy instead
    # The copy is written as a `.part` beside its target and only then takes
    # the final name, so a crash mid-copy leaves a partial the sweeps know,
    # never a truncated image that every later import calls a conflict.
    partial = target.with_name(target.name + ".part")
    try:
        with partial.open("xb") as dest:
            with source.open("rb") as src:
                shutil.copyfileobj(src, dest, _CHUNK)
            dest.flush()
            os.fsync(dest.fileno())
        try:
            _claim(partial, target)
        except FileExistsError:
            raise
        except OSError:
            # No hard links either: claim the name exclusively, then swap
            # the complete copy over that empty claim of our own.
            os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
            installed.append(target)
            os.replace(partial, target)
            return
        installed.append(target)
    finally:
        partial.unlink(missing_ok=True)


def _proven_source_ids(row: dict) -> list[int]:
    """All numeric provenance links carried by a bundle row."""
    sources: list[int] = []
    detail = detailer_from_json(row.get("detailer"))
    if detail is not None and detail.plan.source_id is not None:
        sources.append(detail.plan.source_id)
    edit = edit_from_json(row.get("edit"))
    if edit is not None and edit.source is not None:
        sources.append(edit.source)
    tiled = tiled_refine_from_json(row.get("tiled_refine"))
    if tiled is not None and tiled.source is not None:
        sources.append(tiled.source)
    condition = bundle_images._conditioning(row)
    if isinstance(condition, ControlNetSpec) and condition.source is not None:
        sources.append(condition.source)
    return sources


def _cyclic_proven_sources(rows: dict[int, dict]) -> set[int]:
    """Imported dependency cycles never become usable numeric links."""
    cyclic: set[int] = set()
    finished: set[int] = set()
    for start in rows:
        if start in finished:
            continue
        path: list[int] = []
        on_path: dict[int, int] = {}
        stack: list[tuple[int, list[int], int]] = [(start, _proven_source_ids(rows[start]), 0)]
        on_path[start] = 0
        path.append(start)
        while stack:
            node, neighbors, idx = stack[-1]
            if idx < len(neighbors):
                stack[-1] = (node, neighbors, idx + 1)
                nxt = neighbors[idx]
                if nxt not in rows or nxt in finished:
                    continue
                if nxt in on_path:
                    cyclic.update(path[on_path[nxt]:])
                else:
                    on_path[nxt] = len(path)
                    path.append(nxt)
                    stack.append((nxt, _proven_source_ids(rows[nxt]), 0))
            else:
                stack.pop()
                path.pop()
                on_path.pop(node, None)
                finished.add(node)
    return cyclic


from .export import export_bundle  # noqa: E402, F401


def import_bundle(path: Path, password: str | None = None, progress: Progress = _quiet) -> dict:
    """Consume a published archive under one lease through staging and merge."""
    return _import_bundle(path, password, progress, lambda: bundle_leases.reading(path))


def _import_uploaded_bundle(path: Path, password: str | None = None, progress: Progress = _quiet) -> dict:
    """Only the API worker's owned unpublished upload; never infer by suffix."""
    return _import_bundle(path, password, progress, nullcontext)


def restore_selection(path: Path, archive: zipfile.ZipFile, selection: ArchiveSelection, progress: Progress) -> dict:
    """Merge selected members from a browse worker's pinned source reader."""
    return _import_bundle(path, None, progress, nullcontext, opened=archive, selection=selection)


def _restore_receipt(image_id: int, mapping: dict[int, int], original: dict, by_id: dict[int, dict],
                     carried: set[str], mask_file: Callable[[str], Path]) -> dict:
    local_id = mapping[image_id]
    record = by_id[local_id]
    expected_links = [(role, mapping.get(source) if source is not None else None)
                      for role, source in bundle_images._image_links(original)]
    expected_masks = bundle_images._mask_hashes(original)
    available = (
        expected_links == bundle_images._image_links(record)
        and all(source is not None and not by_id[source].get("binned_at") for _, source in expected_links)
        and expected_masks <= carried and expected_masks <= bundle_images._mask_hashes(record)
    )
    if available:
        for digest in expected_masks:
            path = mask_file(f"{digest}.png")
            if not path.is_file():
                continue  # The verified or rebuilt mask will be installed.
            mask = storage.open_mask(path, digest)
            if mask is None:
                available = False
                break
            mask.close()
    return {"image_id": local_id, "image_binned": bool(record.get("binned_at")), "replay_unavailable": not available}


def _import_bundle(path: Path, password: str | None, progress: Progress,
                   read_scope: Callable[[], AbstractContextManager[bundle_leases.ArchiveRead | None]], *,
                   opened: zipfile.ZipFile | None = None, selection: ArchiveSelection | None = None) -> dict:
    settings = _settings()
    # Every path reserves the destination first. Only published inputs acquire
    # a source reader; private uploads have no shared archive to protect.
    with gallery_lock.hold(settings.db_path), read_scope() as read_owner:
        storage.settle_partials()
        _inventory()  # A partial write or linked destination is not an import target.
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Members unpack on the images' volume, so installing one is a rename
        # there; the merged database is built beside the one it replaces.
        with (tempfile.TemporaryDirectory(prefix=".bundle-import-", dir=storage.bundle_staging_dir()) as work,
              tempfile.TemporaryDirectory(prefix=".bundle-merge-", dir=settings.db_path.parent) as merging):
            work = Path(work)
            current = _rows(settings.db_path)
            existing = {r["filename"].casefold(): r for r in current}

            def present_file(relative: str) -> Path | None:
                known = existing.get(relative.casefold())
                target = settings.outputs_dir / known["filename"] if known else None
                return target if known and known["filename"] == relative and target is not None and target.is_file() else None

            def mask_file(name: str) -> Path:
                return settings.outputs_dir / storage.MASKS_DIR / name

            def inspect(row: dict, data: bytes):
                target = present_file(row["filename"])
                if target is None:
                    pixels = _inspect_source(row, data)
                    return pixels, False, pixels.execution, pixels.edit
                # Keeping the local file also keeps its metadata. Validate
                # that header against its own row before either identity
                # path can call it present; pixel equality says nothing
                # about which arithmetic recipe the PNG records.
                try:
                    with target.open("rb") as stream:
                        require_header_metadata(stream)
                        with Image.open(stream) as image:
                            if image.format != "PNG":
                                raise BundleError(f"not a PNG image: {target.name}")
                            bundle_images._execution(existing[row["filename"].casefold()], image.info)
                            bundle_images._edit(existing[row["filename"].casefold()], image.info)
                            bundle_images._detailer(existing[row["filename"].casefold()], image.info)
                            bundle_images._tiled_refine(existing[row["filename"].casefold()], image.info)
                            bundle_images._conditioning(existing[row["filename"].casefold()], image.info)
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    raise BundleError(f"cannot read existing execution metadata for {target.name}: {exc}") from exc
                # A present image is kept and its bundle copy never unpacked.
                # Identical pixel-deciding chunks mean identical pixels, so the
                # copy is not decoded: its header's size and its row are still
                # validated. Anything else decodes both and compares them,
                # mode and palette included, never by the short hash.
                with target.open("rb") as stream:
                    known = _critical_digest(stream)
                identical = (known is not None and data[12:16] == b"IHDR"
                             and known == _critical_digest(io.BytesIO(data)))
                if identical and not row.get("_full_source_proof_needed"):
                    width, height = struct.unpack(">II", data[16:24])
                    stream = io.BytesIO(data)
                    try:
                        require_header_metadata(stream)
                    except ValueError as exc:
                        raise BundleError(f"invalid PNG metadata for {row['filename']}: {exc}") from exc
                    with Image.open(stream) as image:
                        execution = bundle_images._execution(row, image.info)
                        edit = bundle_images._edit(row, image.info)
                        bundle_images._detailer(row, image.info)
                        bundle_images._tiled_refine(row, image.info)
                        bundle_images._conditioning(row, image.info)
                    _validate_row(row, width, height, existing[row["filename"].casefold()]["content_hash"])
                    return None, True, execution, edit
                pixels = _inspect_source(row, data)
                return pixels, identical or bundle_images._pixels(target).identity == pixels.identity, pixels.execution, pixels.edit

            def extract(member: str) -> bool:
                # An existing image wins on repeated import, so its bundle copy
                # is verified from memory but never unpacked. Any other member
                # whose destination exists is compared in place with its
                # verified manifest entry, so it is not unpacked either; only
                # PNGs, which new rows rewrite, are compared as staged.
                bits = member.split("/")
                if bits[0] == "masks":
                    # Content-addressed: a mask already here under its name
                    # is this one, so its bundle copy is verified but kept.
                    return not mask_file(bits[1]).is_file()
                if bits[-1].lower().endswith(".png"):
                    return not (len(bits) == 2 and present_file(bits[1]))
                return not settings.outputs_dir.joinpath(*bits[1:]).is_file()

            live = settings.db_path.stat().st_size if settings.db_path.exists() else 0
            manifest, source_rows, inspected = _verify_archive(
                Path(path), work, password=password, inspect=inspect, extract=extract,
                merge=(Path(merging), live), progress=progress, read_owner=read_owner,
                opened=opened, selection=selection)
            assert source_rows is not None  # A destination makes the verifier read the staged database.
            stage_db = Path(merging) / "merged.sqlite3"
            _backup(settings.db_path, stage_db)
            bundle_masks = _mask_rows(work / _DATABASE)
            if selection is not None:
                bundle_masks = {digest: row for digest, row in bundle_masks.items()
                                if f"masks/{digest}.png" in selection.members}
            conn = sqlite3.connect(stage_db)
            conn.row_factory = sqlite3.Row
            installed: list[Path] = []
            try:
                carried = _merge_masks(conn, bundle_masks, {
                    PurePosixPath(member).stem: size for member, size in inspected.items()
                    if member.startswith("masks/")
                })
                # Build all new rows against a private database; no live change
                # precedes complete PNG, reference, conflict and metadata checks.
                columns = {r["name"] for r in conn.execute("PRAGMA table_info(images)")}
                kinds = {column: kind for column, kind, _ in storage._ADDED_COLUMNS}
                for column in storage._COLUMNS:
                    if column not in columns:
                        kind = kinds.get(column, "TEXT")
                        conn.execute(f"ALTER TABLE images ADD COLUMN {column} {kind}")
                seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='images'").fetchone()
                next_id = max([r["id"] for r in current] + [seq[0] if seq else 0])
                mapping = {}
                pending = []
                present = 0
                restoring = []
                progress("merging", 0, len(source_rows))
                for row in source_rows:
                    name = row["filename"]
                    pixels, same, execution, edit = inspected["images/" + name]
                    digest = pixels.hash if pixels else None  # None: present and unchanged
                    tiled_refine = bundle_images._tiled_refine(row)
                    known = existing.get(name.casefold())
                    if known:
                        image = settings.outputs_dir / name
                        lost = known["filename"] == name and not (image.exists() or image.is_symlink())
                        if lost:
                            # The row outlived its file (a clear interrupted
                            # between the two, or a file deleted by hand). The
                            # bundle's copy restores it only if it is the very
                            # picture the row recorded; the row is unchanged.
                            # The short hash covers only the raw bytes, so the
                            # size and an RGB mode are held to the row as well.
                            if (pixels is None or not pixels.rgb or digest != known["content_hash"]
                                    or (pixels.width, pixels.height) != (known["width"], known["height"])):
                                raise BundleError(f"the gallery's record for {name} has lost its image, "
                                                  "and the bundle's copy is a different picture")
                        elif not same:
                            raise BundleError(f"another image already uses the filename {name}")
                        bundle_images._check_known_record(known, row, execution, edit)
                        mapping[row["id"]] = known["id"]
                        if lost:
                            restoring.append(known)
                        else:
                            present += 1
                    else:
                        next_id += 1
                        mapping[row["id"]] = next_id
                        values = {key: row.get(key) for key in storage._COLUMNS}
                        values.update(id=next_id, content_hash=digest, execution=execution, edit=edit,
                                      detailer=bundle_images._detailer(row), tiled_refine=tiled_refine)
                        # A result, so a bad one is dropped, never the bundle.
                        for key in ("vram_peak_allocated", "vram_peak_reserved"):
                            values[key] = storage._peak(values[key])
                        pending.append((row, values))
                unresolved = 0
                masks_missing = 0
                outpaints_recovered = 0
                outpaint_masks_rebuilt = 0
                mask_crops_recovered = 0
                # Masks recovered from their results' PNGs, staged as members.
                embedded: dict[str, Path] = {}
                by_id = {r["id"]: r for r in current}
                source_by_id = {r["id"]: r for r in source_rows}
                cyclic = _cyclic_proven_sources(source_by_id)
                for original, values in pending:
                    detail = detailer_from_json(values.get("detailer"))
                    if detail is not None:
                        source = source_by_id.get(detail.plan.source_id)
                        proof = detail.plan.source
                        source_pixels = inspected["images/" + source["filename"]][0] if source is not None else None
                        proven = (
                            original["id"] not in cyclic and source is not None and source_pixels is not None
                            and source["filename"] == proof.filename
                            and (source_pixels.width, source_pixels.height) == (proof.width, proof.height)
                            and source_pixels.rgb_hash == proof.hash
                        )
                        local_id = mapping.get(detail.plan.source_id) if proven else None
                        unresolved += local_id is None
                        remapped = detail.plan.model_copy(update={"source_id": local_id})
                        values["detailer"] = detailer_json(StoredDetailer(plan=remapped, pass_index=detail.pass_index))
                        # The frozen box recipe reconstructs every chain mask,
                        # including future/pass masks absent from this selection.
                        # Hash agreement is checked before any file is installed.
                        for digest, picture in iter_rebuilt_masks(detail.plan):
                            try:
                                if digest in carried:
                                    continue
                                target = work / storage.MASKS_DIR / f"{digest}.png"
                                target.parent.mkdir(parents=True, exist_ok=True)
                                picture.save(target, format="PNG", compress_level=6)
                                conn.execute(
                                    "INSERT OR IGNORE INTO masks (hash, width, height, created_at) VALUES (?, ?, ?, ?)",
                                    (digest, picture.width, picture.height, datetime.now(timezone.utc).isoformat()),
                                )
                                embedded[digest] = target
                                carried.add(digest)
                            finally:
                                picture.close()
                    edit = edit_from_json(values.get("edit"))
                    if edit is not None:
                        source = source_by_id.get(edit.source)
                        proof = edit.edit_source
                        source_pixels = inspected["images/" + source["filename"]][0] if source is not None else None
                        proven = (
                            original["id"] not in cyclic and source is not None and source_pixels is not None
                            and source["filename"] == proof.filename
                            and (source_pixels.width, source_pixels.height) == (proof.width, proof.height)
                            and source_pixels.rgb_hash == proof.hash
                        )
                        local_id = mapping.get(edit.source) if proven else None
                        unresolved += local_id is None
                        values["edit"] = edit_key(StoredInstructionEdit(
                            source=local_id, recipe=edit.recipe, edit_source=proof,
                        ))
                    tiled = tiled_refine_from_json(values.get("tiled_refine"))
                    if tiled is not None:
                        source = source_by_id.get(tiled.source)
                        proof = tiled.root_source
                        root = inspected["images/" + source["filename"]][0] if source is not None else None
                        known_root = existing.get(proof.filename.casefold())
                        proven = (
                            original["id"] not in cyclic and source is not None and root is not None
                            and source["filename"] == proof.filename
                            and (root.width, root.height) == (proof.width, proof.height)
                            and root.rgb_hash == proof.hash and root.prepared_rgb_hash == tiled.prepared_rgb_sha256
                            and (known_root is None or (
                                known_root["content_hash"] == root.hash
                                and (known_root["width"], known_root["height"]) == (proof.width, proof.height)
                            ))
                        )
                        local_id = mapping.get(tiled.source) if proven else None
                        unresolved += local_id is None
                        values["tiled_refine"] = tiled_refine_key(tiled.model_copy(update={"source": local_id}))
                    condition = bundle_images._conditioning(original)
                    if isinstance(condition, ControlNetSpec):
                        source = source_by_id.get(condition.source)
                        proof = condition.guide
                        pixels = inspected["images/" + source["filename"]][0] if source is not None else None
                        proven = (
                            original["id"] not in cyclic and source is not None and pixels is not None
                            and source["filename"] == proof.filename and pixels.rgb_hash == proof.hash
                            and (pixels.width, pixels.height) == (proof.width, proof.height)
                        )
                        local_id = mapping.get(condition.source) if proven else None
                        unresolved += local_id is None
                        values["spatial_conditioning"] = conditioning_json(condition.model_copy(update={"source": local_id}))
                    refs = _references(original)
                    unresolved += sum(i not in mapping for i in refs)
                    refs = [mapping[i] for i in refs if i in mapping]
                    values["reference"] = json.dumps(refs) if refs else None
                    source_refine = original.get("refine")
                    if source_refine is not None and (type(source_refine) is not int or source_refine <= 0):
                        raise BundleError(f"invalid refine source on image {original['id']}")
                    values["refine"] = mapping.get(source_refine)
                    if source_refine is not None and values["refine"] is None:
                        unresolved += 1
                        values["strength"] = None
                        values["upscaler"] = None
                        values["crop_anchor"] = None
                        # Its mask covered that source's pixels, and a mask is
                        # never kept without the source it covers.
                        values["mask"] = None
                    values["crop_anchor"] = png_settings.crop_anchor(
                        values.get("crop_anchor"), source=values.get("refine"),
                        mask=values.get("mask"), outpaint=values.get("outpaint"),
                    )
                    if values.get("mask") is None or values.get("refine") is None:
                        # An outpaint never without its source and its mask.
                        values["outpaint"] = None
                    elif values.get("outpaint") is not None:
                        # Stored in `key()`'s one spelling (`0400` is `400`),
                        # so the row keys as its own re-render does.
                        values["outpaint"] = storage.OutpaintSpec.parse_key(values["outpaint"]).key()
                    else:
                        # An older build's import drops the column and the
                        # chunk keys; the A1111 line it left gives the spec
                        # back where the rebuilt mask is the row's.
                        spec = _recovered_outpaint(work, values, by_id.get(values["refine"]))
                        if spec is not None:
                            values["outpaint"] = spec.key()
                            outpaints_recovered += 1
                    if values.get("mask") is not None and values["mask"] not in carried:
                        # Lost in the gallery it came from, so no member - but
                        # the result's own PNG carries it (`PNG_MASK_KEY`),
                        # which is the picture where it hashes to the name;
                        # an outpaint's is built again from its spec.
                        recovered = _embedded_member(work, values)
                        if recovered is None and values.get("outpaint") is not None:
                            recovered = _rebuilt_member(work, values)
                            outpaint_masks_rebuilt += recovered is not None
                        if recovered is not None:
                            conn.execute(
                                "INSERT OR IGNORE INTO masks (hash, width, height, created_at) VALUES (?, ?, ?, ?)",
                                (values["mask"], values["width"], values["height"],
                                 datetime.now(timezone.utc).isoformat()),
                            )
                            embedded[values["mask"]] = recovered
                            carried.add(values["mask"])
                        else:
                            # The hash stays - it still says what ran - but this
                            # gallery cannot run it again until the mask is back.
                            masks_missing += 1
                    # Only the masked area, once its mask is wherever it
                    # will be: its region proved against it, or recovered.
                    recovered_crop, mismatched = _mask_crop(work, values, embedded, settings.outputs_dir)
                    if mismatched:
                        raise BundleError(
                            f"image {original['id']}'s recorded masked area does not match its mask "
                            f"under rule {mask_crop_rule.RULE}"
                        )
                    mask_crops_recovered += recovered_crop
                    by_id[values["id"]] = values
                rewrites = []
                for _original, values in pending:
                    try:
                        inserted = storage._insert_row(conn, values)
                        if inserted["id"] != values["id"]:
                            raise BundleError("the staged image id sequence changed")
                        storage._row_to_record(inserted)
                        rewrites.append((values["filename"], _metadata(values, by_id)))
                    except (TypeError, ValueError, sqlite3.Error) as exc:
                        raise BundleError(f"invalid metadata for {values['filename']}: {exc}") from exc
                for known in restoring:
                    # Its PNG chunk names this gallery's ids, as the row does.
                    try:
                        rewrites.append((known["filename"], _metadata(known, by_id)))
                    except (TypeError, ValueError) as exc:
                        raise BundleError(f"invalid metadata for {known['filename']}: {exc}") from exc
                _rewrite_all(work / "images", rewrites)
                conn.commit()
                if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise BundleError("the merged database failed its integrity check")
                conn.close()
                conn = None
                targets = []
                known_names = set(existing)
                disk_names = {p.relative_to(settings.outputs_dir).as_posix().casefold(): p for _, p in _inventory()}
                for member in manifest["files"]:
                    if member.startswith("masks/"):
                        source = work.joinpath(*PurePosixPath(member).parts)
                        target = mask_file(PurePosixPath(member).name)
                        if target.is_file():
                            continue  # the same mask, by its name; verified above
                        if not source.exists():
                            raise BundleError(f"the gallery changed during import; try again ({member})")
                        targets.append((source, target))
                        continue
                    if not member.startswith("images/"):
                        continue
                    relative = member.removeprefix("images/")
                    source = work.joinpath(*PurePosixPath(member).parts)
                    target = settings.outputs_dir.joinpath(*PurePosixPath(relative).parts)
                    actual = disk_names.get(relative.casefold())
                    if actual:
                        if actual != target:
                            raise BundleError(f"a filename differing only by letter case already exists: {relative}")
                        if relative.casefold() in known_names and target.suffix.lower() == ".png":
                            continue
                        # A thumbnail caches a known image's pixels, and the
                        # gallery's own wins as the image does, whichever
                        # encoder wrote it. One of a new image is still held
                        # to its bundle bytes below.
                        if (target.suffix.lower() == ".webp"
                                and f"{PurePosixPath(relative).stem}.png".casefold() in known_names):
                            continue
                        # Rewritten PNGs are compared as staged; other members
                        # (not unpacked) are held to their verified manifest entry.
                        if source.suffix.lower() == ".png":
                            size, digest = source.stat().st_size, None
                        else:
                            saved = manifest["files"][member]
                            size, digest = saved["size"], saved["sha256"]
                        if size != actual.stat().st_size or _hash(actual) != (digest or _hash(source)):
                            raise BundleError(f"another file already uses the filename {relative}")
                        continue
                    if not source.exists():
                        # Not unpacked because its destination existed, which
                        # has gone since.
                        raise BundleError(f"the gallery changed during import; try again ({relative})")
                    targets.append((source, target))
                for digest, source in embedded.items():
                    target = mask_file(f"{digest}.png")
                    if not target.is_file():
                        targets.append((source, target))
                receipt = {}
                if selection is not None:
                    image_id = selection.image_id
                    receipt = _restore_receipt(image_id, mapping, source_by_id[image_id], by_id, carried, mask_file)
                _checkpoint()
                try:
                    for done, (source, target) in enumerate(targets, 1):
                        target.parent.mkdir(parents=True, exist_ok=True)
                        # Exclusive creation also protects an external file that
                        # appeared after validation; rollback removes only ours.
                        _install(source, target, installed)
                        progress("installing", done, len(targets))
                    _replace_database(stage_db)
                except BaseException:
                    for target in reversed(installed):
                        target.unlink(missing_ok=True)
                    raise
                # A new row keeps the bin state it was exported with; a
                # known one keeps this gallery's, as it keeps its star.
                return {**receipt, "imported": len(pending), "present": present, "restored": len(restoring),
                        # Only newly inserted rows: known rows and repaired
                        # files must never widen Show newly added's range.
                        "first_id": pending[0][1]["id"] if pending else None,
                        "last_id": pending[-1][1]["id"] if pending else None,
                        "binned": sum(bool(values.get("binned_at")) for _, values in pending),
                        "images": sum(name.startswith("images/") and name.lower().endswith(".png") for name in manifest["files"]),
                        "unresolved_references": unresolved,
                        "masks": sum(target.parent.name == storage.MASKS_DIR for _, target in targets),
                        "masks_missing": masks_missing,
                        "outpaint_masks_rebuilt": outpaint_masks_rebuilt,
                        "outpaints_recovered": outpaints_recovered,
                        "mask_crops_recovered": mask_crops_recovered}
            finally:
                if conn is not None:
                    conn.close()

