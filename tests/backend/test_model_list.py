"""Model list: one bounded, revisioned, atomic set per gallery database,
carrying over any legacy model-favourites sidecar automatically."""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from backend import model_list, sidecar_io
from backend.schemas_model_list import (
    MAX_MODEL_LIST, ModelListChange, ModelListImport,
)

KREA = "black-forest-labs/FLUX.1-Krea-dev"
KREA_LITE = "lite-infer/flux.1-krea-dev-nunchaku-lite-int4_r32-bnb4-text-encoder"
ANIME = "cagliostrolab/animagine-xl-4.0"


def test_first_read_creates_nothing(tmp_path):
    database = tmp_path / "not-created" / "gallery.db"
    assert model_list.read(database) == ([], 0, False)
    assert not database.parent.exists()


def test_legacy_favourites_carry_over_read_only_until_first_write(tmp_path):
    database = tmp_path / "gallery.db"
    legacy = model_list.legacy_favourites_path_for(database)
    legacy_payload = {"version": 1, "revision": 4, "items": [KREA_LITE, ANIME, KREA]}
    legacy.write_text(json.dumps(legacy_payload), encoding="utf-8")
    before = legacy.read_bytes()

    # Read carries over canonical deduplicated items without creating a new file.
    assert model_list.read(database) == ([KREA, ANIME], 0, False)
    assert not model_list.path_for(database).exists()
    assert legacy.read_bytes() == before

    # First write merges legacy items + optional seed, writes model-list, leaves legacy untouched.
    items, revision, initialized = model_list.change(
        database, ANIME, False, seed=["SeeSee21/Z-Anime"],
    )
    assert (items, revision, initialized) == ([KREA, "SeeSee21/Z-Anime"], 1, True)
    assert model_list.path_for(database).exists()
    assert legacy.read_bytes() == before

    # Subsequent reads and writes use the new sidecar exclusively and ignore seed.
    assert model_list.read(database) == ([KREA, "SeeSee21/Z-Anime"], 1, True)
    assert model_list.change(database, KREA, True, seed=["ignored/seed"]) == (
        [KREA, "SeeSee21/Z-Anime"], 1, True,
    )


def test_corrupt_legacy_favourites_are_refused_and_left_unchanged(tmp_path):
    database = tmp_path / "gallery.db"
    legacy = model_list.legacy_favourites_path_for(database)
    legacy.write_bytes(b"corrupt legacy favourites")
    with pytest.raises(model_list.ModelListError, match="left unchanged"):
        model_list.read(database)
    with pytest.raises(model_list.ModelListError, match="left unchanged"):
        model_list.change(database, KREA, True)
    assert legacy.read_bytes() == b"corrupt legacy favourites"
    assert not model_list.path_for(database).exists()


def test_set_changes_are_revisioned_and_databases_are_independent(tmp_path):
    one, two = tmp_path / "one.db", tmp_path / "two.db"
    assert model_list.path_for(one).name == "auradream.model-list-one.db.json"
    assert model_list.change(one, KREA, True) == ([KREA], 1, True)
    # A repeated add writes nothing and keeps the revision.
    before = model_list.path_for(one).read_bytes()
    assert model_list.change(one, KREA, True) == ([KREA], 1, True)
    assert model_list.path_for(one).read_bytes() == before
    assert model_list.change(one, "someone/custom", True) == ([KREA, "someone/custom"], 2, True)
    assert model_list.change(one, KREA, False) == (["someone/custom"], 3, True)
    assert model_list.change(one, KREA, False) == (["someone/custom"], 3, True)
    assert model_list.read(two) == ([], 0, False)
    assert not one.exists() and not two.exists()


def test_seed_applies_only_on_first_write(tmp_path):
    database = tmp_path / "gallery.db"
    assert model_list.change(database, ANIME, True, seed=[KREA]) == ([KREA, ANIME], 1, True)
    assert model_list.change(database, "SeeSee21/Z-Anime", True, seed=["unused/model"]) == (
        [KREA, ANIME, "SeeSee21/Z-Anime"], 2, True,
    )


def test_builds_of_one_entry_share_its_canonical_id(tmp_path):
    database = tmp_path / "gallery.db"
    assert model_list.canonical(KREA_LITE) == KREA
    assert model_list.canonical("someone/custom") == "someone/custom"
    assert model_list.change(database, KREA_LITE, True) == ([KREA], 1, True)
    assert model_list.change(database, KREA_LITE, False) == ([], 2, True)


