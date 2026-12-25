"""Deterministic fuzz tests for backend.search, backend.storage paging, and backend.lineage."""
from __future__ import annotations

import json
import random
from collections.abc import Iterable, Mapping
from typing import Any

import pytest

from backend import gallery_delete, lineage, search, storage

_SEED = 20261225
_SQLITE_MAX_INT = 2**63 - 1

_FILTER_KEYS = tuple(search.FILTERS.keys())
_FUZZ_TOKENS = (
    "AND", "OR", "NOT", "NEAR", "NEAR/3", "NEAR/0", "NEAR/-1",
    '"', '""', '"""', 'a"b', 'a""b', 'a"OR"b', 'a"NOT"b',
    "-", "--", "---", "-foo", "-AND", "-OR", "-NOT", "-NEAR",
    "id:", "seed:", "steps:", "cfg:", "tcfg:", "mu:", "model:", "quant:",
    "lora:", "refine:", "strength:", "mask:", "inpaint:", "outpaint:",
    "maskcrop:", "edit:", "job:", "run:", "hash:", "date:", "size:",
    "unknown:", "foo:bar", "prompt:x", "http://x", "a:b:c",
    "=", "=foo", "none", "null", "off", "yes", "no", "true", "false",
    "0", "1", "-1", "2**63", str(2**63), str(-2**63), str(2**100), str(-2**100),
    "1e-7", "1e308", "1e309", "nan", "inf", "-inf", "0-1", "1-0", "-1-5",
    ">0", ">=1", "<10", "<=0", ">1mp", "<=0mp", ">=1e9mp", ">100mp",
    f">{_SQLITE_MAX_INT // 1_000_000 + 10}mp",
    "100x200", "100×200", "100x²", "0x0", "portrait", "landscape", "square",
    "today", "yesterday", "2026-01-01", "2026-01-01..2026-01-02", "2026-01-02..2026-01-01",
    "2026-02-30", "20260101",
    "(", ")", "*", "^", "+", ":", ".", "..", "...", "%", "_", "\\",
    "\x00", "a\x00b", "🎨", "\u202eمرحبا", "café", "日本語", "a\u200bb", "\ufeff", '26"',
    "'; DROP TABLE images; --", "' OR 1=1 --", '" OR 1=1 --',
)
_SAFE_DATE_TOKENS = (
    "today", "yesterday", "2026-01-01", "2026-01-01..2026-01-02",
    "2025-12-31..2026-01-02", "2026-01-02..2026-01-01", "2026-02-30",
)
_CHAR_ALPHABET = "abc0123456789:-<>=\"'*()^%_\\ \x00🎨\u202e\u200bمرحباé日"

_CURATED_QUERIES = (
    "AND", "OR", "NOT", "NEAR", "NEAR/3", "NEAR/0", "NEAR/-1",
    '"', '""', '"""', '26"', 'a""b', '26" -drag',
    "-", "--", "---", "-:", "-id:", "-unknown:", "-AND", "-OR", "-NOT", "-NEAR",
    "id:", "seed:", "steps:", "cfg:", "tcfg:", "mu:", "model:", "quant:",
    "lora:", "refine:", "strength:", "mask:", "inpaint:", "outpaint:",
    "maskcrop:", "edit:", "job:", "run:", "hash:", "date:", "size:",
    "unknown:value", "prompt:alpha", "http://example.com", "a:b:c",
    "\x00", "alpha\x00beta", "-alpha\x00beta", "model:model/a\x00", "model:=model/a\x00",
    f"seed:{2**63}", f"seed:{-2**63 - 1}", f"id:{2**100}", f"steps:{-2**100}",
    "cfg:nan", "cfg:inf", "cfg:-inf", "cfg:1e-7", "cfg:1e308", "cfg:1e309",
    "mu:nan", "tcfg:inf", "strength:-1-5",
    "size:>1e999mp", "size:>1e-9999mp", "size:<=0mp", "size:>=0mp", "size:<0mp",
    f"size:>{_SQLITE_MAX_INT // 1_000_000 + 1}mp",
    "size:100x²", "size:0x0", "size:256×512", "size:portrait", "size:landscape", "size:square",
    "date:2026-01-01", "date:2026-01-01..2026-01-03", "date:2026-01-03..2026-01-01",
    "date:2026-02-30", "date:20260101", "date:9999-12-31", "date:today", "date:yesterday",
    "café", "日本語", "\u202eمرحبا", "🎨", "alpha\u200bbeta", "\ufeff",
    "model:%_\\", "model:=", "lora:none", "lora:=none", "refine:none", "tcfg:none",
    "'; DROP TABLE images; --", "' OR 1=1 --", '" OR 1=1 --',
    "a" * 2048,
    " ".join(["alpha"] * 340),
    " ".join(["-delta"] * 340),
    " ".join(["steps:10"] * 220),
    '"' * 2048,
    'a"b' * 680,
)

