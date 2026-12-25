"""Targeted mutation-killing tests for `backend.storage` (lines 900-1850)."""
from __future__ import annotations

import contextlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PIL import Image

from backend import grid, storage
from backend.schemas import GenerateRequest, Outpaint


def _base_meta(**overrides) -> dict:
    meta = {
        "prompt": "a calm lake",
        "steps": 8,
        "guidance_scale": 0.0,
        "seed": 1,
        "model": "test/model",
    }
    meta.update(overrides)
    return meta


def _mask(fill: int = 255) -> Image.Image:
    image = Image.new("L", (16, 16), 0)
    image.paste(fill, (4, 4, 12, 12))
    return image


def _holds(store) -> set[tuple[str, str]]:
    with store._session() as conn:
        return {
            (row["hash"], row["job_id"])
            for row in conn.execute("SELECT hash, job_id FROM mask_holds").fetchall()
        }


# ---------------------------------------------------------------------------
# L1505: index_file — `"content_hash": digest or meta.get("hash")`
# ---------------------------------------------------------------------------

def test_index_file_content_hash_precedence(store):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    # digest=None falls back to meta["hash"]
    from_meta_none = store.index_file(
        "none.png", _base_meta(hash="meta-when-none"), 16, 16, now, digest=None,
    )
    assert from_meta_none.content_hash == "meta-when-none"

    # digest="" also falls back to meta["hash"]
    from_meta_empty = store.index_file(
        "empty.png", _base_meta(hash="meta-when-empty"), 16, 16, now, digest="",
    )
    assert from_meta_empty.content_hash == "meta-when-empty"

    # non-empty digest wins over a different meta["hash"]
    from_digest_override = store.index_file(
        "override.png", _base_meta(hash="stale-meta-hash"), 16, 16, now, digest="decoded-digest",
    )
    assert from_digest_override.content_hash == "decoded-digest"

    # non-empty digest is kept when meta has no "hash"
    from_digest_only = store.index_file(
        "only.png", _base_meta(), 16, 16, now, digest="digest-only",
    )
    assert from_digest_only.content_hash == "digest-only"


# ---------------------------------------------------------------------------
# L1544: thumbnail_for — `if not path.exists() and not png.with_suffix(".webp").is_file():`
# ---------------------------------------------------------------------------

def test_thumbnail_for_existence_matrix(store, monkeypatch):
    real_encode = storage._encode_thumb
    calls: list[Path] = []

    def spy_encode(image, path):
        calls.append(path)
        return real_encode(image, path)

    monkeypatch.setattr(storage, "_encode_thumb", spy_encode)
    outputs = store.settings.outputs_dir
    thumbs = outputs / "thumbnails"
    thumbs.mkdir(exist_ok=True)
    img = Image.new("RGB", (32, 32), (10, 20, 30))

    # Neither thumbnail nor legacy webp exists -> encodes and places thumbnail.
    store.thumbnail_for(img, "neither.png")
    assert calls == [thumbs / "neither.webp"]
    assert (thumbs / "neither.webp").is_file()

    # Thumbnail already exists, legacy webp missing -> does not encode or overwrite.
    calls.clear()
    existing_thumb = thumbs / "thumb_only.webp"
    existing_thumb.write_bytes(b"existing-thumb")
    store.thumbnail_for(img, "thumb_only.png")
    assert calls == []
    assert existing_thumb.read_bytes() == b"existing-thumb"

    # Legacy webp exists alongside PNG, thumbnail missing -> does not encode; moves legacy.
    calls.clear()
    (outputs / "legacy_with_png.png").write_bytes(b"png-bytes")
    legacy_with_png = outputs / "legacy_with_png.webp"
    legacy_with_png.write_bytes(b"legacy-bytes")
    store.thumbnail_for(img, "legacy_with_png.png")
    assert calls == []
    assert not legacy_with_png.exists()
    assert (thumbs / "legacy_with_png.webp").read_bytes() == b"legacy-bytes"

    # Legacy webp exists without PNG, thumbnail missing -> does not encode or create thumbnail.
    calls.clear()
    legacy_only = outputs / "legacy_only.webp"
    legacy_only.write_bytes(b"legacy-only-bytes")
    store.thumbnail_for(img, "legacy_only.png")
    assert calls == []
    assert not (thumbs / "legacy_only.webp").exists()
    assert legacy_only.read_bytes() == b"legacy-only-bytes"


