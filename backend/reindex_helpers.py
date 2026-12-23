"""Pure metadata, mask, pass-preflight and database-row helpers for
`backend/reindex.py`.

Patchable hooks (`settings`, `_copy_in`, `_read`) are read from `backend.reindex`
at call time so tests patching `reindex` continue to intercept them.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from PIL import Image

from backend import png_settings, storage, tiled_refine_contract as tiled
from backend.bundles.common import _DB_REQUIRED
from backend.controlnet_contract import ControlNetSpec
from backend.detailer import StoredDetailer, iter_rebuilt_masks, region_mask
from backend.execution import execution_chunk, execution_from_json
from backend.instruction_edit import InstructionEditSource, StoredInstructionEdit, descriptor_from_image
from backend.metadata import (
    PNG_METADATA_KEYS, PNG_SIGNATURE, canonical_detailer, canonical_edit,
    canonical_tiled_refine, detailer_chunk,
    detailer_from_json, detailer_from_sources, edit_chunk,
    edit_from_json, edit_from_sources, embedded_metadata,
    metadata_chunk,
    require_header_metadata, text_chunk, text_keyword, tiled_refine_chunk,
    tiled_refine_from_json, tiled_refine_from_sources,
    validate_detailer_record, validate_edit_record, validate_tiled_refine_record,
)
from backend.spatial_conditioning import (
    canonical_conditioning, conditioning_chunk, conditioning_from_json,
    conditioning_from_sources, validate_record as validate_conditioning_record,
)

# Aliases matching reindex.py's historical private names.
_PNG_SIGNATURE = PNG_SIGNATURE
_text_keyword = text_keyword
_open_mask = storage.open_mask
_embedded_mask = storage.embedded_mask_picture

import re as _re  # noqa: E402
_NAME = _re.compile(r"^(\d{8})-(\d{6})-")
_REQUIRED = ("prompt", "steps", "guidance_scale", "seed", "model")


def _reindex():
    from backend import reindex

    return reindex


def _created_at(path: Path) -> datetime:
    match = _NAME.match(path.name)
    if match:
        try:
            return datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S").replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)


def _read(path: Path, *, require_metadata: bool = True) -> tuple[dict | None, tuple[int, int], Image.Image | None]:
    """The embedded record, the size and a copy of the image for its thumbnail.

    `.info`, not `.text`: the latter is a property that decodes every pixel to
    answer a question the header settles.
    """
    with path.open("rb") as stream:
        require_header_metadata(stream)
        with Image.open(stream) as image:
            raw = embedded_metadata({key: image.info.get(key) for key in PNG_METADATA_KEYS})
            size = image.size
            if not raw:
                return None, size, image.copy()
            try:
                meta = json.loads(raw)
            except ValueError:
                return None, size, image.copy()
            if not isinstance(meta, dict) or (require_metadata and any(meta.get(key) is None for key in _REQUIRED)):
                return None, size, image.copy()
            return meta, size, image.copy()


def _edit_metadata(path: Path) -> dict | None:
    """Read the app header without decoding pixels, before recovery mutation."""
    try:
        with path.open("rb") as stream:
            require_header_metadata(stream)
            with Image.open(stream) as image:
                raw = embedded_metadata({key: image.info.get(key) for key in PNG_METADATA_KEYS})
                value = json.loads(raw) if raw else None
                return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        # Ordinary unreadable images retain the existing skip/report behavior.
        # A SQL edit with no readable PNG representation is refused below.
        return None


def _preflight_passes(source: Path, rows: list[dict] | None = None) -> set[str]:
    """Check durable intent and collect retained roots needed by PNG recovery."""
    tiled_roots: set[str] = set()
    if rows is None:
        for path in source.glob("*.png"):
            meta = _edit_metadata(path)
            if meta is not None:
                validate_edit_record(canonical_edit(meta.get("edit")), meta)
                detailer = canonical_detailer(meta.get("detailer"))
                validate_detailer_record(detailer, meta)
                _verify_detailer_masks(detailer)
                tiled_refine = canonical_tiled_refine(meta.get("tiled_refine"))
                validate_tiled_refine_record(tiled_refine, meta)
                validate_conditioning_record(canonical_conditioning(meta.get("spatial_conditioning")), meta)
                if tiled_refine is not None and tiled_refine.source is not None:
                    tiled_roots.add(tiled_refine.root_source.filename)
        return tiled_roots
    for row in rows:
        stored = edit_from_json(row.get("edit"))
        detailer = detailer_from_json(row.get("detailer"))
        tiled_refine = tiled_refine_from_sources(row, None)
        spatial = conditioning_from_sources(row, None)
        validate_detailer_record(detailer, row)
        _verify_detailer_masks(detailer)
        filename = row.get("filename")
        if not isinstance(filename, str) or Path(filename).name != filename:
            continue  # The normal row validator reports unsafe ordinary names.
        path = source / filename
        if path.is_file():
            meta = _edit_metadata(path)
            if meta is not None or stored is not None:
                edit_from_sources(row, meta or {})
            if meta is not None or detailer is not None:
                detailer_from_sources(row, meta or {})
            if meta is not None or tiled_refine is not None:
                tiled_refine_from_sources(row, meta or {})
            if meta is not None or spatial is not None:
                conditioning_from_sources(row, meta or {})
    return tiled_roots


def _preflight_retained_passes(retained: dict[str, dict], outputs: Path) -> None:
    for filename, row in retained.items():
        path = outputs / filename
        # A missing ordinary destination retains its normal conflict behavior;
        # an edit cannot claim its durable PNG representation is still present.
        if path.is_file() or any(row.get(key) is not None for key in (
            "edit", "detailer", "tiled_refine", "spatial_conditioning",
        )):
            meta = _edit_metadata(path) or {}
            edit_from_sources(row, meta)
            detailer_from_sources(row, meta)
            tiled_refine_from_sources(row, meta)
            conditioning_from_sources(row, meta)


def _verify_detailer_masks(stored: StoredDetailer | None) -> None:
    if stored is not None:
        for _digest, picture in iter_rebuilt_masks(stored.plan):
            picture.close()


def _proves_detailer(path: Path, stored: StoredDetailer) -> bool:
    try:
        if path.is_symlink() or path.is_junction():
            return False
        with Image.open(path) as image:
            return descriptor_from_image(path.name, image) == stored.plan.source
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def _remapped_detailer(stored: StoredDetailer | None, source: int | None, counts: dict[str, int]) -> StoredDetailer | None:
    if stored is None:
        return None
    if source is None:
        counts["unresolved_detailers"] += 1
    return StoredDetailer(plan=stored.plan.model_copy(update={"source_id": source}), pass_index=stored.pass_index)


def _same_detailer(left: StoredDetailer | None, right: StoredDetailer | None) -> bool:
    if left is None or right is None:
        return left is right
    return left.model_dump(exclude={"plan": {"source_id"}}) == right.model_dump(exclude={"plan": {"source_id"}})


def _proves_edit(path: Path, stored: StoredInstructionEdit) -> bool:
    """A source's full decoded RGB identity, never an old row's short digest."""
    try:
        if path.is_symlink() or path.is_junction():
            return False
        with Image.open(path) as image:
            return descriptor_from_image(path.name, image) == stored.edit_source
    except (OSError, ValueError, Image.DecompressionBombError):
        return False


def _remapped_edit(stored: StoredInstructionEdit | None, source: int | None, counts: dict[str, int]) -> StoredInstructionEdit | None:
    if stored is None:
        return None
    if source is None:
        counts["unresolved_edits"] += 1
    return StoredInstructionEdit(source=source, recipe=stored.recipe, edit_source=stored.edit_source)


def _same_edit(left: StoredInstructionEdit | None, right: StoredInstructionEdit | None) -> bool:
    """Local ids may differ across galleries; intent and complete proof cannot."""
    if left is None or right is None:
        return left is right
    return (left.recipe, left.edit_source) == (right.recipe, right.edit_source)


def _prepared_proof(path: Path, expected_hash: str) -> str | None:
    """Prove the original RGB PNG before building its frozen prepared canvas."""
    try:
        if path.is_symlink() or path.is_junction():
            return None
        with Image.open(path) as image:
            if image.format != "PNG" or tiled.descriptor_from_image(path.name, image).hash != expected_hash:
                return None
            with closing(tiled.prepare_canvas(image)) as prepared:
                return tiled.rgb_sha256(prepared)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _remapped_tiled(
    stored: tiled.StoredTiledRefine | None, source: int | None, counts: dict[str, int],
) -> tiled.StoredTiledRefine | None:
    if stored is None:
        return None
    if source is None:
        counts["unresolved_tiled_refines"] += 1
    return stored.model_copy(update={"source": source})


def _matches_tiled_root_row(row: dict, root: InstructionEditSource) -> bool:
    """A destination row must also pass the live gallery provenance check."""
    return (row["width"], row["height"]) == (root.width, root.height) and row.get("content_hash") == root.hash[:16]


def _same_tiled(
    retained: tiled.StoredTiledRefine | None, stored: tiled.StoredTiledRefine | None,
    known: dict, incoming: dict,
) -> bool:
    if retained is None or stored is None:
        return retained is stored
    return retained.model_dump(exclude={"source"}) == stored.model_dump(exclude={"source"}) and all(
        known.get(key) == incoming.get(key) for key in ("prompt", "negative_prompt", "seed")
    )


def _verify_retained_pixels(incoming: Image.Image, kept: Image.Image, row: dict, *, in_place: bool) -> None:
    """Prove same-name adoption independently of the PNG's metadata."""
    if kept.size != (row["width"], row["height"]):
        raise ValueError("the retained PNG dimensions disagree with its gallery row")
    if in_place:
        # The input and destination are the same file. The row's saved hash
        # is the independent check, where the writer recorded one.
        digest = row.get("content_hash")
        if digest is not None and storage.content_hash(incoming) != digest:
            raise ValueError("the retained PNG pixels disagree with its gallery row")
        return
    if (
        kept.size != incoming.size
        or kept.mode != incoming.mode
        or kept.getpalette(None) != incoming.getpalette(None)
        or kept.info.get("transparency") != incoming.info.get("transparency")
        or kept.tobytes() != incoming.tobytes()
    ):
        raise ValueError("different PNG pixels already use that filename")


