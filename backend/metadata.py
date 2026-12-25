"""Names and compatibility reads for metadata embedded in gallery PNGs."""
from __future__ import annotations

import json
import unicodedata
import zlib
from collections.abc import Mapping, Sequence
from typing import Any, IO

from .execution import ExecutionSpec, canonical_execution, execution_from_json
from .spatial_conditioning import SpatialConditioning, conditioning_from_sources
from .instruction_edit import StoredInstructionEdit, geometry, recipe_for, stored_from_json
from .detailer import StoredDetailer, stored_from_json as detailer_stored_from_json
from . import tiled_refine_contract as tiled

PNG_METADATA_KEY = "auradream"

# Images written before each project rename carry an earlier app name: Local
# Diffusion's "local-diffusion" and, before it, "krea". Keep reading those keys
# so old galleries and backups remain reproducible; every new write, copy and
# database-backed import uses ``PNG_METADATA_KEY``, replacing a legacy one.
LEGACY_PNG_METADATA_KEYS = ("local-diffusion", "krea")
PNG_METADATA_KEYS = (PNG_METADATA_KEY, *LEGACY_PNG_METADATA_KEYS)

# An inpaint's mask, its own PNG's bytes in base64, in a text chunk beside the
# record: the result's PNG alone then reproduces it, and a PNG-only reindex
# can put back a mask file that was lost. Text, so no pixel-deciding chunk and
# no decoded identity changes with it.
PNG_MASK_KEY = "auradream-mask"
# The mask chunk as Local Diffusion wrote it. Metadata rewrites leave a mask
# chunk as it is, so an old result keeps this key and is read by it.
LEGACY_PNG_MASK_KEYS = ("local-diffusion-mask",)
PNG_MASK_KEYS = (PNG_MASK_KEY, *LEGACY_PNG_MASK_KEYS)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

IMPORT_NAME_LIMIT = 160


def clean_import_name(name: str) -> str:
    """The filename for display only, never a path or a settings prompt."""
    leaf = name.replace("\\", "/").rsplit("/", 1)[-1]
    printable = "".join(char for char in leaf if not unicodedata.category(char).startswith("C"))
    return unicodedata.normalize("NFC", printable).strip()[:IMPORT_NAME_LIMIT].rstrip() or "Pasted image"


def validate_import_record(record: Mapping[str, Any]) -> None:
    """Keep generated recipes and plain gallery sources distinct in storage."""
    name = record.get("imported_name")
    if name is None:
        return
    if not isinstance(name, str) or name != clean_import_name(name):
        raise ValueError("invalid imported image name")
    model = record.get("model_id", record.get("model"))
    duration = record.get("duration_ms", 0)
    if model != "" or record.get("prompt") != "" or any(
        isinstance(record.get(key), bool) or record.get(key) != 0
        for key in ("seed", "steps", "guidance_scale")
    ) or any(record.get(key) is not None for key in (
        "negative_prompt", "true_cfg", "mu", "quantization", "job_id", "run_id", "job", "run",
        "variables", "reference", "refine", "strength", "lora", "lora_scale", "mask",
        "execution", "edit", "detailer", "tiled_refine", "spatial_conditioning",
        "crop_anchor", "upscaler", "batch", "outpaint", "mask_crop", "mask_crop_box",
        "vram_peak_allocated", "vram_peak_reserved",
    )) or isinstance(duration, bool) or duration != 0:
        raise ValueError("an imported image cannot carry generation settings")


def validate_import_sources(row: Mapping[str, Any], meta: Mapping[str, Any]) -> None:
    validate_import_record(row)
    validate_import_record(meta)
    if row.get("imported_name") != meta.get("imported_name"):
        raise ValueError("imported image names disagree between the database and PNG")


def validate_import_sources_from_info(row: Mapping[str, Any], info: Mapping[Any, Any]) -> None:
    raw = embedded_metadata({key: info.get(key) for key in PNG_METADATA_KEYS})
    meta = json.loads(raw) if raw is not None else {}
    if not isinstance(meta, dict):
        raise ValueError("PNG metadata must be a JSON object")
    validate_import_sources(row, meta)


