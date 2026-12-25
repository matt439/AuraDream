"""A bundle view owns verified input and memory only, including for encrypted archives."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from backend.bundles import archive as bundle_archive, browse_archive as bundle_browse_archive, leases as bundle_leases
from backend import bundles, storage
from tests.helpers.bundle_helpers import bundle_snapshot, save_source


def test_browse_paged_starred_filters_and_settings_are_archive_local(store, monkeypatch):
    images = [save_source(f"Straße %_{number}", number, negative_prompt="rain") for number in range(26)]
    chosen = images[3]
    store.set_favorite(chosen.id, True)
    archive = bundles.export_bundle(expected=26, keep_gallery=True)
    store.set_favorite(chosen.id, False)
    before = bundle_snapshot(store)
    # The archived settings validator must never query the working gallery's
    # thumbnail or calculate a staging directory even for a plain archive.
    def unexpected(*args, **kwargs):
        pytest.fail("browsing reached the live gallery or staging")
    monkeypatch.setattr(storage, "_thumb_path", unexpected)
    monkeypatch.setattr(storage, "bundle_staging_dir", unexpected)
    path = Path(archive["path"])
    with bundle_browse_archive.open_view(path.name, None) as view:
        rows = view.images("", "", False, 0)
        assert rows["total"] == 26 and len(rows["images"]) == 24
        assert rows["images"][0]["id"] == images[-1].id
        assert [row["id"] for row in view.images("", "", False, 24)["images"]] == [images[1].id, images[0].id]
        one = view.images("STRASSE %_", "N-ON", True, 0)
        assert one["total"] == 1
        assert one["images"][0]["id"] == chosen.id
        assert one["images"][0]["settings"]["negative_prompt"] == "rain"
        assert one["images"][0]["settings"]["seed"] == 3
        assert "url" not in one["images"][0]["settings"]
        assert view.images("", "missing run", False, 0)["total"] == 0
        with Image.open(io.BytesIO(view.thumbnail(chosen.id))) as image:
            assert image.format == "WEBP" and max(image.size) <= storage.THUMB_SIDE
            assert "exif" not in image.info and "xmp" not in image.info
        with pytest.raises(KeyError):
            view.thumbnail(5000)
        with pytest.raises(bundle_leases.LeaseBusy):
            with bundle_leases.downloads.exclusive(path):
                pass
    assert not bundle_leases.downloads.leased(path)
    assert bundle_snapshot(store) == before


def test_protected_browse_errors_release_claim_without_creating_plaintext(store, monkeypatch):
    row = save_source("unpublished treasure")
    path = Path(bundles.export_bundle(expected=1, password="secret")["path"])
    files = sorted(file for file in path.parent.rglob("*") if file.is_file())
    with pytest.raises(bundles.BundleError, match="password-protected"):
        with bundle_browse_archive.open_view(path.name, None):
            pass
    with pytest.raises(bundles.BundleError, match="incorrect"):
        with bundle_browse_archive.open_view(path.name, "wrong"):
            pass
    assert not bundle_leases.downloads.leased(path)
    with bundle_browse_archive.open_view(path.name, "secret") as view:
        assert view.images("treasure", "", False, 0)["images"][0]["id"] == row.id
        assert view.thumbnail(row.id).startswith(b"RIFF")
        assert sorted(file for file in path.parent.rglob("*") if file.is_file()) == files
    monkeypatch.setattr(bundle_archive, "_BROWSE_DATABASE_MAX", 1)
    with pytest.raises(bundles.BundleError, match="limit for browsing in memory"):
        with bundle_browse_archive.open_view(path.name, "secret"):
            pass
    assert not bundle_leases.downloads.leased(path)
    assert sorted(file for file in path.parent.rglob("*") if file.is_file()) == files


def test_verified_png_required_before_any_records_and_again_on_read(store, monkeypatch):
    row = save_source()
    path = Path(bundles.export_bundle(expected=1)["path"])
    with bundle_browse_archive.open_view(path.name, None) as view:
        original_read = zipfile.ZipFile.read
        def changed_read(archive, name, *args):
            data = original_read(archive, name, *args)
            return data + b"changed" if name == "images/" + row.filename else data
        monkeypatch.setattr(zipfile.ZipFile, "read", changed_read)
        with pytest.raises(bundles.BundleError, match="changed since it was opened"):
            view.thumbnail(row.id)
    with zipfile.ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    with pytest.raises(bundles.BundleError, match="invalid size or checksum"):
        with bundle_browse_archive.open_view(path.name, None):
            pytest.fail("unverified records were exposed")
    assert not bundle_leases.downloads.leased(path)

def test_closed_during_verify_and_oversized_source_release_archive(store, monkeypatch):
    save_source()
    path = Path(bundles.export_bundle(expected=1)["path"])
    calls = iter([False, True])
    with pytest.raises(bundles.BundleError, match="view was closed"):
        with bundle_browse_archive.open_view(path.name, None, cancelled=lambda: next(calls)):
            pytest.fail("cancelled view was exposed")
    assert not bundle_leases.downloads.leased(path)
    monkeypatch.setattr(bundle_browse_archive, "_THUMB_SOURCE_PIXELS", 255 * 255)
    monkeypatch.setattr(bundle_browse_archive.bundle_images, "_inspect_source",
                        lambda *args: pytest.fail("oversized source was decoded"))
    with pytest.raises(bundles.BundleError, match="too large to browse"):
        with bundle_browse_archive.open_view(path.name, None):
            pytest.fail("oversized view was exposed")
    assert not bundle_leases.downloads.leased(path)


def test_bundle_sqlite_rejects_views_and_generated_columns(tmp_path):
    import sqlite3
    from contextlib import closing
    from backend.bundles import common as bundle_common

    def make_db(name: str, ddl: str) -> bytes:
        db_path = tmp_path / name
        with closing(sqlite3.connect(db_path)) as conn:
            conn.executescript(ddl)
            conn.commit()
        return db_path.read_bytes()

    cols = (
        "id INTEGER PRIMARY KEY, filename TEXT, prompt TEXT, negative_prompt TEXT, "
        "width INTEGER, height INTEGER, steps INTEGER, guidance_scale REAL, mu REAL, "
        "seed INTEGER, model_id TEXT, duration_ms INTEGER, favorite INTEGER, created_at TEXT"
    )
    view_db = make_db(
        "view.sqlite3",
        f"CREATE TABLE real_images ({cols}); "
        "CREATE VIEW images AS SELECT *, hex(zeroblob(5000000)) AS bomb FROM real_images;",
    )
    with pytest.raises(bundles.BundleError, match="no usable AuraDream gallery tables|not a plain table"):
        bundle_browse_archive._catalogue(view_db)
    with pytest.raises(bundles.BundleError, match="not a plain table"):
        bundle_common._rows(tmp_path / "view.sqlite3")

    gen_img_db = make_db(
        "gen_img.sqlite3",
        f"CREATE TABLE images ({cols}, bomb TEXT GENERATED ALWAYS AS (hex(zeroblob(5000000))) VIRTUAL);",
    )
    with pytest.raises(bundles.BundleError, match="generated or hidden columns"):
        bundle_browse_archive._catalogue(gen_img_db)
    with pytest.raises(bundles.BundleError, match="generated or hidden columns"):
        bundle_common._rows(tmp_path / "gen_img.sqlite3")

    gen_mask_db = make_db(
        "gen_mask.sqlite3",
        f"CREATE TABLE images ({cols}); "
        "CREATE TABLE masks (hash TEXT GENERATED ALWAYS AS (hex(zeroblob(5000000))) VIRTUAL, "
        "width INTEGER, height INTEGER, created_at TEXT);",
    )
    with pytest.raises(bundles.BundleError, match="generated or hidden columns"):
        bundle_browse_archive._catalogue(gen_mask_db)
    with pytest.raises(bundles.BundleError, match="generated or hidden columns"):
        bundle_common._mask_rows(tmp_path / "gen_mask.sqlite3")


def test_inspect_mask_refuses_oversized_dimensions_before_load(monkeypatch):
    from backend.bundles import images as bundle_images

    monkeypatch.setattr(bundle_images, "MAX_MASK_PIXELS", 16 * 16)
    buf = io.BytesIO()
    Image.new("L", (32, 32), 255).save(buf, format="PNG")
    with pytest.raises(bundles.BundleError, match="too large"):
        bundle_images._inspect_mask(f"masks/{'a' * 64}.png", buf.getvalue(), None)
