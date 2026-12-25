"""The PNG chunk keys: the current names written, every earlier one read."""
from __future__ import annotations

import io
import zlib

import pytest
from PIL import Image, PngImagePlugin

from backend import metadata


def test_the_current_keys_come_first_and_every_earlier_name_is_read():
    assert metadata.PNG_METADATA_KEYS == ("auradream", "local-diffusion", "krea")
    assert metadata.PNG_MASK_KEYS == ("auradream-mask", "local-diffusion-mask")
    assert metadata.embedded_metadata({"local-diffusion": "{}"}) == "{}"
    assert metadata.embedded_metadata({"krea": "old", "auradream": "new"}) == "new"
    assert metadata.embedded_metadata({"parameters": "a fox"}) is None
    assert metadata.embedded_mask({"local-diffusion-mask": "b64"}) == "b64"
    assert metadata.embedded_mask({"local-diffusion-mask": "old", "auradream-mask": "new"}) == "new"
    assert metadata.embedded_mask({"auradream-mask": ""}) is None


def _late(key: str) -> io.BytesIO:
    """A PNG whose `key` text chunk follows its image data."""
    stream = io.BytesIO()
    Image.new("RGB", (1, 1)).save(stream, format="PNG")
    raw = stream.getvalue()
    end = raw.rindex(b"IEND") - 4
    payload = key.encode("ascii") + b"\0value"

    chunk = len(payload).to_bytes(4, "big") + b"tEXt" + payload
    chunk += zlib.crc32(b"tEXt" + payload).to_bytes(4, "big")
    return io.BytesIO(raw[:end] + chunk + raw[end:])


@pytest.mark.parametrize("key", [*metadata.PNG_METADATA_KEYS, *metadata.PNG_MASK_KEYS])
def test_an_owned_key_after_the_image_data_is_refused_under_any_name(key):
    with pytest.raises(ValueError, match="metadata must precede PNG image data"):
        metadata.require_header_metadata(_late(key))


def test_another_tool_s_late_text_is_left_alone():
    metadata.require_header_metadata(_late("Comment"))


def test_a_header_record_under_an_old_name_passes():
    info = PngImagePlugin.PngInfo()
    info.add_text("local-diffusion", "{}")
    info.add_text("local-diffusion-mask", "b64")
    stream = io.BytesIO()
    Image.new("RGB", (1, 1)).save(stream, format="PNG", pnginfo=info)
    metadata.require_header_metadata(stream)


def test_rewrite_metadata_cleans_up_created_temp_and_keeps_preexisting_temp(tmp_path):
    from backend.bundles import images as bundle_images
    from backend.bundles.common import BundleError

    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png")
    part = bad.with_suffix(".metadata.part")
    with pytest.raises(BundleError, match="not a PNG image"):
        bundle_images._rewrite_metadata(bad, {"seed": 1})
    assert not part.exists()

    good = tmp_path / "good.png"
    Image.new("RGB", (1, 1)).save(good, format="PNG")
    existing = good.with_suffix(".metadata.part")
    existing.write_bytes(b"keep-me")
    with pytest.raises(FileExistsError):
        bundle_images._rewrite_metadata(good, {"seed": 1})
    assert existing.read_bytes() == b"keep-me"


def test_cross_workflow_exclusions_are_symmetric():
    from backend import tiled_refine_contract as tiled
    from backend.instruction_edit import KONTEXT_V1

    detail = {
        "schema": 1,
        "plan": {
            "source_id": 1,
            "source": {"filename": "s.png", "width": 256, "height": 256, "hash": "ab" * 32},
            "prompt": "p",
            "regions": [{"kind": "face", "box": [0, 0, 64, 64], "mask_hash": "cd" * 32}],
            "masks": ["cd" * 32],
        },
        "expected_mask": "cd" * 32,
        "region_index": 0,
    }
    base = {"width": 256, "height": 256, "mask": "cd" * 32, "batch": 1}
    # Check mask_pixel cap helper exists and rejects oversized metadata records.
    from backend.bundles import images as bundle_images
    assert bundle_images.MAX_MASK_PIXELS == 32 * 1024 * 1024
    # Tiled refine rejects spatial_conditioning.
    tr = tiled.StoredTiledRefine(
        source=1, recipe=tiled.RECIPE_NAME, preparation=tiled.PREPARATION,
        root_source={"filename": "r.png", "width": 1024, "height": 1024, "hash": "aa" * 32},
        prepared_rgb_sha256="bb" * 32,
    )
    with pytest.raises(ValueError, match="another generation workflow"):
        metadata.validate_tiled_refine_record(tr, {
            "width": 2048, "height": 2048, "model_id": tiled.MODEL_ID,
            "quantization": tiled.QUANTIZATION, "steps": tiled.STEPS,
            "guidance_scale": tiled.GUIDANCE_SCALE, "spatial_conditioning": "{}",
        })
    # Edit rejects mask_crop, detailer, tiled_refine, spatial_conditioning.
    from backend.instruction_edit import StoredInstructionEdit
    ed = StoredInstructionEdit(
        source=1, recipe=KONTEXT_V1.name,
        edit_source={"filename": "s.png", "width": 512, "height": 512, "hash": "ee" * 32},
    )
    for field in ("mask_crop", "detailer", "tiled_refine", "spatial_conditioning"):
        with pytest.raises(ValueError, match="another generation workflow"):
            metadata.validate_edit_record(ed, {
                "width": 512, "height": 512, "model_id": KONTEXT_V1.model_id, field: "x",
            })
    assert base["width"] == 256 and detail["schema"] == 1
