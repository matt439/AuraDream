"""Image lineage graph traversal over the gallery index.

Reads ancestors and descendants of one gallery row (live or binned) in a
single `storage._session()` snapshot, plus capped same-run siblings.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from . import storage
from .controlnet_contract import ControlNetSpec
from .metadata import detailer_from_json, edit_from_json, tiled_refine_from_json
from .schemas import ImageRecord
from .spatial_conditioning import conditioning_from_json

log = logging.getLogger(__name__)

MAX_LINEAGE_NODES = 120
MAX_LINEAGE_SIBLINGS = 24

_PARENT_CHUNK = 500
_FRONTIER_CHUNK = 50
_JSON_EDGE_COLUMNS = ("reference", "edit", "detailer", "tiled_refine", "spatial_conditioning")
_PROMPT_LIMIT = 240


_SQLITE_MAX_INT = 2**63 - 1


def _valid_parent_id(parent_id: Any, self_id: int) -> int | None:
    if isinstance(parent_id, bool) or not isinstance(parent_id, int):
        return None
    if parent_id <= 0 or parent_id > _SQLITE_MAX_INT or parent_id == self_id:
        return None
    return parent_id


def _append_edge(
    edges: list[tuple[int, str]],
    seen: set[tuple[int, str]],
    parent_id: Any,
    kind: str,
    self_id: int,
) -> None:
    valid = _valid_parent_id(parent_id, self_id)
    if valid is None:
        return
    pair = (valid, kind)
    if pair not in seen:
        seen.add(pair)
        edges.append(pair)


def parent_edges(record: ImageRecord) -> list[tuple[int, str]]:
    """Return deduplicated `(parent_id, kind)` pairs in stable order.

    Skips self-references and non-positive IDs.
    """
    edges: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()
    self_id = record.id

    if record.refine is not None:
        if record.outpaint is not None:
            kind = "outpaint"
        elif record.mask is not None:
            kind = "inpaint"
        else:
            kind = "refine"
        _append_edge(edges, seen, record.refine, kind, self_id)

    if record.tiled_refine is not None and record.tiled_refine.source is not None:
        _append_edge(edges, seen, record.tiled_refine.source, "tiled_refine", self_id)

    if record.edit is not None and record.edit.source is not None:
        _append_edge(edges, seen, record.edit.source, "edit", self_id)

    if record.detailer is not None and record.detailer.plan.source_id is not None:
        _append_edge(edges, seen, record.detailer.plan.source_id, "detailer", self_id)

    if record.reference:
        for ref_id in record.reference:
            _append_edge(edges, seen, ref_id, "reference", self_id)

    conditioning = record.spatial_conditioning
    if isinstance(conditioning, ControlNetSpec) and conditioning.kind == "controlnet" and conditioning.source is not None:
        _append_edge(edges, seen, conditioning.source, "controlnet", self_id)

    return edges


def _fallback_thumb_url(filename: str) -> str | None:
    thumb = storage._thumb_path(storage.settings.outputs_dir / filename)
    if not thumb.is_file():
        thumb = (storage.settings.outputs_dir / filename).with_suffix(".webp")
    if thumb.is_file():
        return f"/outputs/{thumb.relative_to(storage.settings.outputs_dir).as_posix()}"
    return None


def _safe_edges_from_row(row: sqlite3.Row) -> list[tuple[int, str]]:
    """Parse parent edges column-by-column when full record decoding fails."""
    row_id = int(row["id"])
    edges: list[tuple[int, str]] = []
    seen: set[tuple[int, str]] = set()

    refine_id = row["refine"]
    if refine_id is not None:
        if row["outpaint"]:
            kind = "outpaint"
        elif row["mask"] is not None:
            kind = "inpaint"
        else:
            kind = "refine"
        _append_edge(edges, seen, refine_id, kind, row_id)

    raw_tiled = row["tiled_refine"]
    if raw_tiled:
        try:
            tiled = tiled_refine_from_json(raw_tiled)
            if tiled is not None and tiled.source is not None:
                _append_edge(edges, seen, tiled.source, "tiled_refine", row_id)
        except (ValueError, TypeError) as exc:
            log.debug("lineage: skipping corrupt tiled_refine on image %s: %s", row_id, exc)

    raw_edit = row["edit"]
    if raw_edit:
        try:
            edit = edit_from_json(raw_edit)
            if edit is not None and edit.source is not None:
                _append_edge(edges, seen, edit.source, "edit", row_id)
        except (ValueError, TypeError) as exc:
            log.debug("lineage: skipping corrupt edit on image %s: %s", row_id, exc)

    raw_detailer = row["detailer"]
    if raw_detailer:
        try:
            detailer = detailer_from_json(raw_detailer)
            if detailer is not None and detailer.plan.source_id is not None:
                _append_edge(edges, seen, detailer.plan.source_id, "detailer", row_id)
        except (ValueError, TypeError) as exc:
            log.debug("lineage: skipping corrupt detailer on image %s: %s", row_id, exc)

    raw_ref = row["reference"]
    if raw_ref:
        try:
            parsed = json.loads(raw_ref)
            if isinstance(parsed, list):
                for ref_id in parsed:
                    _append_edge(edges, seen, ref_id, "reference", row_id)
            else:
                log.debug("lineage: skipping non-list reference on image %s", row_id)
        except (ValueError, TypeError) as exc:
            log.debug("lineage: skipping corrupt reference on image %s: %s", row_id, exc)

    raw_cond = row["spatial_conditioning"]
    if raw_cond:
        try:
            conditioning = conditioning_from_json(raw_cond)
            if (
                isinstance(conditioning, ControlNetSpec)
                and conditioning.kind == "controlnet"
                and conditioning.source is not None
            ):
                _append_edge(edges, seen, conditioning.source, "controlnet", row_id)
        except (ValueError, TypeError) as exc:
            log.debug("lineage: skipping corrupt spatial_conditioning on image %s: %s", row_id, exc)

    return edges


def _decode_row(row: sqlite3.Row) -> tuple[ImageRecord | None, list[tuple[int, str]]]:
    try:
        rec = storage._row_to_record(row)
        return rec, parent_edges(rec)
    except (ValueError, TypeError, KeyError) as exc:
        log.debug("lineage: falling back to partial decode for image %s: %s", row["id"], exc)
        return None, _safe_edges_from_row(row)


def _node_dict(row: sqlite3.Row, rec: ImageRecord | None, focus_id: int) -> dict[str, Any]:
    if rec is not None:
        return {
            "id": rec.id,
            "url": rec.url,
            "thumb_url": rec.thumb_url,
            "prompt": rec.prompt[:_PROMPT_LIMIT],
            "model_id": rec.model_id,
            "width": rec.width,
            "height": rec.height,
            "seed_decimal": str(rec.seed),
            "steps": rec.steps,
            "guidance_scale": rec.guidance_scale,
            "strength": rec.strength,
            "favorite": rec.favorite,
            "binned": rec.binned_at is not None,
            "binned_at": rec.binned_at,
            "created_at": rec.created_at,
            "run_id": rec.run_id,
            "is_focus": rec.id == focus_id,
        }
    filename = str(row["filename"])
    binned_at = row["binned_at"]
    return {
        "id": int(row["id"]),
        "url": f"/outputs/{filename}",
        "thumb_url": _fallback_thumb_url(filename),
        "prompt": str(row["prompt"])[:_PROMPT_LIMIT],
        "model_id": str(row["model_id"]),
        "width": int(row["width"]),
        "height": int(row["height"]),
        "seed_decimal": str(row["seed"]),
        "steps": int(row["steps"]),
        "guidance_scale": float(row["guidance_scale"]),
        "strength": row["strength"],
        "favorite": bool(row["favorite"]),
        "binned": binned_at is not None,
        "binned_at": binned_at,
        "created_at": str(row["created_at"]),
        "run_id": row["run_id"],
        "is_focus": int(row["id"]) == focus_id,
    }


def _sibling_dict(row: sqlite3.Row) -> dict[str, Any]:
    filename = str(row["filename"])
    binned_at = row["binned_at"]
    return {
        "id": int(row["id"]),
        "filename": filename,
        "url": f"/outputs/{filename}",
        "thumb_url": _fallback_thumb_url(filename),
        "model_id": str(row["model_id"]),
        "width": int(row["width"]),
        "height": int(row["height"]),
        "seed_decimal": str(row["seed"]),
        "prompt": str(row["prompt"])[:_PROMPT_LIMIT],
        "favorite": bool(row["favorite"]),
        "binned": binned_at is not None,
        "binned_at": binned_at,
        "strength": row["strength"],
        "created_at": str(row["created_at"]),
    }


def _fetch_rows_by_ids(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    found: dict[int, sqlite3.Row] = {}
    for start in range(0, len(ids), _PARENT_CHUNK):
        chunk = ids[start : start + _PARENT_CHUNK]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(f"SELECT * FROM images WHERE id IN ({marks})", chunk):
            found[int(row["id"])] = row
    return found


def _fetch_descendant_candidates(
    conn: sqlite3.Connection,
    frontier_ids: list[int],
    already_loaded: set[int],
) -> dict[int, sqlite3.Row]:
    """Batch-query potential children of `frontier_ids`.

    Uses separate indexed queries for exact `refine IN (...)` and each sparse
    JSON edge column guarded with `IS NOT NULL` so SQLite can use partial
    indexes instead of scanning the full `images` table. Callers must verify
    exact parsed integer IDs via parent edges.
    """
    candidates: dict[int, sqlite3.Row] = {}

    def _collect(sql: str, params: list[Any]) -> None:
        for row in conn.execute(sql, params):
            row_id = int(row["id"])
            if row_id not in already_loaded and row_id not in candidates:
                candidates[row_id] = row

    for start in range(0, len(frontier_ids), _FRONTIER_CHUNK):
        chunk = frontier_ids[start : start + _FRONTIER_CHUNK]
        if not chunk:
            continue
        marks = ",".join("?" * len(chunk))
        _collect(
            f"SELECT * FROM images WHERE refine IS NOT NULL AND refine IN ({marks})",
            list(chunk),
        )
        for col in _JSON_EDGE_COLUMNS:
            like_clauses = " OR ".join(f"{col} LIKE ?" for _ in chunk)
            like_params = [f"%{item_id}%" for item_id in chunk]
            _collect(
                f"SELECT * FROM images WHERE {col} IS NOT NULL AND ({like_clauses})",
                like_params,
            )
    return dict(sorted(candidates.items()))


def _fetch_siblings(
    conn: sqlite3.Connection,
    focus_id: int,
    run_id: str | None,
) -> tuple[list[dict[str, Any]], int]:
    if not run_id:
        return [], 0
    total = int(
        conn.execute(
            "SELECT COUNT(*) FROM images WHERE run_id = ? AND id != ?",
            (run_id, focus_id),
        ).fetchone()[0]
    )
    if total == 0:
        return [], 0
    rows = conn.execute(
        "SELECT * FROM images WHERE run_id = ? AND id != ? ORDER BY id ASC LIMIT ?",
        (run_id, focus_id, MAX_LINEAGE_SIBLINGS),
    ).fetchall()
    return [_sibling_dict(row) for row in rows], total


def build_lineage(image_id: int) -> dict[str, Any] | None:
    """Build the ancestor/descendant lineage graph centered on `image_id`.

    Includes binned rows and marks them with `binned: True`. Returns `None`
    when no row exists for `image_id`.
    """
    with storage._session() as conn:
        target_row = conn.execute("SELECT * FROM images WHERE id = ?", (image_id,)).fetchone()
        if target_row is None:
            return None

        target_rec, target_edges = _decode_row(target_row)
        rows_by_id: dict[int, sqlite3.Row] = {image_id: target_row}
        recs_by_id: dict[int, ImageRecord | None] = {image_id: target_rec}
        edges_by_child: dict[int, list[tuple[int, str]]] = {image_id: target_edges}
        missing_parents: set[int] = set()
        truncated = False

        frontier: list[int] = [image_id]
        while frontier:
            frontier_set = set(frontier)
            unseen_parents: set[int] = set()
            for node_id in frontier:
                for parent_id, _ in edges_by_child[node_id]:
                    if parent_id not in rows_by_id and parent_id not in missing_parents:
                        unseen_parents.add(parent_id)

            candidate_items: dict[int, tuple[sqlite3.Row, ImageRecord | None, list[tuple[int, str]]]] = {}

            if unseen_parents:
                fetched_parents = _fetch_rows_by_ids(conn, sorted(unseen_parents))
                for parent_id in sorted(unseen_parents):
                    parent_row = fetched_parents.get(parent_id)
                    if parent_row is None:
                        missing_parents.add(parent_id)
                    else:
                        rec, pairs = _decode_row(parent_row)
                        candidate_items[parent_id] = (parent_row, rec, pairs)

            desc_candidates = _fetch_descendant_candidates(conn, frontier, set(rows_by_id))
            for cand_id in sorted(desc_candidates):
                if cand_id in candidate_items:
                    continue
                cand_row = desc_candidates[cand_id]
                rec, pairs = _decode_row(cand_row)
                # Always verify exact integer match to eliminate LIKE false positives.
                if any(parent_id in frontier_set for parent_id, _ in pairs):
                    candidate_items[cand_id] = (cand_row, rec, pairs)

            next_frontier: list[int] = []
            for cand_id in sorted(candidate_items):
                if len(rows_by_id) >= MAX_LINEAGE_NODES:
                    truncated = True
                    break
                cand_row, rec, pairs = candidate_items[cand_id]
                rows_by_id[cand_id] = cand_row
                recs_by_id[cand_id] = rec
                edges_by_child[cand_id] = pairs
                next_frontier.append(cand_id)

            frontier = next_frontier

        siblings, siblings_total = _fetch_siblings(conn, image_id, target_row["run_id"])

    allowed_sources = set(rows_by_id) | missing_parents
    edges_set: set[tuple[int, int, str]] = set()
    for child_id, pairs in edges_by_child.items():
        for parent_id, kind in pairs:
            if parent_id in allowed_sources:
                edges_set.add((parent_id, child_id, kind))

    nodes = [
        _node_dict(rows_by_id[node_id], recs_by_id[node_id], image_id)
        for node_id in sorted(rows_by_id)
    ]
    edges = [
        {"source": src, "target": dst, "kind": kind}
        for src, dst, kind in sorted(edges_set)
    ]

    return {
        "focus_id": image_id,
        "nodes": nodes,
        "edges": edges,
        "missing_parents": sorted(missing_parents),
        "truncated": truncated,
        "siblings": siblings,
        "siblings_total": siblings_total,
    }