_ROW_COLUMNS = (
    "filename", "prompt", "negative_prompt", "width", "height", "steps", "guidance_scale",
    "mu", "seed", "model_id", "duration_ms", "favorite", "created_at", "job_id", "run_id",
    "quantization", "lora", "refine", "strength", "mask", "outpaint", "reference",
    "edit", "detailer", "tiled_refine", "spatial_conditioning", "binned_at",
)
_INSERT_SQL = (
    f"INSERT INTO images ({', '.join(_ROW_COLUMNS)}) "
    f"VALUES ({', '.join('?' * len(_ROW_COLUMNS))})"
)
_ROW_DEFAULTS: dict[str, Any] = {
    "prompt": "alpha beta",
    "negative_prompt": None,
    "width": 512,
    "height": 512,
    "steps": 10,
    "guidance_scale": 1.5,
    "mu": None,
    "seed": 1,
    "model_id": "model/a",
    "duration_ms": 10,
    "favorite": 0,
    "created_at": "2026-01-01T12:00:00+00:00",
    "job_id": None,
    "run_id": None,
    "quantization": "fp8",
    "lora": None,
    "refine": None,
    "strength": None,
    "mask": None,
    "outpaint": None,
    "reference": None,
    "edit": None,
    "detailer": None,
    "tiled_refine": None,
    "spatial_conditioning": None,
    "binned_at": None,
}


def _insert_rows(store, rows: Iterable[Mapping[str, Any]]) -> list[int]:
    ids: list[int] = []
    with store._session() as conn:
        for spec in rows:
            merged = {**_ROW_DEFAULTS, **spec}
            cur = conn.execute(_INSERT_SQL, tuple(merged[col] for col in _ROW_COLUMNS))
            ids.append(int(cur.lastrowid))
    return ids


def _insert_row(store, **kwargs: Any) -> int:
    return _insert_rows(store, [kwargs])[0]


def _seed_search_corpus(store) -> list[int]:
    rng = random.Random(_SEED)
    prompts = (
        "alpha beta dragon drag blue-eyes café AND OR NOT NEAR x* (bright) ^up 🎨 مرحبا",
        "delta epsilon fox foxglove snapdragon quiet harbor",
        'a 26" monitor statue zeta eta prompt:test 日本語',
        "alpha zeta drag race at night --ar 2:3",
        "gamma café on the corner with \u202eRTL text",
    )
    rows: list[dict[str, Any]] = []
    for i in range(1, 25):
        rows.append({
            "filename": f"s-{i}.png",
            "prompt": f"{prompts[i % len(prompts)]} item{i}",
            "negative_prompt": "blurry" if i % 4 == 0 else None,
            "width": 256 if i % 3 == 0 else (768 if i % 3 == 1 else 512),
            "height": 512,
            "steps": rng.choice((1, 8, 12, 20, 30)),
            "guidance_scale": rng.choice((0.0, 0.5, 1.5, 4.0, 7.5)),
            "mu": rng.choice((None, 0.0, 0.5, 1.0)),
            "seed": i * 100,
            "model_id": "model/a" if i % 2 == 0 else "model/b",
            "favorite": 1 if i % 5 == 0 else 0,
            "created_at": f"2026-01-{(i % 5) + 1:02d}T12:00:00+00:00",
            "run_id": "run-1" if i % 3 == 0 else None,
            "lora": "ink.safetensors" if i % 4 == 0 else None,
            "mask": ("ab" * 32) if i % 6 == 0 else None,
            "refine": 1 if i % 8 == 0 else None,
            "strength": 0.3 if i % 8 == 0 else None,
            "binned_at": "2026-01-02T00:00:00+00:00" if i % 7 == 0 else None,
        })
    return _insert_rows(store, rows)


