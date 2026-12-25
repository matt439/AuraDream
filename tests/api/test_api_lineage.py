"""Unit and HTTP tests for `backend.lineage` and `GET /api/images/{id}/lineage`."""
from __future__ import annotations

import json
import logging

from PIL import Image

from backend import gallery_delete, lineage, main, passcode
from backend import tiled_refine_contract as tiled
from backend.controlnet_contract import WEIGHTS, ControlNetSpec
from backend.detailer import DetailerPlan, DetectorFacts, Region, StoredDetailer, region_mask
from backend.instruction_edit import KONTEXT_V1, StoredInstructionEdit, descriptor_from_image
from backend.schemas import GenerateRequest, ImageRecord, OutpaintSpec
from backend.spatial_conditioning import PromptRegion, RegionalPrompts


def _save_plain(
    store,
    prompt: str = "a quiet harbor",
    *,
    seed: int = 1,
    run_id: str | None = None,
    width: int = 256,
    height: int = 256,
    model_id: str = "test/model",
    reference: list[int] | None = None,
    refine: int | None = None,
    strength: float | None = None,
    mask: str | None = None,
    outpaint: OutpaintSpec | None = None,
) -> ImageRecord:
    if outpaint is not None and mask is not None:
        # Stamped outpaints hold both mask and outpaint, which validation forbids.
        req = GenerateRequest(
            prompt=prompt,
            width=width,
            height=height,
            steps=10,
            guidance_scale=5.0,
            refine=refine,
            strength=strength,
        ).model_copy(update={"mask": mask, "outpaint": outpaint})
    else:
        req = GenerateRequest(
            prompt=prompt,
            width=width,
            height=height,
            steps=10,
            guidance_scale=5.0,
            reference=reference or [],
            refine=refine,
            strength=strength if refine is not None else None,
            mask=mask,
            outpaint=outpaint,
        )
    return store.save_image(
        Image.new("RGB", (width, height), (20, 40, 60)),
        req,
        seed=seed,
        duration_ms=10,
        model_id=model_id,
        quantization="fp8",
        run_id=run_id,
        job_id=run_id,
    )


def _store_blank_mask(store, width: int = 256, height: int = 256) -> str:
    digest, _ = store.store_mask(Image.new("L", (width, height), 255))
    return digest


