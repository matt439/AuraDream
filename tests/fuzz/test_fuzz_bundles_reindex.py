"""Deterministic fuzz and crash-injection tests for bundles and reindex.

Targets `backend/bundles/` (`crypto.py`, `export.py`, `archive.py`,
`browse_archive.py`, `__init__.py`) and `backend/reindex.py`.
"""
from __future__ import annotations

import dataclasses
import errno
import hashlib
import io
import json
import os
import random
import shutil
import sqlite3
import stat
import struct
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

from backend import bundles, reindex, storage
from backend.bundles import browse_archive, crypto
from backend.bundles.common import BrowseUnavailable, BundleError
from backend.schemas import GenerateRequest
from tests.helpers.bundle_helpers import (
    _inpaint_gallery,
    bundle_snapshot,
    export_all,
    save_source,
    use_destination,
)

CHUNK = 4096
SEED = 0xB01D_CAFE


# ---------------------------------------------------------------------------
# Local helpers
# ---------------------------------------------------------------------------


def _integrity_ok(db_path: Path) -> None:
    if not db_path.exists():
        return
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def _db_sequence(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT seq FROM sqlite_sequence WHERE name='images'"
        ).fetchone()
        return int(row[0]) if row else 0


def _seal_bytes(tmp_path: Path, data: bytes, password: str = "fuzz-pw",
                name: str = "sealed.ldbundle", chunk: int = CHUNK) -> Path:
    path = tmp_path / name
    with path.open("xb") as stream:
        writer = crypto.EncryptingWriter(stream, password, chunk=chunk)
        for start in range(0, len(data), 1000):
            writer.write(data[start:start + 1000])
        writer.finish()
    return path


def _minimal_db(path: Path, *, rows: list[dict] | None = None,
                extra_sql: str = "") -> bytes:
    """Build a small valid AuraDream SQLite DB and return its bytes."""
    if path.exists():
        path.unlink()
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(storage._SCHEMA)
        if extra_sql:
            conn.executescript(extra_sql)
        for row in rows or []:
            cols = ", ".join(row.keys())
            marks = ", ".join("?" for _ in row)
            conn.execute(f"INSERT INTO images ({cols}) VALUES ({marks})", tuple(row.values()))
        conn.commit()
    return path.read_bytes()


def _make_png_bytes(size: tuple[int, int] = (16, 16), color: tuple[int, int, int] = (10, 20, 30),
                    meta: dict | None = None) -> bytes:
    img = Image.new("RGB", size, color)
    info = PngImagePlugin.PngInfo()
    if meta is not None:
        info.add_text("auradream", json.dumps(meta))
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def _write_zip(path: Path, entries: list[tuple[str | zipfile.ZipInfo, bytes]],
               *, manifest: dict | bytes | None = None,
               compression: int = zipfile.ZIP_STORED) -> Path:
    """Write a custom ZIP archive with exact member names/ZipInfos and optional manifest."""
    file_map: dict[str, dict] = {}
    with zipfile.ZipFile(path, "w", compression=compression) as zf:
        for entry, data in entries:
            if isinstance(entry, zipfile.ZipInfo):
                name = entry.filename
                zf.writestr(entry, data)
            else:
                name = entry
                zf.writestr(name, data)
            file_map[name] = {
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        if manifest is None:
            manifest_bytes = json.dumps({
                "format": "auradream-gallery",
                "version": 1,
                "records": 0,
                "files": file_map,
            }).encode("utf-8")
            zf.writestr("manifest.json", manifest_bytes)
        elif isinstance(manifest, bytes):
            zf.writestr("manifest.json", manifest)
        else:
            zf.writestr("manifest.json", json.dumps(manifest).encode("utf-8"))
    return path


def _make_dest_with_existing(store, monkeypatch, tmp_path, name: str = "dest"):
    dest_settings = dataclasses.replace(
        store.settings,
        db_path=tmp_path / f"{name}.db",
        outputs_dir=tmp_path / f"{name}-outputs",
    )
    dest_settings.outputs_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage, "settings", dest_settings)
    storage.init_db()
    existing = [save_source("existing alpha", 101), save_source("existing beta", 102)]
    return dest_settings, existing


# ---------------------------------------------------------------------------
# 1. Crypto fuzzing (backend/bundles/crypto.py)
# ---------------------------------------------------------------------------