def test_merge_adds_only_new_ids_and_never_removes(tmp_path):
    database = tmp_path / "gallery.db"
    assert model_list.merge(database, []) == ([], 0, False, 0)
    assert not model_list.path_for(database).exists()
    model_list.change(database, "a/one", True)
    items, revision, initialized, added = model_list.merge(database, ["a/one", KREA_LITE, KREA, "b/two"])
    assert (items, revision, initialized, added) == (["a/one", KREA, "b/two"], 2, True, 2)
    assert model_list.merge(database, ["a/one"]) == (["a/one", KREA, "b/two"], 2, True, 0)


def test_the_set_is_bounded_before_publication(tmp_path):
    database = tmp_path / "gallery.db"
    path = model_list.path_for(database)
    full = [f"a/{n}" for n in range(MAX_MODEL_LIST)]
    model_list._write(path, full, 7)
    before = path.read_bytes()
    with pytest.raises(model_list.ModelListError, match="at most") as error:
        model_list.change(database, "a/new", True)
    assert error.value.status == 422
    with pytest.raises(model_list.ModelListError, match="at most"):
        model_list.merge(database, ["a/new"])
    assert path.read_bytes() == before
    # Removing from a full list still works.
    assert model_list.change(database, "a/0", False)[1] == 8


@pytest.mark.parametrize("data", [
    b"not JSON", b'{"version":2,"revision":0,"items":[]}', b'{"version":1,"items":[]}',
    b'{"version":1,"revision":-1,"items":[]}', b'{"version":1,"revision":true,"items":[]}',
    b'{"version":1,"revision":0,"items":["a","a"]}', b'{"version":1,"revision":0,"items":[" a"]}',
    b'{"version":1,"revision":0,"items":[""]}', b'{"version":1,"revision":0,"items":[3]}',
    b'{"version":1,"revision":0,"items":["a\\u0007"]}', b'{"version":1,"revision":0,"revision":0,"items":[]}',
    b'{"version":1,"revision":0,"items":[],"extra":1}', b"[" * 2000 + b"]" * 2000,
    '{"version":1,"revision":0,"items":[]}'.encode("utf-16"),
])
def test_invalid_or_newer_files_are_never_overwritten(tmp_path, data):
    database = tmp_path / "gallery.db"
    path = model_list.path_for(database)
    path.write_bytes(data)
    with pytest.raises(model_list.ModelListError, match="left unchanged"):
        model_list.read(database)
    with pytest.raises(model_list.ModelListError, match="left unchanged"):
        model_list.change(database, KREA, True)
    assert path.read_bytes() == data


def test_a_too_large_file_is_refused(tmp_path):
    database = tmp_path / "gallery.db"
    path = model_list.path_for(database)
    path.write_bytes(b" " * (model_list.MAX_FILE_BYTES + 1))
    with pytest.raises(model_list.ModelListError):
        model_list.read(database)


def test_a_failed_replace_keeps_the_previous_list(tmp_path, monkeypatch):
    database = tmp_path / "gallery.db"
    model_list.change(database, KREA, True)
    before = model_list.path_for(database).read_bytes()

    def refuse(*args, **kwargs):
        raise OSError("disk")

    monkeypatch.setattr(sidecar_io.os, "replace", refuse)
    with pytest.raises(model_list.ModelListError, match="previous list"):
        model_list.change(database, "a/new", True)
    assert model_list.path_for(database).read_bytes() == before
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


@pytest.mark.parametrize("body", [
    {"model_id": "", "listed": True}, {"model_id": "  ", "listed": True},
    {"model_id": "x" * 513, "listed": True}, {"model_id": "a\nb", "listed": True},
    {"model_id": "\ud800", "listed": True}, {"model_id": 3, "listed": True},
    {"model_id": "a", "listed": "true"}, {"model_id": "a", "listed": True, "extra": 1},
    {"model_id": "a", "listed": True, "seed": "a"}, {"model_id": "a", "listed": True, "seed": [""]},
])
def test_change_fields_are_strict(body):
    with pytest.raises(ValidationError):
        ModelListChange(**body)


def test_import_fields_are_strict_and_trimmed():
    assert ModelListImport(model_ids=["  a/b  "]).model_ids == ["a/b"]
    for body in (
        {"model_ids": "a"}, {"model_ids": [""]}, {"model_ids": ["a"] * (MAX_MODEL_LIST + 1)},
        {"model_ids": ["a"], "seed": "a"},
    ):
        with pytest.raises(ValidationError):
            ModelListImport(**body)


def test_the_file_is_plain_versioned_json(tmp_path):
    database = tmp_path / "gallery.db"
    model_list.change(database, "Ünïcode/model", True)
    payload = json.loads(model_list.path_for(database).read_text(encoding="utf-8"))
    assert payload == {"version": 1, "revision": 1, "items": ["Ünïcode/model"]}