def _dependency_order(rows: list[dict], cycles: set[int]) -> list[dict]:
    """Make a complete id map for forward edit sources as well as old links.

    Cycles cannot prove a link: the missing map entry stays unresolved. Visit
    ordinary reference/refine dependencies too, so an edit-source reorder
    cannot break an otherwise earlier ordinary dependency.
    """
    by_id = {row["id"]: row for row in rows}
    ordered: list[dict] = []
    visited: set[int] = set()
    visiting: set[int] = set()

    def visit(row: dict) -> None:
        identifier = row["id"]
        if identifier in visiting:
            cycles.update(visiting)
            return
        if identifier in visited:
            return
        visiting.add(identifier)
        stored = edit_from_json(row.get("edit"))
        detailer = detailer_from_json(row.get("detailer"))
        tiled_refine = tiled_refine_from_json(row.get("tiled_refine"))
        spatial = conditioning_from_json(row.get("spatial_conditioning"))
        links = [*_json_list(row.get("reference")), row.get("refine"), stored.source if stored else None,
                 detailer.plan.source_id if detailer is not None else None,
                 tiled_refine.source if tiled_refine is not None else None,
                 spatial.source if isinstance(spatial, ControlNetSpec) else None]
        for source_id in links:
            if type(source_id) is int and source_id in by_id:
                visit(by_id[source_id])
        visiting.remove(identifier)
        visited.add(identifier)
        ordered.append(row)

    for row in rows:
        visit(row)
    return ordered


