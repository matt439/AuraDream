"""Setup portability previews are cold; only a pinned atomic commit saves raw drafts."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from threading import Barrier

import pytest

from backend.api import presets as api_presets
from backend import gallery_lock, main, model_selection, preset_portability as portable, presets
from backend.schemas.preset_portability import PresetImportCommit
from backend.schemas.presets import Preset, PresetFields, PresetUpdate
from tests.helpers.portability_helpers import (
    chosen_rows as _chosen_rows,
    commit_body as _commit_body,
    preview_request,
    storage_body as _storage_body,
)


FORMAT = "auradream.generation-presets"
FOREIGN = "example/Exact-Checkpoint"
OTHER = "cagliostrolab/animagine-xl-4.0"


def fields(name="Study", model_id=FOREIGN, **changes):
    raw = {
        "mode": "generate", "prompt": "  first line\n日本語 🎨  ",
        "negative_prompt": "  blurry\r\n lowres  ",
        "steps": None, "guidance_scale": 0, "mu": None, "true_cfg": None,
        "seed": None, "num_images": 2, "runs": 3, **changes,
    }
    return {"name": name, "model_id": model_id, "payload": raw}


def grid_fields(name="Grid", model_id=FOREIGN, **changes):
    return fields(name, model_id, mode="grid", grid={
        "prompt_axis": "  light = night | day\ncolour = 青 | red  ",
        "prompt_mode": "random", "steps_axis": "28, 12", "cfg_axis": "3,0",
        "mu_axis": "", "size_axis": "1024x768,768x1024",
        "seeds": 5, "seed_axis": "44,11,22", "budget_minutes": 45,
    }, **changes)


def complete(item):
    return PresetFields.model_validate(item).model_dump()


def payload(*items):
    return {"format": FORMAT, "version": 1, "items": list(items)}


def save(database, item):
    return presets.change(database, PresetFields.model_validate(item))


def preview(client, document, decisions=None):
    return preview_request(client, "/api/presets", document, decisions)


def chosen_rows(shown):
    return _chosen_rows(shown, "preset")


def commit_body(document, shown, decisions=None):
    return _commit_body(document, shown, "preset", decisions)


def storage_body(database, document, decisions):
    return _storage_body(
        database, document, decisions,
        portable_mod=portable, store_mod=presets, commit_cls=PresetImportCommit,
    )


def test_export_is_one_complete_snapshot_of_every_checkpoint_without_identity_or_write(client, store, monkeypatch):
    database = store.settings.db_path
    save(database, fields())
    save(database, grid_fields(model_id=OTHER))
    save(database, fields("Selected", main.services.model_id()))
    before = presets.path_for(database).read_bytes()

    def no_write(*args, **kwargs):
        pytest.fail("export wrote the setup file")

    monkeypatch.setattr(presets, "_write", no_write)
    exported = client.get("/api/presets/export")
    assert exported.status_code == 200, exported.text
    disposition = exported.headers["content-disposition"]
    assert "attachment" in disposition and "auradream-generation-setups.json" in disposition
    assert exported.headers["cache-control"] == "no-store"
    assert exported.headers["content-type"].startswith("application/json")
    document = json.loads(exported.content.decode("utf-8"))
    assert set(document) == {"format", "version", "items"}
    assert document["format"] == FORMAT and document["version"] == 1
    assert document["items"] == [
        complete(fields()), complete(grid_fields(model_id=OTHER)),
        complete(fields("Selected", main.services.model_id())),
    ]
    assert document["items"][0]["payload"]["seed"] is None
    assert document["items"][0]["payload"]["guidance_scale"] == 0
    assert "id" not in document["items"][0] and "revision" not in document["items"][0]
    assert presets.path_for(database).read_bytes() == before


def test_version_two_recipe_round_trips_through_export_import_and_restore_validation(client, store):
    model_id = main.services.model_id()
    database = store.settings.db_path
    recipe = {"scale": 1.25, "strength": 0.4, "steps": None}
    save(database, fields("Ordinary", model_id))
    older, original = save(database, fields("Two-stage", model_id, then_refine=recipe))
    document = client.get("/api/presets/export").json()
    assert document["version"] == 2
    assert "then_refine" not in document["items"][0]["payload"]
    assert document["items"][1]["payload"]["then_refine"] == recipe
    assert client.post("/api/presets/import/preview", json={"payload": {**document, "version": 1}}).status_code == 422

    client.delete(f"/api/presets/{original.id}?revision={original.revision}").raise_for_status()
    path = presets.path_for(database)
    assert json.loads(path.read_bytes())["version"] == 1
    shown = preview(client, document)
    assert [row["action"] for row in shown["rows"]] == ["skip", "add"]
    result = client.post("/api/presets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    saved_older, restored = result.json()["items"]
    assert saved_older == older.model_dump()
    assert restored["id"] != original.id and restored["payload"] == original.payload.model_dump()
    assert json.loads(path.read_bytes())["version"] == 2

    checked = client.post(f"/api/presets/{restored['id']}/validate", json={
        "revision": restored["revision"], "model_revision": model_selection.revision(),
    })
    assert checked.status_code == 200, checked.text
    assert checked.json()["saved"]["then_refine"] == recipe
def test_export_keeps_its_snapshot_when_crud_commits_during_the_read(client, store, monkeypatch):
    database = store.settings.db_path
    original = save(database, fields())[0]
    read = presets.read
    calls = []

    def capture_then_edit(selected):
        result = read(selected)
        calls.append(selected)
        presets.change(selected, PresetUpdate.model_validate({**fields("Edited"), "revision": 1}), item_id=original.id)
        return result

    monkeypatch.setattr(presets, "read", capture_then_edit)
    response = client.get("/api/presets/export")
    assert response.status_code == 200, response.text
    assert calls == [database]
    assert response.json()["items"] == [complete(fields())]
    assert read(database)[0].name == "Edited"


def test_export_route_is_registered_before_the_item_route(client, store):
    router = api_presets.create_router(main.services)
    paths = [getattr(route, "path", None) for route in router.routes]
    assert paths.index("/api/presets/export") < paths.index("/api/presets/{item_id}")
    response = client.get("/api/presets/export")
    assert response.status_code == 200 and response.json() == payload()


def test_preview_shows_every_candidate_exact_ids_and_file_index_collisions(client, store):
    database = store.settings.db_path
    first = save(database, fields())[0]
    second = save(database, fields(prompt="local variant"))[1]
    save(database, fields(model_id=OTHER))
    path = presets.path_for(database)
    before = path.read_bytes()
    shown = preview(client, payload(
        fields(), fields(prompt="incoming"), fields("New"), grid_fields("NEW"),
    ))
    assert [row["action"] for row in shown["rows"]] == ["skip", "skip", "add", "add"]
    assert shown["rows"][0]["exact_ids"] == [first.id]
    assert [row["id"] for row in shown["rows"][1]["matches"]] == [first.id, second.id]
    assert shown["rows"][2]["incoming_collisions"] == [3]
    assert shown["rows"][3]["incoming_collisions"] == [2]
    assert (shown["add_count"], shown["replace_count"], shown["skip_count"]) == (2, 0, 2)
    assert path.read_bytes() == before


def test_commit_replaces_only_the_explicit_target_and_appends_in_file_order(client, store):
    database = store.settings.db_path
    first = save(database, fields())[0]
    second = save(database, fields(prompt="local variant"))[1]
    document = payload(fields(prompt="new variant"), fields(), grid_fields("Other", OTHER))
    decisions = [
        {"index": 1, "action": "copy", "name": "Copy"},
        {"index": 0, "action": "replace", "item_id": second.id, "revision": second.revision},
        {"index": 2, "action": "add"},
    ]
    shown = preview(client, document, decisions)
    committed = client.post("/api/presets/import", json=commit_body(document, shown, decisions))
    assert committed.status_code == 200, committed.text
    saved = committed.json()["items"]
    assert [item["name"] for item in saved] == ["Study", "Study", "Copy", "Other"]
    assert saved[0] == first.model_dump()
    assert saved[1] == {**second.model_dump(), "payload": complete(fields(prompt="new variant"))["payload"], "revision": 2}
    assert saved[3]["model_id"] == OTHER and saved[3]["payload"]["mode"] == "grid"
    assert [item["revision"] for item in saved[2:]] == [1, 1]
    assert len({item["id"] for item in saved}) == 4
    assert [item.model_dump() for item in presets.read(database)] == saved


def test_commit_uses_one_existing_atomic_writer_without_capture_validation(client, store, monkeypatch):
    document = payload(fields("First"), grid_fields("Second"))
    shown = preview(client, document)
    calls = []
    write = presets._write

    def counted_write(path, items):
        calls.append([item.name for item in items])
        assert not path.exists()
        return write(path, items)

    def forbidden(*args, **kwargs):
        pytest.fail("import reached capture validation or the model selection")

    monkeypatch.setattr(presets, "_write", counted_write)
    monkeypatch.setattr(api_presets, "validate_payload", forbidden)
    monkeypatch.setattr(model_selection, "current_settings", forbidden)
    result = client.post("/api/presets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    assert calls == [["First", "Second"]]


def test_unrelated_crud_change_invalidates_whole_preview_without_saving_any_row(client, store):
    database = store.settings.db_path
    save(database, fields("Existing"))
    document = payload(fields("Incoming"))
    shown = preview(client, document)
    save(database, fields("Other tab"))
    before = presets.path_for(database).read_bytes()
    result = client.post("/api/presets/import", json=commit_body(document, shown))
    assert result.status_code == 409, result.text
    assert "changed" in result.json()["detail"]
    assert presets.path_for(database).read_bytes() == before


@pytest.mark.parametrize("change", [
    "digest", "payload", "missing_choice", "partial_choice", "duplicate_choice", "extra_choice", "all_skip",
])
def test_stale_file_digest_or_incomplete_choices_are_refused_without_a_sidecar(client, store, change):
    document = payload(fields(), fields("Second"))
    shown = preview(client, document)
    body = commit_body(document, shown)
    if change == "digest":
        body["payload_digest"] = "0" * 64
    elif change == "payload":
        body["payload"] = payload(fields(prompt="different"), fields("Second"))
    elif change == "missing_choice":
        body["decisions"] = []
    elif change == "partial_choice":
        body["decisions"] = body["decisions"][:1]
    elif change == "duplicate_choice":
        body["decisions"] = [body["decisions"][0]] * 2
    elif change == "extra_choice":
        body["decisions"].append({"index": 2, "action": "skip"})
    else:
        body["decisions"] = [{"index": 0, "action": "skip"}, {"index": 1, "action": "skip"}]
    result = client.post("/api/presets/import", json=body)
    assert result.status_code == 422, result.text
    assert "first line" not in result.text
    assert not presets.path_for(store.settings.db_path).exists()


def test_replacement_never_crosses_checkpoints_or_targets_one_row_twice(client, store):
    database = store.settings.db_path
    local = save(database, fields())[0]
    other = save(database, fields(model_id=OTHER))[1]
    before = presets.path_for(database).read_bytes()
    document = payload(fields(prompt="first incoming"), fields(prompt="second incoming"))
    shown = preview(client, document)
    twice = [
        {"index": index, "action": "replace", "item_id": local.id, "revision": local.revision}
        for index in range(2)
    ]
    crossed = [
        {"index": 0, "action": "replace", "item_id": other.id, "revision": other.revision},
        {"index": 1, "action": "skip"},
    ]
    for choices in (twice, crossed):
        response = client.post("/api/presets/import", json=commit_body(document, shown, choices))
        assert response.status_code == 422, response.text
    assert presets.path_for(database).read_bytes() == before


def test_import_shares_the_existing_sidecar_with_crud(client, store):
    database = store.settings.db_path
    document = payload(fields())
    shown = preview(client, document)
    result = client.post("/api/presets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    assert presets.path_for(database).name == "auradream.presets.json"
    assert client.get("/api/presets").json()["items"] == result.json()["items"]
    names = {path.name.lower() for path in database.parent.glob("*presets*")} - {"auradream.presets.json.gallery.lock"}
    assert names == {"auradream.presets.json"}


def test_concurrent_crud_and_import_from_one_snapshot_never_merge_partially(tmp_path):
    database = tmp_path / "gallery.db"
    local = save(database, fields("Local"))[0]
    body = storage_body(database, payload(fields("Incoming")), [{"index": 0, "action": "add"}])
    barrier = Barrier(2)

    def crud():
        barrier.wait(timeout=30)
        try:
            return presets.change(
                database, PresetUpdate.model_validate({**fields("Renamed"), "revision": 1}), item_id=local.id,
            )
        except presets.PresetsError as exc:
            return exc.status

    def import_once():
        barrier.wait(timeout=30)
        try:
            return presets.import_collection(database, body)
        except (presets.PresetsError, portable.PortabilityError) as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        edited, imported = pool.submit(crud), pool.submit(import_once)
        edited, imported = edited.result(), imported.result()
    assert isinstance(edited, list)
    final = presets.read(database)
    if isinstance(imported, list):
        # The import won the reservation; the CRUD edit then applied on top.
        assert [item.name for item in final] == ["Renamed", "Incoming"]
    else:
        assert imported == 409
        assert final == edited and [item.name for item in final] == ["Renamed"]


def test_preset_lock_contention_refuses_without_changing_the_destination(tmp_path, monkeypatch):
    database = tmp_path / "gallery.db"
    save(database, fields("Kept"))
    body = storage_body(database, payload(fields("Incoming")), [{"index": 0, "action": "add"}])
    path = presets.path_for(database)
    before = path.read_bytes()

    @contextmanager
    def busy(selected, **kwargs):
        assert selected == path
        raise gallery_lock.GalleryBusy("synthetic external holder")
        yield

    monkeypatch.setattr(gallery_lock, "hold", busy)
    with pytest.raises((presets.PresetsError, portable.PortabilityError)) as error:
        presets.import_collection(database, body)
    assert error.value.status == 409
    assert path.read_bytes() == before


def test_foreign_and_unavailable_checkpoints_are_stored_raw_without_switching(client, store):
    model_before = model_selection._selection
    document = payload(fields(model_id="someone/Not-In-The-Catalogue"), grid_fields(model_id=OTHER))
    shown = preview(client, document)
    result = client.post("/api/presets/import", json=commit_body(document, shown))
    assert result.status_code == 200, result.text
    saved = result.json()["items"]
    assert [item["model_id"] for item in saved] == ["someone/Not-In-The-Catalogue", OTHER]
    assert [item["payload"] for item in saved] == [complete(item)["payload"] for item in document["items"]]
    assert model_selection._selection == model_before


@pytest.mark.parametrize("maintenance", [False, True])
def test_portability_routes_bypass_gallery_model_switch_hub_and_queue_work(client, store, fake, monkeypatch, maintenance):
    manager = main.bundle_manager
    if maintenance:
        monkeypatch.setitem(manager.state, "state", "running")
    # A switch in progress refuses model-dependent requests; transfer is not one.
    monkeypatch.setattr(main, "_switching", True)

    def forbidden(*args, **kwargs):
        pytest.fail("setup portability reached model/gallery/queue/Hub work")

    for obj, names in (
        (fake, ("describe", "load", "generate")),
        (main.jobs, ("submit", "submit_cells", "run_when_idle", "wait_for_gate")),
        (main, ("ensure_loaded",)),
        (main.hub_access, ("check",)),
        (api_presets, ("validate_payload",)),
        (model_selection, ("current_settings",)),
    ):
        for name in names:
            monkeypatch.setattr(obj, name, forbidden)
    read = presets.read
    hold = gallery_lock.hold
    preset_path = presets.path_for(store.settings.db_path)

    def outside_gallery(selected):
        assert manager.readers == 0 and main._model_requests == 0
        return read(selected)

    @contextmanager
    def only_preset_lock(selected, **kwargs):
        assert selected == preset_path
        assert manager.readers == 0 and main._model_requests == 0
        with hold(selected, **kwargs):
            yield

    monkeypatch.setattr(presets, "read", outside_gallery)
    monkeypatch.setattr(gallery_lock, "hold", only_preset_lock)
    headers = {"X-AuraDream-Model-Revision": "malformed"}
    document = payload(fields("Portable"))
    assert client.get("/api/presets/export", headers=headers).status_code == 200
    shown = preview(client, document)
    result = client.post("/api/presets/import", json=commit_body(document, shown), headers=headers)
    assert result.status_code == 200, result.text
    assert not fake.requests
    if maintenance:
        assert client.get("/api/presets/import/unrelated").status_code == 409
        assert client.get("/api/presets/export/unrelated").status_code == 409


def test_transfer_routes_are_not_model_dependent():
    for method, path in (
        ("GET", "/api/presets/export"), ("POST", "/api/presets/import/preview"), ("POST", "/api/presets/import"),
    ):
        assert not api_presets.depends_on_model(method, path)
    assert api_presets.depends_on_model("POST", "/api/presets")


def test_imported_setups_keep_preset_model_identity(client, store):
    document = payload(fields())
    shown = preview(client, document)
    saved = client.post("/api/presets/import", json=commit_body(document, shown)).json()["items"]
    assert Preset.model_validate(saved[0]).model_id == FOREIGN