def require_header_metadata(stream: IO[bytes]) -> None:
    """Refuse app text after IDAT, which header-only readers cannot see.

    Inspect chunk headers and at most 80 bytes of each text keyword; skip
    image data and text values without reading or decompressing them. The
    caller's position is restored on both success and refusal. This checks
    metadata placement, not PNG CRCs or decoded image validity.
    """
    position = stream.tell()
    owned = {key.encode("ascii") for key in (*PNG_METADATA_KEYS, *PNG_MASK_KEYS)}
    image_data = False
    try:
        stream.seek(0)
        if stream.read(8) != PNG_SIGNATURE:
            raise ValueError("not a PNG image")
        while header := stream.read(8):
            if len(header) != 8:
                raise ValueError("truncated PNG chunk header")
            length, kind = int.from_bytes(header[:4], "big"), header[4:]
            size = min(length, 80) if kind in {b"tEXt", b"zTXt", b"iTXt"} else 0
            keyword = stream.read(size).split(b"\0", 1)[0] if size else None
            if image_data and keyword in owned:
                raise ValueError("AuraDream metadata must precede PNG image data; app text after IDAT is unsupported")
            stream.seek(length - size + 4, 1)  # Unread payload and CRC.
            if kind == b"IDAT":
                image_data = True
            elif kind == b"IEND":
                return
        raise ValueError("PNG has no IEND chunk")
    finally:
        stream.seek(position)


def text_keyword(kind: bytes, data: bytes) -> bytes | None:
    """The keyword from a PNG text chunk, without decompressing its value."""
    if kind not in {b"tEXt", b"zTXt", b"iTXt"} or b"\0" not in data:
        return None
    return data.split(b"\0", 1)[0]


def metadata_chunk(meta: dict[str, Any]) -> bytes:
    """The whole `auradream` tEXt chunk for ``meta``: length, type, payload and CRC.

    The one encoding the reindex's copy-in and a bundle import's streaming
    rewrite both insert in place of the app's earlier metadata chunks.
    """
    payload = PNG_METADATA_KEY.encode("ascii") + b"\0" + json.dumps(meta).encode("ascii")
    return _chunk(b"tEXt", payload)


def text_chunk(keyword: str, text: str) -> bytes:
    """A whole PNG text chunk for ``keyword``, as Pillow's `add_text` writes
    one uncompressed: tEXt where the text is Latin-1, else iTXt in UTF-8."""
    try:
        return _chunk(b"tEXt", keyword.encode("latin-1") + b"\0" + text.encode("latin-1"))
    except UnicodeEncodeError:
        return _chunk(b"iTXt", keyword.encode("latin-1") + b"\0\0\0\0\0" + text.encode("utf-8"))


def rewrite_png_metadata(
    source: IO[bytes],
    target: IO[bytes],
    meta: dict[str, Any],
    *,
    extra_text: Sequence[tuple[str, str]] = (),
    chunk_size: int = 1 << 20,
) -> None:
    """Stream a PNG from ``source`` to ``target`` replacing app text chunks.

    Inserts the replacement before the first ``IDAT``/``IEND`` so header-only
    readers see it, leaves all other chunks untouched, and raises
    ``ValueError`` on malformed input or missing image data.
    """
    if source.read(8) != PNG_SIGNATURE:
        raise ValueError("not a PNG image")
    replacement = metadata_chunk(meta)
    owned = {key.encode("ascii") for key in PNG_METADATA_KEYS}
    for key, value in extra_text:
        replacement += text_chunk(key, value)
        owned.add(key.encode("ascii"))
    target.write(PNG_SIGNATURE)
    inserted = False
    while header := source.read(8):
        if len(header) != 8:
            raise ValueError("truncated PNG")
        length, kind = int.from_bytes(header[:4], "big"), header[4:]
        start = source.tell()
        keyword = text_keyword(kind, source.read(min(length, 80)))
        source.seek(start)
        if keyword in owned:
            end = source.seek(0, 2)
            skip = length + 4
            if skip > end - start:
                raise ValueError("truncated PNG")
            source.seek(start + skip)
            continue
        # Pillow reads metadata preceding image data during Image.open().
        if kind in {b"IDAT", b"IEND"} and not inserted:
            target.write(replacement)
            inserted = True
        target.write(header)
        remaining = length + 4
        while remaining:
            block = source.read(min(chunk_size, remaining))
            if not block:
                raise ValueError("truncated PNG")
            target.write(block)
            remaining -= len(block)
        if kind == b"IEND":
            break
    if not inserted:
        raise ValueError("PNG has no image data")


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return len(payload).to_bytes(4, "big") + kind + payload + zlib.crc32(kind + payload).to_bytes(4, "big")


