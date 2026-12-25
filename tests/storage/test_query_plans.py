"""Index migration and SQLite EXPLAIN QUERY PLAN checks for gallery & lineage queries."""
from __future__ import annotations

import dataclasses
import json
import sqlite3

import pytest

from backend import lineage, storage
from tests.helpers.gallery_helpers import OLD_SCHEMA

_EXISTING_INDEXES = (
    "idx_images_created",
    "idx_images_job",
    "idx_images_run",
    "idx_images_binned",
    "idx_images_mask",
    "idx_images_outpaint",
)

_NEW_INDEXES = (
    "idx_images_live_model_id",
    "idx_images_live_fav_id",
    "idx_images_binned_id",
    "idx_images_binned_cover",
    "idx_images_seed",
    "idx_images_content_hash",
    "idx_images_refine",
    "idx_images_live_refine",
    "idx_images_ref_sparse",
    "idx_images_edit_sparse",
    "idx_images_detailer_sparse",
    "idx_images_tiled_sparse",
    "idx_images_spatial_sparse",
)


def _point_storage(tmp_path, monkeypatch) -> None:
    outputs = tmp_path / "outputs"
    outputs.mkdir(exist_ok=True)
    db = tmp_path / "auradream.db"
    monkeypatch.setattr(
        storage,
        "settings",
        dataclasses.replace(storage.settings, db_path=db, outputs_dir=outputs),
    )


def _index_names(conn: sqlite3.Connection) -> set[str]:
    return {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='images'"
        )
    }


def _explain(conn: sqlite3.Connection, sql: str, params: tuple | list = ()) -> list[str]:
    return [row["detail"] for row in conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


def _assert_uses_index(details: list[str], *, label: str) -> None:
    assert details, f"{label}: empty query plan"
    joined = " | ".join(details)
    for detail in details:
        assert not (
            detail.startswith("SCAN images")
            and "USING INDEX" not in detail
            and "USING COVERING INDEX" not in detail
        ), f"{label}: unexpected full-table scan: {joined}"
    assert any(
        "USING INDEX" in detail or "USING COVERING INDEX" in detail
        for detail in details
    ), f"{label}: expected index usage, got: {joined}"


def _insert_row(
    conn: sqlite3.Connection,
    *,
    filename: str,
    seed: int = 1,
    model_id: str = "test/model",
    favorite: int = 0,
    binned_at: str | None = None,
    content_hash: str | None = None,
    refine: int | None = None,
    strength: float | None = None,
    reference: str | None = None,
    edit: str | None = None,
    detailer: str | None = None,
    tiled_refine: str | None = None,
    spatial_conditioning: str | None = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO images (
            filename, prompt, width, height, steps, guidance_scale, seed,
            model_id, duration_ms, favorite, created_at, binned_at,
            content_hash, refine, strength, reference, edit, detailer,
            tiled_refine, spatial_conditioning
        ) VALUES (?, 'p', 256, 256, 10, 5.0, ?, ?, 10, ?, '2026-01-01T00:00:00+00:00',
                  ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            filename,
            seed,
            model_id,
            favorite,
            binned_at,
            content_hash,
            refine,
            strength,
            reference,
            edit,
            detailer,
            tiled_refine,
            spatial_conditioning,
        ),
    )
    return int(cur.lastrowid)


def test_init_db_creates_all_existing_and_new_indexes(tmp_path, monkeypatch):
    _point_storage(tmp_path, monkeypatch)
    storage.init_db()
    with storage._session() as conn:
        names = _index_names(conn)
    for name in (*_EXISTING_INDEXES, *_NEW_INDEXES):
        assert name in names


def test_migrate_creates_missing_indexes_idempotently_on_legacy_db(tmp_path):
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(OLD_SCHEMA)
        storage._migrate(conn)
        names = _index_names(conn)
        for name in _NEW_INDEXES:
            assert name in names

        # Simulate a DB missing a subset of the new indexes and re-run _migrate.
        conn.execute("DROP INDEX idx_images_live_model_id")
        conn.execute("DROP INDEX idx_images_ref_sparse")
        assert "idx_images_live_model_id" not in _index_names(conn)
        assert "idx_images_ref_sparse" not in _index_names(conn)

        storage._migrate(conn)
        storage._migrate(conn)
        names = _index_names(conn)
        for name in _NEW_INDEXES:
            assert name in names
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("label", "sql", "params", "expected_index"),
    [
        (
            "model-scoped live listing",
            "SELECT id FROM images WHERE binned_at IS NULL AND model_id = ? ORDER BY id DESC",
            ("test/model-a",),
            "idx_images_live_model_id",
        ),
        (
            "favorites live listing",
            "SELECT id FROM images WHERE binned_at IS NULL AND favorite = 1 ORDER BY id DESC",
            (),
            None,
        ),
        (
            "binned listing",
            "SELECT id FROM images WHERE binned_at IS NOT NULL ORDER BY id DESC",
            (),
            "idx_images_binned_id",
        ),
        (
            "binned cover listing",
            "SELECT id, filename FROM images WHERE binned_at IS NOT NULL ORDER BY binned_at, id",
            (),
            "idx_images_binned_cover",
        ),
        (
            "refine descendant lookup",
            "SELECT * FROM images WHERE refine IS NOT NULL AND refine IN (1, 2)",
            (),
            "idx_images_refine",
        ),
        (
            "live refine lookup",
            "SELECT * FROM images WHERE binned_at IS NULL AND refine IS NOT NULL AND refine IN (1, 2)",
            (),
            "idx_images_live_refine",
        ),
        (
            "reference sparse edge lookup",
            "SELECT * FROM images WHERE reference IS NOT NULL AND (reference LIKE ? OR reference LIKE ?)",
            ("%1%", "%2%"),
            "idx_images_ref_sparse",
        ),
        (
            "edit sparse edge lookup",
            "SELECT * FROM images WHERE edit IS NOT NULL AND (edit LIKE ? OR edit LIKE ?)",
            ("%1%", "%2%"),
            "idx_images_edit_sparse",
        ),
        (
            "detailer sparse edge lookup",
            "SELECT * FROM images WHERE detailer IS NOT NULL AND (detailer LIKE ? OR detailer LIKE ?)",
            ("%1%", "%2%"),
            "idx_images_detailer_sparse",
        ),
        (
            "tiled_refine sparse edge lookup",
            "SELECT * FROM images WHERE tiled_refine IS NOT NULL AND (tiled_refine LIKE ? OR tiled_refine LIKE ?)",
            ("%1%", "%2%"),
            "idx_images_tiled_sparse",
        ),
        (
            "spatial_conditioning sparse edge lookup",
            "SELECT * FROM images WHERE spatial_conditioning IS NOT NULL AND (spatial_conditioning LIKE ? OR spatial_conditioning LIKE ?)",
            ("%1%", "%2%"),
            "idx_images_spatial_sparse",
        ),
        (
            "seed lookup",
            "SELECT id FROM images WHERE seed = ? AND binned_at IS NULL ORDER BY id DESC",
            (42,),
            "idx_images_seed",
        ),
        (
            "content_hash lookup",
            "SELECT id FROM images WHERE content_hash = ? ORDER BY id DESC",
            ("deadbeef01234567",),
            "idx_images_content_hash",
        ),
    ],
)
def test_query_plans_use_indexes(tmp_path, monkeypatch, label, sql, params, expected_index):
    _point_storage(tmp_path, monkeypatch)
    storage.init_db()
    with storage._session() as conn:
        for i in range(1, 101):
            _insert_row(
                conn,
                filename=f"img-{i}.png",
                seed=i,
                model_id="test/model-a" if i % 2 else "test/model-b",
                favorite=1 if i % 20 == 1 else 0,
                binned_at="2026-01-02T00:00:00+00:00" if i % 10 == 0 else None,
                content_hash=f"{i:016x}" if i % 5 == 0 else None,
                refine=1 if i % 15 == 1 else None,
                strength=0.35 if i % 15 == 1 else None,
                reference="[1]" if i == 5 else None,
                edit=json.dumps({"source": 1}) if i == 6 else None,
                detailer=json.dumps({"plan": {"source_id": 1}}) if i == 7 else None,
                tiled_refine=json.dumps({"source": 1}) if i == 8 else None,
                spatial_conditioning=json.dumps({"source": 1}) if i == 9 else None,
            )
        conn.execute("ANALYZE")
        details = _explain(conn, sql, params)
    _assert_uses_index(details, label=label)
    if expected_index is not None:
        assert any(expected_index in d for d in details), (
            f"{label}: expected {expected_index}, got: {' | '.join(details)}"
        )