# ---------------------------------------------------------------------------
# 1. Fuzzed search queries (FTS5, quotes, filters, extremes, unicode, 2KB)
# ---------------------------------------------------------------------------


def test_fuzz_search_curated_queries_safe(store):
    _insert_row(store, filename="seed.png", prompt="alpha beta café 🎨")
    for query in _CURATED_QUERIES:
        try:
            items, total, others = storage.list_images(search=query)
        except ValueError:
            pass
        else:
            assert isinstance(total, int) and total >= 0, query
            assert isinstance(others, int) and others >= 0, query
            assert len(items) <= total, query
    with store._session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 1


def test_fuzz_search_random_queries_safe(store):
    _seed_search_corpus(store)
    rng = random.Random(_SEED)
    # Run the pure parser broadly and execute a fast subset against SQLite.
    with store._session() as conn:
        for case in range(300):
            mode = case % 4
            if mode == 0:
                query = " ".join(rng.choices(_FUZZ_TOKENS, k=rng.randint(1, 6)))
            elif mode == 1:
                key = rng.choice((*_FILTER_KEYS, "unknown", "prompt", ""))
                value = rng.choice(_SAFE_DATE_TOKENS if key == "date" else _FUZZ_TOKENS)
                prefix = "-" if rng.random() < 0.3 else ""
                query = f"{prefix}{key}:{value}"
            elif mode == 2:
                query = " ".join(
                    f"{'-' if rng.random() < 0.25 else ''}{key}:"
                    f"{rng.choice(_SAFE_DATE_TOKENS if key == 'date' else _FUZZ_TOKENS)}"
                    for key in rng.choices((*_FILTER_KEYS, "unknown"), k=rng.randint(1, 4))
                )
            else:
                query = "".join(rng.choices(_CHAR_ALPHABET, k=rng.randint(1, 48)))

            try:
                terms = search.parse_search(query)
            except ValueError:
                continue
            where = list(terms.clauses)
            params = list(terms.params)
            if terms.words:
                where.append("id IN (SELECT rowid FROM images_fts WHERE images_fts MATCH ?)")
                params.append(search.fts_prefix_match(terms.words))
            if terms.excluded:
                where.append("id NOT IN (SELECT rowid FROM images_fts WHERE images_fts MATCH ?)")
                params.append(" OR ".join(f'"{t}"' for t in terms.excluded))
            clause = f"WHERE {' AND '.join(where)}" if where else ""
            if case < 120:
                try:
                    items, total, _ = storage.list_images(search=query, limit=50)
                except ValueError:
                    pass
                else:
                    assert 0 <= len(items) <= total
                    assert len({item.id for item in items}) == len(items)
            else:
                try:
                    conn.execute(f"SELECT id FROM images {clause}", params).fetchall()
                except Exception:
                    # Fallback path lives in storage.list_images; verify it handles it cleanly.
                    items, total, _ = storage.list_images(search=query, limit=50)
                    assert 0 <= len(items) <= total

        assert conn.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 24