def test_fuzz_crypto_tampered_headers(tmp_path):
    rng = random.Random(SEED + 1)
    base_path = _seal_bytes(tmp_path, rng.randbytes(2 * CHUNK + 137))
    original = base_path.read_bytes()

    # Wrong magic, wrong version, out-of-range scrypt/chunk params.
    bad_headers: list[bytes] = [
        b"",
        original[:1],
        original[:len(crypto.MAGIC)],
        original[:crypto.HEADER_SIZE - 1],
        original[:crypto.HEADER_SIZE],  # header only, no ciphertext/tag
        b"WRONGMAG" + original[8:],
        b"ldbundle" + original[8:],
    ]
    for bad_ver in (0, 2, 3, 127, 255):
        b = bytearray(original)
        b[8] = bad_ver
        bad_headers.append(bytes(b))
    for bad_log2_n in (0, 1, 13, 19, 30, 255):
        b = bytearray(original)
        b[9] = bad_log2_n
        bad_headers.append(bytes(b))
    for bad_r in (0, 9, 255):
        b = bytearray(original)
        b[10] = bad_r
        bad_headers.append(bytes(b))
    for bad_p in (0, 5, 255):
        b = bytearray(original)
        b[11] = bad_p
        bad_headers.append(bytes(b))
    for bad_chunk in (0, 1, 4095, 16 * 1024 * 1024 + 1, 0xFFFFFFFF):
        b = bytearray(original)
        struct.pack_into(">I", b, 28, bad_chunk)
        bad_headers.append(bytes(b))

    # Random single-byte flips in salt (12..27), nonce prefix (32..39), check (40..55).
    for _ in range(18):
        b = bytearray(original)
        idx = rng.randrange(12, crypto.HEADER_SIZE)
        b[idx] ^= 1 << rng.randrange(8)
        bad_headers.append(bytes(b))

    for i, blob in enumerate(bad_headers):
        p = tmp_path / f"bad_hdr_{i}.ldbundle"
        p.write_bytes(blob)
        with pytest.raises(crypto.CryptoError):
            with crypto.DecryptingReader(p, "fuzz-pw") as reader:
                reader.read()


def test_fuzz_crypto_flipped_ciphertext_truncated_and_reordered(tmp_path):
    rng = random.Random(SEED + 2)
    payload = rng.randbytes(3 * CHUNK + 250)
    base_path = _seal_bytes(tmp_path, payload)
    original = base_path.read_bytes()
    head = crypto.HEADER_SIZE
    stride = CHUNK + crypto._TAG

    mutations: list[bytes] = []
    # Random bit flips across all chunks and tags.
    for _ in range(12):
        b = bytearray(original)
        idx = rng.randrange(head, len(b))
        b[idx] ^= 1 << rng.randrange(8)
        mutations.append(bytes(b))
    # Truncations at critical and random offsets.
    for cut in (
        head,
        head + 1,
        head + crypto._TAG - 1,
        head + stride - 1,
        head + stride,
        head + 3 * stride,  # drop final chunk
        len(original) - 1,
        len(original) - crypto._TAG,
        rng.randrange(head, len(original) - 1),
        rng.randrange(0, head),
    ):
        mutations.append(original[:cut])
    # Extensions and chunk reordering/duplication.
    mutations.append(original + b"\x00")
    mutations.append(original + rng.randbytes(16))
    mutations.append(original + original[head:head + stride])
    swapped = bytearray(original)
    c0, c1 = swapped[head:head + stride], swapped[head + stride:head + 2 * stride]
    swapped[head:head + stride], swapped[head + stride:head + 2 * stride] = c1, c0
    mutations.append(bytes(swapped))

    for i, blob in enumerate(mutations):
        p = tmp_path / f"mut_{i}.ldbundle"
        p.write_bytes(blob)
        with pytest.raises(crypto.CryptoError):
            with crypto.DecryptingReader(p, "fuzz-pw") as reader:
                reader.read()


def test_fuzz_crypto_wrong_and_edge_passwords(tmp_path):
    rng = random.Random(SEED + 3)
    right = "caf\u00e9-p\u00e4ss"
    path = _seal_bytes(tmp_path, b"secret payload " * 10, password=right)
    header = path.read_bytes()[:crypto.HEADER_SIZE]

    # NFD equivalent of the right password opens cleanly.
    with crypto.DecryptingReader(path, "cafe\u0301-pa\u0308ss") as reader:
        assert reader.read() == b"secret payload " * 10

    wrong_passwords: list[object] = [
        "",
        " ",
        right.upper(),
        right + " ",
        "wrong",
        "caf\u00e9-p\u00e4s",
        "\x00",
        None,
        12345,
        *[
            "".join(rng.choice("abcdef0123456789!@#$%éü") for _ in range(rng.randint(1, 20)))
            for _ in range(5)
        ],
    ]
    for bad in wrong_passwords:
        with pytest.raises(crypto.WrongPassword):
            crypto.check_password(header, bad)  # type: ignore[arg-type]
        with pytest.raises(crypto.WrongPassword):
            crypto.DecryptingReader(path, bad)  # type: ignore[arg-type]

    # Lone surrogate rejected without leaking codec/position details.
    with pytest.raises(crypto.CryptoError) as exc_info:
        crypto.check_password(header, "bad\ud800pw")
    assert "position" not in str(exc_info.value) and "codec" not in str(exc_info.value)

    # Short/corrupt headers refused by check_password before scrypt runs.
    for short in (b"", b"LDBUNDLE", header[:crypto.HEADER_SIZE - 1]):
        with pytest.raises(crypto.CryptoError):
            crypto.check_password(short, right)