def _with_auradream_metadata(data: bytes, meta: dict, parameters: str | None = None) -> bytes:
    """Replace app metadata without recompressing or changing pixels; with
    `parameters`, the A1111 block too (`png_settings.PARAMETERS_KEY`)."""
    if not data.startswith(_PNG_SIGNATURE):
        raise OSError("not a PNG")
    replacement = metadata_chunk(meta)
    owned = {key.encode("ascii") for key in PNG_METADATA_KEYS}
    if parameters is not None:
        replacement += text_chunk(png_settings.PARAMETERS_KEY, parameters)
        owned.add(png_settings.PARAMETERS_KEY.encode("ascii"))
    out = bytearray(_PNG_SIGNATURE)
    offset = len(_PNG_SIGNATURE)
    inserted = False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        end = offset + 12 + length
        if end > len(data):
            raise OSError("truncated PNG")
        kind = data[offset + 4 : offset + 8]
        chunk_data = data[offset + 8 : offset + 8 + length]
        if _text_keyword(kind, chunk_data) in owned:
            offset = end
            continue
        # Pillow reads metadata preceding the image data during Image.open().
        # A text chunk immediately before IEND is legal but stays invisible
        # until load(), which would make the gallery's normal header-only read
        # miss it.
        if kind in {b"IDAT", b"IEND"} and not inserted:
            out.extend(replacement)
            inserted = True
        out.extend(data[offset:end])
        offset = end
        if kind == b"IEND":
            break
    if not inserted:
        raise OSError("PNG has no IEND chunk")
    return bytes(out)