def test_fuzz_search_2kb_random_strings(store):
    _seed_search_corpus(store)
    rng = random.Random(_SEED + 1)
    queries = (
        "".join(rng.choices("abc0123456789:-=\"'()*^ \u202e🎨é", k=2048)),
        " ".join(rng.choices(("alpha", "beta", "steps:10", "cfg:0-5", "-delta", "OR", "NEAR"), k=300)),
        "model:" + "m" * 2042,
        "prompt:" + "p" * 2041,
        " ".join(["id:1-2"] * 300),
    )
    for query in queries:
        assert len(query) >= 1800
        try:
            _, total, _ = storage.list_images(search=query, limit=50)
        except ValueError:
            pass
        else:
            assert total >= 0


def test_fuzz_bug_unstarred_scope_nul_byte(store):
    _insert_row(store, filename="a.png", prompt="hello world")
    try:
        clauses, params = search.unstarred_scope("hello\x00world")
    except ValueError:
        return
    with store._session() as conn:
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        conn.execute(f"SELECT id FROM images {where}", params).fetchall()


def test_fuzz_bug_fts_even_quote_operator_injection(store):
    _insert_rows(store, [
        {"filename": "a.png", "prompt": "alpha beta"},
        {"filename": "b.png", "prompt": "delta epsilon"},
        {"filename": "c.png", "prompt": "zeta eta"},
    ])
    # Neither row contains the literal substring alpha"OR"delta.
    pos_items, pos_total, _ = storage.list_images(search='alpha"OR"delta')
    neg_items, neg_total, _ = storage.list_images(search='-alpha"OR"delta')
    assert pos_total == 0 and pos_items == []
    assert neg_total == 3 and len(neg_items) == 3


@pytest.mark.parametrize("raw_date", ["0001-01-01", "1969-12-31", "9999-12-30"])
def test_fuzz_bug_date_clause_oserror_win32(raw_date):
    try:
        search.date_clause(raw_date)
    except ValueError:
        pass


# ---------------------------------------------------------------------------
# 2. unstarred_scope consistency with list_images
# ---------------------------------------------------------------------------


def test_fuzz_unstarred_scope_matches_list_images(store):
    _seed_search_corpus(store)
    rng = random.Random(_SEED + 2)
    words = (
        "alpha", "beta", "drag", "dragon", "caf", "café", "AND", "OR", "NOT", "NEAR",
        "blue-ey", "x*", "(bri", "^u", "...", "🎨", "مرحبا", "26", "-", "--ar",
    )
    filters = (
        "seed:200", "seed:>500", "seed:<=1200", "seed:400-1500", "-seed:400",
        "steps:>=8", "-steps:12", "cfg:0.5-4.0", "cfg:>2", "tcfg:none", "-tcfg:none",
        "mu:none", "model:model/a", "model:=model/b", "-model:model/a",
        "lora:none", "-lora:none", "lora:ink", "run:run-1", "-run:run-1",
        "size:portrait", "size:landscape", "size:square", "size:>0.1mp", "size:<=0.3mp",
        "inpaint:yes", "inpaint:no", "outpaint:no", "maskcrop:no", "edit:no", "refine:none",
        "date:2026-01-02", "date:2026-01-01..2026-01-04", "id:1-15", "-id:4",
        "prompt:x", "unknown:val",
    )
    with store._session() as conn:
        for _ in range(150):
            parts = rng.sample(words, k=rng.randint(0, 3)) + rng.sample(filters, k=rng.randint(0, 3))
            rng.shuffle(parts)
            query = " ".join(parts)

            listed, total, _ = storage.list_images(search=query, limit=100)
            listed_ids = sorted(item.id for item in listed)

            clauses, params = search.unstarred_scope(query)
            clauses.append(storage._LIVE)
            scope_ids = sorted(
                row[0]
                for row in conn.execute(
                    f"SELECT id FROM images WHERE {' AND '.join(clauses)}", params
                ).fetchall()
            )
            assert scope_ids == listed_ids, f"mismatch for query {query!r}"
            assert total == len(scope_ids), f"total mismatch for query {query!r}"