def embedded_metadata(info: Mapping[str, Any]) -> str | None:
    """Return this app's JSON text from either the current or a legacy key."""
    for key in PNG_METADATA_KEYS:
        raw = info.get(key)
        if isinstance(raw, str) and raw:
            return raw
    return None


def embedded_mask(info: Mapping[Any, Any]) -> str | None:
    """Return the base64 mask text from either the current or a legacy key."""
    for key in PNG_MASK_KEYS:
        raw = info.get(key)
        if isinstance(raw, str) and raw:
            return raw
    return None


def canonical_edit(value: object) -> StoredInstructionEdit | None:
    """Strict stored intent; absence alone means an ordinary image."""
    return None if value is None else StoredInstructionEdit.model_validate(value)


def canonical_detailer(value: object) -> StoredDetailer | None:
    """A complete frozen detailer manifest; malformed presence is an error."""
    return None if value is None else StoredDetailer.model_validate(value)


def detailer_from_json(value: str | None) -> StoredDetailer | None:
    return None if value is None else detailer_stored_from_json(value)


def detailer_chunk(value: object) -> dict[str, Any]:
    stored = canonical_detailer(value)
    return {} if stored is None else {"detailer": stored.model_dump(mode="json")}


def validate_detailer_record(stored: StoredDetailer | None, record: Mapping[str, Any]) -> None:
    """Preserve pass provenance even when an imported direct source is absent.

    A detailer child is an ordinary inpaint. Recovery can lose its numeric
    source link, but cannot erase the frozen operation or claim another mask
    was used. The manifest alone never grants permission to replay a chain.
    """
    if stored is None:
        return
    expected = stored.plan.source.width, stored.plan.source.height
    size = record.get("width"), record.get("height")
    if "size" in record and "width" not in record and "height" not in record:
        parts = tuple(str(record["size"]).split("x"))
        if parts == tuple(str(value) for value in expected):
            size = expected
    if size != expected:
        raise ValueError("detailer result dimensions must match its original source")
    mask = record.get("mask")
    if mask is not None and mask != stored.expected_mask:
        raise ValueError("detailer result mask disagrees with its frozen region")
    if any(record.get(key) is not None for key in (
        "edit", "outpaint", "mask_crop", "upscaler", "crop_anchor", "tiled_refine", "spatial_conditioning",
    )):
        raise ValueError("detailer provenance belongs to a whole-canvas ordinary inpaint")
    batch = record.get("batch")
    if batch is not None and (type(batch) is not int or batch != 1):
        raise ValueError("detailer passes require one image per pipeline call")


def detailer_from_sources(row: Mapping[str, Any], meta: Mapping[str, Any] | None) -> StoredDetailer | None:
    """SQL and PNG must retain the same manifest, including unresolved proof."""
    database = detailer_from_json(row.get("detailer"))
    validate_detailer_record(database, row)
    if meta is None:
        return database
    embedded = canonical_detailer(meta.get("detailer"))
    validate_detailer_record(embedded, meta)
    if database != embedded:
        raise ValueError("detailer manifests disagree between the database and PNG")
    return database


