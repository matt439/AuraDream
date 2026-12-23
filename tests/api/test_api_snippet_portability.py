"""Snippet portability previews are cold; only a pinned atomic commit saves."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Barrier

import pytest

from backend import gallery_lock, main, snippet_portability as portable, snippets
from backend.schemas.snippet_portability import SnippetImportCommit
from backend.schemas.snippets import SnippetFields, SnippetUpdate
from tests.helpers.portability_helpers import (
    chosen_rows as _chosen_rows,
    commit_body as _commit_body,
    preview_request,
    storage_body as _storage_body,
)


FORMAT = "auradream.prompt-snippets"


def fields(name="Style", text="soft light", target="prompt"):
    return {"name": name, "text": text, "target": target}


def payload(*items):
    return {"format": FORMAT, "version": 1, "items": list(items)}


def public(item):
    return {key: item[key] for key in ("name", "text", "target")}


def preview(client, document, decisions=None):
    return preview_request(client, "/api/snippets", document, decisions)


def chosen_rows(shown):
    return _chosen_rows(shown, "snippet")


def commit_body(document, shown, decisions=None):
    return _commit_body(document, shown, "snippet", decisions)


def storage_body(database, document, decisions):
    return _storage_body(
        database, document, decisions,
        portable_mod=portable, store_mod=snippets, commit_cls=SnippetImportCommit,
    )


def test_export_is_one_saved_snapshot_without_local_identity_or_a_write(client, store, monkeypatch):
    database = store.settings.db_path
    saved = snippets.change(database, SnippetFields(**fields(text="  exact\n日本語 🎨  ")))[0]
    snippets.change(database, SnippetFields(**fields("Negative", "blurry\n lowres", "negative")))
    before = snippets.path_for(database).read_bytes()

    def no_write(*args, **kwargs):
        pytest.fail("export wrote the snippet file")

    monkeypatch.setattr(snippets, "_write", no_write)
    exported = client.get("/api/snippets/export")
    assert exported.status_code == 200, exported.text
    assert "auradream-snippets.json" in exported.headers["content-disposition"]
    assert "attachment" in exported.headers["content-disposition"]
    document = json.loads(exported.content.decode("utf-8"))
    assert set(document) == {"format", "version", "items"}
    assert document["format"] == FORMAT and document["version"] == 1
    assert document["items"] == [
        fields(text=saved.text), fields("Negative", "blurry\n lowres", "negative"),
    ]
    assert snippets.path_for(database).read_bytes() == before


@pytest.mark.parametrize("bad_name", ["a\x7fb", "a\x85b"])
def test_snippet_name_rejects_all_cc_control_characters(bad_name):
    with pytest.raises(ValueError, match="control characters"):
        SnippetFields(**fields(name=bad_name))


def test_export_keeps_its_complete_snapshot_when_crud_commits_during_the_read(client, store, monkeypatch):
    database = store.settings.db_path
    original = snippets.change(database, SnippetFields(**fields()))[0]
    read = snippets.read
    calls = []

    def capture_then_edit(selected):
        result = read(selected)
        calls.append(selected)
        snippets.change(selected, SnippetUpdate(**fields(text="concurrent update"), revision=1), item_id=original.id)
        return result

    monkeypatch.setattr(snippets, "read", capture_then_edit)
    response = client.get("/api/snippets/export")
    assert response.status_code == 200, response.text
    assert calls == [database]
    assert response.json()["items"] == [fields()]
    assert read(database)[0].text == "concurrent update"


def test_preview_shows_duplicate_candidates_exact_ids_and_file_index_collisions(client, store):
    database = store.settings.db_path
    first = snippets.change(database, SnippetFields(**fields()))[0]
    second = snippets.change(database, SnippetFields(**fields(text="local variant")))[1]
    path = snippets.path_for(database)
    before = path.read_bytes()
    shown = preview(client, payload(fields(), fields(text="incoming"), fields("New"), fields("NEW", "copy")))
    assert [row["action"] for row in shown["rows"]] == ["skip", "skip", "add", "add"]
    assert shown["rows"][0]["exact_ids"] == [first.id]
    assert [row["id"] for row in shown["rows"][1]["matches"]] == [first.id, second.id]
    assert shown["rows"][2]["incoming_collisions"] == [3]
    assert shown["rows"][3]["incoming_collisions"] == [2]
    assert (shown["add_count"], shown["replace_count"], shown["skip_count"]) == (2, 0, 2)
    assert path.read_bytes() == before


def test_commit_replaces_only_the_explicit_duplicate_and_appends_copies_in_file_order(client, store):
    database = store.settings.db_path
    first = snippets.change(database, SnippetFields(**fields()))[0]
    second = snippets.change(database, SnippetFields(**fields(text="local variant")))[1]
    document = payload(fields(text="new variant"), fields(), fields("Other", "negative text", "negative"))
    decisions = [
        {"index": 1, "action": "copy", "name": "Copy"},
        {"index": 0, "action": "replace", "item_id": second.id, "revision": second.revision},
        {"index": 2, "action": "add"},
    ]
    shown = preview(client, document, decisions)
    committed = client.post("/api/snippets/import", json=commit_body(document, shown, decisions))
    assert committed.status_code == 200, committed.text
    saved = committed.json()["items"]
    assert [item["name"] for item in saved] == ["Style", "Style", "Copy", "Other"]
    assert saved[0] == first.model_dump()
    assert saved[1] == {**second.model_dump(), "text": "new variant", "revision": 2}
    assert [item["revision"] for item in saved[2:]] == [1, 1]
    assert len({item["id"] for item in saved}) == 4
    assert {item["id"] for item in saved[2:]}.isdisjoint({first.id, second.id})
    assert [item.model_dump() for item in snippets.read(database)] == saved


def test_commit_uses_one_existing_atomic_writer_and_does_not_partially_publish(client, store, monkeypatch):
    document = payload(fields("First"), fields("Second"))
    shown = preview(client, document)
    calls = []
    write = snippets._write

    def counted_write(path, items):
        calls.append([item.name for item in items])
        assert not path.exists()
        return write(path, items)

    monkeypatch.setattr(snippets, "_write", counted_write)
    result = client.post("/api/snippets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    assert calls == [["First", "Second"]]


def test_unrelated_crud_change_invalidates_whole_preview_without_saving_any_incoming_row(client, store):
    database = store.settings.db_path
    snippets.change(database, SnippetFields(**fields("Existing")))
    document = payload(fields("Incoming"))
    shown = preview(client, document)
    snippets.change(database, SnippetFields(**fields("Other tab")))
    before = snippets.path_for(database).read_bytes()
    result = client.post("/api/snippets/import", json=commit_body(document, shown))
    assert result.status_code == 409, result.text
    assert snippets.path_for(database).read_bytes() == before


@pytest.mark.parametrize("change", ["digest", "payload", "missing_choice", "duplicate_choice", "extra_choice"])
def test_tampered_or_incomplete_commit_is_refused_without_a_sidecar(client, store, change):
    document = payload(fields())
    shown = preview(client, document)
    body = commit_body(document, shown)
    if change == "digest":
        body["payload_digest"] = "0" * 64
    elif change == "payload":
        body["payload"] = payload(fields(text="different"))
    elif change == "missing_choice":
        body["decisions"] = []
    elif change == "duplicate_choice":
        body["decisions"] *= 2
    else:
        body["decisions"].append({"index": 1, "action": "skip"})
    result = client.post("/api/snippets/import", json=body)
    assert result.status_code == 422, result.text
    assert not snippets.path_for(store.settings.db_path).exists()


def test_conflicting_replacement_choices_are_recomputed_before_any_write(client, store):
    database = store.settings.db_path
    local = snippets.change(database, SnippetFields(**fields()))[0]
    document = payload(fields(text="first incoming"), fields(text="second incoming"))
    shown = preview(client, document)
    choices = [
        {"index": index, "action": "replace", "item_id": local.id, "revision": local.revision}
        for index in range(2)
    ]
    before = snippets.path_for(database).read_bytes()
    response = client.post("/api/snippets/import", json=commit_body(document, shown, choices))
    assert response.status_code == 422, response.text
    assert snippets.path_for(database).read_bytes() == before


def test_snippet_lock_contention_refuses_without_changing_the_destination(tmp_path, monkeypatch):
    database = tmp_path / "gallery.db"
    snippets.change(database, SnippetFields(**fields("Kept")))
    body = storage_body(database, payload(fields("Incoming")), [{"index": 0, "action": "add"}])
    path = snippets.path_for(database)
    before = path.read_bytes()

    @contextmanager
    def busy(selected, **kwargs):
        assert selected == path
        raise gallery_lock.GalleryBusy("synthetic external holder")
        yield

    monkeypatch.setattr(gallery_lock, "hold", busy)
    with pytest.raises((snippets.SnippetsError, portable.PortabilityError)) as error:
        snippets.import_collection(database, body)
    assert error.value.status == 409
    assert path.read_bytes() == before


@pytest.mark.parametrize("maintenance", [False, True])
def test_portability_routes_bypass_gallery_model_and_vault_work(client, store, fake, monkeypatch, maintenance):
    manager = main.bundle_manager
    if maintenance:
        monkeypatch.setitem(manager.state, "state", "running")
    monkeypatch.setattr(main, "_switching", True)

    def forbidden(*args, **kwargs):
        pytest.fail("snippet portability reached model/gallery work")

    monkeypatch.setattr(main, "ensure_loaded", forbidden)
    monkeypatch.setattr(fake, "load", forbidden)
    monkeypatch.setattr(main.jobs, "run_when_idle", forbidden)
    monkeypatch.setattr(main.jobs, "wait_for_gate", forbidden)
    monkeypatch.setattr(main.jobs, "submit_cells", forbidden)
    read = snippets.read
    hold = gallery_lock.hold
    snippet_path = snippets.path_for(store.settings.db_path)

    def outside_gallery(selected):
        assert manager.readers == 0
        return read(selected)

    @contextmanager
    def only_snippet_lock(selected, **kwargs):
        assert selected == snippet_path
        assert manager.readers == 0
        with hold(selected, **kwargs):
            yield

    monkeypatch.setattr(snippets, "read", outside_gallery)
    monkeypatch.setattr(gallery_lock, "hold", only_snippet_lock)
    document = payload(fields("Portable"))
    assert client.get("/api/snippets/export").status_code == 200
    shown = preview(client, document)
    result = client.post("/api/snippets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    if maintenance:
        assert client.get("/api/snippets/import/unrelated").status_code == 409
        assert client.get("/api/snippets/export/unrelated").status_code == 409


def test_duplicate_keys_in_local_sidecar_refuse_export_and_import_without_rewriting(client, store):
    database = store.settings.db_path
    document = payload(fields())
    body = storage_body(database, document, [{"index": 0, "action": "add"}]).model_dump(mode="json")
    path = snippets.path_for(database)
    data = b'{"version":1,"items":[],"items":[]}'
    path.write_bytes(data)
    assert client.get("/api/snippets/export").status_code == 503
    assert client.post("/api/snippets/import/preview", json={"payload": document}).status_code == 503
    assert client.post("/api/snippets/import", json=body).status_code == 503
    assert path.read_bytes() == data


# The third destination (GEN#54), the grid's Prompt variables box.
BLOCK = "size = big | small | none\nground = grass | dirt"


def test_variables_snippets_export_preview_and_import_through_the_routes(client, store):
    database = store.settings.db_path
    snippets.change(database, SnippetFields(**fields("Sizes", BLOCK, "variables")))
    exported = client.get("/api/snippets/export")
    assert exported.status_code == 200, exported.text
    document = json.loads(exported.content)
    assert document == payload(fields("Sizes", BLOCK, "variables"))
    # The exact copy is skipped; the same name under Prompt is another snippet.
    document["items"].append(fields("Sizes", "a prompt of that name"))
    document["items"].append(fields("Grounds", "ground = sand | snow", "variables"))
    shown = preview(client, document)
    assert [row["action"] for row in shown["rows"]] == ["skip", "add", "add"]
    assert shown["rows"][0]["snippet"]["target"] == "variables"
    assert [match["target"] for match in shown["rows"][0]["matches"]] == ["variables"]
    assert shown["rows"][1]["matches"] == []
    committed = client.post("/api/snippets/import", json=commit_body(document, shown))
    assert committed.status_code == 200, committed.text
    saved = snippets.read(database)
    assert [(item.name, item.target, item.text) for item in saved] == [
        ("Sizes", "variables", BLOCK), ("Sizes", "prompt", "a prompt of that name"),
        ("Grounds", "variables", "ground = sand | snow"),
    ]


def test_an_unknown_target_in_a_file_is_still_refused_whole(client, store):
    document = payload(fields("Sizes", BLOCK, "variables"), fields("Odd", "text", "variable"))
    response = client.post("/api/snippets/import/preview", json={"payload": document})
    assert response.status_code == 422, response.text
    assert not snippets.path_for(store.settings.db_path).exists()
