"""Nova keeps its own prompting advice and exact Anima tokenizer recipe."""
from backend import model_info, prompt_order, prompt_sources
from backend.backends import anima_loading
from backend.encoder_table import ANIMA_SEQUENCE, encoders_for
from backend.model_defaults import NOVA_MODEL_ID, NOVA_REPO_ID, defaults_for, guide_for, hints_for


def test_nova_uses_its_own_defaults_and_holds_refine():
    defaults = defaults_for(NOVA_MODEL_ID)
    assert (defaults["steps"], defaults["guidance_scale"], defaults["mu"]) == (30, 5, None)
    assert defaults["negative_prompt_supported"] and defaults["cfg_threshold"] == 1
    assert defaults["refine_settled"] and not defaults["refine_supported"]
    assert "Euler a Normal" in hints_for(NOVA_MODEL_ID)["steps"]

    detail = model_info.details_for(NOVA_MODEL_ID)
    assert detail["favourite_id"] == NOVA_MODEL_ID
    assert detail["url"] == f"https://huggingface.co/{NOVA_REPO_ID}"
    assert (detail["megapixels"], detail["megapixels_label"]) == ("1.61 MP", "Reference size")
    assert detail["refine"] == "No"


def test_nova_shares_pinned_anima_tokenizers_and_sources_only_its_prefix_order():
    encoders = encoders_for(NOVA_MODEL_ID)
    assert encoders is not None
    assert [encoder.source.subfolder for encoder in encoders] == ["tokenizer", "t5_tokenizer"]
    assert all(encoder.source.repo == anima_loading.SHARED["repo_id"] for encoder in encoders)
    assert all(encoder.max_length == ANIMA_SEQUENCE for encoder in encoders)

    [prefix] = prompt_sources.author_orders(NOVA_MODEL_ID)
    assert prompt_order.documented_order(NOVA_MODEL_ID) is None
    guide = guide_for(NOVA_MODEL_ID)
    assert guide["tag_helper"]["recommended_prefix"] == prefix["text"].split(", ")
    assert guide["tag_helper"]["vocabulary"] == "danbooru"
    assert "vocabulary_cutoff" in guide["tag_helper"]
    assert guide["tag_helper"]["vocabulary_cutoff"] is None
    [example] = guide["examples"]
    assert "neon hydroelectric turbine engineer" in example
    assert guide["pixels_word"] == "example"