def _insert_raw_row(
    store,
    *,
    filename: str,
    prompt: str = "raw row",
    seed: int = 1,
    model_id: str = "test/model",
    width: int = 256,
    height: int = 256,
    run_id: str | None = None,
    refine: int | None = None,
    strength: float | None = None,
    mask: str | None = None,
    outpaint: str | None = None,
    reference: str | None = None,
    edit: str | None = None,
    detailer: str | None = None,
    tiled_refine: str | None = None,
    spatial_conditioning: str | None = None,
    binned_at: str | None = None,
) -> int:
    with store._session() as conn:
        cur = conn.execute(
            """INSERT INTO images (
                filename, prompt, width, height, steps, guidance_scale, seed,
                model_id, duration_ms, favorite, created_at, run_id,
                refine, strength, mask, outpaint, reference,
                edit, detailer, tiled_refine, spatial_conditioning, binned_at
            ) VALUES (?, ?, ?, ?, 10, 5.0, ?, ?, 10, 0, '2026-01-01T00:00:00+00:00', ?,
                      ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                filename, prompt, width, height, seed, model_id, run_id,
                refine, strength, mask, outpaint, reference,
                edit, detailer, tiled_refine, spatial_conditioning, binned_at,
            ),
        )
        return int(cur.lastrowid)


def _make_edit_spec(source: ImageRecord, store) -> StoredInstructionEdit:
    with Image.open(store.settings.outputs_dir / source.filename) as image:
        proof = descriptor_from_image(source.filename, image)
    return StoredInstructionEdit(source=source.id, recipe=KONTEXT_V1.name, edit_source=proof)


def _make_tiled_spec(source_id: int) -> tiled.StoredTiledRefine:
    return tiled.StoredTiledRefine(
        source=source_id,
        recipe=tiled.RECIPE_NAME,
        preparation=tiled.PREPARATION,
        root_source={"filename": "root.png", "width": 1024, "height": 1024, "hash": "ab" * 32},
        prepared_rgb_sha256="cd" * 32,
    )


def _make_detailer(source: ImageRecord, store) -> tuple[StoredDetailer, str]:
    with Image.open(store.settings.outputs_dir / source.filename) as image:
        proof = descriptor_from_image(source.filename, image)
    region = Region(id="r0", kind="face", box=(16, 16, 64, 64), confidence=0.95, detector="test-face-v1")
    with region_mask(source.width, source.height, region, 4, 2) as pic:
        mask_hash, _ = store.store_mask(pic)
    plan = DetailerPlan(
        source_id=source.id,
        source=proof,
        detectors=[
            DetectorFacts(
                id="test-face-v1", runtime="fixture", version="1",
                asset_revision="1", asset_sha256="a" * 64, preprocessing="RGB",
            ),
        ],
        candidates=[region],
        accepted=[region.id],
        masks=[mask_hash],
        padding=4,
        feather=2,
        threshold=0.5,
        nms_iou=0.5,
        base_seed=7,
        recipe={"prompt": source.prompt, "steps": 10, "guidance_scale": 5.0, "strength": 0.4},
    )
    return StoredDetailer(plan=plan, pass_index=0), mask_hash


def _make_controlnet(guide_id: int | None) -> ControlNetSpec:
    return ControlNetSpec(
        mode="depth",
        source=guide_id,
        weight_revision=WEIGHTS["depth"].revision,
        strength=0.8,
        guide={"filename": "guide.png", "width": 1024, "height": 1024, "hash": "2a" * 32},
    )


_OUTPAINT = OutpaintSpec(fill="edge-box3-r16", left=0, top=0, right=64, bottom=0, band=32)


def _record_base(**overrides) -> ImageRecord:
    data = {
        "id": 10,
        "filename": "img.png",
        "url": "/outputs/img.png",
        "prompt": "test",
        "negative_prompt": None,
        "width": 1024,
        "height": 1024,
        "steps": 28,
        "guidance_scale": 5.0,
        "seed": 1,
        "model_id": tiled.MODEL_ID,
        "quantization": tiled.QUANTIZATION,
        "duration_ms": 1,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    data.update(overrides)
    return ImageRecord(**data)


def test_parent_edges_all_kinds_dedup_and_skip_invalid(store):
    assert lineage.parent_edges(_record_base()) == []
    assert lineage.parent_edges(_record_base(refine=3, strength=0.3)) == [(3, "refine")]
    assert lineage.parent_edges(_record_base(refine=3, strength=0.3, mask="a" * 64)) == [(3, "inpaint")]
    assert lineage.parent_edges(
        _record_base(refine=3, strength=0.3, mask="a" * 64, outpaint=_OUTPAINT)
    ) == [(3, "outpaint")]

    tiled_rec = _record_base(
        width=2048, height=2048, steps=28, guidance_scale=5.0, tiled_refine=_make_tiled_spec(4),
    )
    assert lineage.parent_edges(tiled_rec) == [(4, "tiled_refine")]

    src = _save_plain(store, "source", seed=1, width=256, height=256)
    edit_spec = _make_edit_spec(src, store)
    assert lineage.parent_edges(
        _record_base(edit=edit_spec, width=512, height=512, model_id=KONTEXT_V1.model_id)
    ) == [(src.id, "edit")]

    detailer_spec, mask_hash = _make_detailer(src, store)
    detail_rec = _record_base(
        width=src.width, height=src.height, refine=9, strength=0.4, mask=mask_hash, detailer=detailer_spec,
    )
    assert lineage.parent_edges(detail_rec) == [(9, "inpaint"), (src.id, "detailer")]

    # Deduplicated reference IDs + self-reference and non-positive IDs skipped.
    ref_rec = _record_base(id=10, reference=[10, 0, -5, 2, 3, 2])
    assert lineage.parent_edges(ref_rec) == [(2, "reference"), (3, "reference")]

    # ControlNet uses `source` (not `guide_id`); regional_prompts emits no edge.
    cn_rec = _record_base(spatial_conditioning=_make_controlnet(5), batch=1)
    assert lineage.parent_edges(cn_rec) == [(5, "controlnet")]
    rp_rec = _record_base(
        spatial_conditioning=RegionalPrompts(
            kind="regional_prompts",
            method="sdxl-attention-v1",
            regions=(PromptRegion(prompt="sky", left=0, top=0, right=100, bottom=50),),
        ),
        batch=1,
    )
    assert lineage.parent_edges(rp_rec) == []


def test_build_lineage_unknown_returns_none(store):
    assert lineage.build_lineage(999999) is None


def test_build_lineage_traverses_all_edge_kinds(store):
    root = _save_plain(store, "root " + "x" * 300, seed=2**60 + 7, run_id="run-root")
    ref_parent = _save_plain(store, "ref parent", seed=2)
    mask_hash = _store_blank_mask(store)

    refined = _save_plain(store, "refined", seed=3, refine=root.id, strength=0.3)
    inpainted = _save_plain(store, "inpainted", seed=4, refine=refined.id, strength=0.5, mask=mask_hash)
    outpainted = _save_plain(
        store, "outpainted", seed=5, refine=inpainted.id, strength=0.4,
        mask=mask_hash, outpaint=_OUTPAINT,
    )
    referenced = _save_plain(store, "referenced", seed=6, reference=[root.id, ref_parent.id])

    tiled_id = _insert_raw_row(
        store, filename="tiled.png", prompt="tiled", width=2048, height=2048,
        tiled_refine=tiled.tiled_refine_key(_make_tiled_spec(root.id)),
    )
    edit_spec = _make_edit_spec(root, store)
    edit_id = _insert_raw_row(
        store, filename="edit.png", prompt="edited", width=512, height=512,
        edit=json.dumps(edit_spec.model_dump(mode="json")),
    )
    detailer_spec, d_mask = _make_detailer(root, store)
    detailer_id = _insert_raw_row(
        store, filename="detail.png", prompt="detailed", width=root.width, height=root.height,
        refine=refined.id, strength=0.4, mask=d_mask,
        detailer=json.dumps(detailer_spec.model_dump(mode="json")),
    )
    cn_id = _insert_raw_row(
        store, filename="cn.png", prompt="controlnet", width=1024, height=1024,
        spatial_conditioning=json.dumps(_make_controlnet(ref_parent.id).model_dump(mode="json")),
    )

    result = lineage.build_lineage(inpainted.id)
    assert result is not None
    assert result["focus_id"] == inpainted.id
    assert result["truncated"] is False
    assert result["missing_parents"] == []

    node_ids = {node["id"] for node in result["nodes"]}
    assert node_ids == {
        root.id, ref_parent.id, refined.id, inpainted.id, outpainted.id,
        referenced.id, tiled_id, edit_id, detailer_id, cn_id,
    }
    edges = {(e["source"], e["target"], e["kind"]) for e in result["edges"]}
    assert edges == {
        (root.id, refined.id, "refine"),
        (refined.id, inpainted.id, "inpaint"),
        (inpainted.id, outpainted.id, "outpaint"),
        (root.id, referenced.id, "reference"),
        (ref_parent.id, referenced.id, "reference"),
        (root.id, tiled_id, "tiled_refine"),
        (root.id, edit_id, "edit"),
        (refined.id, detailer_id, "inpaint"),
        (root.id, detailer_id, "detailer"),
        (ref_parent.id, cn_id, "controlnet"),
    }

    by_id = {n["id"]: n for n in result["nodes"]}
    assert by_id[inpainted.id]["is_focus"] is True
    assert by_id[root.id]["is_focus"] is False
    assert by_id[root.id]["seed_decimal"] == str(2**60 + 7)
    assert len(by_id[root.id]["prompt"]) == 240
    assert sorted(n["id"] for n in result["nodes"]) == [n["id"] for n in result["nodes"]]
    assert sorted((e["source"], e["target"], e["kind"]) for e in result["edges"]) == [
        (e["source"], e["target"], e["kind"]) for e in result["edges"]
    ]
    assert set(by_id[root.id]) == {
        "id", "url", "thumb_url", "prompt", "model_id", "width", "height",
        "seed_decimal", "steps", "guidance_scale", "strength", "favorite",
        "binned", "binned_at", "created_at", "run_id", "is_focus",
    }


def test_build_lineage_binned_nodes_and_missing_parents(store):
    ancestor = _save_plain(store, "binned ancestor", seed=1)
    focus = _save_plain(store, "focus", seed=2, refine=ancestor.id, strength=0.3)
    descendant = _save_plain(store, "binned descendant", seed=3, refine=focus.id, strength=0.3)
    ghost = _insert_raw_row(store, filename="ghost.png", prompt="orphan", refine=888888, strength=0.3)

    gallery_delete.bin_images([ancestor.id, descendant.id])

    graph = lineage.build_lineage(focus.id)
    assert graph is not None
    by_id = {n["id"]: n for n in graph["nodes"]}
    assert by_id[ancestor.id]["binned"] is True and by_id[ancestor.id]["binned_at"] is not None
    assert by_id[focus.id]["binned"] is False and by_id[focus.id]["binned_at"] is None
    assert by_id[descendant.id]["binned"] is True and by_id[descendant.id]["binned_at"] is not None

    # Focus can also be a binned row.
    binned_focus = lineage.build_lineage(ancestor.id)
    assert binned_focus is not None
    assert binned_focus["focus_id"] == ancestor.id

    orphan = lineage.build_lineage(ghost)
    assert orphan is not None
    assert orphan["missing_parents"] == [888888]
    assert orphan["edges"] == [{"source": 888888, "target": ghost, "kind": "refine"}]


def test_build_lineage_handles_self_2_and_3_node_cycles(store):
    a = _insert_raw_row(store, filename="a.png", refine=None)
    b = _insert_raw_row(store, filename="b.png", refine=a, strength=0.3)
    c = _insert_raw_row(store, filename="c.png", refine=b, strength=0.3)
    # Create a 3-node cycle a -> b -> c -> a.
    with store._session() as conn:
        conn.execute("UPDATE images SET refine = ?, strength = 0.3 WHERE id = ?", (c, a))

    res3 = lineage.build_lineage(a)
    assert res3 is not None
    assert {n["id"] for n in res3["nodes"]} == {a, b, c}
    assert {(e["source"], e["target"], e["kind"]) for e in res3["edges"]} == {
        (a, b, "refine"), (b, c, "refine"), (c, a, "refine"),
    }

    # 2-node cycle + self-cycle on d.
    d = _insert_raw_row(store, filename="d.png")
    e_id = _insert_raw_row(store, filename="e.png", refine=d, strength=0.3)
    with store._session() as conn:
        conn.execute(
            "UPDATE images SET refine = ?, strength = 0.3, reference = ? WHERE id = ?",
            (e_id, json.dumps([d]), d),
        )
    res2 = lineage.build_lineage(d)
    assert res2 is not None
    assert {n["id"] for n in res2["nodes"]} == {d, e_id}
    assert {(e["source"], e["target"], e["kind"]) for e in res2["edges"]} == {
        (d, e_id, "refine"), (e_id, d, "refine"),
    }


def test_build_lineage_avoids_like_false_positives(store):
    id1 = _insert_raw_row(store, filename="one.png", prompt="id one")
    assert id1 == 1
    for n in range(2, 10):
        _insert_raw_row(store, filename=f"pad-{n}.png")
    id10 = _insert_raw_row(store, filename="ten.png")
    id11 = _insert_raw_row(store, filename="eleven.png")
    id121 = _insert_raw_row(store, filename="onetwentyone.png", reference=json.dumps([id10, id11]))

    graph = lineage.build_lineage(id1)
    assert graph is not None
    assert [n["id"] for n in graph["nodes"]] == [id1]
    assert graph["edges"] == []
    assert id121 not in {n["id"] for n in graph["nodes"]}


def test_build_lineage_skips_corrupt_optional_json(store, caplog):
    parent = _save_plain(store, "parent", seed=1)
    corrupt_id = _insert_raw_row(
        store,
        filename="corrupt.png",
        prompt="corrupt row",
        refine=parent.id,
        strength=0.3,
        reference="{not-json",
        edit="{bad",
        detailer="{bad",
        tiled_refine="{bad",
        spatial_conditioning="{bad",
    )

    with caplog.at_level(logging.DEBUG, logger="backend.lineage"):
        graph = lineage.build_lineage(parent.id)

    assert graph is not None
    assert {n["id"] for n in graph["nodes"]} == {parent.id, corrupt_id}
    assert graph["edges"] == [{"source": parent.id, "target": corrupt_id, "kind": "refine"}]
    assert any("skipping corrupt" in rec.message for rec in caplog.records)


def test_build_lineage_truncates_at_max_nodes(store):
    root = _insert_raw_row(store, filename="root.png")
    total_children = lineage.MAX_LINEAGE_NODES + 5
    for idx in range(total_children):
        _insert_raw_row(store, filename=f"child-{idx}.png", refine=root, strength=0.3)

    graph = lineage.build_lineage(root)
    assert graph is not None
    assert graph["truncated"] is True
    assert len(graph["nodes"]) == lineage.MAX_LINEAGE_NODES
    node_ids = {n["id"] for n in graph["nodes"]}
    assert root in node_ids
    assert graph["missing_parents"] == []
    assert all(e["source"] in node_ids and e["target"] in node_ids for e in graph["edges"])


def test_build_lineage_siblings_capped_and_ordered(store):
    focus = _save_plain(store, "focus", seed=1, run_id="batch-run")
    sibling_ids = []
    for s in range(2, lineage.MAX_LINEAGE_SIBLINGS + 7):
        sib = _save_plain(store, f"sib-{s}", seed=s, run_id="batch-run")
        sibling_ids.append(sib.id)
    gallery_delete.bin_images([sibling_ids[0]])
    _save_plain(store, "other run", seed=999, run_id="other-run")

    graph = lineage.build_lineage(focus.id)
    assert graph is not None
    assert graph["siblings_total"] == len(sibling_ids)
    assert len(graph["siblings"]) == lineage.MAX_LINEAGE_SIBLINGS
    assert [s["id"] for s in graph["siblings"]] == sibling_ids[: lineage.MAX_LINEAGE_SIBLINGS]
    assert focus.id not in {s["id"] for s in graph["siblings"]}
    assert graph["siblings"][0]["binned"] is True
    assert graph["siblings"][1]["binned"] is False
    assert set(graph["siblings"][0]) == {
        "id", "filename", "url", "thumb_url", "model_id", "width", "height",
        "seed_decimal", "prompt", "favorite", "binned", "binned_at", "strength", "created_at",
    }


def test_http_lineage_404_on_unknown(client):
    resp = client.get("/api/images/999999/lineage")
    assert resp.status_code == 404


def test_http_lineage_live_and_binned_200(client, store):
    parent = _save_plain(store, "parent", seed=1, run_id="r1")
    child = _save_plain(store, "child", seed=2, run_id="r1", refine=parent.id, strength=0.3)
    gallery_delete.bin_images([child.id])

    live = client.get(f"/api/images/{parent.id}/lineage")
    assert live.status_code == 200, live.text
    body = live.json()
    assert body["focus_id"] == parent.id
    assert {n["id"] for n in body["nodes"]} == {parent.id, child.id}
    assert body["edges"] == [{"source": parent.id, "target": child.id, "kind": "refine"}]
    assert body["siblings_total"] == 1

    binned = client.get(f"/api/images/{child.id}/lineage")
    assert binned.status_code == 200, binned.text
    binned_body = binned.json()
    assert binned_body["focus_id"] == child.id
    by_id = {n["id"]: n for n in binned_body["nodes"]}
    assert by_id[child.id]["binned"] is True


def test_http_lineage_requires_passcode_when_gated(client, store, monkeypatch):
    img = _save_plain(store, "gated", seed=1)
    monkeypatch.setattr(main, "_passcode_gate", passcode.Gate("test-passcode-123", port=7860))
    resp = client.get(f"/api/images/{img.id}/lineage")
    assert resp.status_code == 401