def test_fuzz_unstarred_scope_matches_preview_and_rejects_hazards(store):
    _seed_search_corpus(store)
    for query in ("alpha", "drag -seed:400", "model:model/a size:portrait", ""):
        preview = gallery_delete.matching_preview(query, live_only=True, free_words=True)
        _, total, _ = storage.list_images(search=query, limit=100)
        assert preview["records"] == total

    for bad_query in ('26" drag', 'a"b', "-drag", "alpha -beta", "seed:1 -fox"):
        with pytest.raises(ValueError):
            search.unstarred_scope(bad_query)
    for bad_strict in ("alpha", "-drag", '26"'):
        with pytest.raises(ValueError):
            search.strict_scope(bad_strict)


# ---------------------------------------------------------------------------
# 3. storage.list_images / list_images_at_head paging invariants
# ---------------------------------------------------------------------------


def test_fuzz_storage_paging_invariants(store):
    _seed_search_corpus(store)
    rng = random.Random(_SEED + 3)

    all_combos = (
        {"search": None, "favorites_only": False, "model_id": None, "binned": False},
        {"search": None, "favorites_only": True, "model_id": None, "binned": False},
        {"search": None, "favorites_only": False, "model_id": "model/a", "binned": False},
        {"search": None, "favorites_only": False, "model_id": None, "binned": True},
        {"search": "alpha", "favorites_only": False, "model_id": None, "binned": False},
        {"search": "-model:model/b", "favorites_only": False, "model_id": None, "binned": False},
    )

    with store._session() as conn:
        expected_head = int(conn.execute("SELECT MAX(id) FROM images").fetchone()[0] or 0)

    for combo in all_combos:
        full_items, full_total, full_others = storage.list_images(limit=1000, offset=0, **combo)
        full_ids = [item.id for item in full_items]
        assert full_ids == sorted(full_ids, reverse=True)
        assert len(full_ids) == full_total

        page_size = rng.randint(1, 7)
        seen_ids: list[int] = []
        before: int | None = None
        while True:
            page, total, others = storage.list_images(limit=page_size, before=before, **combo)
            assert total == full_total
            assert others == full_others
            if not page:
                break
            page_ids = [item.id for item in page]
            assert page_ids == sorted(page_ids, reverse=True)
            if before is not None:
                assert all(item_id < before for item_id in page_ids)
            seen_ids.extend(page_ids)
            before = page_ids[-1]
        assert seen_ids == full_ids

        for _ in range(8):
            limit = rng.choice((0, 1, 2, 5, 13, 50, 500))
            offset = rng.choice((0, 1, 3, 10, 40, 100))
            before_opt = rng.choice((None, -5, 0, 1, 5, 12, 24, expected_head + 100))
            items, total, others, newest = storage.list_images_at_head(
                limit=limit, offset=offset, before=before_opt, **combo
            )
            assert total == full_total
            assert others == full_others
            assert newest == expected_head
            expected = full_ids if before_opt is None else [i for i in full_ids if i < before_opt]
            assert [item.id for item in items] == expected[offset : offset + limit]


def test_fuzz_storage_paging_empty_and_extreme_bounds(store):
    items, total, others, newest = storage.list_images_at_head(limit=10, offset=0, before=None)
    assert items == [] and total == 0 and others == 0 and newest == 0

    for kw in ({"limit": _SQLITE_MAX_INT + 1}, {"offset": _SQLITE_MAX_INT + 1}, {"before": _SQLITE_MAX_INT + 1}):
        with pytest.raises(OverflowError):
            storage.list_images(**kw)


# ---------------------------------------------------------------------------
# 4. lineage.build_lineage on randomized and adversarial graphs
# ---------------------------------------------------------------------------