def test_fuzz_crypto_roundtrip_random_writes_and_seeks(tmp_path):
    rng = random.Random(SEED + 4)
    for trial in range(6):
        size = rng.choice([0, 1, CHUNK - 1, CHUNK, CHUNK + 1, rng.randint(2, 4 * CHUNK)])
        data = rng.randbytes(size)
        path = tmp_path / f"rt_{trial}.ldbundle"
        with path.open("xb") as stream:
            writer = crypto.EncryptingWriter(stream, "rt-pw", chunk=CHUNK)
            pos = 0
            while pos < size:
                step = rng.randint(1, min(CHUNK + 500, size - pos))
                buf = bytearray(data[pos:pos + step])
                assert writer.write(buf) == step
                buf[:] = b"\xaa" * len(buf)  # caller buffer reuse
                pos += step
            writer.finish()
        with crypto.DecryptingReader(path, "rt-pw") as reader:
            assert reader.read() == data
            if size:
                for _ in range(5):
                    offset = rng.randint(0, size - 1)
                    count = rng.randint(1, min(700, size - offset))
                    reader.seek(offset, io.SEEK_SET)
                    assert reader.read(count) == data[offset:offset + count]
                reader.seek(0, io.SEEK_SET)
                out = bytearray(size)
                assert reader.readinto(out) == size
                assert bytes(out) == data
                with pytest.raises(OSError):
                    reader.seek(-1, io.SEEK_SET)


def test_fuzz_tampered_encrypted_bundle_leaves_gallery_intact(store, monkeypatch, tmp_path):
    rng = random.Random(SEED + 5)
    save_source("enc source", 1)
    exported = bundles.export_bundle(keep_gallery=True, password="correct-password")
    bundle_file = Path(exported["path"])
    assert crypto.is_encrypted(bundle_file)
    original = bundle_file.read_bytes()

    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    before = bundle_snapshot(store)

    tampered_cases: list[tuple[str, bytes, str | None]] = [
        ("wrong_pw", original, "wrong-password"),
        ("empty_pw", original, ""),
        ("wrong_magic", b"AURADRM!" + original[8:], "correct-password"),
        ("wrong_version", original[:8] + b"\x02" + original[9:], "correct-password"),
        ("bad_log2n", original[:9] + b"\x1f" + original[10:], "correct-password"),
        ("short_header", original[:20], "correct-password"),
        ("truncated_tail", original[:-13], "correct-password"),
        ("header_only", original[:crypto.HEADER_SIZE], "correct-password"),
    ]
    for k in range(4):
        b = bytearray(original)
        pos = rng.randrange(crypto.HEADER_SIZE, len(b))
        b[pos] ^= 1 << rng.randrange(8)
        tampered_cases.append((f"flip_{k}", bytes(b), "correct-password"))

    for label, blob, pw in tampered_cases:
        p = tmp_path / f"{label}.ldbundle"
        p.write_bytes(blob)
        with pytest.raises((BundleError, BrowseUnavailable)):
            bundles.import_bundle(p, password=pw)
        assert bundle_snapshot(store) == before
        _integrity_ok(dest_settings.db_path)

    # Wrong password / tampered header also cleanly refused by browse_archive.open_view.
    bad_dir = storage.bundle_directory()
    bad_dir.mkdir(parents=True, exist_ok=True)
    bad_name = "tampered-view.ldbundle"
    (bad_dir / bad_name).write_bytes(original[:8] + b"\x99" + original[9:])
    with pytest.raises((BundleError, BrowseUnavailable)):
        with browse_archive.open_view(bad_name, "correct-password"):
            pass
    assert bundle_snapshot(store) == before
    _integrity_ok(dest_settings.db_path)


# ---------------------------------------------------------------------------
# 2. Zip-slip, traversal, symlinks, duplicates & malformed manifests
# ---------------------------------------------------------------------------


_UNSAFE_MEMBERS = [
    "../evil.png",
    "../../evil.png",
    "images/../evil.png",
    "images/../../evil.png",
    "images/sub/evil.png",
    "/etc/passwd",
    "/images/evil.png",
    "C:\\evil.png",
    "C:/evil.png",
    "images\\evil.png",
    "images\\\\evil.png",
    "masks\\a.png",
    "images/CON.png",
    "images/nul.png",
    "images/LPT1.png",
    "images/COM9.png",
    "images/foo.png ",
    "images/foo.png.",
    "images/foo\x00.png",
    "images/foo\n.png",
    "images/foo:bar.png",
    "images/foo?.png",
    "images/foo*.png",
    "images/thumbnails/../evil.webp",
    "images/thumbnails/evil.png",
    "images/a.jpg",
    "masks/../evil.png",
    "masks/nothex.png",
    "masks/" + ("A" * 64) + ".png",
    "masks/" + ("a" * 63) + ".png",
    "other/a.png",
    "./database.sqlite3",
    "database.sqlite3/",
]


def test_fuzz_zip_slip_and_unsafe_members(store, monkeypatch, tmp_path):
    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    before = bundle_snapshot(store)
    db_bytes = _minimal_db(tmp_path / "empty.db")
    png_bytes = _make_png_bytes()

    for i, bad_name in enumerate(_UNSAFE_MEMBERS):
        bundle_path = tmp_path / f"unsafe_{i}.zip"
        _write_zip(bundle_path, [("database.sqlite3", db_bytes), (bad_name, png_bytes)])
        with pytest.raises(BundleError):
            bundles.import_bundle(bundle_path)
        assert bundle_snapshot(store) == before
        assert not (tmp_path / "evil.png").exists()
        assert not (dest_settings.outputs_dir.parent / "evil.png").exists()
        _integrity_ok(dest_settings.db_path)