def test_fetch_descendant_candidates_splits_queries_and_deduplicates(tmp_path, monkeypatch):
    _point_storage(tmp_path, monkeypatch)
    storage.init_db()
    with storage._session() as conn:
        parent_id = _insert_row(conn, filename="parent.png", seed=1)
        refine_child = _insert_row(conn, filename="refine.png", seed=2, refine=parent_id, strength=0.3)
        dual_child = _insert_row(
            conn,
            filename="dual.png",
            seed=3,
            refine=parent_id,
            strength=0.4,
            reference=json.dumps([parent_id]),
        )
        false_pos = _insert_row(
            conn,
            filename="false-pos.png",
            seed=4,
            reference=json.dumps([10, 121]),
        )
        edit_child = _insert_row(
            conn,
            filename="edit.png",
            seed=5,
            edit=json.dumps({"source": parent_id, "recipe": "kontext-v1"}),
        )
        detailer_child = _insert_row(
            conn,
            filename="detailer.png",
            seed=6,
            detailer=json.dumps({"plan": {"source_id": parent_id}}),
        )
        tiled_child = _insert_row(
            conn,
            filename="tiled.png",
            seed=7,
            tiled_refine=json.dumps({"source": parent_id}),
        )
        spatial_child = _insert_row(
            conn,
            filename="spatial.png",
            seed=8,
            spatial_conditioning=json.dumps({"kind": "controlnet", "source": parent_id}),
        )

        executed: list[str] = []
        conn.set_trace_callback(executed.append)
        try:
            candidates = lineage._fetch_descendant_candidates(
                conn,
                [parent_id],
                already_loaded={parent_id},
            )
        finally:
            conn.set_trace_callback(None)

    selects = [stmt for stmt in executed if stmt.lstrip().upper().startswith("SELECT * FROM IMAGES")]
    assert len(selects) == 1 + len(lineage._JSON_EDGE_COLUMNS)
    assert "refine IS NOT NULL AND refine IN (" in selects[0]
    for sql, col in zip(selects[1:], lineage._JSON_EDGE_COLUMNS, strict=True):
        assert f"{col} IS NOT NULL AND ({col} LIKE " in sql
        assert "refine" not in sql or col == "tiled_refine"

    assert list(candidates) == sorted(candidates)
    assert parent_id not in candidates
    expected_ids = {
        refine_child,
        dual_child,
        false_pos,
        edit_child,
        detailer_child,
        tiled_child,
        spatial_child,
    }
    assert set(candidates) == expected_ids

    # Exact integer verification in build_lineage eliminates LIKE false positives (10, 121).
    graph = lineage.build_lineage(parent_id)
    assert graph is not None
    node_ids = {node["id"] for node in graph["nodes"]}
    assert false_pos not in node_ids
    assert refine_child in node_ids
    assert dual_child in node_ids