def detailer_from_info(row: Mapping[str, Any], info: Mapping[str, Any] | None) -> StoredDetailer | None:
    raw = embedded_metadata(info) if info is not None else None
    meta = json.loads(raw) if raw is not None else {}
    if not isinstance(meta, dict):
        raise ValueError("PNG metadata must be a JSON object")
    return detailer_from_sources(row, meta)


def canonical_tiled_refine(value: object) -> tiled.StoredTiledRefine | None:
    return None if value is None else tiled.bound_spec(value)


def tiled_refine_from_json(value: str | None) -> tiled.StoredTiledRefine | None:
    return None if value is None else tiled.stored_from_json(value)


def tiled_refine_chunk(value: tiled.StoredTiledRefine | None) -> dict[str, Any]:
    return {} if value is None else {"tiled_refine": value.model_dump(mode="json")}


def validate_tiled_refine_record(stored: tiled.StoredTiledRefine | None, record: Mapping[str, Any]) -> None:
    if stored is None:
        return
    size = record.get("width"), record.get("height")
    if "size" in record and "width" not in record and "height" not in record:
        if record["size"] == "x".join(map(str, tiled.CANVAS_SIZE)):
            size = tiled.CANVAS_SIZE
    if (
        size != tiled.CANVAS_SIZE or record.get("model_id", record.get("model")) != tiled.MODEL_ID
        or record.get("quantization") != tiled.QUANTIZATION
        or record.get("steps") != tiled.STEPS or record.get("guidance_scale") != tiled.GUIDANCE_SCALE
        or record.get("true_cfg") not in (None, tiled.GUIDANCE_SCALE if record.get("negative_prompt") else None)
    ):
        raise ValueError("Tiled Refine result disagrees with its frozen checkpoint, dimensions or sampling recipe.")
    if any(record.get(key) is not None for key in (
        "refine", "strength", "mask", "outpaint", "upscaler", "mask_crop", "crop_anchor", "lora", "lora_scale",
        "edit", "detailer", "mu", "spatial_conditioning",
    )) or record.get("reference") not in (None, [], "[]") or record.get("execution") not in (None, {}, "{}", "null"):
        raise ValueError("Tiled Refine result cannot carry another generation workflow.")


def tiled_refine_from_sources(
    row: Mapping[str, Any], meta: Mapping[str, Any] | None,
) -> tiled.StoredTiledRefine | None:
    """Keep the private pass intent intact across gallery formats."""
    database = tiled_refine_from_json(row.get("tiled_refine"))
    validate_tiled_refine_record(database, row)
    if meta is None:
        return database
    embedded = canonical_tiled_refine(meta.get("tiled_refine"))
    validate_tiled_refine_record(embedded, meta)
    if database != embedded:
        raise ValueError("Tiled Refine recipes disagree between the database and PNG.")
    if database is not None and any(row.get(key) != meta.get(key) for key in ("prompt", "negative_prompt", "seed")):
        raise ValueError("Tiled Refine inputs disagree between the database and PNG.")
    return database


def tiled_refine_from_info(
    row: Mapping[str, Any], info: Mapping[str, Any] | None,
) -> tiled.StoredTiledRefine | None:
    raw = embedded_metadata(info) if info is not None else None
    meta = json.loads(raw) if raw is not None else {}
    if not isinstance(meta, dict):
        raise ValueError("PNG metadata must be a JSON object")
    return tiled_refine_from_sources(row, meta)


def edit_from_json(value: str | None) -> StoredInstructionEdit | None:
    return None if value is None else stored_from_json(value)


def edit_chunk(value: object) -> dict[str, Any]:
    edit = canonical_edit(value)
    return {} if edit is None else {"edit": edit.model_dump(mode="json")}