def test_fuzz_zip_special_modes_duplicates_and_flags(store, monkeypatch, tmp_path):
    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    before = bundle_snapshot(store)
    db_bytes = _minimal_db(tmp_path / "empty.db")
    png_bytes = _make_png_bytes()

    archives: list[tuple[str, Path]] = []

    # Symlink, dir, FIFO, char/block device, socket.
    for label, mode in (
        ("symlink", stat.S_IFLNK | 0o777),
        ("dir", stat.S_IFDIR | 0o755),
        ("fifo", stat.S_IFIFO | 0o644),
        ("chr", stat.S_IFCHR | 0o644),
        ("blk", stat.S_IFBLK | 0o644),
        ("sock", stat.S_IFSOCK | 0o755),
    ):
        info = zipfile.ZipInfo("images/special.png")
        info.external_attr = mode << 16
        p = tmp_path / f"mode_{label}.zip"
        _write_zip(p, [("database.sqlite3", db_bytes), (info, png_bytes)])
        archives.append((label, p))

    # Exact and case-insensitive duplicates, duplicate manifest/database.
    import warnings
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
        for label, extra in (
            ("dup_exact", [("images/a.png", png_bytes), ("images/a.png", png_bytes)]),
            ("dup_case", [("images/a.png", png_bytes), ("images/A.png", png_bytes)]),
            ("dup_db", [("database.sqlite3", db_bytes)]),
        ):
            p = tmp_path / f"{label}.zip"
            _write_zip(p, [("database.sqlite3", db_bytes), *extra])
            archives.append((label, p))

        dup_manifest = tmp_path / "dup_manifest.zip"
        with zipfile.ZipFile(dup_manifest, "w") as zf:
            zf.writestr("database.sqlite3", db_bytes)
            m = json.dumps({"format": "auradream-gallery", "version": 1, "records": 0,
                            "files": {"database.sqlite3": {"size": len(db_bytes),
                                                           "sha256": hashlib.sha256(db_bytes).hexdigest()}}})
            zf.writestr("manifest.json", m)
            zf.writestr("manifest.json", m)
        archives.append(("dup_manifest", dup_manifest))

    # Encrypted flag bit set (patch raw ZIP headers since writestr clears flag_bits).
    p_enc = tmp_path / "flag_enc.zip"
    _write_zip(p_enc, [("database.sqlite3", db_bytes), ("images/a.png", png_bytes)])
    raw_enc = bytearray(p_enc.read_bytes())
    for sig, flag_off, name_off, hdr_len in (
        (b"PK\x03\x04", 6, 26, 30),
        (b"PK\x01\x02", 8, 28, 46),
    ):
        pos = raw_enc.find(sig)
        while pos != -1:
            name_len = struct.unpack_from("<H", raw_enc, pos + name_off)[0]
            if raw_enc[pos + hdr_len:pos + hdr_len + name_len] == b"images/a.png":
                flags = struct.unpack_from("<H", raw_enc, pos + flag_off)[0]
                struct.pack_into("<H", raw_enc, pos + flag_off, flags | 1)
            pos = raw_enc.find(sig, pos + 4)
    p_enc.write_bytes(bytes(raw_enc))
    archives.append(("flag_enc", p_enc))

    # Unsupported compression type (BZIP2).
    try:
        p_bz2 = tmp_path / "comp_bz2.zip"
        _write_zip(p_bz2, [("database.sqlite3", db_bytes), ("images/a.png", png_bytes)],
                   compression=zipfile.ZIP_BZIP2)
        archives.append(("comp_bz2", p_bz2))
    except NotImplementedError:
        pass

    # Directory member named with trailing slash.
    p_dir = tmp_path / "trailing_dir.zip"
    _write_zip(p_dir, [("database.sqlite3", db_bytes), ("images/", b"")])
    archives.append(("trailing_dir", p_dir))

    # Inflated compress_size metadata lying larger than file_size bound.
    p_ratio = tmp_path / "bad_ratio.zip"
    with zipfile.ZipFile(p_ratio, "w") as zf:
        zf.writestr("database.sqlite3", db_bytes)
        zf.writestr("images/a.png", b"x" * 2048)
        m = {
            "format": "auradream-gallery", "version": 1, "records": 0,
            "files": {
                "database.sqlite3": {"size": len(db_bytes), "sha256": hashlib.sha256(db_bytes).hexdigest()},
                "images/a.png": {"size": 2048, "sha256": hashlib.sha256(b"x" * 2048).hexdigest()},
            },
        }
        zf.writestr("manifest.json", json.dumps(m))
    # Patch central directory compress_size of images/a.png to exceed file_size + overhead.
    raw = bytearray(p_ratio.read_bytes())
    marker = b"PK\x01\x02"
    pos = raw.find(marker)
    while pos != -1:
        name_len = struct.unpack_from("<H", raw, pos + 28)[0]
        name = raw[pos + 46:pos + 46 + name_len]
        if name == b"images/a.png":
            struct.pack_into("<I", raw, pos + 20, 10_000)
            break
        pos = raw.find(marker, pos + 4)
    p_ratio.write_bytes(bytes(raw))
    archives.append(("bad_ratio", p_ratio))

    for label, archive_path in archives:
        with pytest.raises(BundleError, match="."):
            bundles.import_bundle(archive_path)
        assert bundle_snapshot(store) == before, f"{label} mutated destination"
        _integrity_ok(dest_settings.db_path)


