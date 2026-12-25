"""Restore one selected archived image through its private browsing view."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from backend.bundles import leases as bundle_leases
from backend import bundles, storage
from backend.api.bundle_browse import VIEW_HEADER
from backend.bundles.manager import BROWSE_PREFIX, RESTORE_PATH
from tests.helpers.bundle_helpers import bundle_snapshot, png_metadata, save_source, use_destination
from tests.helpers.bundle_helpers import _finish
from tests.helpers.bundle_helpers import _inpaint_gallery
from tests.helpers.bundle_helpers import _open, _selected


@pytest.mark.parametrize("password", [None, "private password"])
def test_restore_keeper_and_mask_remaps_the_collision_and_recognizes_a_repeat(
    client, store, tmp_path, monkeypatch, password,
):
    source, keeper, digest, unused = _inpaint_gallery()
    unrelated = save_source("unrelated archive record", 20)
    # A second keeper proves that the source can be reused without being
    # selected a second time once the destination contains the same image.
    second = save_source("second keeper", 21, reference=[source.id])
    path = Path(bundles.export_bundle(password=password, keep_gallery=True)["path"])
    use_destination(store, monkeypatch, tmp_path)
    collision = save_source("unrelated live image", 90)
    assert collision.id == source.id
    headers = _open(client, path, password)
    before = bundle_snapshot(store)

    request = {"image_id": keeper.id}
    assert client.post(RESTORE_PATH + "/preview", json=request).status_code == 410
    preview = client.post(RESTORE_PATH + "/preview", headers=headers, json=request)
    assert "no-store" in preview.headers["cache-control"]
    dependencies = preview.json()["dependencies"]
    assert [(item["kind"], item["id"], item["status"]) for item in dependencies] == [
        ("image", source.id, "available"), ("mask", digest, "available"),
    ]
    refused = _finish(client, _selected(client, headers, keeper.id, [unrelated.id]))
    assert refused["state"] == "failed" and "only replay dependencies" in refused["error"].lower()
    assert bundle_snapshot(store) == before

    outcome = _finish(client, _selected(client, headers, keeper.id, [source.id]))
    assert outcome["state"] == "done", outcome
    result = outcome["result"]
    assert result["imported"] == 2 and not result["replay_unavailable"]
    assert "private password" not in str(outcome) and path.name not in str(outcome)
    restored = store.get_image(result["image_id"])
    assert restored.mask == digest
    local_source = store.get_image(restored.refine)
    assert local_source.id != collision.id and local_source.filename == source.filename
    assert png_metadata(store.settings.outputs_dir / restored.filename)["refine"] == local_source.id
    assert store.mask_path(digest).is_file() and unused not in store._tracked_masks()
    assert {row.prompt for row in store.list_images()[0]} == {keeper.prompt, source.prompt, collision.prompt}
    assert not (store.settings.outputs_dir / unrelated.filename).exists()

    repeated = _finish(client, _selected(client, headers, keeper.id, [source.id]))["result"]
    assert repeated["imported"] == 0 and repeated["present"] == 2 and repeated["image_id"] == restored.id
    preview = client.post(RESTORE_PATH + "/preview", headers=headers, json={"image_id": second.id}).json()
    assert preview["dependencies"][0]["status"] == "present"
    result = _finish(client, _selected(client, headers, second.id))["result"]
    assert result["present"] == 1 and result["imported"] == 1 and not result["replay_unavailable"]
    assert store.get_image(result["image_id"]).reference == [local_source.id]
    store.bin_images([restored.id])
    binned = _finish(client, _selected(client, headers, keeper.id))["result"]
    assert binned["image_id"] == restored.id and binned["image_binned"] and binned["imported"] == 0


def test_missing_archive_source_does_not_bind_to_a_colliding_live_id(client, store, tmp_path, monkeypatch):
    source = save_source()
    keeper = save_source("keeper without its source", 5, refine=source.id, strength=0.6)
    path = Path(bundles.export_bundle(keep_gallery=True, ids=[keeper.id])["path"])
    use_destination(store, monkeypatch, tmp_path)
    assert save_source("different image reusing the original source ID", 18).id == source.id
    headers = _open(client, path)
    preview = client.post(RESTORE_PATH + "/preview", headers=headers, json={"image_id": keeper.id}).json()
    assert preview["dependencies"] == [
        {"kind": "image", "id": source.id, "used_by": keeper.id, "role": "refine", "status": "missing"},
    ]
    result = _finish(client, _selected(client, headers, keeper.id))["result"]
    assert result["replay_unavailable"] and result["unresolved_references"] == 1
    assert store.get_image(result["image_id"]).refine is None


def test_importing_source_later_leaves_a_known_keepers_unresolved_link_visible(client, store):
    source = save_source()
    keeper = save_source("keeper with an omitted source", 6, refine=source.id, strength=0.6)
    path = Path(bundles.export_bundle(expected=2)["path"])
    headers = _open(client, path)
    first = _finish(client, _selected(client, headers, keeper.id))["result"]
    assert first["replay_unavailable"] and first["imported"] == 1
    repeat = _finish(client, _selected(client, headers, keeper.id, [source.id]))["result"]
    assert repeat["replay_unavailable"] and repeat["imported"] == 1 and repeat["present"] == 1
    assert repeat["image_id"] == first["image_id"] and store.get_image(repeat["image_id"]).refine is None


def test_accepted_restore_keeps_its_pinned_input_after_view_closes(client, store, monkeypatch):
    keeper = save_source("binned keeper")
    storage.bin_images([keeper.id])
    archive = Path(bundles.export_bundle(expected=1)["path"])
    headers = _open(client, archive)
    reached, proceed = threading.Event(), threading.Event()
    original = bundles.restore_selection

    def held(*args):
        reached.set()
        assert proceed.wait(10)
        return original(*args)

    monkeypatch.setattr(bundles, "restore_selection", held)
    operation = _selected(client, headers, keeper.id)
    try:
        assert reached.wait(10)
        assert client.delete(BROWSE_PREFIX, headers=headers).status_code == 204
        assert client.post(BROWSE_PREFIX + "/images", headers=headers, json={}).status_code == 410
        assert bundle_leases.downloads.leased(archive)
    finally:
        proceed.set()
    state = _finish(client, operation)
    assert state["state"] == "done", state
    result = state["result"]
    assert result["image_binned"] is True and store.get_image(result["image_id"]) is None
    assert store.get_image(result["image_id"], include_binned=True).filename == keeper.filename
    assert not bundle_leases.downloads.leased(archive)


def test_restore_edit_detailer_and_controlnet_selective_dependencies(client, store, tmp_path, monkeypatch):
    from PIL import Image
    from backend import controlnet_admission
    from backend.controlnet_contract import SIZE as CN_SIZE, ControlNetPreview
    from backend.instruction_edit import KONTEXT_V1, StoredInstructionEdit, descriptor_from_image
    from backend.schemas import GenerateRequest
    from backend.tiled_refine_contract import MODEL_ID, QUANTIZATION
    from tests.helpers.detailer_helpers import plan_for, save_detail

    # 1) Edit record with full RGB source proof
    with Image.new("RGB", (1024, 1024), (11, 32, 47)) as src_img:
        edit_src = store.save_image(
            src_img, GenerateRequest(prompt="edit source", width=1024, height=1024),
            seed=3, duration_ms=1, model_id="source/checkpoint", quantization="fp8",
        )
        proof = descriptor_from_image(edit_src.filename, src_img)
    bound = StoredInstructionEdit(source=edit_src.id, recipe="kontext-v1", edit_source=proof)
    with Image.new("RGB", (512, 512), (50, 30, 10)) as child_img:
        edited = store.save_image(
            child_img, GenerateRequest(prompt="make it night", edit=bound, width=512, height=512, seed=7),
            seed=7, duration_ms=1, model_id=KONTEXT_V1.model_id, quantization="fp8",
        )

    # 2) Detailer record with frozen plan masks
    det_src = save_source("detailer source", seed=11)
    plan = plan_for(det_src, regions=2)
    detailed = save_detail(det_src, plan, pass_index=0)

    # 3) ControlNet record with guide link
    with Image.new("RGB", CN_SIZE, (32, 8, 128)) as guide_img:
        guide = store.save_image(
            guide_img, GenerateRequest(prompt="cn guide", width=1024, height=1024),
            seed=4, duration_ms=1, model_id=MODEL_ID, quantization=QUANTIZATION,
        )
    cn_spec = controlnet_admission.preview(ControlNetPreview(source=guide.id, mode="pose"))
    with Image.new("RGB", CN_SIZE, (12, 34, 56)) as cn_out:
        conditioned = store.save_image(
            cn_out,
            GenerateRequest(prompt="cn out", width=1024, height=1024, steps=28,
                            guidance_scale=5, num_images=1, seed=42, spatial_conditioning=cn_spec),
            seed=42, duration_ms=1, model_id=MODEL_ID, quantization=QUANTIZATION,
        )

    archive = Path(bundles.export_bundle(keep_gallery=True)["path"])
    use_destination(store, monkeypatch, tmp_path)
    headers = _open(client, archive)

    # Edit: omitted source keeps intent unresolved; included source restores and remaps.
    edit_preview = client.post(RESTORE_PATH + "/preview", headers=headers, json={"image_id": edited.id}).json()
    assert [(d["kind"], d["role"], d["id"], d["status"]) for d in edit_preview["dependencies"]] == [
        ("image", "edit", edit_src.id, "available"),
    ]
    omitted_edit = _finish(client, _selected(client, headers, edited.id))["result"]
    assert omitted_edit["replay_unavailable"] and store.get_image(omitted_edit["image_id"]).edit.source is None

    # Detailer: mask dependency comes from plan.masks even without selecting refine source.
    det_preview = client.post(RESTORE_PATH + "/preview", headers=headers, json={"image_id": detailed.id}).json()
    mask_deps = [d for d in det_preview["dependencies"] if d["kind"] == "mask"]
    assert {d["id"] for d in mask_deps} == set(plan.masks)
    assert all(d["status"] == "available" for d in mask_deps)
    # Restore detailer alone (refine source omitted): masks from detailer plan are still included.
    det_alone = _finish(client, _selected(client, headers, detailed.id))["result"]
    assert det_alone["imported"] == 1
    assert all(store.mask_path(digest).is_file() for digest in plan.masks)

    # ControlNet: colliding live ID never hijacks an omitted guide.
    save_source("colliding cn id", seed=99)
    cn_preview = client.post(RESTORE_PATH + "/preview", headers=headers, json={"image_id": conditioned.id}).json()
    assert [(d["kind"], d["role"], d["id"], d["status"]) for d in cn_preview["dependencies"]] == [
        ("image", "controlnet", guide.id, "available"),
    ]
    cn_omitted = _finish(client, _selected(client, headers, conditioned.id))["result"]
    assert cn_omitted["replay_unavailable"]
    assert store.get_image(cn_omitted["image_id"]).spatial_conditioning.source is None

    # Fresh destination: restoring with sources resolves and remaps edit and ControlNet links.
    use_destination(store, monkeypatch, tmp_path / "with-sources")
    save_source("unrelated colliding id", seed=77)
    included_edit = _finish(client, _selected(client, headers, edited.id, [edit_src.id]))["result"]
    assert not included_edit["replay_unavailable"]
    assert store.get_image(included_edit["image_id"]).edit.source is not None

    cn_included = _finish(client, _selected(client, headers, conditioned.id, [guide.id]))["result"]
    assert not cn_included["replay_unavailable"]
    restored_cn = store.get_image(cn_included["image_id"]).spatial_conditioning
    assert restored_cn.source is not None and store.get_image(restored_cn.source).filename == guide.filename


def test_restore_catalogue_archived_mask_fallbacks_and_source_proven_negatives(store, tmp_path):
    import json
    import zipfile
    from PIL import Image
    from backend import outpaint
    from backend.bundles.restore import RestoreCatalogue
    from backend.bundles.common import _rows
    from backend.bundles import images as bundle_images
    from backend.schemas import Outpaint

    # Embedded-mask fallback and rebuilt-outpaint fallback without standalone masks/<digest>.png
    source, keeper, digest, _ = _inpaint_gallery()
    spec = Outpaint(left=32, right=16)
    with outpaint.mask(304, 256, spec) as built:
        op_digest = storage.store_mask(built)[0]
    from backend.schemas import GenerateRequest
    op_req = GenerateRequest(
        prompt="outpainted", width=304, height=256, steps=28,
        refine=source.id, strength=0.6, outpaint=spec,
    ).model_copy(update={"mask": op_digest})
    op_keeper = storage.save_image(
        Image.new("RGB", (304, 256), (20, 40, 60)), op_req,
        seed=5, duration_ms=1, model_id="test/model", job_id="job-op", run_id="run-op",
    )
    archive = Path(bundles.export_bundle(keep_gallery=True)["path"])
    with zipfile.ZipFile(archive) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        # Drop standalone mask files to force PNG-embedded and outpaint-rebuild fallbacks.
        stripped_files = {k: v for k, v in manifest["files"].items() if not k.startswith("masks/")}
        rows = _rows(store.settings.db_path)
        cat = RestoreCatalogue(archive, zf, rows, {**manifest, "files": stripped_files}, {})
        keeper_row = next(r for r in rows if r["id"] == keeper.id)
        op_row = next(r for r in rows if r["id"] == op_keeper.id)
        assert cat._archived_mask(keeper_row, digest) is True
        assert cat._archived_mask(op_row, op_digest) is True

        # Direct _source_proven negative cases: self-reference, mismatched filename, mismatched hash.
        from backend.instruction_edit import StoredInstructionEdit, descriptor_from_image
        with Image.new("RGB", (1024, 1024), (1, 2, 3)) as img:
            src_rec = store.save_image(
                img, GenerateRequest(prompt="s", width=1024, height=1024),
                seed=1, duration_ms=1, model_id="test/model",
            )
            good_proof = descriptor_from_image(src_rec.filename, img)
        edit_spec = StoredInstructionEdit(source=src_rec.id, recipe="kontext-v1", edit_source=good_proof)
        fake_row = {
            "id": 999, "edit": edit_spec.model_dump_json(),
        }
        src_entry = {"id": src_rec.id, "filename": src_rec.filename}
        cat.inspected[f"images/{src_rec.filename}"] = bundle_images._Pixels(
            hash="f" * 16, width=1024, height=1024, identity="x", rgb=True,
            rgb_hash="f" * 64, prepared_rgb_hash="f" * 64,
        )
        # Self-referencing source ID is always refused.
        assert cat._source_proven({**fake_row, "id": src_rec.id}, "edit", src_entry) is False
        cat.inspected["images/other.png"] = cat.inspected[f"images/{src_rec.filename}"]
        # Mismatched filename is refused.
        assert cat._source_proven(fake_row, "edit", {"id": src_rec.id, "filename": "other.png"}) is False
        # Mismatched hash is refused.
        bad_edit = edit_spec.model_copy(update={"edit_source": good_proof.model_copy(update={"hash": "0" * 64})})
        assert cat._source_proven({"id": 999, "edit": bad_edit.model_dump_json()}, "edit", src_entry) is False