_CORRUPT_JSON_VALUES = (
    None,
    "",
    "{not-json",
    "[1, 2",
    "null",
    "true",
    "false",
    "0",
    "123",
    "1.5",
    '"str"',
    "[]",
    "{}",
    '{"source": true}',
    '{"source": -1}',
    '{"source": 0}',
    '{"source": "1"}',
    '{"source": 1.5}',
    '{"kind": "controlnet", "source": true}',
    '{"plan": null}',
    '[true, false, null, 0, -5, 1.5, {}, "1"]',
    '{"a": 1}',
)


def _assert_lineage_invariants(graph: dict[str, Any], focus_id: int) -> None:
    assert graph["focus_id"] == focus_id
    nodes = graph["nodes"]
    edges = graph["edges"]
    missing = graph["missing_parents"]

    assert len(nodes) <= lineage.MAX_LINEAGE_NODES
    assert len(graph["siblings"]) <= lineage.MAX_LINEAGE_SIBLINGS
    assert graph["siblings_total"] >= len(graph["siblings"])

    node_ids = [n["id"] for n in nodes]
    assert node_ids == sorted(node_ids)
    assert len(node_ids) == len(set(node_ids))
    node_id_set = set(node_ids)
    assert focus_id in node_id_set
    assert missing == sorted(set(missing))
    assert node_id_set.isdisjoint(missing)

    assert [n["id"] for n in nodes if n["is_focus"]] == [focus_id]

    allowed_sources = node_id_set | set(missing)
    edge_keys: list[tuple[int, int, str]] = []
    for edge in edges:
        src, dst, kind = edge["source"], edge["target"], edge["kind"]
        assert src != dst, f"self-loop leaked: {edge}"
        assert src in allowed_sources, f"edge source missing: {edge}"
        assert dst in node_id_set, f"edge target missing: {edge}"
        assert isinstance(kind, str) and kind
        edge_keys.append((src, dst, kind))
    assert edge_keys == sorted(edge_keys)
    assert len(edge_keys) == len(set(edge_keys))


def test_fuzz_lineage_random_graphs_and_corrupt_json(store):
    rng = random.Random(_SEED + 4)
    n_nodes = 40
    all_ids = _insert_rows(
        store,
        [
            {
                "filename": f"g-{i}.png",
                "prompt": f"node {i}",
                "seed": i,
                "run_id": rng.choice((None, "run-a", "run-b")),
                "binned_at": "2026-01-02T00:00:00+00:00" if rng.random() < 0.3 else None,
            }
            for i in range(1, n_nodes + 1)
        ],
    )

    dangling = (999901, 999902, 999903)
    updates: dict[int, dict[str, object]] = {node_id: {} for node_id in all_ids}

    # Self-loop (refine + reference)
    updates[1]["refine"] = 1
    updates[1]["strength"] = 0.3
    updates[1]["reference"] = json.dumps([1])
    # 2-node cycle: 2 <-> 3
    updates[2]["refine"] = 3
    updates[3]["refine"] = 2
    # 3-node cycle: 4 -> 5 -> 6 -> 4
    updates[4]["refine"] = 5
    updates[5]["refine"] = 6
    updates[6]["refine"] = 4
    # 5-node cycle: 7 -> 8 -> 9 -> 10 -> 11 -> 7
    for a, b in ((7, 8), (8, 9), (9, 10), (10, 11), (11, 7)):
        updates[a]["refine"] = b
    # Diamond DAG: 12 -> {13, 14} -> 15
    updates[13]["refine"] = 12
    updates[14]["refine"] = 12
    updates[15]["reference"] = json.dumps([13, 14, 13, 0, -3])

    json_cols = ("reference", "edit", "detailer", "tiled_refine", "spatial_conditioning")
    for node_id in all_ids:
        if "refine" not in updates[node_id] and rng.random() < 0.4:
            updates[node_id]["refine"] = rng.choice((*all_ids, *dangling))
            updates[node_id]["strength"] = 0.3
        if "reference" not in updates[node_id] and rng.random() < 0.55:
            if rng.random() < 0.5:
                refs = [rng.choice((*all_ids, *dangling, 0, -1, True, "bad")) for _ in range(rng.randint(1, 5))]
                updates[node_id]["reference"] = json.dumps(refs)
            else:
                updates[node_id]["reference"] = rng.choice(_CORRUPT_JSON_VALUES)
        for col in json_cols[1:]:
            if rng.random() < 0.45:
                updates[node_id][col] = rng.choice(_CORRUPT_JSON_VALUES)

    with store._session() as conn:
        for node_id, fields in updates.items():
            if not fields:
                continue
            assignments = ", ".join(f"{col} = ?" for col in fields)
            conn.execute(
                f"UPDATE images SET {assignments} WHERE id = ?",
                (*fields.values(), node_id),
            )

    for focus_id in (1, 2, 4, 7, 12, 15, *rng.sample(all_ids, k=10)):
        first = lineage.build_lineage(focus_id)
        second = lineage.build_lineage(focus_id)
        assert first is not None and second is not None
        assert first == second, f"non-deterministic lineage for node {focus_id}"
        _assert_lineage_invariants(first, focus_id)

    for node_id in (2, 3):
        graph = lineage.build_lineage(node_id)
        assert graph is not None
        assert {2, 3}.issubset({n["id"] for n in graph["nodes"]})