def test_fuzz_malformed_manifests_and_archive_dbs(store, monkeypatch, tmp_path):
    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    before = bundle_snapshot(store)
    db_bytes = _minimal_db(tmp_path / "empty.db")
    db_entry = {"size": len(db_bytes), "sha256": hashlib.sha256(db_bytes).hexdigest()}

    cases: list[tuple[str, Path]] = []

    # Missing manifest.
    no_manifest = tmp_path / "no_manifest.zip"
    with zipfile.ZipFile(no_manifest, "w") as zf:
        zf.writestr("database.sqlite3", db_bytes)
    cases.append(("no_manifest", no_manifest))

    # Bad manifest payloads.
    bad_manifests: list[dict | bytes] = [
        b"{not json",
        b"\xff\xfe\x00",
        b"[]",
        b"null",
        b"42",
        b'"hello"',
        {"format": "wrong", "version": 1, "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": 0, "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": 5, "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": True, "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": "1", "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": 1, "records": 99, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": 1, "records": 0, "files": {}},
        {"format": "auradream-gallery", "version": 1, "records": 0, "files": {"database.sqlite3": "bad"}},
        {"format": "auradream-gallery", "version": 1, "records": 0,
         "files": {"database.sqlite3": {"size": len(db_bytes) + 1, "sha256": db_entry["sha256"]}}},
        {"format": "auradream-gallery", "version": 1, "records": 0,
         "files": {"database.sqlite3": {"size": len(db_bytes), "sha256": "0" * 64}}},
        {"format": "auradream-gallery", "version": 1, "records": 0,
         "files": {"database.sqlite3": {"size": True, "sha256": db_entry["sha256"]}}},
        # Version 3 without Tiled Refine / version 4 without spatial conditioning.
        {"format": "auradream-gallery", "version": 3, "records": 0, "files": {"database.sqlite3": db_entry}},
        {"format": "auradream-gallery", "version": 4, "records": 0, "files": {"database.sqlite3": db_entry}},
    ]
    for i, m in enumerate(bad_manifests):
        p = tmp_path / f"bad_man_{i}.zip"
        _write_zip(p, [("database.sqlite3", db_bytes)], manifest=m)
        cases.append((f"bad_man_{i}", p))

    # Corrupt/hostile SQLite databases inside an otherwise valid ZIP.
    hostile_dbs: list[tuple[str, bytes]] = [
        ("garbage_db", b"not a sqlite database at all"),
        ("truncated_db", db_bytes[:100]),
        ("empty_db_file", b""),
    ]
    # DB with images as a VIEW.
    view_db_path = tmp_path / "view.db"
    with closing(sqlite3.connect(view_db_path)) as conn:
        conn.execute("CREATE VIEW images AS SELECT 1 AS id")
        conn.commit()
    hostile_dbs.append(("images_view", view_db_path.read_bytes()))

    # DB with missing required columns.
    thin_db_path = tmp_path / "thin.db"
    with closing(sqlite3.connect(thin_db_path)) as conn:
        conn.execute("CREATE TABLE images (id INTEGER PRIMARY KEY, filename TEXT)")
        conn.commit()
    hostile_dbs.append(("thin_images", thin_db_path.read_bytes()))

    # DB with traversal filename inside images table.
    bad_row_db = _minimal_db(
        tmp_path / "bad_row.db",
        rows=[{
            "filename": "../escape.png", "prompt": "x", "negative_prompt": None,
            "width": 16, "height": 16, "steps": 1, "guidance_scale": 1.0, "mu": None,
            "seed": 1, "model_id": "m", "duration_ms": 0, "favorite": 0,
            "created_at": "2026-01-01T00:00:00+00:00",
        }],
    )
    hostile_dbs.append(("traversal_row", bad_row_db))

    # DB with generated column on masks table.
    gen_db_path = tmp_path / "gen.db"
    _minimal_db(gen_db_path)
    with closing(sqlite3.connect(gen_db_path)) as conn:
        conn.execute("DROP TABLE IF EXISTS masks")
        conn.execute(
            "CREATE TABLE masks (hash TEXT PRIMARY KEY, width INT, height INT, "
            "created_at TEXT, area INT GENERATED ALWAYS AS (width * height) VIRTUAL)"
        )
        conn.commit()
    hostile_dbs.append(("generated_col", gen_db_path.read_bytes()))

    for label, blob in hostile_dbs:
        p = tmp_path / f"db_{label}.zip"
        _write_zip(p, [("database.sqlite3", blob)])
        cases.append((label, p))

    for label, p in cases:
        with pytest.raises(BundleError):
            bundles.import_bundle(p)
        assert bundle_snapshot(store) == before, f"{label} mutated destination"
        _integrity_ok(dest_settings.db_path)


def test_fuzz_deeply_nested_manifest_raises_bundle_error(store, monkeypatch, tmp_path):
    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    db_bytes = _minimal_db(tmp_path / "empty.db")
    deep = (b"[" * 5000) + (b"]" * 5000)
    p = tmp_path / "deep_manifest.zip"
    _write_zip(p, [("database.sqlite3", db_bytes)], manifest=deep)
    with pytest.raises(BundleError):
        bundles.import_bundle(p)
    _integrity_ok(dest_settings.db_path)


def test_fuzz_browse_archive_edge_cases(store, tmp_path):
    rng = random.Random(SEED + 6)
    src = save_source("sunset mountains", 7)
    store.set_favorite(src.id, True)
    exported = bundles.export_bundle(keep_gallery=True)
    name = exported["name"]

    # Valid view fuzz queries.
    with browse_archive.open_view(name, None) as view:
        for _ in range(12):
            q = "".join(rng.choice("sunset\x00%_'\"\\*😀") for _ in range(rng.randint(0, 8)))
            res = view.images(q, "", rng.choice([True, False]), rng.choice([0, 1, 100]))
            assert res["total"] >= len(res["images"])
        thumb = view.thumbnail(src.id)
        assert thumb.startswith(b"RIFF") and b"WEBP" in thumb[:16]

    # Unsafe / missing / garbage files.
    for bad_name in ("../escape.zip", "nope.txt", "CON.zip"):
        with pytest.raises(BundleError):
            with browse_archive.open_view(bad_name, None):
                pass
    with pytest.raises(FileNotFoundError):
        with browse_archive.open_view("does-not-exist.zip", None):
            pass

    bundle_dir = storage.bundle_directory()
    garbage = bundle_dir / "garbage.zip"
    garbage.write_bytes(rng.randbytes(512))
    with pytest.raises(BundleError):
        with browse_archive.open_view("garbage.zip", None):
            pass


# ---------------------------------------------------------------------------
# 3. Crash-injection & monotonic IDs (export, import, reindex)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("err_factory", [
    lambda: OSError(errno.ENOSPC, "No space left on device"),
    lambda: OSError("disk error"),
])
def test_crash_export_bundle_preserves_gallery(store, monkeypatch, err_factory):
    s = save_source("exp src", 1)
    save_source("exp ref", 2, reference=[s.id])
    save_source("exp refine", 3, refine=s.id, strength=0.4)
    before = bundle_snapshot(store)
    bundle_dir = storage.bundle_directory()

    # 1. Crash during _backup -> nothing cleared, no .part left.
    with monkeypatch.context() as m:
        def boom(*a, **kw):
            raise err_factory()
        m.setattr(bundles, "_backup", boom)
        with pytest.raises(OSError):
            export_all()
    assert bundle_snapshot(store) == before
    assert not list(bundle_dir.glob("*.part"))
    _integrity_ok(store.settings.db_path)

    # 2. Crash during _verify_archive -> .part removed, gallery intact.
    with monkeypatch.context() as m:
        def boom(*a, **kw):
            raise err_factory()
        m.setattr(bundles, "_verify_archive", boom)
        with pytest.raises(OSError):
            export_all()
    assert bundle_snapshot(store) == before
    assert not list(bundle_dir.glob("*.part"))
    _integrity_ok(store.settings.db_path)

    # 3. Crash during os.fsync while writing the bundle -> .part removed, gallery intact.
    with monkeypatch.context() as m:
        real_fsync = os.fsync
        calls = {"n": 0}

        def fail_fsync(fd):
            calls["n"] += 1
            if calls["n"] == 1:
                raise err_factory()
            return real_fsync(fd)

        m.setattr(os, "fsync", fail_fsync)
        with pytest.raises(OSError):
            export_all()
    assert bundle_snapshot(store) == before
    assert not list(bundle_dir.glob("*.part"))
    _integrity_ok(store.settings.db_path)

    # 4. Crash during _remove_file in post-export clear -> bundle saved, files retained.
    with monkeypatch.context() as m:
        real_rm = bundles._remove_file
        rm_calls = {"n": 0}

        def fail_second_rm(path):
            rm_calls["n"] += 1
            if rm_calls["n"] == 2:
                raise err_factory()
            return real_rm(path)

        m.setattr(bundles, "_remove_file", fail_second_rm)
        result = export_all()
    assert result["cleared"] is False
    assert Path(result["path"]).is_file()
    assert result["retained"]
    _integrity_ok(store.settings.db_path)
    # Every surviving image row still has its PNG on disk.
    with closing(sqlite3.connect(store.settings.db_path)) as conn:
        surviving = conn.execute("SELECT filename FROM images").fetchall()
    for (filename,) in surviving:
        assert (store.settings.outputs_dir / filename).is_file()

    # 5. Crash during _replace_database in post-export clear -> DB stays intact.
    with monkeypatch.context() as m:
        def boom(*a, **kw):
            raise err_factory()
        m.setattr(bundles, "_replace_database", boom)
        result2 = bundles.export_bundle(expected=bundles.preview()["records"])
    assert result2["cleared"] is False
    assert "cleanup_error" in result2
    assert Path(result2["path"]).is_file()
    _integrity_ok(store.settings.db_path)