def edit_from_sources(row: Mapping[str, Any], meta: Mapping[str, Any] | None) -> StoredInstructionEdit | None:
    """SQL and PNG must both retain the same edit, including unresolved proof.

    Unlike older optional reproduction data, an absent representation cannot
    recover an edit from the other: accepting that would permit an older
    reader to erase the pass kind. SQL-only validation passes ``meta=None``.
    """
    database = edit_from_json(row.get("edit"))
    validate_edit_record(database, row)
    if meta is None:
        return database
    embedded = canonical_edit(meta.get("edit"))
    validate_edit_record(embedded, meta)
    if database != embedded or (database is not None and row.get("prompt") != meta.get("prompt")):
        raise ValueError("instruction edits disagree between the database and PNG")
    return database


def validate_edit_record(edit: StoredInstructionEdit | None, record: Mapping[str, Any]) -> None:
    """A stored edit is the frozen pass, never a disguised direct/refine result."""
    if edit is None:
        return
    recipe = recipe_for(edit.recipe)
    expected = geometry(edit.edit_source.width, edit.edit_source.height, recipe=edit.recipe).output_size
    size = (record.get("width"), record.get("height"))
    if "size" in record and "width" not in record and "height" not in record:
        size = tuple(str(record["size"]).split("x"))
        if size == tuple(str(value) for value in expected):
            size = expected
    if record.get("model_id", record.get("model")) != recipe.model_id or size != expected:
        raise ValueError("instruction-edit result must use its frozen editor checkpoint and output geometry")
    if record.get("negative_prompt") not in (None, "") or record.get("reference") not in (None, [], "[]"):
        raise ValueError("instruction edits cannot carry negative prompts or references")
    if any(record.get(key) is not None for key in (
        "refine", "strength", "mask", "outpaint", "upscaler", "mask_crop", "crop_anchor", "lora", "lora_scale",
        "true_cfg", "mu", "detailer", "tiled_refine", "spatial_conditioning",
    )) or record.get("execution") not in (None, {}, "{}", "null"):
        raise ValueError("an instruction edit cannot also carry another generation workflow")
    batch = record.get("batch")
    if batch is not None and (type(batch) is not int or batch != 1):
        raise ValueError("instruction edits require one image per pipeline call")


def edit_from_info(row: Mapping[str, Any], info: Mapping[str, Any] | None) -> StoredInstructionEdit | None:
    raw = embedded_metadata(info) if info is not None else None
    meta = json.loads(raw) if raw is not None else {}
    if not isinstance(meta, dict):
        raise ValueError("PNG metadata must be a JSON object")
    return edit_from_sources(row, meta)


def execution_from_sources(row: Mapping[str, Any], meta: Mapping[str, Any] | None) -> ExecutionSpec | None:
    """Read stored recipes without granting generation availability.

    An older SQL schema or PNG may omit execution entirely: recover the
    other source's recipe then. Explicit NULL/empty is an Eager statement,
    so two present fields must agree, including Eager versus a recipe.
    Validate both values even when one is absent or empty.
    """
    database = execution_from_json(row.get("execution"))
    embedded = canonical_execution(meta.get("execution") if meta is not None else None)
    if "execution" in row and meta is not None and "execution" in meta and database != embedded:
        raise ValueError("execution recipes disagree between the database and PNG")
    return database if "execution" in row else embedded


def conditioning_from_info(row: Mapping[str, Any], info: Mapping[str, Any]) -> SpatialConditioning | None:
    raw = embedded_metadata(info)
    metadata = json.loads(raw) if raw else {}
    if not isinstance(metadata, dict):
        raise ValueError("the PNG metadata is not an object")
    return conditioning_from_sources(row, metadata)


def execution_from_info(row: Mapping[str, Any], info: Mapping[str, Any] | None) -> ExecutionSpec | None:
    """Strict recipe reconciliation from PNG header metadata, without decoding pixels."""
    raw = embedded_metadata(info) if info is not None else None
    metadata = json.loads(raw) if raw else None
    if raw is not None and not isinstance(metadata, dict):
        raise ValueError("PNG metadata must be a JSON object")
    return execution_from_sources(row, metadata)
