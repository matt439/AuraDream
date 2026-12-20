"""Model list routes: model-free, revisioned, outside gallery maintenance."""
from __future__ import annotations

import json

import pytest

from backend import main, model_list, passcode

ROOT = "/api/models/list"
KREA = "black-forest-labs/FLUX.1-Krea-dev"
KREA_LITE = "lite-infer/flux.1-krea-dev-nunchaku-lite-int4_r32-bnb4-text-encoder"
ANIME = "cagliostrolab/animagine-xl-4.0"


def test_add_remove_and_import_answer_the_whole_revisioned_set(client, store):
    path = model_list.path_for(store.settings.db_path)
    assert client.get(ROOT).json() == {
        "items": [], "revision": 0, "initialized": False, "max_items": 200, "imported": None,
    }
    assert not path.exists()
    added = client.post(ROOT, json={"model_id": KREA_LITE, "listed": True})
    assert added.status_code == 200, added.text
    assert added.json()["items"] == [KREA] and added.json()["revision"] == 1 and added.json()["initialized"] is True
    imported = client.post(ROOT + "/import", json={"model_ids": [KREA, "someone/custom"]}).json()
    assert imported == {
        "items": [KREA, "someone/custom"], "revision": 2, "initialized": True, "max_items": 200, "imported": 1,
    }
    removed = client.post(ROOT, json={"model_id": KREA, "listed": False}).json()
    assert removed["items"] == ["someone/custom"] and removed["revision"] == 3
    assert client.get(ROOT).json()["revision"] == 3


def test_legacy_favourites_are_served_and_carried_over_via_http(client, store):
    legacy = model_list.legacy_favourites_path_for(store.settings.db_path)
    legacy.write_text(json.dumps({"version": 1, "revision": 2, "items": [ANIME]}), encoding="utf-8")
    initial = client.get(ROOT).json()
    assert initial == {
        "items": [ANIME], "revision": 0, "initialized": False, "max_items": 200, "imported": None,
    }
    assert not model_list.path_for(store.settings.db_path).exists()
    updated = client.post(ROOT, json={"model_id": "SeeSee21/Z-Anime", "listed": True, "seed": [KREA]}).json()
    assert updated["items"] == [ANIME, KREA, "SeeSee21/Z-Anime"]
    assert updated["revision"] == 1 and updated["initialized"] is True


@pytest.mark.parametrize("body", [
    {"model_id": "", "listed": True}, {"model_id": "private\nsecret", "listed": True},
    {"model_id": "a", "listed": "yes"}, {"model_id": "a"}, {"private-field": "private-value"},
])
def test_invalid_fields_have_a_fixed_redacted_answer(client, store, body):
    response = client.post(ROOT, content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422, response.text
    assert response.json()["detail"] == "Model list fields are invalid. Check the model ids and the list choice."
    assert "private" not in response.text
    assert client.post(ROOT + "/import", json={"model_ids": ["ok", "private\nsecret"]}).status_code == 422
    assert not model_list.path_for(store.settings.db_path).exists()


def test_a_corrupt_file_is_kept_and_a_foreign_origin_refused(client, store):
    path = model_list.path_for(store.settings.db_path)
    path.write_bytes(b"private corrupted model list")
    assert client.get(ROOT).status_code == 503
    result = client.post(ROOT, json={"model_id": KREA, "listed": True})
    assert result.status_code == 503 and "private corrupted" not in result.text
    path.unlink()
    assert client.post(ROOT, json={"model_id": KREA, "listed": True},
                       headers={"Origin": "https://elsewhere.example"}).status_code == 403
    assert not path.exists()


@pytest.mark.parametrize("maintenance", [False, True])
def test_routes_bypass_gallery_maintenance_model_load_and_gpu_gate(client, monkeypatch, maintenance):
    manager = main.bundle_manager
    if maintenance:
        monkeypatch.setitem(manager.state, "state", "running")
    monkeypatch.setattr(main, "_switching", True)

    async def forbidden(*args, **kwargs):
        pytest.fail("model list touched the model load or GPU gate")

    monkeypatch.setattr(main, "ensure_loaded", forbidden)
    monkeypatch.setattr(main.jobs, "wait_for_gate", forbidden)
    read = model_list.read

    def independent(database):
        assert manager.readers == 0
        return read(database)

    monkeypatch.setattr(model_list, "read", independent)
    assert client.get(ROOT).json()["items"] == []
    assert client.post(ROOT, json={"model_id": KREA, "listed": True}).status_code == 200
    assert client.post(ROOT + "/import", json={"model_ids": ["a/b"]}).status_code == 200
    if maintenance:
        assert client.get("/api/gallery").status_code == 409
        assert client.get(ROOT + "-other").status_code == 409


def test_behind_the_passcode_the_routes_need_a_session(client, monkeypatch):
    gate = passcode.Gate("modellist-pass-1", port=main.settings.port)
    monkeypatch.setattr(main, "_passcode_gate", gate)
    refused = client.get(ROOT)
    assert refused.status_code == 401 and refused.json()["code"] == "passcode_required"
    assert client.post(ROOT, json={"model_id": KREA, "listed": True}).status_code == 401
    signed = client.get(ROOT, headers={"Authorization": "Bearer modellist-pass-1"})
    assert signed.status_code == 200, signed.text
