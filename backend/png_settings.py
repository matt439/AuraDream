"""Settings read back from a PNG's text chunks, shared by `--from-image` and
the page's Load settings from PNG (`backend/api/png.py`).

Two blocks are read: this app's own JSON record (`metadata.embedded_metadata`,
the whole reproduction set) and the A1111 'parameters' text that A1111,
Forge, Civitai and this app's own PNGs carry. Pure, like `metadata`: nothing
here imports config, so the CLI can call it before `apply_env`. (Pillow does
load at import, through `metadata` and `instruction_edit`.)
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from backend.metadata import PNG_METADATA_KEYS, embedded_metadata, require_header_metadata
from backend.execution import canonical_execution
from backend.metadata import (
    canonical_detailer, canonical_edit, canonical_tiled_refine, validate_detailer_record, validate_tiled_refine_record,
)
from backend.refine_rules import CROP_ANCHORS
from backend.spatial_conditioning import canonical_conditioning, validate_record as validate_conditioning_record

if TYPE_CHECKING:
    from .schemas.generate import CropAnchor

# A1111's own keyword for the block (`modules/images.py`), which Forge and
# Civitai keep and `storage.save_image` writes beside ours.
PARAMETERS_KEY = "parameters"

# The A1111 infotext format: one `Key: value` per comma, a value that holds a
# comma quoted as JSON. The settings line is the last line, and only when it
# holds three or more. Parsed linearly so pathological colon-less text cannot
# trigger regex backtracking while holding the GIL.
MAX_PARAMETERS_CHARS = 128 * 1024
_NEGATIVE = "Negative prompt:"


def _is_key_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_ -/"


def _parse_param_pairs(line: str) -> list[tuple[str, str]]:
    """Single-pass linear parser for A1111 `Key: value, ...` infotext lines."""
    pairs: list[tuple[str, str]] = []
    n = len(line)
    i = 0
    while i < n:
        while i < n and line[i].isspace():
            i += 1
        if i >= n:
            break
        if not (line[i].isalnum() or line[i] == "_"):
            break
        key_start = i
        i += 1
        while i < n and _is_key_char(line[i]):
            i += 1
        if i >= n or line[i] != ":":
            break
        key = line[key_start:i]
        keep = len(key) >= 2
        i += 1  # skip ':'
        while i < n and line[i].isspace():
            i += 1
        if i < n and line[i] == '"':
            val_start = i
            j = i + 1
            escaped = False
            closed = False
            while j < n:
                ch = line[j]
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    closed = True
                    j += 1
                    break
                j += 1
            if closed and j > val_start + 2 and (j == n or line[j] == ","):
                if keep:
                    pairs.append((key, line[val_start:j]))
                i = j + 1 if j < n else j
                continue
        val_start = i
        comma = line.find(",", i)
        if comma == -1:
            if keep:
                pairs.append((key, line[val_start:]))
            break
        if keep:
            pairs.append((key, line[val_start:comma]))
        i = comma + 1
    return pairs


class PngSettingsError(ValueError):
    """A PNG whose settings cannot be read, in words for the CLI or the page."""


def crop_anchor(value: Any, *, source: Any, mask: Any = None, outpaint: Any = None) -> CropAnchor | None:
    """A stored crop anchor, with the legacy centered choice represented by NULL.

    Noncenter crops describe an ordinary Refine source. Validate before
    provenance remapping; a caller dropping that source must drop its anchor
    too rather than turn a source-dependent setting into a direct render.
    Pure so the CLI can read a PNG before selecting its configuration.
    """
    if value is None or value == "center":
        return None
    if not isinstance(value, str) or value not in CROP_ANCHORS:
        raise ValueError("invalid crop anchor")
    if type(source) is not int or source <= 0 or mask is not None or outpaint is not None:
        raise ValueError("a noncenter crop anchor needs an ordinary Refine source")
    return value


def record(chunks: Mapping[str, Any], name: str, *, for_cli: bool = False) -> dict[str, Any] | None:
    """This app's record in `chunks`, or None when it carries none.

    A record that is there but is not a JSON object is refused rather than
    passed over: another reader of the same file would take the 'parameters'
    line and fill a panel that is not what made the image.

    Its `mask_crop` is not read here: Load settings from PNG drops it with
    the mask, and `--from-image` carries it only beside the mask or outpaint
    it crops, refusing there, by name, a spec or region this build cannot
    run - a later build's rule never refuses the whole file.
    """
    for key in PNG_METADATA_KEYS:
        value = chunks.get(key)
        if value is not None and value != "":
            if not isinstance(value, str):
                raise PngSettingsError(f"the AuraDream metadata in {name} is not JSON")
            break
    raw = embedded_metadata(chunks)
    if not raw:
        return None
    try:
        meta = json.loads(raw)
    except (ValueError, RecursionError):
        raise PngSettingsError(f"the AuraDream metadata in {name} is not JSON") from None
    if not isinstance(meta, dict):
        raise PngSettingsError(f"the AuraDream metadata in {name} is not a settings record")
    if meta.get("imported_name") is not None:
        raise PngSettingsError(f"{name} is an imported gallery source and has no generation settings")
    try:
        if canonical_edit(meta.get("edit")) is not None:
            raise ValueError("instruction-edit settings must be reopened from the gallery image")
        tiled = canonical_tiled_refine(meta.get("tiled_refine"))
        validate_tiled_refine_record(tiled, meta)
        if tiled is not None and not for_cli:
            raise ValueError(
                "a Tiled Refine recipe tied to its original gallery source. Open Reuse on the saved image "
                "or use --from-image on the command line"
            )
        canonical_execution(meta.get("execution"))
        spatial = canonical_conditioning(meta.get("spatial_conditioning"))
        validate_conditioning_record(spatial, meta)
        if spatial is not None and not for_cli:
            raise ValueError(
                "a spatial conditioning recipe. Open Reuse on the saved image "
                "or use --from-image on the command line"
            )
        # Loading sampling text never imports the source, masks or operation.
        # Still validate a manifest that is present instead of treating damaged
        # detailer metadata as an unrelated plain-generation settings record.
        validate_detailer_record(canonical_detailer(meta.get("detailer")), meta)
        crop_anchor(
            meta.get("crop_anchor"), source=meta.get("refine"),
            mask=meta.get("mask"), outpaint=meta.get("outpaint"),
        )
    except ValueError as exc:
        raise PngSettingsError(f"the AuraDream metadata in {name} has {exc}") from None
    return meta


def image_settings(path: str) -> dict[str, Any]:
    """The AuraDream record a gallery PNG on disk carries, as a dict.

    `Image.open(p).info` - not `.text`, which is a property that calls `load()`
    and decodes every pixel to answer a question the header settles. A JPEG
    has no such block and neither has a PNG from another tool; both are
    refusals in words, not tracebacks.
    """
    from PIL import Image

    try:
        with Image.open(path) as image:
            if image.format == "PNG":
                if image.fp is None:
                    raise ValueError("the PNG metadata stream is unavailable")
                require_header_metadata(image.fp)
            info = {key: value for key, value in image.info.items() if isinstance(key, str)}
    except (OSError, ValueError) as exc:
        raise PngSettingsError(f"cannot open {path}: {exc}") from None
    meta = record(info, path, for_cli=True)
    if meta is None:
        raise PngSettingsError(f"{path} carries no AuraDream metadata; only this app's PNGs do")
    return meta


def _unquote(value: str) -> str:
    if len(value) > 1 and value[0] == '"' and value[-1] == '"':
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def parse_parameters(text: str) -> tuple[str, str, dict[str, str]]:
    """An A1111 'parameters' block as (prompt, negative prompt, settings).

    A1111's own reading of it: the prompt is every line before the one that
    opens with "Negative prompt:", the negative that line and the rest, and
    the last line is the settings - `Steps: 20, Sampler: Euler a, ...` - when
    it holds at least three `Key: value` pairs; otherwise it is prompt text
    too. Each line is stripped, as A1111 strips it. The settings keep A1111's
    keys and their order, unread here: what they mean is the caller's to say.
    """
    if len(text) > MAX_PARAMETERS_CHARS:
        raise PngSettingsError("the 'parameters' text is too large to read")
    lines = text.strip().split("\n")
    last = lines.pop() if lines else ""
    parsed = _parse_param_pairs(last)
    if len(parsed) < 3:
        lines.append(last)
        parsed = []
    prompt: list[str] = []
    negative: list[str] = []
    in_negative = False
    for line in lines:
        line = line.strip()
        if line.startswith(_NEGATIVE):
            in_negative = True
            line = line[len(_NEGATIVE):].strip()
        (negative if in_negative else prompt).append(line)
    params: dict[str, str] = {}
    for key, value in parsed:
        params.setdefault(key.strip(), _unquote(value.strip()))
    if any(key.casefold() == "instruction edit" for key in params):
        raise PngSettingsError("instruction-edit settings must be reopened from the gallery image")
    if any(key.casefold() == "tiled refine" for key in params):
        raise PngSettingsError("Tiled Refine needs the original source proof from the AuraDream metadata.")
    return "\n".join(prompt).strip(), "\n".join(negative).strip(), params