@pytest.mark.parametrize("err_factory", [
    lambda: OSError(errno.ENOSPC, "No space left on device"),
    lambda: OSError("disk error"),
])
def test_crash_import_bundle_rolls_back_cleanly(store, monkeypatch, tmp_path, err_factory):
    _inpaint_gallery()
    save_source("extra", 3)
    bundle_path = Path(bundles.export_bundle(keep_gallery=True)["path"])

    dest_settings, _existing = _make_dest_with_existing(store, monkeypatch, tmp_path)
    before = bundle_snapshot(store)

    # 1. Crash during _rewrite_all.
    with monkeypatch.context() as m:
        def boom(*a, **kw):
            raise err_factory()
        m.setattr(bundles, "_rewrite_all", boom)
        with pytest.raises(OSError):
            bundles.import_bundle(bundle_path)
    assert bundle_snapshot(store) == before
    _integrity_ok(dest_settings.db_path)

    # 2. Crash inside _install on the 1st, 2nd, and 3rd target file.
    for fail_at in (1, 2, 3):
        with monkeypatch.context() as m:
            real_install = bundles._install
            seen = {"n": 0}

            def fail_install(source, target, installed, _fail_at=fail_at, _seen=seen, _real=real_install):
                _seen["n"] += 1
                if _seen["n"] == _fail_at:
                    raise err_factory()
                return _real(source, target, installed)

            m.setattr(bundles, "_install", fail_install)
            with pytest.raises(OSError):
                bundles.import_bundle(bundle_path)
        assert bundle_snapshot(store) == before, f"install crash at #{fail_at} leaked state"
        _integrity_ok(dest_settings.db_path)

    # 3. Crash inside _claim forces copy fallback; failing fsync too rolls back.
    with monkeypatch.context() as m:
        def fail_claim(src, dst):
            raise err_factory()
        real_fsync = os.fsync

        def fail_fsync(fd):
            raise err_factory()

        m.setattr(bundles, "_claim", fail_claim)
        m.setattr(os, "fsync", fail_fsync)
        with pytest.raises(OSError):
            bundles.import_bundle(bundle_path)
        m.setattr(os, "fsync", real_fsync)
    assert bundle_snapshot(store) == before
    assert not list(dest_settings.outputs_dir.rglob("*.part"))
    _integrity_ok(dest_settings.db_path)

    # 4. Crash inside _replace_database after all files were installed -> full rollback.
    with monkeypatch.context() as m:
        def boom(*a, **kw):
            raise err_factory()
        m.setattr(bundles, "_replace_database", boom)
        with pytest.raises(OSError):
            bundles.import_bundle(bundle_path)
    assert bundle_snapshot(store) == before
    _integrity_ok(dest_settings.db_path)

    # 5. Recovery: clean import after all crashes succeeds completely.
    imported = bundles.import_bundle(bundle_path)
    assert imported["imported"] == 3
    _integrity_ok(dest_settings.db_path)