def _copy_in(source: Path, target: Path, meta: dict | None = None, parameters: str | None = None) -> None:
    """Copy into outputs under a temporary name, optionally replacing app
    metadata (and, with it, the A1111 block)."""
    partial = target.with_name(target.name + ".part")
    data = source.read_bytes()
    payload = _with_auradream_metadata(data, meta, parameters) if meta is not None else data
    try:
        with partial.open("wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        storage._rename_with_retry(partial, target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def _read_embedded_mask(path: Path, digest: str) -> Image.Image | None:
    try:
        with Image.open(path) as image:
            # Like _read, include PNG text chunks that follow IDAT.
            image.load()
            return _reindex()._embedded_mask(image, digest)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


class _Masks:
    """The masks a reindex can find, and the ones it put back.

    Keep the verified path or recipe for each restored mask. Crop proofs can
    read one back even in a dry run, which writes no mask files. The decoded
    pictures are used and closed one at a time.
    """

    def __init__(
        self, counts: dict[str, int], dry_run: bool, out,
        mask_path: Callable[[str], Path | None],
    ):
        self.counts = counts
        self.dry_run = dry_run
        self.out = out
        self.mask_path = mask_path
        self.restored: dict[str, Callable[[], Image.Image | None]] = {}

    def held(self, digest: str) -> bool:
        return digest in self.restored or self.mask_path(digest) is not None

    def _restore(
        self, digest: str, mask: Image.Image, read_again: Callable[[], Image.Image | None],
    ) -> None:
        if not self.dry_run:
            storage.store_mask(mask)
        self.restored[digest] = read_again
        self.counts["masks"] += 1

    def detailer(self, stored: StoredDetailer | None) -> None:
        if stored is None:
            return
        plan = stored.plan
        for (digest, picture), region in zip(iter_rebuilt_masks(plan), plan.accepted_regions, strict=True):
            with closing(picture):
                if not self.held(digest):
                    read_again = partial(region_mask, plan.source.width, plan.source.height, region,
                                         plan.padding, plan.feather)
                    self._restore(digest, picture, read_again)
                    self.counts["detailer_masks_rebuilt"] += 1

    def from_directory(self, directory: Path) -> None:
        """Every `masks/*.png` named by the hash of its own pixels."""
        if not directory.is_dir():
            return
        for path in sorted(directory.glob("*.png")):
            digest = path.stem
            if storage._MASK_HASH.fullmatch(digest) is None or (mask := _reindex()._open_mask(path, digest)) is None:
                self.counts["bad_masks"] += 1
                print(f"  skip  masks/{path.name}: not the mask its name says", file=self.out)
                continue
            with closing(mask):
                if not self.held(digest):
                    self._restore(digest, mask, partial(_open_mask, path, digest))

    def _picture(
        self, digest: str, directory: Path, image: Image.Image | None,
        outpaint: storage.OutpaintSpec | None, size: tuple[int, int],
    ) -> Image.Image | None:
        """Open a restored or otherwise available mask to prove a crop region."""
        if digest in self.restored and (mask := self.restored[digest]()) is not None:
            return mask
        path = directory / f"{digest}.png"
        mask = _reindex()._open_mask(path, digest) if path.is_file() else None
        if mask is None and (held := self.mask_path(digest)) is not None:
            mask = _reindex()._open_mask(held, digest)
        if mask is None:
            mask = _reindex()._embedded_mask(image, digest)
        if mask is None and outpaint is not None:
            mask = storage.rebuilt_outpaint_mask(*size, outpaint, digest)
        return mask

    def resolve(
        self, digest: str | None, directory: Path, result: Path, image: Image.Image | None,
        outpaint: storage.OutpaintSpec | None, size: tuple[int, int],
    ) -> None:
        """Make sure a result's mask is held: from its file in `directory`,
        else from the result's own embedded copy, else - an outpaint's - built
        again from its spec at the result's `size` where it hashes to the
        name; counted where none of them."""
        if digest is None or self.held(digest):
            return
        path = directory / f"{digest}.png"
        read_again = partial(_open_mask, path, digest)
        mask = read_again() if path.is_file() else None
        if mask is None:
            mask = _reindex()._embedded_mask(image, digest)
            read_again = partial(_read_embedded_mask, result, digest)
        if mask is None and outpaint is not None:
            read_again = partial(storage.rebuilt_outpaint_mask, *size, outpaint, digest)
            mask = read_again()
            if mask is not None:
                self.counts["outpaint_masks_rebuilt"] += 1
        if mask is None:
            self.counts["unresolved_masks"] += 1
            print(f"  note  mask {digest[:16]} was found neither in masks/ nor in its result", file=self.out)
            return
        with closing(mask):
            self._restore(digest, mask, read_again)

    def crop(
        self, digest: str | None, recorded, malformed: bool, directory: Path,
        image: Image.Image | None, outpaint: storage.OutpaintSpec | None, size: tuple[int, int],
    ):
        painted = (
            self._picture(digest, directory, image, outpaint, size)
            if digest is not None and not malformed and _names_a_mask_crop(recorded, image) else None
        )
        try:
            return _mask_crop(digest, recorded, malformed, painted, image, self.counts)
        finally:
            if painted is not None:
                painted.close()


@contextmanager
def _connect_read(database: Path) -> Iterator[sqlite3.Connection]:
    database = database.resolve()
    wal = database.with_name(database.name + "-wal")
    has_wal = wal.exists()
    with ExitStack() as resources:
        if has_wal and not database.with_name(database.name + "-shm").exists():
            # A database and WAL from a backup have no shared-memory index.
            # Even a read-only SQLite connection would build it alongside them.
            snapshot = Path(resources.enter_context(TemporaryDirectory())) / database.name
            copyfile(database, snapshot)
            copyfile(wal, snapshot.with_name(wal.name))
            database = snapshot
        uri = database.as_uri() + "?mode=ro"
        if not has_wal:
            # A checkpointed WAL-mode database needs no sidecars for this read.
            uri += "&immutable=1"
        conn = resources.enter_context(closing(sqlite3.connect(uri, uri=True, timeout=15)))
        conn.row_factory = sqlite3.Row
        yield conn


class _Destination:
    """Snapshot of the existing rows this recovery will need, without migration."""

    def __init__(self, database: Path, outputs: Path, filenames: Iterable[str]):
        self.outputs = outputs
        self.existing: dict[str, int] = {}
        self.retained: dict[str, dict] = {}
        self.mask_hashes: set[str] = set()
        if not database.exists():
            return
        wanted = set(filenames)
        with _connect_read(database) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "images" in tables:
                for row in conn.execute("SELECT * FROM images"):
                    filename = row["filename"]
                    self.existing[filename] = row["id"]
                    if filename in wanted:
                        self.retained[filename] = dict(row)
            if "masks" in tables:
                self.mask_hashes = {row[0] for row in conn.execute("SELECT hash FROM masks")}

    def mask_path(self, digest: str) -> Path | None:
        if digest not in self.mask_hashes:
            return None
        path = self.outputs / storage.MASKS_DIR / f"{digest}.png"
        return path if path.is_file() else None


def _source_rows(database: Path) -> list[dict]:
    """Read another app database without migrating or otherwise changing it."""
    try:
        with _connect_read(database) as conn:
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(images)")}
            missing = sorted(_DB_REQUIRED - columns)
            if missing:
                raise ValueError("source database has no usable images table; missing " + ", ".join(missing))
            return [dict(row) for row in conn.execute("SELECT * FROM images ORDER BY id")]
    except (OSError, sqlite3.Error) as exc:
        raise ValueError(f"cannot read source database: {exc}") from exc


def _json_list(value) -> list:
    if value is None:
        return []
    try:
        decoded = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return []
    return decoded if isinstance(decoded, list) else []


def _outpaint(mask: str | None, spec, image: Image.Image | None, width: int, height: int,
              source_size: tuple[int, int] | None, counts: dict[str, int]):
    """A result's outpaint as this reindex records it: its spec only beside
    a mask (and so a source); where none came with it, one an older build's
    import stripped, from the A1111 line, where the rebuilt mask is the
    row's (`storage.recovered_outpaint`), counted."""
    if mask is None:
        return None
    if spec is not None:
        return spec
    parameters = image.info.get("parameters") if image is not None else None
    recovered = storage.recovered_outpaint(parameters, width, height, mask, source_size)
    if recovered is not None:
        counts["outpaints_recovered"] += 1
    return recovered


def _mask_crop(mask: str | None, recorded, malformed: bool, painted, image: Image.Image | None,
               counts: dict[str, int]):
    """A result's masked area as this reindex records it, `(spec, region,
    parameters)`, `(None, None, ...)` for none: only beside a mask; its
    recorded region proved against the mask under the frozen rule
    (`storage.proven_mask_crop`), drawn again
    where none was recorded, and left off - counted malformed - where it is
    not the mask's; a spec this build cannot read is left off and counted
    too. Where none came with it, one an older build's import stripped, from
    the A1111 line, its region drawn from the mask
    (`storage.recovered_mask_crop`), counted. Without the mask to read, a
    recorded spec and region are kept as given.

    `parameters` is the A1111 block to write in place of the PNG's, or None
    to keep it: one left off takes its `Mask crop:` out of the _reindex().settings
    line (`storage.without_mask_crop_parameters`), which would otherwise
    give it back - drawn again from the mask it did not match - on the next
    reindex or import."""
    parameters = image.info.get("parameters") if image is not None else None
    if mask is None:
        return None, None, None
    if malformed:
        counts["mask_crop_malformed"] += 1
        return None, None, storage.without_mask_crop_parameters(parameters)
    if recorded is not None:
        spec, region = recorded
        if painted is None:
            return spec, region, None
        proven = storage.proven_mask_crop(spec, painted, region)
        if proven is None:
            counts["mask_crop_malformed"] += 1
            return None, None, storage.without_mask_crop_parameters(parameters)
        return spec, proven, None
    recovered = storage.recovered_mask_crop(parameters, painted)
    if recovered is None:
        return None, None, None
    counts["mask_crops_recovered"] += 1
    return (*recovered, None)


def _names_a_mask_crop(recorded, image: Image.Image | None) -> bool:
    """Whether a row has a masked area to prove or recover, so its mask is
    worth reading as a picture."""
    if recorded is not None:
        return True
    parameters = image.info.get("parameters") if image is not None else None
    return storage.parameters_mask_crop(parameters) is not None


def _provenance_size(provenance) -> tuple[int, int] | None:
    if not isinstance(provenance, dict):
        return None
    width, height = provenance.get("width"), provenance.get("height")
    return (width, height) if type(width) is int and type(height) is int else None


def _database_meta(
    row: dict, width: int, height: int, digest: str, references: list[int], refine: int | None,
    mask: str | None = None, outpaint=None, mask_crop=None,
) -> dict:
    try:
        variables = json.loads(row["variables"]) if row.get("variables") else None
    except (TypeError, ValueError):
        variables = None
    upscaler = storage._upscaler(
        row.get("upscaler"), source=refine, model_id=row.get("model_id"), mask=mask, outpaint=outpaint,
    )
    crop_anchor = png_settings.crop_anchor(
        row.get("crop_anchor") if refine is not None else None,
        source=refine, mask=mask, outpaint=outpaint,
    )
    return {
        "prompt": row["prompt"],
        **({"imported_name": row["imported_name"]} if row.get("imported_name") is not None else {}),
        "negative_prompt": row.get("negative_prompt"),
        "steps": row["steps"],
        "guidance_scale": row["guidance_scale"],
        "true_cfg": row.get("true_cfg"),
        "mu": row.get("mu"),
        "seed": row["seed"],
        "model": row["model_id"],
        "quantization": row.get("quantization"),
        "job": row.get("job_id"),
        "run": row.get("run_id"),
        "size": f"{width}x{height}",
        "variables": variables if isinstance(variables, dict) else None,
        "hash": digest,
        "reference": references or None,
        "reference_sources": [storage.image_provenance(i) for i in references] or None,
        "lora": row.get("lora"),
        "lora_scale": row.get("lora_scale") if row.get("lora") else None,
        "refine": refine,
        "refine_source": storage.image_provenance(refine),
        "strength": row.get("strength") if refine is not None else None,
        "mask": mask,
        "mask_source": storage.mask_provenance(mask, width, height),
        "mask_blend": "overlay" if mask is not None else None,
        "outpaint": storage.outpaint_chunk(outpaint),
        "outpaint_fill": outpaint.fill if outpaint is not None else None,
        "batch": storage._batch(row.get("batch")),
        **({"crop_anchor": crop_anchor} if crop_anchor is not None else {}),
        **({"mask_crop": storage.mask_crop_chunk(*mask_crop)} if mask_crop is not None else {}),
        **({"upscaler": upscaler} if upscaler is not None else {}),
        **execution_chunk(execution_from_json(row.get("execution"))),
        **edit_chunk(edit_from_json(row.get("edit"))),
        **detailer_chunk(detailer_from_json(row.get("detailer"))),
        **tiled_refine_chunk(tiled_refine_from_json(row.get("tiled_refine"))),
        **conditioning_chunk(conditioning_from_json(row.get("spatial_conditioning"))),
        **storage.peak_chunk(row),
    }
