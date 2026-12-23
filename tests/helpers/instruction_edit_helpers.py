"""Synthetic stored edits; these helpers never invoke an editor backend."""
from __future__ import annotations

from PIL import Image

from backend import instruction_edit as edit
from backend import instruction_edit_preflight as preflight
from backend import model_selection, storage
from backend.instruction_edit import KONTEXT_V1, StoredInstructionEdit, descriptor_from_image, geometry
from backend.schemas import GenerateRequest


def stored_edit(source, *, recipe=KONTEXT_V1.name):
    with Image.open(storage.settings.outputs_dir / source.filename) as image:
        proof = descriptor_from_image(source.filename, image)
    return StoredInstructionEdit(source=source.id, recipe=recipe, edit_source=proof)


def save_edit(source, *, prompt="make the sky green", seed=2, recipe=KONTEXT_V1.name):
    spec = stored_edit(source, recipe=recipe)
    # Other fixtures may pass a copy with altered row geometry. Resolve from
    # the original proof, as the editor does.
    size = geometry(spec.edit_source.width, spec.edit_source.height, recipe=recipe).output_size
    request = GenerateRequest(prompt=prompt, width=size[0], height=size[1], seed=seed, mu=None, edit=spec)
    return storage.save_image(
        Image.new("RGB", size, (17, 90, seed)), request,
        seed=seed, duration_ms=23, model_id=KONTEXT_V1.model_id,
        quantization="fp8", batch=1,
    )


def stored(**changes):
    return StoredInstructionEdit.model_validate({
        "source": 17, "recipe": "kontext-v1",
        "edit_source": {"filename": "source.png", "hash": "ab" * 32, "width": 1024, "height": 1024},
        **changes,
    })


def request(**changes):
    return GenerateRequest(**{
        "prompt": "make it night", "width": 512, "height": 512,
        "edit": stored(), "seed": 7, **changes,
    })


def applied(req):
    return req.applied(negative_prompt_supported=False, cfg_threshold=1, instruction_edit_supported=True)


def _configs():
    # These are synthetic boundary fixtures, never copied/qualified Hub configs.
    return {
        "model_index.json": {
            "_class_name": "FluxKontextPipeline", "_diffusers_version": "synthetic",
            "scheduler": ["diffusers", "FlowMatchEulerDiscreteScheduler"],
            "transformer": ["diffusers", "FluxTransformer2DModel"],
            "vae": ["diffusers", "AutoencoderKL"],
            "text_encoder": ["transformers", "CLIPTextModel"],
            "text_encoder_2": ["transformers", "T5EncoderModel"],
            "tokenizer": ["transformers", "CLIPTokenizer"],
            "tokenizer_2": ["transformers", "T5TokenizerFast"],
            "image_encoder": [None, None], "feature_extractor": [None, None],
        },
        "scheduler/scheduler_config.json": {"_class_name": "FlowMatchEulerDiscreteScheduler"},
        "transformer/config.json": {
            "_class_name": "FluxTransformer2DModel", "in_channels": 64,
            "joint_attention_dim": 4096, "pooled_projection_dim": 768, "guidance_embeds": True,
        },
        "vae/config.json": {
            "_class_name": "AutoencoderKL", "block_out_channels": [128, 256, 512, 512],
            "latent_channels": 16, "in_channels": 3, "out_channels": 3,
            "scaling_factor": 0.3611, "shift_factor": 0.1159,
        },
        "text_encoder/config.json": {
            "architectures": ["CLIPTextModel"], "model_type": "clip_text_model",
            "hidden_size": 768, "max_position_embeddings": 77,
        },
        "text_encoder_2/config.json": {
            "architectures": ["T5EncoderModel"], "model_type": "t5", "d_model": 4096,
        },
    }


def _check(configs=None, **changes):
    return preflight.validate_configs(
        changes.get("model_id", edit.KONTEXT_V1.model_id),
        changes.get("revision", edit.KONTEXT_V1.revision),
        _configs() if configs is None else configs,
    )


def select_editor(monkeypatch, model_id=KONTEXT_V1.model_id):
    # An explicit synthetic selection exercises a hand-entered startup id;
    # this does not make a catalogue option, download or load the editor.
    monkeypatch.setattr(model_selection, "_selection", (model_id, 1))


def source(store, *, width=256, height=256, colour=(11, 32, 47)):
    image = Image.new("RGB", (width, height), colour)
    rec = store.save_image(
        image, GenerateRequest(prompt="original", width=width, height=height, mu=None),
        seed=3, duration_ms=1, model_id="source/checkpoint", quantization="fp8",
    )
    proof = descriptor_from_image(rec.filename, image)
    return rec, StoredInstructionEdit(source=rec.id, recipe="kontext-v1", edit_source=proof)


def open_gate(fake, monkeypatch):
    select_editor(monkeypatch)
    fake.edit_qualified = True


def edited(store, bound, *, width=512, height=512, seed=7, run_id="instruction-edit-run"):
    """A saved edit of `bound`'s source, as the editor writes one."""
    return store.save_image(
        Image.new("RGB", (width, height), (50, 30, 10)),
        GenerateRequest(prompt="make it night", edit=bound, width=width, height=height, seed=seed),
        seed=seed, duration_ms=1, model_id=KONTEXT_V1.model_id, quantization="fp8",
        run_id=run_id, batch=1,
    )