def test_fuzz_lineage_id_prefix_collisions(store):
    # Ensure IDs 1, 10, 11, 101, 110, 1010 never bleed into each other via LIKE '%1%'.
    rows = [
        {
            "filename": f"p-{i}.png",
            "prompt": f"row {i}",
            "seed": i,
            "reference": json.dumps([10, 11, 101]) if i == 102 else None,
        }
        for i in range(1, 112)
    ]
    rows.append({
        "filename": "p-112.png",
        "prompt": "ref 11",
        "seed": 999,
        "reference": json.dumps([11]),
    })
    _insert_rows(store, rows)

    g1 = lineage.build_lineage(1)
    assert g1 is not None
    _assert_lineage_invariants(g1, 1)
    assert [n["id"] for n in g1["nodes"]] == [1]
    assert g1["edges"] == []

    g10 = lineage.build_lineage(10)
    assert g10 is not None
    _assert_lineage_invariants(g10, 10)
    assert {n["id"] for n in g10["nodes"]} == {10, 11, 101, 102, 112}


def test_fuzz_lineage_respects_max_nodes_cap(store):
    rng = random.Random(_SEED + 5)
    total_children = lineage.MAX_LINEAGE_NODES + 25
    rows: list[dict[str, Any]] = [
        {"filename": "root.png", "prompt": "root", "seed": 1, "run_id": "big-run"}
    ]
    for idx in range(2, total_children + 2):
        parent = 1 if idx % 3 == 0 else rng.randint(1, idx - 1)
        rows.append({
            "filename": f"c-{idx}.png",
            "prompt": f"child {idx}",
            "seed": idx,
            "run_id": "big-run" if idx <= 40 else None,
            "refine": parent if idx % 2 == 0 else None,
            "strength": 0.3 if idx % 2 == 0 else None,
            "reference": json.dumps([1, parent]) if idx % 2 == 1 else None,
        })
    root = _insert_rows(store, rows)[0]

    graph = lineage.build_lineage(root)
    assert graph is not None
    _assert_lineage_invariants(graph, root)
    assert len(graph["nodes"]) == lineage.MAX_LINEAGE_NODES
    assert graph["truncated"] is True
    assert len(graph["siblings"]) == lineage.MAX_LINEAGE_SIBLINGS


def test_fuzz_bug_lineage_oversized_reference_id(store):
    row_id = _insert_row(
        store,
        filename="big-ref.png",
        prompt="oversized ref",
        reference=json.dumps([2**100]),
    )
    graph = lineage.build_lineage(row_id)
    assert graph is not None
    _assert_lineage_invariants(graph, row_id)
