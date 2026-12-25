"""Mutation-killing tests for backend.gallery_delete."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from backend import gallery_delete, instruction_edit, tiled_refine_contract
from tests.helpers.gallery_helpers import keep


class _SpyConn:
    """Thin sqlite3 connection wrapper that records execute() calls."""

    def __init__(self, conn: Any, calls: list[tuple[str, tuple[Any, ...]]]):
        self._conn = conn
        self._calls = calls

    def execute(self, sql: str, parameters: Any = ()):
        self._calls.append((sql, tuple(parameters) if parameters is not None else ()))
        return self._conn.execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Any):
        rows = [tuple(p) for p in seq_of_parameters]
        self._calls.append((sql, tuple(rows)))
        return self._conn.executemany(sql, rows)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


def _record_sessions(monkeypatch, storage_mod) -> list[list[tuple[str, tuple[Any, ...]]]]:
    """Intercept storage._session() and record SQL calls per session."""
    real_session = storage_mod._session
    sessions: list[list[tuple[str, tuple[Any, ...]]]] = []

    @contextmanager
    def wrapped():
        calls: list[tuple[str, tuple[Any, ...]]] = []
        sessions.append(calls)
        with real_session() as conn:
            yield _SpyConn(conn, calls)

    monkeypatch.setattr(storage_mod, "_session", wrapped)
    return sessions


def _age_binned(store, image_ids: list[int], days: int) -> None:
    stamp = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with store._session() as conn:
        conn.executemany("UPDATE images SET binned_at = ? WHERE id = ?", [(stamp, i) for i in image_ids])


def _unresolved_edit_json() -> str:
    edit = instruction_edit.StoredInstructionEdit(
        source=None,
        recipe=instruction_edit.KONTEXT_V1.name,
        edit_source=instruction_edit.InstructionEditSource(
            filename="source.png",
            hash="a" * 64,
            width=512,
            height=512,
        ),
    )
    return edit.model_dump_json()


def _unresolved_tiled_refine_json() -> str:
    spec = tiled_refine_contract.StoredTiledRefine(
        source=None,
        recipe=tiled_refine_contract.RECIPE_NAME,
        root_source=instruction_edit.InstructionEditSource(
            filename="source.png",
            hash="a" * 64,
            width=1024,
            height=1024,
        ),
        preparation=tiled_refine_contract.PREPARATION,
        prepared_rgb_sha256="b" * 64,
    )
    return spec.model_dump_json()


def test_edit_sources_skips_unresolved_edit_and_normal_row_without_id_lookup(store):
    """Kills L75 [or -> and]: unresolved source=None must continue before SQL lookup."""
    keep(store, "normal non-edit row", seed=1)
    unresolved = keep(store, "unresolved edit row", seed=2)
    with store._session() as conn:
        conn.execute(
            "UPDATE images SET edit = ? WHERE id = ?",
            (_unresolved_edit_json(), unresolved.id),
        )

    calls: list[tuple[str, tuple[Any, ...]]] = []
    with store._session() as conn:
        result = gallery_delete._edit_sources(_SpyConn(conn, calls))

    assert result == set()
    assert not any(params == (None,) for _, params in calls)


def test_edit_sources_skips_when_edit_deserializes_to_none(store, monkeypatch):
    """Kills L75 [or -> and]: edit is None must short-circuit before edit.source."""
    keep(store, "normal non-edit row", seed=1)
    row = keep(store, "row whose edit parses to None", seed=2)
    with store._session() as conn:
        conn.execute("UPDATE images SET edit = ? WHERE id = ?", ("placeholder", row.id))
    monkeypatch.setattr(gallery_delete, "edit_from_json", lambda _value: None)

    with store._session() as conn:
        assert gallery_delete._edit_sources(conn) == set()


def test_tiled_refine_sources_skips_unresolved_spec_and_normal_row_without_id_lookup(store):
    """Kills L133 [or -> and]: unresolved source=None must continue before SQL lookup."""
    keep(store, "normal non-tiled row", seed=1)
    unresolved = keep(store, "unresolved tiled row", seed=2)
    with store._session() as conn:
        conn.execute(
            "UPDATE images SET tiled_refine = ? WHERE id = ?",
            (_unresolved_tiled_refine_json(), unresolved.id),
        )

    calls: list[tuple[str, tuple[Any, ...]]] = []
    with store._session() as conn:
        result = gallery_delete._tiled_refine_sources(_SpyConn(conn, calls))

    assert result == set()
    assert not any(params == (None,) for _, params in calls)


def test_tiled_refine_sources_skips_when_spec_deserializes_to_none(store, monkeypatch):
    """Kills L133 [or -> and]: spec is None must short-circuit before spec.source."""
    keep(store, "normal non-tiled row", seed=1)
    row = keep(store, "row whose tiled_refine parses to None", seed=2)
    with store._session() as conn:
        conn.execute("UPDATE images SET tiled_refine = ? WHERE id = ?", ("placeholder", row.id))
    monkeypatch.setattr(gallery_delete, "tiled_refine_from_json", lambda _value: None)

    with store._session() as conn:
        assert gallery_delete._tiled_refine_sources(conn) == set()


def test_empty_bin_before_only_begins_immediate_and_scopes_rows(store, monkeypatch):
    """Kills L690 [or -> and]/[IsNot -> Is] and L694 [IsNot -> Is] with before only."""
    old = keep(store, "old binned", seed=1)
    fresh = keep(store, "fresh binned", seed=2)
    live = keep(store, "live", seed=3)
    store.bin_images([old.id, fresh.id])
    _age_binned(store, [old.id], 10)
    before = gallery_delete.bin_cutoff(7)

    sessions = _record_sessions(monkeypatch, store)
    result = gallery_delete.empty_bin(expected=None, pin=None, before=before)

    sqls = [sql for sql, _ in sessions[0]]
    assert "BEGIN IMMEDIATE" in sqls
    assert any("SELECT id, filename, binned_at FROM images WHERE binned_at IS NOT NULL" in s for s in sqls)
    assert (result["records"], result["files"], result["ids"]) == (1, 1, [old.id])
    assert store.get_image(old.id, include_binned=True) is None
    assert store.get_image(fresh.id, include_binned=True).binned_at is not None
    assert store.get_image(live.id).binned_at is None


def test_empty_bin_expected_only_begins_immediate(store, monkeypatch):
    """Kills L690 [or -> and] when only expected is provided."""
    row = keep(store, "binned", seed=1)
    store.bin_images([row.id])

    sessions = _record_sessions(monkeypatch, store)
    result = gallery_delete.empty_bin(expected=1, pin=None, before=None)

    sqls = [sql for sql, _ in sessions[0]]
    assert "BEGIN IMMEDIATE" in sqls
    assert result["ids"] == [row.id]


def test_empty_bin_pin_only_begins_immediate(store, monkeypatch):
    """Kills L690 [or -> and] when only pin is provided."""
    row = keep(store, "binned", seed=1)
    store.bin_images([row.id])
    pin = gallery_delete.bin_pin([row.id])

    sessions = _record_sessions(monkeypatch, store)
    result = gallery_delete.empty_bin(expected=None, pin=pin, before=None)

    sqls = [sql for sql, _ in sessions[0]]
    assert "BEGIN IMMEDIATE" in sqls
    assert result["ids"] == [row.id]


def test_empty_bin_all_none_skips_immediate_and_scoped_lookup(store, monkeypatch):
    """Kills L690 [IsNot -> Is] and L694 [IsNot -> Is] when all guard args are None."""
    row = keep(store, "binned", seed=1)
    store.bin_images([row.id])

    sessions = _record_sessions(monkeypatch, store)
    result = gallery_delete.empty_bin(expected=None, pin=None, before=None)

    sqls = [sql for sql, _ in sessions[0]]
    assert "BEGIN IMMEDIATE" not in sqls
    assert not any("SELECT id, filename, binned_at" in s for s in sqls)
    assert result["ids"] == [row.id]


def test_empty_bin_pin_mismatch_selection_changed_expected_count(store):
    """Kills L700 [Is -> IsNot]: SelectionChanged.expected when expected is None vs provided."""
    first = keep(store, "binned 1", seed=1)
    second = keep(store, "binned 2", seed=2)
    store.bin_images([first.id, second.id])
    wrong_pin = "0" * 16

    with pytest.raises(gallery_delete.SelectionChanged) as without_expected:
        gallery_delete.empty_bin(expected=None, pin=wrong_pin)
    assert (without_expected.value.found, without_expected.value.expected) == (2, 2)
    assert str(without_expected.value) == "other images match now than the 2 confirmed"

    with pytest.raises(gallery_delete.SelectionChanged) as with_expected:
        gallery_delete.empty_bin(expected=2, pin=wrong_pin)
    assert (with_expected.value.found, with_expected.value.expected) == (2, 2)
    assert str(with_expected.value) == "other images match now than the 2 confirmed"

    assert store.get_image(first.id, include_binned=True) is not None
    assert store.get_image(second.id, include_binned=True) is not None
