"""Shared HTTP and storage portability contracts for presets and snippets."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from threading import Barrier
from typing import Any, Callable

import pytest

from backend import preset_portability, presets, sidecar_io, snippet_portability, snippets
from backend.api import presets as api_presets
from backend.api import snippets as api_snippets
from backend.schemas.preset_portability import PresetImportCommit
from backend.schemas.presets import MAX_PRESETS, PresetFields, PresetUpdate
from backend.schemas.snippet_portability import SnippetImportCommit
from backend.schemas.snippets import MAX_SNIPPETS, SnippetFields, SnippetUpdate
from tests.helpers.portability_helpers import commit_body, preview_request, storage_body

MAX_REQUEST_BYTES = 8 * 1024 * 1024 + 64 * 1024
_PRESET_ITEM = '{"name":"a","model_id":"m/x","payload":{"prompt":"private_personal_text"}}'


def _preset_fields(name: str = "Study", text: str = "  first line\n日本語 🎨  ", model_id: str = "example/Exact-Checkpoint"):
    return {
        "name": name,
        "model_id": model_id,
        "payload": {
            "mode": "generate", "prompt": text,
            "negative_prompt": "  blurry\r\n lowres  ",
            "steps": None, "guidance_scale": 0, "mu": None, "true_cfg": None,
            "seed": None, "num_images": 2, "runs": 3,
        },
    }


def _preset_grid(name: str = "Grid", model_id: str = "cagliostrolab/animagine-xl-4.0"):
    item = _preset_fields(name=name, model_id=model_id)
    item["payload"]["mode"] = "grid"
    item["payload"]["grid"] = {
        "prompt_axis": "  light = night | day\ncolour = 青 | red  ",
        "prompt_mode": "random", "steps_axis": "28, 12", "cfg_axis": "3,0",
        "mu_axis": "", "size_axis": "1024x768,768x1024",
        "seeds": 5, "seed_axis": "44,11,22", "budget_minutes": 45,
    }
    return item


def _preset_heavy(name: str):
    def nul(length: int) -> str:
        return chr(0) * (length - 1) + "x"

    item = _preset_grid(name=name, model_id="example/Exact-Checkpoint")
    item["payload"]["prompt"] = nul(4000)
    item["payload"]["negative_prompt"] = nul(4000)
    item["payload"]["grid"].update(
        prompt_axis=nul(2000), size_axis=nul(2000), seed_axis=nul(2000),
        steps_axis=nul(200), cfg_axis=nul(200), mu_axis=nul(200),
    )
    return item


def _snippet_fields(name: str = "Style", text: str = "soft light", target: str = "prompt"):
    return {"name": name, "text": text, "target": target}


def _snippet_heavy(name: str):
    return _snippet_fields(name, "\x00" * 15999 + "x")


@dataclass(frozen=True)
class PortabilitySpec:
    name: str
    prefix: str
    format: str
    item_key: str
    max_items: int
    api_mod: Any
    portable_mod: Any
    store_mod: Any
    error_cls: type[Exception]
    commit_cls: Any
    fields_cls: Any
    update_cls: Any
    tmp_glob: str
    request_too_large_detail: str
    payload_too_large_detail: str | None
    make_item: Callable[..., dict[str, Any]]
    make_updated: Callable[[str], dict[str, Any]]
    make_heavy: Callable[[str], dict[str, Any]]
    round_trip_items: Callable[[], list[dict[str, Any]]]
    public_item: Callable[[Any], dict[str, Any]]
    raw_parser_cases: tuple[bytes, ...]
    unreadable_cases: tuple[bytes, ...]

    def payload(self, *items: dict[str, Any]) -> dict[str, Any]:
        return {"format": self.format, "version": 1, "items": list(items)}

    def save(self, database: Any, item: dict[str, Any]):
        return self.store_mod.change(database, self.fields_cls.model_validate(item))

    def preview(self, client: Any, document: dict[str, Any], decisions: list[dict[str, Any]] | None = None):
        return preview_request(client, self.prefix, document, decisions)

    def commit(self, document: dict[str, Any], shown: dict[str, Any], decisions: list[dict[str, Any]] | None = None):
        return commit_body(document, shown, self.item_key, decisions)

    def storage_body(self, database: Any, document: dict[str, Any], decisions: list[dict[str, Any]]):
        return storage_body(
            database, document, decisions,
            portable_mod=self.portable_mod, store_mod=self.store_mod, commit_cls=self.commit_cls,
        )


PRESET_SPEC = PortabilitySpec(
    name="presets",
    prefix="/api/presets",
    format="auradream.generation-presets",
    item_key="preset",
    max_items=MAX_PRESETS,
    api_mod=api_presets,
    portable_mod=preset_portability,
    store_mod=presets,
    error_cls=presets.PresetsError,
    commit_cls=PresetImportCommit,
    fields_cls=PresetFields,
    update_cls=PresetUpdate,
    tmp_glob=".auradream.presets.*.tmp",
    request_too_large_detail="The setup import request is too large.",
    payload_too_large_detail="The portable setup file would exceed 8 MiB.",
    make_item=lambda name="Study", text="  first line\n日本語 🎨  ": _preset_fields(name=name, text=text),
    make_updated=lambda text: {**_preset_fields(text=text), "revision": 1},
    make_heavy=_preset_heavy,
    round_trip_items=lambda: [_preset_fields(), _preset_grid()],
    public_item=lambda item: item.model_dump(include={"name", "model_id", "payload"}),
    raw_parser_cases=(
        b'{"payload":{"format":"auradream.generation-presets","version":1,"items":[]},"payload":{}}',
        b'{"payload":{"format":"auradream.generation-presets","version":1,"items":[{"name":"a","name":"b",'
        b'"model_id":"m/x","payload":{"prompt":"private_personal_text"}}]}}',
        b'{"payload":{"format":"auradream.generation-presets","version":1,"items":[],"private_personal_text":true}}',
        ('{"payload":{"format":"auradream.generation-presets","version":1,"items":['
         + _PRESET_ITEM.replace('"m/x"', '"m/x","id":"' + "0" * 32 + '"') + "]}}").encode(),
        ('{"payload":{"format":"auradream.generation-presets","version":1,"items":['
         + _PRESET_ITEM.replace('"private_personal_text"', '"private_personal_text","step_cache":"fbc"') + "]}}").encode(),
        b'{"payload":{"format":"auradream.generation-presets","version":1,"items":[{"name":"a","model_id":"m/x",'
        b'"payload":{"prompt":"\\ud800"}}]}}',
        b'{"payload":{"format":"auradream.generation-presets","version":true,"items":[]}}',
        b'{"payload":{"format":"auradream.generation-presets","version":3,"items":[]}}',
        b'{"payload":{"format":"auradream.generation-presets","version":NaN,"items":[]}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":1,"items":[]}}',
        b"[" * 17 + b"0" + b"]" * 17,
        b"\xff",
        json.dumps({"payload": {"format": "auradream.generation-presets", "version": 1, "items": []}}).encode("utf-16"),
    ),
    unreadable_cases=(
        b"broken", b'{"version":3,"items":[]}', b'{"version":true,"items":[]}', b'{"version":1,"items":[],"items":[]}',
    ),
)

SNIPPET_SPEC = PortabilitySpec(
    name="snippets",
    prefix="/api/snippets",
    format="auradream.prompt-snippets",
    item_key="snippet",
    max_items=MAX_SNIPPETS,
    api_mod=api_snippets,
    portable_mod=snippet_portability,
    store_mod=snippets,
    error_cls=snippets.SnippetsError,
    commit_cls=SnippetImportCommit,
    fields_cls=SnippetFields,
    update_cls=SnippetUpdate,
    tmp_glob=".auradream.snippets.*.tmp",
    request_too_large_detail="The snippet import request is too large.",
    payload_too_large_detail=None,
    make_item=lambda name="Style", text="soft light": _snippet_fields(name=name, text=text),
    make_updated=lambda text: {**_snippet_fields(text=text), "revision": 1},
    make_heavy=_snippet_heavy,
    round_trip_items=lambda: [
        _snippet_fields(text="  exact\n🎨  "), _snippet_fields("Negative", "blurry", "negative"),
    ],
    public_item=lambda item: {key: item.model_dump()[key] for key in ("name", "text", "target")},
    raw_parser_cases=(
        b'{"payload":{"format":"auradream.prompt-snippets","version":1,"items":[]},"payload":{}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":1,"items":[{"name":"a","name":"b","text":"x","target":"prompt"}]}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":1,"items":[],"private_personal_text":true}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":1,"items":[{"name":"a","text":"\\ud800","target":"prompt"}]}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":true,"items":[]}}',
        b'{"payload":{"format":"auradream.prompt-snippets","version":NaN,"items":[]}}',
        b"[" * 17 + b"0" + b"]" * 17,
        b"\xff",
        json.dumps({"payload": {"format": "auradream.prompt-snippets", "version": 1, "items": []}}).encode("utf-16"),
    ),
    unreadable_cases=(
        b"broken", b'{"version":2,"items":[]}', b'{"version":true,"items":[]}',
    ),
)

SPECS = [PRESET_SPEC, SNIPPET_SPEC]
SPEC_IDS = [spec.name for spec in SPECS]


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_export_and_preview_of_missing_collection_create_no_sidecar(client, store, spec):
    path = spec.store_mod.path_for(store.settings.db_path)
    assert not path.exists()
    assert client.get(f"{spec.prefix}/export").json() == spec.payload()
    shown = spec.preview(client, spec.payload(spec.make_item()))
    assert shown["can_import"] and shown["changed"] and shown["add_count"] == 1
    assert not path.exists() and not list(path.parent.glob(f"*{spec.name}*"))


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_replaying_a_successful_commit_is_stale_and_never_adds_copies_twice(client, store, spec):
    database = store.settings.db_path
    spec.save(database, spec.make_item())
    document = spec.payload(spec.make_item())
    shown = spec.preview(client, document, [{"index": 0, "action": "copy"}])
    body = spec.commit(document, shown)
    assert client.post(f"{spec.prefix}/import", json=body).status_code == 200
    before = spec.store_mod.path_for(database).read_bytes()
    assert client.post(f"{spec.prefix}/import", json=body).status_code == 409
    assert spec.store_mod.path_for(database).read_bytes() == before
    assert len(spec.store_mod.read(database)) == 2


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_stale_target_revision_is_refused_even_with_a_fresh_collection_pin(client, store, spec):
    database = store.settings.db_path
    original = spec.save(database, spec.make_item())[0]
    spec.store_mod.change(database, spec.update_cls.model_validate(spec.make_updated("updated")), item_id=original.id)
    document = spec.payload(spec.make_item(text="incoming"))
    fresh = spec.preview(client, document)
    stale = [{"index": 0, "action": "replace", "item_id": original.id, "revision": 1}]
    before = spec.store_mod.path_for(database).read_bytes()
    result = client.post(f"{spec.prefix}/import", json=spec.commit(document, fresh, stale))
    assert result.status_code == 409, result.text
    assert spec.store_mod.path_for(database).read_bytes() == before


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("empty", [True, False])
def test_empty_and_exact_match_only_previews_are_held_and_commit_does_not_write(client, store, spec, empty, monkeypatch):
    database = store.settings.db_path
    spec.save(database, spec.make_item())
    document = spec.payload() if empty else spec.payload(spec.make_item())
    before = spec.store_mod.path_for(database).read_bytes()
    shown = spec.preview(client, document)
    assert not shown["changed"] and not shown["can_import"] and shown["reason"]

    def forbidden(*args, **kwargs):
        pytest.fail("a no-op import attempted a write")

    monkeypatch.setattr(spec.store_mod, "_write", forbidden)
    result = client.post(f"{spec.prefix}/import", json=spec.commit(document, shown))
    assert result.status_code == 422, result.text
    assert spec.store_mod.path_for(database).read_bytes() == before


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("route_suffix", ["/import/preview", "/import"])
def test_raw_parser_refusals_are_fixed_and_never_echo_personal_input(client, store, spec, route_suffix):
    for raw in spec.raw_parser_cases:
        response = client.post(f"{spec.prefix}{route_suffix}", content=raw, headers={"Content-Type": "application/json"})
        assert response.status_code == 422, response.text
        assert "private_personal_text" not in response.text
        assert not spec.store_mod.path_for(store.settings.db_path).exists()


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("route_suffix", ["/import/preview", "/import"])
def test_request_byte_limit_is_applied_before_json_parsing(client, store, spec, route_suffix):
    raw = b" " * (MAX_REQUEST_BYTES + 1)
    response = client.post(f"{spec.prefix}{route_suffix}", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 413, response.text
    assert response.json()["detail"] == spec.request_too_large_detail
    assert len(response.content) < 1024
    assert not spec.store_mod.path_for(store.settings.db_path).exists()


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("declared_length", [None, "1"])
def test_stream_limit_ignores_missing_or_incorrect_content_length(client, store, spec, monkeypatch, declared_length):
    monkeypatch.setattr(spec.api_mod, "MAX_IMPORT_REQUEST_BYTES", 128)
    headers = {"Content-Type": "application/json"}
    if declared_length is not None:
        headers["Content-Length"] = declared_length
    response = client.post(
        f"{spec.prefix}/import/preview", content=iter([b" " * 80, b" " * 80]), headers=headers,
    )
    assert response.status_code == 413
    assert not spec.store_mod.path_for(store.settings.db_path).exists()


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_payload_has_its_own_byte_bound_inside_a_bounded_request(client, store, spec, monkeypatch):
    monkeypatch.setattr(spec.portable_mod, "MAX_PORTABLE_BYTES", 256)
    response = client.post(
        f"{spec.prefix}/import/preview",
        json={"payload": spec.payload(spec.make_item(text="x" * 500))},
    )
    assert response.status_code == 422
    if spec.payload_too_large_detail is not None:
        assert response.json()["detail"] == spec.payload_too_large_detail
    assert not spec.store_mod.path_for(store.settings.db_path).exists()


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_unreadable_destination_blocks_export_preview_and_commit_without_replacing_file(client, store, spec):
    database = store.settings.db_path
    document = spec.payload(spec.make_item())
    body = spec.storage_body(database, document, [{"index": 0, "action": "add"}]).model_dump(mode="json")
    path = spec.store_mod.path_for(database)
    for raw in spec.unreadable_cases:
        path.write_bytes(raw)
        assert client.get(f"{spec.prefix}/export").status_code == 503
        assert client.post(f"{spec.prefix}/import/preview", json={"payload": document}).status_code == 503
        assert client.post(f"{spec.prefix}/import", json=body).status_code == 503
        assert path.read_bytes() == raw


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_round_trip_between_scratch_databases_assigns_fresh_ids_and_repeats_as_exact_skips(tmp_path, spec):
    source = tmp_path / "source" / "gallery.db"
    destination = tmp_path / "destination" / "gallery.db"
    original = []
    for item in spec.round_trip_items():
        original = spec.save(source, item)
    raw = spec.portable_mod.export_portable(original)
    document = json.loads(raw)
    body = spec.storage_body(destination, document, [{"index": 0, "action": "add"}, {"index": 1, "action": "add"}])
    saved = spec.store_mod.import_collection(destination, body)
    assert [spec.public_item(item) for item in saved] == document["items"]
    assert {item.id for item in saved}.isdisjoint({item.id for item in original})
    assert [item.revision for item in saved] == [1, 1]
    assert spec.store_mod.read(source) == original and spec.store_mod.read(destination) == saved
    repeated = spec.portable_mod.plan_merge(saved, spec.portable_mod.parse_portable(raw))
    assert not repeated.changed and repeated.skip_count == 2
    assert not source.exists() and not destination.exists()


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_two_simultaneous_imports_from_one_snapshot_allow_only_one_atomic_commit(tmp_path, spec):
    database = tmp_path / "gallery.db"
    body = spec.storage_body(database, spec.payload(spec.make_item("Incoming")), [{"index": 0, "action": "add"}])
    barrier = Barrier(2)

    def import_once():
        barrier.wait(timeout=30)
        try:
            return spec.store_mod.import_collection(database, body)
        except (spec.error_cls, spec.portable_mod.PortabilityError) as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: import_once(), range(2)))
    successes = [result for result in results if isinstance(result, list)]
    assert len(successes) == 1 and results.count(409) == 1
    assert spec.store_mod.read(database) == successes[0] and len(successes[0]) == 1


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("operation", ["write", "fsync", "replace"])
def test_import_write_failures_preserve_every_old_row_and_remove_temporary_files(tmp_path, monkeypatch, spec, operation):
    database = tmp_path / "gallery.db"
    spec.save(database, spec.make_item("Kept"))
    body = spec.storage_body(database, spec.payload(spec.make_item("Incoming 1"), spec.make_item("Incoming 2")), [
        {"index": 0, "action": "add"}, {"index": 1, "action": "add"},
    ])
    path = spec.store_mod.path_for(database)
    before = path.read_bytes()

    def fail(*args, **kwargs):
        raise PermissionError("synthetic storage failure")

    if operation == "write":
        temporary_file = sidecar_io.tempfile.NamedTemporaryFile

        class BrokenWriter:
            def __init__(self, *args, **kwargs):
                self.file = temporary_file(*args, **kwargs)

            def __enter__(self):
                self.file.__enter__()
                return self

            def __exit__(self, *args):
                return self.file.__exit__(*args)

            @property
            def name(self):
                return self.file.name

            def fileno(self):
                return self.file.fileno()

            write = staticmethod(fail)

        monkeypatch.setattr(sidecar_io.tempfile, "NamedTemporaryFile", BrokenWriter)
    else:
        monkeypatch.setattr(sidecar_io.os, operation, fail)
    with pytest.raises((spec.error_cls, spec.portable_mod.PortabilityError)) as error:
        spec.store_mod.import_collection(database, body)
    assert error.value.status == 503
    assert path.read_bytes() == before
    assert list(tmp_path.glob(spec.tmp_glob)) == []


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_commit_rechecks_final_count_under_lock_without_partial_additions(tmp_path, spec):
    database = tmp_path / "gallery.db"
    first = spec.save(database, spec.make_item("Local 0"))[0]
    full = [first.model_copy(update={"id": f"{index:032x}", "name": f"Local {index}"}) for index in range(spec.max_items)]
    spec.store_mod._write(spec.store_mod.path_for(database), full)
    body = spec.storage_body(database, spec.payload(spec.make_item("Too many")), [{"index": 0, "action": "add"}])
    before = spec.store_mod.path_for(database).read_bytes()
    with pytest.raises((spec.error_cls, spec.portable_mod.PortabilityError)) as error:
        spec.store_mod.import_collection(database, body)
    assert error.value.status == 422
    assert spec.store_mod.path_for(database).read_bytes() == before


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
def test_commit_rechecks_combined_encoded_bytes_without_partial_additions(tmp_path, spec):
    database = tmp_path / "gallery.db"
    first = spec.save(database, spec.make_heavy("Local 0"))[0]
    local = [first.model_copy(update={"id": f"{index:032x}", "name": f"Local {index}"}) for index in range(50)]
    spec.store_mod._write(spec.store_mod.path_for(database), local)
    incoming = spec.payload(*(spec.make_heavy(f"Incoming {index}") for index in range(50)))
    body = spec.storage_body(database, incoming, [{"index": index, "action": "add"} for index in range(50)])
    before = spec.store_mod.path_for(database).read_bytes()
    with pytest.raises((spec.error_cls, spec.portable_mod.PortabilityError)) as error:
        spec.store_mod.import_collection(database, body)
    assert error.value.status == 422
    if spec.payload_too_large_detail is not None:
        assert "8 MiB" in str(error.value)
    assert spec.store_mod.path_for(database).read_bytes() == before


@pytest.mark.parametrize("spec", SPECS, ids=SPEC_IDS)
@pytest.mark.parametrize("route_suffix", ["/import/preview", "/import"])
def test_import_routes_refuse_foreign_origin_before_writing(client, store, spec, route_suffix):
    result = client.post(
        f"{spec.prefix}{route_suffix}",
        json={"payload": spec.payload(spec.make_item())},
        headers={"Origin": "https://elsewhere.example"},
    )
    assert result.status_code == 403
    assert not spec.store_mod.path_for(store.settings.db_path).exists()
