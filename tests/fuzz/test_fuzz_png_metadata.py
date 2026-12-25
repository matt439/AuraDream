"""Deterministic fuzz tests for PNG metadata, A1111 parameters, and record sanitizers.

Targets:
- ``backend/metadata.py``
- ``backend/png_settings.py``
- ``backend/record_fields.py``
"""
from __future__ import annotations

import base64
import io
import json
import random
import struct
import time
import zlib

import pytest
from PIL import Image

from backend import metadata, outpaint, png_settings, record_fields
from backend import tiled_refine_contract as tiled
from backend.instruction_edit import KONTEXT_V1, StoredInstructionEdit
from backend.mask_crop import Crop
from backend.schemas import OutpaintSpec
from backend.schemas.mask_crop import MaskCropSpec

_SEED = 20261225


def _base_png_bytes(size: tuple[int, int] = (4, 4), mode: str = "RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color=128 if mode == "L" else (64, 128, 192)).save(buf, format="PNG")
    return buf.getvalue()


def _raw_chunk(kind: bytes, payload: bytes, *, length: int | None = None, crc: bytes | None = None) -> bytes:
    declared = len(payload) if length is None else length
    checksum = zlib.crc32(kind + payload).to_bytes(4, "big") if crc is None else crc
    return declared.to_bytes(4, "big") + kind + payload + checksum


def _insert_before_idat(png: bytes, chunk: bytes) -> bytes:
    at = png.index(b"IDAT") - 4
    return png[:at] + chunk + png[at:]


def _insert_after_idat(png: bytes, chunk: bytes) -> bytes:
    at = png.rindex(b"IEND") - 4
    return png[:at] + chunk + png[at:]


def _chunk_kinds(png: bytes) -> list[bytes]:
    assert png.startswith(metadata.PNG_SIGNATURE)
    pos = len(metadata.PNG_SIGNATURE)
    kinds: list[bytes] = []
    while pos + 8 <= len(png):
        length = int.from_bytes(png[pos : pos + 4], "big")
        kind = png[pos + 4 : pos + 8]
        kinds.append(kind)
        pos += 8 + length + 4
        if kind == b"IEND":
            break
    return kinds


def _valid_detailer_dict(mask_hash: str = "cd" * 32) -> dict:
    return {
        "plan": {
            "version": "detailer-v1",
            "source_id": 1,
            "source": {"filename": "s.png", "width": 256, "height": 256, "hash": "ab" * 32},
            "detectors": [
                {
                    "id": "det1",
                    "runtime": "onnxruntime",
                    "version": "1.0",
                    "asset_revision": "rev1",
                    "asset_sha256": "11" * 32,
                    "preprocessing": "letterbox",
                }
            ],
            "candidates": [
                {"id": "r1", "kind": "face", "box": [0, 0, 64, 64], "confidence": 0.9, "detector": "det1"}
            ],
            "accepted": ["r1"],
            "masks": [mask_hash],
            "padding": 16,
            "feather": 8,
            "threshold": 0.5,
            "nms_iou": 0.5,
            "mask_rule": "box-feather-v1",
            "base_seed": 1,
            "recipe": {"steps": 20},
        },
        "pass_index": 0,
    }


def _valid_edit_model() -> StoredInstructionEdit:
    return StoredInstructionEdit(
        source=1,
        recipe=KONTEXT_V1.name,
        edit_source={"filename": "s.png", "width": 512, "height": 512, "hash": "ee" * 32},
    )


def _valid_tiled_refine_model() -> tiled.StoredTiledRefine:
    return tiled.StoredTiledRefine(
        source=1,
        recipe=tiled.RECIPE_NAME,
        preparation=tiled.PREPARATION,
        root_source={"filename": "r.png", "width": 1024, "height": 1024, "hash": "aa" * 32},
        prepared_rgb_sha256="bb" * 32,
    )


# ---------------------------------------------------------------------------
# 1. Malformed, truncated, oversized, bad-CRC, bomb, and late-IDAT PNG chunks
# ---------------------------------------------------------------------------


def test_fuzz_require_header_metadata_handles_malformed_streams_and_restores_pos():
    rng = random.Random(_SEED)
    owned = [k.encode("ascii") for k in (*metadata.PNG_METADATA_KEYS, *metadata.PNG_MASK_KEYS)]
    chunk_types = [b"IHDR", b"tEXt", b"zTXt", b"iTXt", b"IDAT", b"IEND", b"pHYs", b"xxxx"]
    for _ in range(400):
        mode = rng.choice(["random", "sig_garbage", "crafted"])
        if mode == "random":
            data = rng.randbytes(rng.randint(0, 128))
        elif mode == "sig_garbage":
            data = metadata.PNG_SIGNATURE + rng.randbytes(rng.randint(0, 160))
        else:
            parts = [metadata.PNG_SIGNATURE]
            for _ in range(rng.randint(0, 8)):
                ctype = rng.choice(chunk_types)
                kw = rng.choice([*owned, b"Comment", b"parameters", b"auradream2", b"krea-note"])
                sep = b"\0" if rng.random() < 0.8 else b""
                payload = kw + sep + rng.randbytes(rng.randint(0, 120))
                if rng.random() < 0.25:
                    length = rng.choice([0, 1, 79, 80, 81, 0x7FFFFFFF, 0xFFFFFFFF])
                    crc = rng.randbytes(4)
                    parts.append(_raw_chunk(ctype, payload, length=length, crc=crc))
                else:
                    crc = rng.randbytes(4) if rng.random() < 0.3 else None
                    parts.append(_raw_chunk(ctype, payload, crc=crc))
            data = b"".join(parts)
            if rng.random() < 0.25:
                data = data[: rng.randint(0, len(data))]
        stream = io.BytesIO(data)
        start_pos = rng.randint(0, len(data))
        stream.seek(start_pos)
        try:
            metadata.require_header_metadata(stream)
        except ValueError:
            pass
        assert stream.tell() == start_pos


@pytest.mark.parametrize("key", [*metadata.PNG_METADATA_KEYS, *metadata.PNG_MASK_KEYS])
@pytest.mark.parametrize("kind", [b"tEXt", b"zTXt", b"iTXt"])
def test_owned_chunks_after_idat_refused_across_all_text_types(tmp_path, key, kind):
    base = _base_png_bytes()
    if kind == b"tEXt":
        payload = key.encode("ascii") + b'\0{"prompt":"late","seed":1}'
    elif kind == b"zTXt":
        payload = key.encode("ascii") + b"\0\0" + zlib.compress(b'{"prompt":"late","seed":1}')
    else:
        payload = key.encode("ascii") + b"\0\0\0\0\0" + '{"prompt":"late","seed":1}'.encode("utf-8")
    late_png = _insert_after_idat(base, _raw_chunk(kind, payload))
    with pytest.raises(ValueError, match="metadata must precede PNG image data"):
        metadata.require_header_metadata(io.BytesIO(late_png))
    path = tmp_path / f"late_{key}_{kind.decode()}.png"
    path.write_bytes(late_png)
    with pytest.raises(png_settings.PngSettingsError, match="metadata must precede PNG image data"):
        png_settings.image_settings(str(path))


@pytest.mark.parametrize("key", ["auradream2", "krea-note", "auradream-extra", "Comment", "parameters"])
def test_unowned_similar_keys_after_idat_are_allowed(key):
    base = _base_png_bytes()
    late = _insert_after_idat(base, _raw_chunk(b"tEXt", key.encode("ascii") + b"\0value"))
    metadata.require_header_metadata(io.BytesIO(late))


def test_header_legacy_plus_late_current_key_is_refused(tmp_path):
    base = _base_png_bytes()
    with_header = _insert_before_idat(base, _raw_chunk(b"tEXt", b'krea\0{"prompt":"old","seed":1}'))
    both = _insert_after_idat(with_header, _raw_chunk(b"tEXt", b'auradream\0{"prompt":"new","seed":2}'))
    path = tmp_path / "both.png"
    path.write_bytes(both)
    with pytest.raises(png_settings.PngSettingsError, match="metadata must precede PNG image data"):
        png_settings.image_settings(str(path))


def test_decompression_bomb_ztxt_and_itxt_safe(tmp_path):
    base = _base_png_bytes()
    raw_big = b'{"prompt":"' + b"a" * (5 * 1024 * 1024) + b'"}'
    compressed = zlib.compress(raw_big, 9)
    ztxt_bomb = _raw_chunk(b"zTXt", b"auradream\0\0" + compressed)
    itxt_bomb = _raw_chunk(b"iTXt", b"auradream\0\x01\x00\0\0" + compressed)
    for label, chunk in (("ztxt", ztxt_bomb), ("itxt", itxt_bomb)):
        # Before IDAT: require_header_metadata skips without decompressing.
        hdr_png = _insert_before_idat(base, chunk)
        metadata.require_header_metadata(io.BytesIO(hdr_png))
        path = tmp_path / f"bomb_{label}_hdr.png"
        path.write_bytes(hdr_png)
        with pytest.raises(png_settings.PngSettingsError, match="MAX_TEXT_CHUNK|cannot open"):
            png_settings.image_settings(str(path))
        # After IDAT: refused immediately by header placement check without decompressing.
        late_png = _insert_after_idat(base, chunk)
        with pytest.raises(ValueError, match="metadata must precede PNG image data"):
            metadata.require_header_metadata(io.BytesIO(late_png))


@pytest.mark.parametrize(
    ("label", "mutated"),
    [
        ("bad_crc_text", lambda b: _insert_before_idat(b, _raw_chunk(b"tEXt", b'auradream\0{"p":1}', crc=b"\xde\xad\xbe\xef"))),
        ("bad_zlib_ztxt", lambda b: _insert_before_idat(b, _raw_chunk(b"zTXt", b"auradream\0\0not-zlib"))),
        ("truncated_ztxt", lambda b: _insert_before_idat(b, _raw_chunk(b"zTXt", b"auradream\0"))),
        ("bad_method_ztxt", lambda b: _insert_before_idat(b, _raw_chunk(b"zTXt", b"auradream\0\x09" + zlib.compress(b"{}")))),
        ("invalid_utf8_itxt", lambda b: _insert_before_idat(b, _raw_chunk(b"iTXt", b"auradream\0\0\0\0\0\xff\xfe\x80"))),
        ("no_null_text", lambda b: _insert_before_idat(b, _raw_chunk(b"tEXt", b"auradream"))),
        ("missing_iend", lambda b: b[:-12]),
        ("truncated_chunk_hdr", lambda b: b[:-12] + b"\x00\x00\x00"),
        ("oversized_text_len", lambda b: _insert_before_idat(b, _raw_chunk(b"tEXt", b"auradream\0{}", length=0xFFFFFFFF))),
        ("not_a_png", lambda _b: b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"),
        ("empty_file", lambda _b: b""),
    ],
)
def test_image_settings_refuses_corrupt_pngs_cleanly(tmp_path, label, mutated):
    path = tmp_path / f"{label}.png"
    path.write_bytes(mutated(_base_png_bytes()))
    with pytest.raises(png_settings.PngSettingsError):
        png_settings.image_settings(str(path))


def test_image_settings_reads_valid_ztxt_and_itxt_utf8(tmp_path):
    base = _base_png_bytes()
    ztxt_png = _insert_before_idat(base, _raw_chunk(b"zTXt", b"auradream\0\0" + zlib.compress(b'{"prompt":"z","seed":7}')))
    p1 = tmp_path / "ztxt.png"
    p1.write_bytes(ztxt_png)
    assert png_settings.image_settings(str(p1)) == {"prompt": "z", "seed": 7}

    itxt_png = _insert_before_idat(
        base, _raw_chunk(b"iTXt", b"auradream\0\0\0\0\0" + '{"prompt":"héllo 日本語","seed":9}'.encode("utf-8"))
    )
    p2 = tmp_path / "itxt.png"
    p2.write_bytes(itxt_png)
    assert png_settings.image_settings(str(p2)) == {"prompt": "héllo 日本語", "seed": 9}


def test_fuzz_rewrite_png_metadata_preserves_structure_and_replaces_owned():
    rng = random.Random(_SEED + 1)
    base = _base_png_bytes()
    # Clean rewrite removes all legacy metadata keys and preserves mask + parameters.
    source = _insert_before_idat(base, _raw_chunk(b"tEXt", b'krea\0{"old":1}'))
    source = _insert_before_idat(source, _raw_chunk(b"tEXt", b'local-diffusion\0{"old":2}'))
    source = _insert_before_idat(source, _raw_chunk(b"tEXt", b"auradream-mask\0AAAA"))
    source = _insert_before_idat(source, _raw_chunk(b"tEXt", b"parameters\0cat\nSteps: 10, Seed: 1, Size: 4x4"))
    out = io.BytesIO()
    metadata.rewrite_png_metadata(io.BytesIO(source), out, {"prompt": "new", "seed": 42})
    rewritten = out.getvalue()
    metadata.require_header_metadata(io.BytesIO(rewritten))
    with Image.open(io.BytesIO(rewritten)) as img:
        assert "krea" not in img.info
        assert "local-diffusion" not in img.info
        assert json.loads(img.info["auradream"]) == {"prompt": "new", "seed": 42}
        assert img.info["auradream-mask"] == "AAAA"
        assert img.info["parameters"].startswith("cat\n")

    # Random corrupted inputs raise ValueError, never another exception.
    for _ in range(300):
        parts = [metadata.PNG_SIGNATURE if rng.random() < 0.9 else rng.randbytes(8)]
        for _ in range(rng.randint(0, 6)):
            ctype = rng.choice([b"IHDR", b"tEXt", b"zTXt", b"iTXt", b"IDAT", b"IEND", b"pHYs"])
            kw = rng.choice([b"auradream", b"local-diffusion", b"krea", b"Comment", b"parameters"])
            payload = kw + b"\0" + rng.randbytes(rng.randint(0, 48))
            if rng.random() < 0.2:
                parts.append(_raw_chunk(ctype, payload, length=rng.choice([0, 1, 80, 0xFFFFFFFF])))
            else:
                parts.append(_raw_chunk(ctype, payload))
        data = b"".join(parts)
        if rng.random() < 0.25:
            data = data[: rng.randint(0, len(data))]
        try:
            metadata.rewrite_png_metadata(io.BytesIO(data), io.BytesIO(), {"seed": 1})
        except ValueError:
            pass


def test_rewrite_png_metadata_rejects_oversized_owned_chunk_after_idat():
    base = _base_png_bytes()
    forged = _raw_chunk(b"tEXt", b"auradream\0{}", length=0xFFFFFFFF)
    bad_png = _insert_after_idat(base, forged)
    out = io.BytesIO()
    with pytest.raises(ValueError, match="truncated|IEND"):
        metadata.rewrite_png_metadata(io.BytesIO(bad_png), out, {"seed": 1})


def test_fuzz_metadata_chunk_round_trip():
    rng = random.Random(_SEED + 2)
    values = [None, True, False, 0, -42, 10**30, 1.5, "", "hello", "日本語🚀", "a\x00b", "line1\nline2", [1, 2], {"k": "v"}]
    for _ in range(150):
        meta = {f"k{i}": rng.choice(values) for i in range(rng.randint(0, 8))}
        chunk = metadata.metadata_chunk(meta)
        length = int.from_bytes(chunk[:4], "big")
        kind = chunk[4:8]
        payload = chunk[8 : 8 + length]
        crc = int.from_bytes(chunk[8 + length :], "big")
        assert kind == b"tEXt"
        assert crc == zlib.crc32(kind + payload)
        kw, body = payload.split(b"\0", 1)
        assert kw == metadata.PNG_METADATA_KEY.encode("ascii")
        assert json.loads(body.decode("ascii")) == meta


# ---------------------------------------------------------------------------
# 2. Legacy key fallbacks vs auradream
# ---------------------------------------------------------------------------


def test_legacy_key_precedence_and_non_fallback_on_bad_json():
    assert metadata.embedded_metadata({"krea": "k", "local-diffusion": "ld", "auradream": "ad"}) == "ad"
    assert metadata.embedded_metadata({"krea": "k", "local-diffusion": "ld"}) == "ld"
    assert metadata.embedded_metadata({"krea": "k", "auradream": ""}) == "k"
    assert metadata.embedded_metadata({"parameters": "p", "workflow": "{}"}) is None
    assert metadata.embedded_mask({"local-diffusion-mask": "old", "auradream-mask": "new"}) == "new"
    assert metadata.embedded_mask({"local-diffusion-mask": "old", "auradream-mask": ""}) == "old"
    assert metadata.embedded_mask({"local-diffusion-mask": 123, "auradream-mask": ["bad"]}) is None

    # Malformed or null JSON in higher-priority key must refuse rather than fall through.
    params = "safe prompt\nSteps: 20, Seed: 1, Size: 512x512"
    for bad in ("{not json", "null", "[]", "123", '"str"'):
        with pytest.raises(png_settings.PngSettingsError):
            png_settings.record({"auradream": bad, "local-diffusion": '{"seed": 1}', "parameters": params}, "t.png")
        with pytest.raises(png_settings.PngSettingsError):
            png_settings.record({"local-diffusion": bad, "krea": '{"seed": 1}', "parameters": params}, "t.png")
        with pytest.raises(png_settings.PngSettingsError):
            png_settings.record({"krea": bad, "parameters": params}, "t.png")


@pytest.mark.parametrize("bad_value", [123, True, ["x"], {"seed": 1}])
def test_non_string_metadata_value_does_not_raise_type_error(bad_value):
    with pytest.raises(png_settings.PngSettingsError):
        png_settings.record({"auradream": bad_value}, "bad.png")


def test_fuzz_clean_import_name_and_import_validation():
    rng = random.Random(_SEED + 3)
    chars = "abc/\\._- \t\n\r\x00\x07\x1b\x7f日本語e\u0301🚀"
    for _ in range(250):
        raw = "".join(rng.choices(chars, k=rng.randint(0, 260)))
        cleaned = metadata.clean_import_name(raw)
        assert cleaned
        assert len(cleaned) <= metadata.IMPORT_NAME_LIMIT
        assert "/" not in cleaned and "\\" not in cleaned
        assert metadata.clean_import_name(cleaned) == cleaned

    valid = {"imported_name": "pic.png", "model": "", "prompt": "", "seed": 0, "steps": 0, "guidance_scale": 0, "duration_ms": 0}
    metadata.validate_import_record(valid)
    metadata.validate_import_sources(valid, dict(valid))
    with pytest.raises(ValueError, match="disagree"):
        metadata.validate_import_sources(valid, {**valid, "imported_name": "other.png"})
    for key, val in [("prompt", "x"), ("model", "m"), ("seed", 1), ("steps", 20), ("guidance_scale", 3.5), ("lora", "l"), ("edit", {})]:
        with pytest.raises(ValueError, match="generation settings"):
            metadata.validate_import_record({**valid, key: val})


def test_validate_import_record_rejects_boolean_false_as_zero():
    forged = {
        "imported_name": "pic.png",
        "model": "",
        "prompt": "",
        "seed": False,
        "steps": False,
        "guidance_scale": False,
        "duration_ms": False,
    }
    with pytest.raises(ValueError, match="generation settings"):
        metadata.validate_import_record(forged)


# ---------------------------------------------------------------------------
# 3. Fuzzed A1111 `parameters` blocks & png_settings.record JSON fuzzing
# ---------------------------------------------------------------------------


def test_fuzz_parse_parameters_robustness():
    rng = random.Random(_SEED + 4)
    alphabet = 'abcXYZ0123456789 \t\r\n:,;"\\{}[]()-+/=@.#_' + "日本語é🚀\x00"
    keys = [
        "Steps", "Sampler", "Schedule type", "CFG scale", "Seed", "Size", "Model",
        "Model hash", "Prompt", "Outpaint", "Mask crop", "Extra/Key", "Bad:Key",
        "AA", "KK",
    ]
    vals = [
        "20", "-5.5", "0", "99999999999999999999999999999", "NaN", "inf",
        "512x512", "9999999999x0", "0x-16", "abcxdef",
        '""', '"a, b"', '"a\\"b"', '"a\\\\"', '"unclosed', '"a, b" trailing',
        '{"edit": 1, "seed": 42}', "日本語 é 🚀\x00", "",
    ]
    for _ in range(1000):
        if rng.random() < 0.3:
            text = "".join(rng.choices(alphabet, k=rng.randint(0, 320)))
        else:
            lines = [
                rng.choice([
                    "a cat", "a cat, looking left", "Negative prompt: blurry, bad",
                    "Negative prompt: nested Negative prompt: again",
                    '{"model":"fake","seed":1}', "日本語プロンプト 🚀\x00", "",
                ])
                for _ in range(rng.randint(0, 4))
            ]
            pairs = [f"{rng.choice(keys)}: {rng.choice(vals)}" for _ in range(rng.randint(0, 8))]
            lines.append(", ".join(pairs))
            text = rng.choice(["\n", "\r\n"]).join(lines)
        try:
            prompt, neg, params = png_settings.parse_parameters(text)
        except png_settings.PngSettingsError:
            continue
        assert isinstance(prompt, str)
        assert isinstance(neg, str)
        assert isinstance(params, dict)
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in params.items())


def test_parse_parameters_refusals_and_linear_time():
    with pytest.raises(png_settings.PngSettingsError, match="too large"):
        png_settings.parse_parameters("a" * (png_settings.MAX_PARAMETERS_CHARS + 1))

    for marker in ("Instruction Edit", "instruction edit", "INSTRUCTION EDIT"):
        with pytest.raises(png_settings.PngSettingsError, match="instruction-edit"):
            png_settings.parse_parameters(f'p\nSteps: 20, Foo: "x, y", {marker}: 1')
    with pytest.raises(png_settings.PngSettingsError, match="Tiled Refine"):
        png_settings.parse_parameters('p\nSteps: 20, Foo: "x\\\\", Tiled Refine: 1')

    # Unclosed quote before refusal marker still catches the marker.
    with pytest.raises(png_settings.PngSettingsError, match="instruction-edit"):
        png_settings.parse_parameters('p\nSteps: 20, Foo: "unclosed, Instruction Edit: 1, Seed: 2')

    # Colon-heavy/quote-heavy input near max length must stay linear (no ReDoS).
    pathological = ("a " * 20000) + "\n" + ("Key1: val, " * 5000)
    pathological = pathological[: png_settings.MAX_PARAMETERS_CHARS]
    t0 = time.monotonic()
    png_settings.parse_parameters(pathological)
    assert time.monotonic() - t0 < 1.0


@pytest.mark.parametrize("marker", ["Instruction Edit: 1", "Tiled Refine: 1"])
def test_single_letter_key_does_not_bypass_refusal_marker(marker):
    text = f"p\nSteps: 20, Seed: 1, Size: 512x512, A: 1, {marker}"
    with pytest.raises(png_settings.PngSettingsError):
        png_settings.parse_parameters(text)


def test_fuzz_png_settings_record_json_objects():
    rng = random.Random(_SEED + 5)
    fields = [
        "imported_name", "edit", "tiled_refine", "execution", "spatial_conditioning",
        "detailer", "crop_anchor", "refine", "mask", "outpaint", "outpaint_fill",
        "mask_crop", "upscaler", "batch", "vram_peak_allocated", "vram_peak_reserved",
        "width", "height", "size", "model", "model_id", "prompt", "negative_prompt",
        "seed", "steps", "guidance_scale", "true_cfg", "mu", "quantization", "reference",
        "lora", "lora_scale", "strength",
    ]
    vals = [
        None, "", "x", "center", "top", "bbox16:32@1", 0, 1, -1, True, False, 1.5,
        [], {}, {"a": 1}, "ab" * 32, "512x512", "1x1",
    ]
    for _ in range(800):
        obj = {rng.choice(fields): rng.choice(vals) for _ in range(rng.randint(0, 8))}
        key = rng.choice(metadata.PNG_METADATA_KEYS)
        try:
            res = png_settings.record({key: json.dumps(obj)}, "fuzz.png", for_cli=rng.random() < 0.5)
            assert isinstance(res, dict)
        except png_settings.PngSettingsError:
            pass


# ---------------------------------------------------------------------------
# 4. Forged/mismatched provenance hashes and outpaint/mask/peak sanitizers
# ---------------------------------------------------------------------------


def test_provenance_validators_reject_forged_hashes_and_cross_workflow():
    detailer_row = {"detailer": json.dumps(_valid_detailer_dict()), "width": 256, "height": 256, "mask": "cd" * 32, "batch": 1}
    assert metadata.detailer_from_sources(detailer_row, {**detailer_row, "detailer": _valid_detailer_dict()}) is not None
    # Forged mask hash in record.
    with pytest.raises(ValueError, match="mask disagrees"):
        metadata.detailer_from_sources({**detailer_row, "mask": "ef" * 32}, None)
    # Wrong dimensions.
    with pytest.raises(ValueError, match="dimensions"):
        metadata.detailer_from_sources({**detailer_row, "width": 512}, None)
    # Bool/non-1 batch refused.
    for bad_batch in (0, 2, True, "1"):
        with pytest.raises(ValueError, match="one image"):
            metadata.detailer_from_sources({**detailer_row, "batch": bad_batch}, None)
    # Database vs PNG manifest mismatch.
    with pytest.raises(ValueError, match="disagree"):
        metadata.detailer_from_sources(detailer_row, {**detailer_row, "detailer": _valid_detailer_dict("00" * 32)})

    # Edit provenance.
    ed = _valid_edit_model()
    ed_meta = {"width": 512, "height": 512, "model_id": KONTEXT_V1.model_id, "prompt": "edit me", "edit": ed.model_dump(mode="json")}
    ed_row = {**ed_meta, "edit": ed.model_dump_json()}
    assert metadata.edit_from_sources(ed_row, ed_meta) == ed
    with pytest.raises(ValueError, match="disagree"):
        metadata.edit_from_sources(ed_row, {**ed_meta, "prompt": "different prompt"})
    with pytest.raises(ValueError, match="negative prompts or references"):
        metadata.validate_edit_record(ed, {**ed_meta, "negative_prompt": "bad"})
    with pytest.raises(ValueError, match="another generation workflow"):
        metadata.validate_edit_record(ed, {**ed_meta, "mask": "ab" * 32})

    # Tiled Refine provenance.
    tr = _valid_tiled_refine_model()
    tr_meta = {
        "width": tiled.CANVAS_SIZE[0], "height": tiled.CANVAS_SIZE[1],
        "model_id": tiled.MODEL_ID, "quantization": tiled.QUANTIZATION,
        "steps": tiled.STEPS, "guidance_scale": tiled.GUIDANCE_SCALE,
        "prompt": "hi", "negative_prompt": "", "seed": 1,
        "tiled_refine": tr.model_dump(mode="json"),
    }
    tr_row = {**tr_meta, "tiled_refine": tr.model_dump_json()}
    assert metadata.tiled_refine_from_sources(tr_row, tr_meta) == tr
    with pytest.raises(ValueError, match="disagree"):
        metadata.tiled_refine_from_sources(tr_row, {**tr_meta, "seed": 2})
    with pytest.raises(ValueError, match="another generation workflow"):
        metadata.validate_tiled_refine_record(tr, {**tr_meta, "lora": "some_lora"})

    # Execution reconciliation: invalid recipe is rejected, and explicit NULL vs recipe must disagree.
    with pytest.raises(ValueError):
        metadata.execution_from_info({"execution": None}, {"auradream": json.dumps({"execution": "invalid"})})
    with pytest.raises(ValueError, match="execution recipes disagree"):
        metadata.execution_from_info(
            {"execution": None},
            {"auradream": json.dumps({"execution": {"compilation": "regional-v1"}})},
        )


def test_fuzz_scalar_sanitizers_and_mask_decoding(tmp_path):
    rng = random.Random(_SEED + 6)
    weird = [
        None, "", " ", "../../etc/passwd", "a" * 64, "A" * 64, "0" * 63, "0" * 65, "g" * 64,
        0, 1, -1, True, False, 1.5, float("nan"), float("inf"), 10**40, [], {}, b"bytes",
    ]
    for _ in range(300):
        v = rng.choice(weird)
        v2 = rng.choice(weird)
        m = record_fields._mask(v)
        assert m is None or (isinstance(m, str) and len(m) == 64 and all(c in "0123456789abcdef" for c in m))
        assert record_fields._batch(v) is None or (type(v) is int and v >= 1)
        assert record_fields._peak(v) is None or (type(v) is int and v >= 0)
        assert record_fields._upscaler(
            v, source=v2 if type(v2) is int else None, model_id=v2 if isinstance(v2, str) else None
        ) is None
        peaks = record_fields.peak_chunk({"vram_peak_allocated": v, "vram_peak_reserved": v2})
        assert all(type(pv) is int and pv >= 0 for pv in peaks.values())

    assert record_fields.mask_provenance(None, 64, 64) is None
    assert record_fields.mask_provenance("a" * 64, 64, 64) == {
        "filename": f"{'a' * 64}.png", "hash": "a" * 64, "width": 64, "height": 64,
    }

    # Valid L mask verifies from bytes, file path, and embedded chunk; 1-px tamper fails.
    mask_img = Image.new("L", (32, 32), 0)
    mask_img.putpixel((5, 5), 255)
    digest = record_fields.mask_hash(mask_img)
    buf = io.BytesIO()
    mask_img.save(buf, format="PNG")
    mask_bytes = buf.getvalue()
    assert record_fields.open_mask(mask_bytes, digest) is not None
    mask_path = tmp_path / "m.png"
    mask_path.write_bytes(mask_bytes)
    assert record_fields.open_mask(mask_path, digest) is not None

    tampered = mask_img.copy()
    tampered.putpixel((5, 5), 254)
    tbuf = io.BytesIO()
    tampered.save(tbuf, format="PNG")
    assert record_fields.open_mask(tbuf.getvalue(), digest) is None

    # Wrong modes, bad base64, whitespace base64, decompression-bomb IHDR all return None.
    for mode in ("RGB", "RGBA", "LA", "P", "1"):
        mbuf = io.BytesIO()
        Image.new(mode, (32, 32)).save(mbuf, format="PNG")
        assert record_fields.open_mask(mbuf.getvalue(), digest) is None
    bomb_ihdr = _raw_chunk(b"IHDR", struct.pack(">IIBBBBB", 100000, 100000, 8, 0, 0, 0, 0))
    assert record_fields.open_mask(metadata.PNG_SIGNATURE + bomb_ihdr + _raw_chunk(b"IEND", b""), digest) is None

    b64 = base64.b64encode(mask_bytes).decode("ascii")
    holder = Image.new("RGB", (32, 32))
    holder.info["local-diffusion-mask"] = b64
    assert record_fields.embedded_mask_picture(holder, digest) is not None
    holder.info["auradream-mask"] = "not!base64"
    # Higher-priority corrupt mask does not fall back to legacy mask.
    assert record_fields.embedded_mask_picture(holder, digest) is None
    holder.info["auradream-mask"] = b64[:10] + "\n" + b64[10:]
    assert record_fields.embedded_mask_picture(holder, digest) is None
    holder.info["auradream-mask"] = b64
    assert record_fields.embedded_mask_picture(holder, digest) is not None


def test_fuzz_outpaint_and_mask_crop_sanitizers():
    rng = random.Random(_SEED + 7)
    weird_values = [
        None, "", "bad", "bbox16:32@1", "bbox16:032@1", "०,0,16,16>256x256",
        "0,0,16,16>256x256", "0,0,16,16>256x256\n", "0,0,0,16>256x256", "0,0,16,16>0x256",
        "edge-box3-r16:16,0,0,0@0", "edge-box3-r16:016,0,0,0@0", "UPPER:16,0,0,0@0",
        0, -1, True, False, 1.5, [], {},
        {"left": 16, "top": 0, "right": 0, "bottom": 0, "band": 0},
        {"left": True, "top": 0, "right": 0, "bottom": 0, "band": 0},
        {"left": 0, "top": 0, "right": 0, "bottom": 0, "band": 0},
        {"left": 16, "top": 0, "right": 0, "bottom": 0, "band": 9999},
        {"left": 15, "top": 0, "right": 0, "bottom": 0, "band": 0},
        {"left": 16 * 10**20, "top": 0, "right": 0, "bottom": 0, "band": 0},
        {"rule": "bbox16", "pad": 32, "tier": 1},
        {"rule": "bbox16", "pad": True, "tier": 1},
        {"rule": "bbox16", "pad": 32, "tier": 1, "box": [0, 0, 16, 16]},
        {"rule": "bbox16", "pad": 32, "tier": 1, "working": [256, 256]},
        {"rule": "bbox16", "pad": 32, "tier": 1, "box": [True, 0, 16, 16], "working": [256, 256]},
        {"rule": "bbox16", "pad": 32, "tier": 1, "box": [16, 0, 16, 16], "working": [256, 256]},
    ]
    fills = [None, "", "edge-box3-r16", "unknown-fill", "-bad", "BAD", "a" * 33, 123]
    for _ in range(400):
        v = rng.choice(weird_values)
        f = rng.choice(fills)
        co = record_fields.chunk_outpaint({"outpaint": v, "outpaint_fill": f})
        assert co is None or (isinstance(co, OutpaintSpec) and co.wellformed())
        if v is not None:
            assert record_fields.malformed_outpaint({"outpaint": v, "outpaint_fill": f}) == (co is None)
        cc = record_fields.chunk_mask_crop({"mask_crop": v})
        assert cc is None or (isinstance(cc[0], MaskCropSpec) and (cc[1] is None or isinstance(cc[1], Crop)))
        if v is not None:
            assert record_fields.malformed_mask_crop({"mask_crop": v}) == (cc is None)
        record_fields._canonical_outpaint(v if isinstance(v, str) or v is None else None)
        record_fields._canonical_mask_crop(v if isinstance(v, str) or v is None else None)
        assert record_fields.stored_mask_crop(v) is None or isinstance(record_fields.stored_mask_crop(v), str)
        assert record_fields.stored_mask_crop_box(v) is None or isinstance(record_fields.stored_mask_crop_box(v), str)

    # Exact mask hash verification on outpaint recovery and rebuild.
    spec = OutpaintSpec(fill="edge-box3-r16", left=16, top=0, right=0, bottom=0, band=0)
    real_mask = outpaint.mask(64, 64, spec)
    real_hash = record_fields.mask_hash(real_mask)
    line = f"cat\nSteps: 20{record_fields.outpaint_parameters(spec)}"
    assert record_fields.recovered_outpaint(line, 64, 64, real_hash, (48, 64)) == spec
    assert record_fields.recovered_outpaint(line, 64, 64, "0" * 64, (48, 64)) is None
    assert record_fields.recovered_outpaint(line, 64, 64, real_hash, (64, 64)) is None
    assert record_fields.recovered_outpaint(line, 64, 64, real_hash, (32, 64)) is None
    assert record_fields.rebuilt_outpaint_mask(64, 64, spec, real_hash) is not None
    assert record_fields.rebuilt_outpaint_mask(64, 64, spec, "0" * 64) is None
    assert record_fields.rebuilt_outpaint_mask(16, 64, spec, real_hash) is None

    # Mask crop parameters: prompt text never trusted; only settings line stripped/read.
    crop_spec = MaskCropSpec(rule="bbox16", pad=32, tier=1)
    injected = "a fox, Mask crop: bbox16:32@1\nNegative prompt: ugly, Mask crop: bbox16:32@1\nSteps: 20, Seed: 1"
    assert record_fields.parameters_mask_crop(injected) is None
    assert record_fields.without_mask_crop_parameters(injected) is None
    with_crop = injected + record_fields.mask_crop_parameters(crop_spec)
    assert record_fields.parameters_mask_crop(with_crop) == crop_spec
    stripped = record_fields.without_mask_crop_parameters(with_crop)
    assert stripped == injected
    # Proof refuses forged box and missing mask.
    painted = Image.new("L", (128, 128), 0)
    painted.paste(255, (32, 32, 64, 64))
    recovered = record_fields.recovered_mask_crop(with_crop, painted)
    assert recovered is not None and recovered[0] == crop_spec
    assert record_fields.proven_mask_crop(crop_spec, None) is None
    assert record_fields.proven_mask_crop(crop_spec, painted, Crop((0, 0, 16, 16), (256, 256))) is None
    assert record_fields.proven_mask_crop(crop_spec, Image.new("L", (128, 128), 0)) is None

    detailer_payload = _valid_detailer_dict()
    detailer_row = {"detailer": json.dumps(detailer_payload), "width": 256, "height": 256, "mask": "cd" * 32, "batch": 1}
    assert metadata.detailer_from_info(detailer_row, {"auradream": json.dumps({**detailer_row, "detailer": detailer_payload})}) is not None
    assert _chunk_kinds(_base_png_bytes()) == [b"IHDR", b"IDAT", b"IEND"]