# ---------------------------------------------------------------------------
# L1687: _store_mask — `if not encoded and not path.is_file():`
# ---------------------------------------------------------------------------

def test_store_mask_reencodes_if_swept_before_lock(store, monkeypatch):
    mask = _mask()
    digest = storage.mask_hash(mask)
    path = store.masks_dir() / f"{digest}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Pre-create file so the initial check outside the lock sees it (encoded=False).
    mask.save(path, format="PNG")

    real_hold = storage.gallery_lock.hold
    swept = False

    @contextlib.contextmanager
    def sweeping_hold(db_path, wait=None):
        nonlocal swept
        with real_hold(db_path, wait=wait):
            if not swept:
                swept = True
                path.unlink(missing_ok=True)
            yield

    monkeypatch.setattr(storage.gallery_lock, "hold", sweeping_hold)

    stored_digest, created = store.store_mask(mask)
    assert stored_digest == digest
    assert created is True
    assert path.is_file()
    assert store.mask_path(digest) == path


def test_store_mask_save_count_without_race(store, monkeypatch):
    mask = _mask(200)
    real_save = Image.Image.save
    part_saves: list[Path] = []

    def spy_save(self, fp, *args, **kwargs):
        if isinstance(fp, Path) and fp.name.endswith(".png.part"):
            part_saves.append(fp)
        return real_save(self, fp, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", spy_save)

    # Fresh mask: encoded=True and path missing inside lock -> must NOT save a second time.
    digest, created = store.store_mask(mask)
    assert created is True
    assert len(part_saves) == 1

    # Already stored mask: encoded=False and path present inside lock -> must NOT save at all.
    part_saves.clear()
    digest_again, created_again = store.store_mask(mask)
    assert digest_again == digest
    assert created_again is False
    assert part_saves == []


# ---------------------------------------------------------------------------
# L1695: _store_mask — `created = conn.execute(...).rowcount == 1`
# ---------------------------------------------------------------------------

def test_store_mask_rowcount_sets_created_and_refreshes_timestamp(store):
    mask = _mask(180)
    digest = storage.mask_hash(mask)
    path = store.masks_dir() / f"{digest}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    # File exists on disk without a DB row, so `encoded` is False and the return
    # value comes straight from `rowcount == 1`.
    mask.save(path, format="PNG")

    got_digest, created = store.store_mask(mask)
    assert got_digest == digest
    assert created is True

    old_ts = "2020-01-01T00:00:00+00:00"
    with store._session() as conn:
        conn.execute("UPDATE masks SET created_at = ? WHERE hash = ?", (old_ts, digest))

    # Both file and row exist: `created` must be False and `created_at` refreshed.
    got_digest_again, created_again = store.store_mask(mask)
    assert got_digest_again == digest
    assert created_again is False
    with store._session() as conn:
        updated_ts = conn.execute(
            "SELECT created_at FROM masks WHERE hash = ?", (digest,),
        ).fetchone()["created_at"]
    assert updated_ts > old_ts


# ---------------------------------------------------------------------------
# L1709: _store_mask — `if not committed: _unlink(partial)`
# ---------------------------------------------------------------------------

def test_store_mask_unlinks_partial_on_pre_commit_error(store):
    mask = _mask(120)
    digest = storage.mask_hash(mask)
    path = store.masks_dir() / f"{digest}.png"
    partial = path.with_name(path.name + ".part")

    with store._session() as conn:
        conn.execute(
            "CREATE TRIGGER fail_mask_insert BEFORE INSERT ON masks "
            "BEGIN SELECT RAISE(ABORT, 'simulated db error'); END"
        )

    with pytest.raises(sqlite3.IntegrityError, match="simulated db error"):
        store.store_mask(mask)

    assert not partial.exists()
    assert not path.exists()
    assert store.mask_size(digest) is None


def test_store_mask_keeps_partial_on_post_commit_error(store, monkeypatch):
    mask = _mask(140)
    digest = storage.mask_hash(mask)
    path = store.masks_dir() / f"{digest}.png"
    partial = path.with_name(path.name + ".part")

    def fail_rename(_src, _dst, attempts=5):
        raise PermissionError("simulated rename failure")

    monkeypatch.setattr(storage, "_rename_with_retry", fail_rename)

    with pytest.raises(PermissionError, match="simulated rename failure"):
        store.store_mask(mask)

    # Row committed, so partial is the only copy and must be preserved.
    assert partial.is_file()
    assert not path.exists()
    assert store.mask_size(digest) == (mask.width, mask.height)


# ---------------------------------------------------------------------------
# L1739: stamp_outpaints — `if request.outpaint is None or request.refine is None:`
# ---------------------------------------------------------------------------

def test_stamp_outpaints_skips_non_outpaint_and_refineless(store, monkeypatch):
    real_store_mask = storage.store_mask
    stored_calls: list[Image.Image] = []

    def spy_store_mask(image):
        stored_calls.append(image)
        return real_store_mask(image)

    monkeypatch.setattr(storage, "store_mask", spy_store_mask)

    plain = grid.Cell(
        request=GenerateRequest(prompt="plain", width=256, height=256, steps=8),
        seed=1,
    )
    refine_only = grid.Cell(
        request=GenerateRequest(
            prompt="refine", width=256, height=256, steps=8, refine=1, strength=0.5,
        ),
        seed=2,
    )
    outpaint_without_refine = grid.Cell(
        request=GenerateRequest(
            prompt="orphan", width=288, height=256, steps=8, refine=1, strength=0.9,
            outpaint=Outpaint(left=32),
        ).model_copy(update={"refine": None}),
        seed=3,
    )
    valid_outpaint = grid.Cell(
        request=GenerateRequest(
            prompt="extend", width=288, height=256, steps=8, refine=1, strength=0.9,
            outpaint=Outpaint(left=32),
        ),
        seed=4,
    )

    result = store.stamp_outpaints([plain, refine_only, outpaint_without_refine])
    assert [cell.request.mask for cell in result] == [None, None, None]
    assert stored_calls == []

    stamped = store.stamp_outpaints([refine_only, outpaint_without_refine, valid_outpaint])
    assert stamped[0].request.mask is None
    assert stamped[1].request.mask is None
    assert stamped[2].request.mask is not None
    assert len(stamped[2].request.mask) == 64
    assert len(stored_calls) == 1
    assert store.mask_path(stamped[2].request.mask).is_file()


# ---------------------------------------------------------------------------
# L1774: hold_masks — `if not wanted: return []`
# ---------------------------------------------------------------------------

def test_hold_masks_empty_short_circuits_without_db_session(store, monkeypatch):
    real_session = storage._session
    sessions_opened = 0

    def spy_session():
        nonlocal sessions_opened
        sessions_opened += 1
        return real_session()

    monkeypatch.setattr(storage, "_session", spy_session)
    assert store.hold_masks("job-empty", []) == []
    assert sessions_opened == 0

    monkeypatch.setattr(storage, "_session", real_session)
    digest, _ = store.store_mask(_mask(210))
    missing = "0" * 64
    assert store.hold_masks("job-real", [digest, missing]) == [missing]
    assert _holds(store) == {(digest, "job-real")}


# ---------------------------------------------------------------------------
# L1791: release_masks — `if job_id is None:`
# ---------------------------------------------------------------------------

def test_release_masks_single_job_vs_empty_string_vs_none(store):
    digest_a, _ = store.store_mask(_mask(220))
    digest_b, _ = store.store_mask(_mask(230))

    store.hold_masks("job-a", [digest_a])
    store.hold_masks("job-b", [digest_b])
    store.hold_masks("", [digest_a])

    # Releasing a named job removes only that job's holds.
    store.release_masks("job-a")
    assert _holds(store) == {(digest_b, "job-b"), (digest_a, "")}

    # Releasing "" is not treated as None (must not clear other jobs).
    store.release_masks("")
    assert _holds(store) == {(digest_b, "job-b")}

    # Releasing None clears all remaining holds.
    store.hold_masks("job-c", [digest_a])
    store.release_masks(None)
    assert _holds(store) == set()