def test_monotonic_ids_across_clear_and_import(store):
    rng = random.Random(SEED + 7)
    max_seen_id = 0
    saved_bundles: list[tuple[Path, int]] = []

    for round_idx in range(3):
        count = rng.randint(2, 4)
        ids = []
        for i in range(count):
            rec = save_source(f"round {round_idx} item {i}", seed=round_idx * 100 + i)
            assert rec.id > max_seen_id
            max_seen_id = rec.id
            ids.append(rec.id)
        exported = bundles.export_bundle(expected=bundles.preview()["records"])
        assert exported["cleared"] is True
        with closing(sqlite3.connect(store.settings.db_path)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 0
        _integrity_ok(store.settings.db_path)
        assert _db_sequence(store.settings.db_path) >= max_seen_id
        saved_bundles.append((Path(exported["path"]), count))

    # Re-import all cleared bundles and ensure every new ID stays strictly monotonic.
    for bundle_path, expected_count in saved_bundles:
        prev_max = max_seen_id
        imported = bundles.import_bundle(bundle_path)
        assert imported["imported"] == expected_count
        assert imported["first_id"] > prev_max
        assert imported["last_id"] >= imported["first_id"]
        max_seen_id = imported["last_id"]
        _integrity_ok(store.settings.db_path)


def test_crash_reindex_copy_in_and_merge_database(store, monkeypatch, tmp_path):
    mine = store.settings
    monkeypatch.setattr(reindex, "settings", mine)

    # Create a separate source gallery with 2 images.
    src_dir = tmp_path / "src-outputs"
    src_dir.mkdir()
    src_db = tmp_path / "src.db"
    other = dataclasses.replace(mine, db_path=src_db, outputs_dir=src_dir)
    monkeypatch.setattr(storage, "settings", other)
    storage.init_db()
    made = [
        storage.save_image(
            Image.new("RGB", (32, 32), (10 + i * 40, 20, 30)),
            GenerateRequest(prompt=f"src {i}", width=256, height=256, steps=4),
            seed=10 + i, duration_ms=100, model_id="test/model",
        )
        for i in range(2)
    ]
    src_bytes = {m.filename: (src_dir / m.filename).read_bytes() for m in made}
    monkeypatch.setattr(storage, "settings", mine)

    # 1. Crash during _copy_in's os.fsync -> no .part, source untouched, DB ok.
    with monkeypatch.context() as m:
        def fail_fsync(fd):
            raise OSError(errno.ENOSPC, "No space left on device")
        m.setattr(os, "fsync", fail_fsync)
        with pytest.raises(OSError):
            reindex.reindex(src_dir)
    assert not list(mine.outputs_dir.glob("*.part"))
    assert {k: (src_dir / k).read_bytes() for k in src_bytes} == src_bytes
    _integrity_ok(mine.db_path)

    # 2. Crash during storage.import_file in merge_database -> copied target cleaned up.
    with monkeypatch.context() as m:
        def fail_import(values):
            raise OSError(errno.ENOSPC, "No space left on device")
        m.setattr(storage, "import_file", fail_import)
        with pytest.raises(OSError):
            reindex.reindex(src_dir, database=src_db)
    assert not (mine.outputs_dir / made[0].filename).exists()
    assert not (mine.outputs_dir / made[1].filename).exists()
    _integrity_ok(mine.db_path)

    # 3. Clean merge_database succeeds afterwards.
    counts = reindex.reindex(src_dir, database=src_db)
    assert counts["indexed"] == 2
    assert store.list_images()[1] == 2
    _integrity_ok(mine.db_path)


def test_crash_reindex_index_file_cleans_up_copied_target(store, monkeypatch, tmp_path):
    mine = store.settings
    monkeypatch.setattr(reindex, "settings", mine)

    src_dir = tmp_path / "src-outputs"
    src_dir.mkdir()
    other = dataclasses.replace(mine, db_path=tmp_path / "src.db", outputs_dir=src_dir)
    monkeypatch.setattr(storage, "settings", other)
    storage.init_db()
    storage.save_image(
        Image.new("RGB", (32, 32), (80, 90, 100)),
        GenerateRequest(prompt="orphan check", width=256, height=256, steps=4),
        seed=55, duration_ms=10, model_id="test/model",
    )
    monkeypatch.setattr(storage, "settings", mine)

    with monkeypatch.context() as m:
        def fail_index(*a, **kw):
            raise OSError(errno.ENOSPC, "No space left on device")
        m.setattr(storage, "index_file", fail_index)
        with pytest.raises(OSError):
            reindex.reindex(src_dir)

    _integrity_ok(mine.db_path)
    # Retry should succeed instead of skipping the orphaned copy as a conflict.
    counts = reindex.reindex(src_dir)
    assert counts["indexed"] == 1 and counts["conflicts"] == 0


def test_fuzz_reindex_corrupt_pngs_and_masks(store, monkeypatch, tmp_path):
    rng = random.Random(SEED + 8)
    mine = store.settings
    monkeypatch.setattr(reindex, "settings", mine)
    src = tmp_path / "messy"
    src.mkdir()
    masks_dir = src / storage.MASKS_DIR
    masks_dir.mkdir()

    # One valid PNG so we confirm recovery keeps working alongside junk.
    other = dataclasses.replace(mine, db_path=tmp_path / "other.db", outputs_dir=src)
    monkeypatch.setattr(storage, "settings", other)
    storage.init_db()
    good = storage.save_image(
        Image.new("RGB", (32, 32), (12, 34, 56)),
        GenerateRequest(prompt="valid survivor", width=256, height=256, steps=4),
        seed=99, duration_ms=10, model_id="test/model",
    )
    monkeypatch.setattr(storage, "settings", mine)

    # Junk PNGs.
    (src / "01_garbage.png").write_bytes(rng.randbytes(256))
    (src / "02_empty.png").write_bytes(b"")
    (src / "03_bad_json.png").write_bytes(_make_png_bytes(meta=None))
    img = Image.new("RGB", (16, 16), (1, 2, 3))
    info = PngImagePlugin.PngInfo()
    info.add_text("auradream", "{broken json")
    img.save(src / "04_corrupt_chunk.png", format="PNG", pnginfo=info)
    (src / "05_list_chunk.png").write_bytes(
        _make_png_bytes(meta=[1, 2, 3])  # type: ignore[arg-type]
    )
    (src / "06_bad_upscaler.png").write_bytes(_make_png_bytes(meta={
        "prompt": "p", "steps": 4, "guidance_scale": 1.0, "seed": 1, "model": "m",
        "upscaler": "definitely-invalid",
    }))
    (src / "07_bad_crop.png").write_bytes(_make_png_bytes(meta={
        "prompt": "p", "steps": 4, "guidance_scale": 1.0, "seed": 1, "model": "m",
        "crop_anchor": "diagonal-moon",
    }))
    (src / "08_bad_exec.png").write_bytes(_make_png_bytes(meta={
        "prompt": "p", "steps": 4, "guidance_scale": 1.0, "seed": 1, "model": "m",
        "execution": {"bad": True},
    }))

    # Bad mask files.
    (masks_dir / "not-a-hash.png").write_bytes(_make_png_bytes())
    (masks_dir / ("a" * 64 + ".png")).write_bytes(_make_png_bytes())  # RGB, wrong hash
    buf = io.BytesIO()
    Image.new("L", (16, 16), 255).save(buf, format="PNG")
    (masks_dir / ("b" * 64 + ".png")).write_bytes(buf.getvalue())  # L, wrong hash

    # Dry run changes nothing.
    dry = reindex.reindex(src, dry_run=True, out=io.StringIO())
    assert dry["indexed"] == 1
    assert dry["bad_masks"] == 3
    assert store.list_images()[1] == 0

    # Real run indexes the valid PNG and skips all junk cleanly.
    real = reindex.reindex(src, out=io.StringIO())
    assert real["indexed"] == 1
    assert real["bad_masks"] == 3
    assert store.list_images()[1] == 1
    assert store.list_images()[0][0].filename == good.filename
    _integrity_ok(mine.db_path)
    shutil.rmtree(src)
