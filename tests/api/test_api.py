"""End-to-end through the HTTP layer, with a backend that draws nothing:
the profile defaults a bare request takes, what /api/status says, and the
guards. The stream, cancellation, the grid and the conditioning inputs
have their own test_api_* files on the same fixtures (tests/conftest.py,
tests/fakes.py, tests/helpers/api_helpers.py)."""
from __future__ import annotations

import dataclasses
import re
import time

import pytest

from backend.api import prompt as api_prompt
from backend import hf_sign_in, hub_access, main, tag_lookup
from backend.config import settings
from backend.model_defaults import defaults_for, hints_for
from backend.tags import TagLookupUnavailable
from tests.helpers.api_helpers import ORIGIN, run_one, stream_job, wait_for_status


# ------------------------------------------------------------------ defaults


def test_a_bare_request_takes_the_checkpoints_profile(client, fake):
    # The schema used to carry Turbo's 8 / 0.0 / 1.15 whatever the checkpoint,
    # so `curl -d '{"prompt": "..."}'` ran FLUX at 8 steps.
    run_one(client)
    profile = defaults_for(settings.model_id)
    request = fake.requests[-1]
    assert (request.steps, request.guidance_scale, request.mu) == (
        profile["steps"],
        profile["guidance_scale"],
        profile["mu"],
    )


@pytest.mark.parametrize(
    "model_id",
    ["krea/Krea-2-Turbo", "krea/Krea-2-Raw", "black-forest-labs/FLUX.1-Krea-dev", "nobody/whatever"],
)
def test_every_profile_explains_its_controls(model_id):
    # The hints are format strings over the profile's own numbers, so they can
    # never quote a value the controls are not seeded with - and a mu of None or
    # a renamed key would blow up here rather than on the first hover.
    hints = hints_for(model_id)
    # The Refine dialog's words past the size a pass was measured at - the run
    # it quotes, `refine_tight`, and FLUX.1's `refine_large` - are only where
    # a pass was measured; FLUX.1's name for its CFG box, `cfg_label`, only
    # where the box is a distilled guidance value (test_profiles); the
    # Strength note of an inpaint, `inpaint_strength`, only where the profile
    # enables one (FLUX.1 here, from 2026-10-19).
    assert set(hints) - {"refine_large", "refine_tight", "cfg_label", "inpaint_strength"} == {
        "steps", "guidance_scale", "mu", "true_cfg", "reference", "refine", "prompt", "size"
    }
    assert all(text and "{" not in text for text in hints.values())
    assert ("inpaint_strength" in hints) is defaults_for(model_id)["inpaint_supported"]
    # The LoRA box is the one control no profile can speak for: whether an
    # adapter can be applied is the installation's answer, so the hint appears
    # only once something has given one.
    assert set(hints_for(model_id, lora_supported=True)) == set(hints) | {"lora"}


def test_status_hints_quote_the_loaded_pipelines_threshold(client, fake, monkeypatch):
    # Where guidance switches on is the pipeline's answer, not the id's guess.
    # The tooltip and the greyed-out negative prompt field read the same number
    # - on the box that drives the negative prompt, which on FLUX.1 is True CFG.
    described = dict(fake.describe(), cfg_threshold=7.0)
    monkeypatch.setattr(fake, "describe", lambda: described)
    body = client.get("/api/status").json()
    assert body["defaults"]["cfg_threshold"] == 7.0
    knob = "true_cfg" if body["defaults"]["true_cfg_supported"] else "guidance_scale"
    assert "7" in body["hints"][knob]


def test_status_says_whether_real_cfg_is_a_separate_knob(client, fake, monkeypatch):
    # The profile's guess until a pipeline is loaded, then the parameter list -
    # and the hint for the True CFG box follows the answer, so a pipeline the
    # id table did not expect cannot show a live box under a "not a knob" tip.
    guess = defaults_for(settings.model_id)["true_cfg_supported"]
    body = client.get("/api/status").json()
    assert body["defaults"]["true_cfg_supported"] is guess
    described = dict(fake.describe(), true_cfg_supported=not guess)
    monkeypatch.setattr(fake, "describe", lambda: described)
    body = client.get("/api/status").json()
    assert body["defaults"]["true_cfg_supported"] is not guess
    assert ("Not a separate knob" in body["hints"]["true_cfg"]) is guess


def test_status_says_whether_mu_applies_to_the_scheduler(client, fake, monkeypatch):
    guess = defaults_for(settings.model_id)["mu_supported"]
    assert client.get("/api/status").json()["defaults"]["mu_supported"] is guess
    described = dict(fake.describe(), mu_supported=not guess)
    monkeypatch.setattr(fake, "describe", lambda: described)
    assert client.get("/api/status").json()["defaults"]["mu_supported"] is not guess


def test_status_carries_when_the_server_started(client):
    # Set once, at import: a page that sees it change knows the server it was
    # following restarted, and every job with it.
    first = client.get("/api/status").json()["started_at"]
    assert first == main.STARTED_AT
    assert client.get("/api/status").json()["started_at"] == first


def test_status_carries_the_commit_the_process_started_from(client, monkeypatch):
    # Read once, at import, never per request: a pull without a restart moves
    # the checkout's commit and must leave the running process's.
    assert main.COMMIT is None or re.fullmatch(r"[0-9a-f]{4,40}", main.COMMIT)
    assert client.get("/api/status").json()["commit"] == main.COMMIT
    monkeypatch.setattr(main, "_read_commit", lambda: "fffffff")   # the checkout moved on
    monkeypatch.setattr(main, "COMMIT", "abc1234")
    assert client.get("/api/status").json()["commit"] == "abc1234"
    monkeypatch.setattr(main, "COMMIT", None)                      # no Git checkout
    assert client.get("/api/status").json()["commit"] is None


def test_status_carries_the_servers_clock(client):
    # A pause's `paused_at` is on the server's clock, and a WSL server's
    # drifts from the host's: the page counts the pause against this.
    before = time.time()
    now = client.get("/api/status").json()["server_time"]
    assert before <= now <= time.time()


def test_status_names_the_checkpoint_by_its_catalogue_label(client, fake, monkeypatch):
    # The start-up menu's name, which carries the pinned version the
    # repository's own name hides; off the catalogue, none, and the page
    # shows the id. The id itself is unchanged either way.
    body = client.get("/api/status").json()
    assert body["model_id"] == settings.model_id
    assert body["model_label"] == next(c.name for c in main.CHECKPOINTS if c.repo == settings.model_id)
    for repo, label in (
        ("duongve/NetaYume-Lumina-Image-2.0", "NetaYume Lumina v4"),
        ("SeeSee21/Z-Anime", "Z-Anime Base"),
        ("circlestone-labs/Anima", "Anima Turbo v1.1"),
        ("circlestone-labs/Anima@aesthetic-v1.1", "Anima Aesthetic v1.1"),
        ("someone/a-checkpoint-of-their-own", None),
    ):
        described = dict(fake.describe(), model_id=repo)
        monkeypatch.setattr(fake, "describe", lambda described=described: described)
        body = client.get("/api/status").json()
        assert (body["model_id"], body["model_label"]) == (repo, label)


def test_status_lists_the_live_jobs(client, fake):
    # A page watching no job learns from the poll that another tab's holds
    # the card; one watching its own, of jobs queued behind it from
    # elsewhere and of queued ones cancelled there. Oldest first.
    assert client.get("/api/status").json()["active_jobs"] == []
    # Long enough to outlive every call below on a loaded machine (20 s);
    # cancelled at the end, not waited out.
    fake.step_seconds = 0.2
    ahead = client.post(
        "/api/generate", json={"prompt": "x", "width": 256, "height": 256, "steps": 100}
    ).json()["job_id"]
    behind = client.post(
        "/api/generate", json={"prompt": "y", "width": 256, "height": 256, "steps": 2}
    ).json()["job_id"]
    assert client.get("/api/status").json()["active_jobs"] == [ahead, behind]
    client.post(f"/api/jobs/{behind}/cancel")
    assert client.get("/api/status").json()["active_jobs"] == [ahead]
    client.post(f"/api/jobs/{ahead}/cancel")
    stream_job(client, ahead)
    assert client.get("/api/status").json()["active_jobs"] == []


def _gated():
    from huggingface_hub.errors import GatedRepoError

    # As huggingface_hub raises it, without the HTTP response its init wants.
    error = GatedRepoError.__new__(GatedRepoError)
    error.args = ("Cannot access gated repo for url https://huggingface.co/x/resolve/main/model_index.json.",)
    return error


@pytest.mark.parametrize("wrapped", [False, True])
def test_a_gated_load_says_what_to_do(client, fake, monkeypatch, wrapped):
    # The default checkpoints are gated, so this is the likeliest first
    # failure: the library's words named a JSON file's URL and no steps. Said
    # with the steps and the gate's kind from the catalogue, the model page
    # beside it - and found through a loader's OSError raised from it too.
    def load():
        if not wrapped:
            raise _gated()
        try:
            raise _gated()
        except Exception as exc:
            raise OSError("black-forest-labs is not a valid model identifier") from exc

    fake.loaded = False
    monkeypatch.setattr(fake, "load", load)
    # The catalogue's entry for the id the status names - a click-through gate.
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, model_id="black-forest-labs/FLUX.1-Krea-dev"))
    client.post("/api/model/load")
    body = wait_for_status(client, state="error")
    assert body["detail"] == (
        "FLUX.1 Krea [dev] is gated on Hugging Face: accept its terms on the model page "
        f"(a click-through), {hub_access.LOGIN}, then press Retry load."
    )
    assert body["detail_kind"] == "gated"
    assert body["detail_url"] == "https://huggingface.co/black-forest-labs/FLUX.1-Krea-dev"
    # A job that ends at the load says the same sentence, not the library's.
    job_id = client.post("/api/generate", json={"prompt": "x", "width": 256, "height": 256}).json()["job_id"]
    done = stream_job(client, job_id)[-1]
    assert (done["status"], done["error"], done["started_at"]) == ("error", body["detail"], None)
    # And a load that then succeeds clears the kind and the page with the detail.
    monkeypatch.setattr(fake, "load", lambda: setattr(fake, "loaded", True))
    client.post("/api/model/load")
    ready = wait_for_status(client, state="ready")
    assert (ready["detail"], ready["detail_kind"], ready["detail_url"]) == (None, None, None)


def _refused(status: int):
    """A bare 401/403 as huggingface_hub raises it for a token that is invalid,
    expired or without the permission: not Gated, not NotFound."""
    import httpx
    from huggingface_hub.errors import HfHubHTTPError

    response = httpx.Response(status, request=httpx.Request("GET", "https://huggingface.co/x"))
    return HfHubHTTPError(f"{status} Client Error. Invalid credentials in Authorization header", response=response)


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("wrapped", [False, True])
def test_a_refused_sign_in_on_the_load_says_what_to_do(client, fake, monkeypatch, status, wrapped):
    # Was the library's raw text; now the switch check's own sentence
    # (`hub_access.denied`), ending in the load's next step.
    def load():
        if not wrapped:
            raise _refused(status)
        try:
            raise _refused(status)
        except Exception as exc:
            raise OSError("Cannot load the pipeline's index") from exc

    fake.loaded = False
    monkeypatch.setattr(fake, "load", load)
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, model_id="black-forest-labs/FLUX.1-Krea-dev"))
    client.post("/api/model/load")
    body = wait_for_status(client, state="error")
    assert body["detail"] == (
        "Hugging Face refused this sign-in for black-forest-labs/FLUX.1-Krea-dev: check its access "
        f"on the model page, {hf_sign_in.login_instructions(replace=True)}, then press Retry load."
    )
    assert body["detail"] == hub_access.denied("black-forest-labs/FLUX.1-Krea-dev", "the model page", "press Retry load")
    assert (body["detail_kind"], body["detail_url"]) == ("gated", "https://huggingface.co/black-forest-labs/FLUX.1-Krea-dev")


def test_a_server_error_from_the_hub_keeps_its_own_words():
    # Only 401/403 is a refusal; a 500 settles nothing about the sign-in.
    import httpx
    from huggingface_hub.errors import HfHubHTTPError

    response = httpx.Response(500, request=httpx.Request("GET", "https://huggingface.co/x"))
    assert main._hub_failure(HfHubHTTPError("500 Server Error", response=response)) is None
    assert main._hub_failure(_refused(401)) == "denied"
    # A GatedRepoError is an HfHubHTTPError answering 403: the narrower name wins.
    assert main._hub_failure(_gated()) == "GatedRepoError"


def _offline_miss(tmp_path, monkeypatch):
    """What huggingface_hub raises for an uncached file under HF_HUB_OFFLINE:
    the library's own call, its offline switch on and an empty cache, so the
    chain is the one it builds - LocalEntryNotFoundError raised from
    OfflineModeIsEnabled - and no request leaves the process. From its own
    module: the conftest refuses the package's re-export."""
    from huggingface_hub import constants
    from huggingface_hub.file_download import hf_hub_download

    monkeypatch.setattr(constants, "HF_HUB_OFFLINE", True)
    try:
        hf_hub_download("auradream-test/none", "model_index.json", cache_dir=str(tmp_path))
    except Exception as exc:  # noqa: BLE001 - the exception is the point
        return exc
    raise AssertionError("an offline download of an uncached file succeeded")


@pytest.mark.parametrize("wrapped", [False, True])
def test_an_offline_load_names_the_variable_not_the_network(client, fake, monkeypatch, tmp_path, wrapped):
    from huggingface_hub.errors import LocalEntryNotFoundError, OfflineModeIsEnabled

    miss = _offline_miss(tmp_path, monkeypatch)
    # The chain as huggingface_hub 1.29 builds it: the outer class alone sent
    # the user to connect to a network that was up.
    assert isinstance(miss, LocalEntryNotFoundError)
    assert isinstance(miss.__cause__, OfflineModeIsEnabled)

    def load():
        if not wrapped:
            raise miss
        try:
            raise miss
        except Exception as exc:
            raise OSError("Cannot load the pipeline's index") from exc

    fake.loaded = False
    monkeypatch.setattr(fake, "load", load)
    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, model_id="black-forest-labs/FLUX.1-Krea-dev"))
    client.post("/api/model/load")
    body = wait_for_status(client, state="error")
    assert body["detail"] == (
        "FLUX.1 Krea [dev] is not all downloaded yet, and HF_HUB_OFFLINE is set: unset it for "
        "one load, then press Retry load."
    )
    assert (body["detail_kind"], body["detail_url"]) == ("offline", None)
    # A miss with the network merely down still says to connect.
    down = LocalEntryNotFoundError("Cannot find the requested files in the local cache")
    down.__cause__ = ConnectionError("no route")
    assert main._load_failure(down)[0].endswith("connect to the network, then press Retry load.")


def test_any_other_load_failure_keeps_its_own_words(client, fake, monkeypatch):
    def load():
        raise RuntimeError("CUDA out of memory")

    fake.loaded = False
    monkeypatch.setattr(fake, "load", load)
    client.post("/api/model/load")
    body = wait_for_status(client, state="error")
    assert (body["detail"], body["detail_kind"], body["detail_url"]) == (
        "RuntimeError: CUDA out of memory", None, None,
    )


def test_status_carries_the_prompting_guide(client):
    # The prose half rides with the tooltips; the data half - the documented
    # pixel range, the word for it, the examples - is its own object, so the
    # size line and the Examples menu read numbers and a list, not a sentence.
    body = client.get("/api/status").json()
    assert body["hints"]["prompt"] and body["hints"]["size"]
    guide = body["guide"]
    assert guide["examples"] and all(isinstance(text, str) and text for text in guide["examples"])
    assert len(guide["pixels"]) == 2 and guide["pixels"][0] <= guide["pixels"][1]
    assert guide["pixels_word"]
    assert "aspects" in guide
    assert "resolutions" in guide
    assert "tag_helper" in guide


def test_tag_vocabulary_endpoints_are_checkpoint_scoped_and_read_only(client, monkeypatch):
    helper = {
        "vocabulary": "danbooru",
        "vocabulary_cutoff": "2025-01-07",
        "groups": [{"tags": ["great score"]}],
        "recommended_suffix": ["absurdres"],
    }

    class Vocabulary:
        def suggest(self, query, cutoff):
            assert (query, cutoff) == ("green h", "2025-01-07")
            return [{
                "text": "green hair", "canonical": "green_hair",
                "category": "general", "post_count": 591_000,
            }]

        def validate(self, tags, special, cutoff, allow_year_tag):
            assert special == {"great score", "absurdres"} and cutoff == "2025-01-07"
            assert allow_year_tag is False
            return [{
                "tag": tag, "valid": True, "canonical": tag,
                "source": "model", "category": None, "post_count": None,
            } for tag in tags]

    monkeypatch.setattr(api_prompt, "tag_helper_config", lambda model_id: helper)
    monkeypatch.setattr(tag_lookup, "tag_vocabulary", Vocabulary())
    suggestions = client.get("/api/tags/suggest?q=green%20h").json()
    assert suggestions == {
        "available": True,
        "suggestions": [{
            "text": "green hair", "canonical": "green_hair",
            "category": "general", "post_count": 591_000,
        }],
        "detail": None,
        "snapshot_date": None,
    }
    validation = client.post("/api/tags/validate", json={"tags": ["great score"]}).json()
    assert validation["available"] is True
    assert validation["results"][0]["source"] == "model"


def test_an_offline_tag_index_leaves_unknown_tags_unchecked(client, monkeypatch):
    helper = {
        "vocabulary": "danbooru",
        "vocabulary_cutoff": "2025-01-07",
        "groups": [{"tags": ["great score"]}],
        "recommended_suffix": [],
    }

    class OfflineVocabulary:
        def suggest(self, query, cutoff):
            raise TagLookupUnavailable("offline")

        def validate(self, tags, special, cutoff, allow_year_tag):
            assert allow_year_tag is False
            raise TagLookupUnavailable("offline")

    monkeypatch.setattr(api_prompt, "tag_helper_config", lambda model_id: helper)
    monkeypatch.setattr(tag_lookup, "tag_vocabulary", OfflineVocabulary())
    suggestions = client.get("/api/tags/suggest?q=great").json()
    assert suggestions["available"] is False
    assert suggestions["suggestions"][0]["text"] == "great score"
    body = client.post(
        "/api/tags/validate", json={"tags": ["great score", "green hair"]}
    ).json()
    assert body["available"] is False
    assert [item["valid"] for item in body["results"]] == [True, None]


def test_suggestions_never_lead_with_the_recommended_negative(client, monkeypatch):
    # "lo" then Tab took the first item, and the guide's own tags came first
    # by construction: `low quality` went into the positive prompt.
    helper = {
        "vocabulary": "danbooru",
        "vocabulary_cutoff": "2025-01-07",
        "groups": [{"tags": ["low quality", "great score"]}],
        "recommended_suffix": [],
        "negative_prompt": "lowres, low quality",
    }

    class Vocabulary:
        def suggest(self, query, cutoff):
            rows = {
                "lo": [("lowres", 900_000), ("long_hair", 4_000_000)],
                "gre": [("green_eyes", 900_000), ("green_hair", 590_000)],
            }[query]
            return [
                {"text": name.replace("_", " "), "canonical": name, "category": "general",
                 "post_count": count}
                for name, count in rows
            ]

    monkeypatch.setattr(api_prompt, "tag_helper_config", lambda model_id: helper)
    monkeypatch.setattr(tag_lookup, "tag_vocabulary", Vocabulary())
    lo = [item["text"] for item in client.get("/api/tags/suggest?q=lo").json()["suggestions"]]
    assert lo[0] == "long hair" and set(lo) == {"long hair", "lowres", "low quality"}
    gre = [item["text"] for item in client.get("/api/tags/suggest?q=gre").json()["suggestions"]]
    assert gre == ["green eyes", "green hair", "great score"]


def test_the_tag_finder_answers_from_the_wiki_and_offline_says_so(client, monkeypatch):
    helper = {"vocabulary": "danbooru", "vocabulary_cutoff": "2025-01-07", "groups": []}
    online = True

    class Vocabulary:
        def describe(self, query, cutoff):
            assert (query, cutoff) == ("stupid hair", "2025-01-07")
            if not online:
                raise TagLookupUnavailable("offline")
            return [{"text": "ahoge", "canonical": "ahoge", "category": "general",
                     "post_count": 994_000, "definition": "A single long lock of hair."}]

    monkeypatch.setattr(api_prompt, "tag_helper_config", lambda model_id: helper)
    monkeypatch.setattr(tag_lookup, "tag_vocabulary", Vocabulary())
    body = client.get("/api/tags/describe?q=stupid%20hair").json()
    assert body == {
        "available": True,
        "results": [{"text": "ahoge", "canonical": "ahoge", "category": "general",
                     "post_count": 994_000, "definition": "A single long lock of hair."}],
        "detail": None,
    }
    online = False
    body = client.get("/api/tags/describe?q=stupid%20hair").json()
    assert body["available"] is False and body["results"] == [] and "offline" in body["detail"]
    assert client.get("/api/tags/describe?q=%20").json() == {"available": True, "results": [], "detail": None}
    assert client.get("/api/tags/describe?q=").status_code == 422


def test_the_tag_finder_is_absent_without_a_tag_vocabulary(client):
    # The default fake is no tag checkpoint: no helper, so no finder.
    assert client.get("/api/tags/describe?q=hair").status_code == 404


def test_tag_specials_allow_a_profile_without_quick_actions():
    helper = {"groups": [{"tags": ["masterpiece"]}]}
    assert tag_lookup.special_tags(helper) == {"masterpiece"}


def test_prompt_expansion_loads_the_model_and_returns_reviewable_text(client, fake):
    fake.prompt_expander_supported = True
    fake.loaded = False
    response = client.post(
        "/api/prompt/expand",
        json={"prompt": "a lighthouse", "width": 1264, "height": 848},
    )
    assert response.status_code == 200
    assert response.json() == {
        "original_prompt": "a lighthouse",
        "expanded_prompt": "Expanded: a lighthouse (1264x848)",
        "translated_prompt": "English: Expanded: a lighthouse (1264x848)",
        "translation_detail": None,
    }
    assert fake.loads == 1 and fake.expansions == [("a lighthouse", 1264, 848)]
    assert fake.translator.translations == ["Expanded: a lighthouse (1264x848)"]
    assert client.get("/api/status").json()["prompt_expansion_supported"] is True


def test_translation_failure_keeps_the_expanded_prompt(client, fake):
    fake.prompt_expander_supported = True
    fake.translator.fail = True
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 200
    assert response.json() == {
        "original_prompt": "a lighthouse",
        "expanded_prompt": "Expanded: a lighthouse (1024x1024)",
        "translated_prompt": None,
        # The page says whose failure it is; the class name stays in the log.
        "translation_detail": "translation broke",
    }


def test_status_names_what_a_first_expansion_downloads(client, fake):
    # Before the press that starts it: ERNIE's 7.7 GB rewriter and the
    # translator behind it, as the critic's line names its own download.
    assert client.get("/api/status").json()["prompt_expander"] is None
    fake.prompt_expander_supported = True
    first = client.get("/api/status").json()["prompt_expander"]
    # Each at its step: the rewriter before the expansion, the translator
    # after it - the order the page's running line names them in.
    rewriter = {"name": "ERNIE's prompt rewriter", "bytes": 7_663_346_520, "step": "expand"}
    translator = {"name": "the opus-mt-zh-en translator", "bytes": main.TRANSLATOR_BYTES, "step": "translate"}
    named = {"name": "ERNIE's prompt rewriter", "translates": True, "held": None}
    assert first == {
        "loaded": False,
        "fetch": [rewriter, translator],
        "fetch_bytes": 7_663_346_520 + main.TRANSLATOR_BYTES,
        **named,
    }
    # The rewriter on disk already: the translator alone, still after the
    # expansion, with the rewriter's load still ahead.
    fake.expander_cached = True
    assert client.get("/api/status").json()["prompt_expander"] == {
        "loaded": False, "fetch": [translator], "fetch_bytes": main.TRANSLATOR_BYTES, **named,
    }
    assert client.post("/api/prompt/expand", json={"prompt": "a lighthouse"}).status_code == 200
    after = client.get("/api/status").json()["prompt_expander"]
    assert after == {"loaded": True, "fetch": [], "fetch_bytes": 0, **named}
    # Unload lets the rewriter go; it stays on disk.
    assert client.post("/api/model/unload").status_code == 200
    assert client.get("/api/status").json()["prompt_expander"] == {
        "loaded": False, "fetch": [], "fetch_bytes": 0, **named,
    }


def _flux3(fake, monkeypatch):
    """The fake claiming FLUX 3 [Klein], whose Expand is BFL's upsampler."""
    from backend.backends import flux3_loading

    main.model_selection.select(flux3_loading.MODEL_ID)
    assert fake.prompt_expansion_supported() and fake.prompt_upsampler


def test_flux3s_status_names_its_upsampler_and_no_translator(client, fake, monkeypatch):
    from backend.backends import flux3_upsampler

    _flux3(fake, monkeypatch)
    upsampler = {"name": flux3_upsampler.NAME, "bytes": flux3_upsampler.BYTES, "step": "expand"}
    named = {"name": "FLUX 3's prompt upsampler", "translates": False, "held": None}
    # Its 18.8 GB alone: the answer is English, so no translator is fetched.
    assert client.get("/api/status").json()["prompt_expander"] == {
        "loaded": False, "fetch": [upsampler], "fetch_bytes": flux3_upsampler.BYTES, **named,
    }
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse", "width": 1264, "height": 848})
    assert response.status_code == 200
    assert response.json() == {
        "original_prompt": "a lighthouse",
        "expanded_prompt": "Upsampled: a lighthouse",
        "translated_prompt": None,
        "translation_detail": None,
    }
    assert fake.translator.translations == []
    assert client.get("/api/status").json()["prompt_expander"] == {
        "loaded": True, "fetch": [], "fetch_bytes": 0, **named,
    }


def test_flux3s_upsampler_held_by_the_settings_is_refused_before_the_load(client, fake, monkeypatch):
    _flux3(fake, monkeypatch)
    fake.loaded = False
    fake.expansion_refusal = "FLUX 3's prompt upsampler runs only with model or sequential offload"
    assert client.get("/api/status").json()["prompt_expander"]["held"] == fake.expansion_refusal
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 422
    assert response.json()["detail"] == fake.expansion_refusal
    # Nothing loaded, nothing ran.
    assert fake.loads == 0 and fake.expansions == []


def test_flux3s_caption_stopped_at_the_prompt_limit_is_a_422_in_its_words(client, fake, monkeypatch):
    # The upsampler stops itself at the box's limit and says why; the page
    # shows the sentence, never a 500 or advice to shorten the request.
    from backend.backends import ExpansionTooLong, flux3_upsampler

    _flux3(fake, monkeypatch)
    fake.expand_error = ExpansionTooLong(flux3_upsampler.too_long())
    response = client.post("/api/prompt/expand", json={"prompt": "a crowded market"})
    assert response.status_code == 422
    assert response.json()["detail"] == flux3_upsampler.too_long()
    assert "4,000 characters" in response.json()["detail"]


def test_expand_is_refused_off_ernie_and_flux3(client, fake):
    assert not fake.prompt_expansion_supported()
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "this checkpoint has no prompt expander; ERNIE-Image and FLUX 3 [Klein] are the ones here that do"
    )
    assert fake.expansions == []


def test_flux3s_upsampler_waits_for_the_card_and_never_beside_a_job(client, fake, monkeypatch):
    # GPU work outside jobs: through run_when_idle, as "expand", after the
    # load - and refused while an image job is queued or running.
    _flux3(fake, monkeypatch)
    jobs = main.jobs
    holders: list[tuple[str | None, str | None]] = []
    original = jobs.run_when_idle

    async def recorded(fn, *, holder=None, ticket=None, **kwargs):
        holders.append((holder, ticket))
        return await original(fn, holder=holder, ticket=ticket, **kwargs)

    monkeypatch.setattr(jobs, "run_when_idle", recorded)
    monkeypatch.setattr(jobs, "busy", lambda: True)
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 409 and fake.expansions == [] and holders == []
    monkeypatch.setattr(jobs, "busy", lambda: False)
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse", "ticket": "t-1"})
    assert response.status_code == 200
    assert holders == [("expand", "t-1")] and fake.expansions == [("a lighthouse", 1024, 1024)]


def test_an_expansion_failure_reads_without_the_class_name(client, fake):
    # The page wraps it ("Expand did not finish: ..."); the log keeps the class.
    fake.prompt_expander_supported = True
    fake.expand_error = RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 500
    assert response.json()["detail"] == "CUDA out of memory. Tried to allocate 2.00 GiB"
    # A message of one word keeps its class: it is most of what says why.
    fake.expand_error = KeyError("pe")
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 500 and response.json()["detail"] == "KeyError: 'pe'"


def test_an_expansion_that_ends_at_the_load_is_a_503_with_the_status_sentence(client, fake, monkeypatch):
    # The page tells it from the expander's own failures by the code, and
    # points at the viewer's card rather than repeating the sentence.
    fake.prompt_expander_supported = True
    fake.loaded = False

    def gated() -> None:
        raise RuntimeError("401 Client Error: no access")

    monkeypatch.setattr(fake, "load", gated)
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    status = client.get("/api/status").json()
    assert response.status_code == 503 and status["state"] == "error"
    assert response.json()["detail"] == status["detail"]
    assert fake.expansions == []


def test_status_names_what_holds_the_card_and_whose_expansion(client, fake, monkeypatch):
    # An Expand waiting behind another tab's critique or Expand said
    # "Expanding…" for the whole of it: the status names what holds the card
    # and the ticket it was sent with, so a page tells its own from another's.
    fake.prompt_expander_supported = True
    assert client.get("/api/status").json()["card_holder"] is None
    seen = []
    expand = fake.expand_prompt

    def watched(prompt, width, height, should_cancel=None):
        seen.append(main.jobs.card())
        return expand(prompt, width, height, should_cancel)

    monkeypatch.setattr(fake, "expand_prompt", watched)
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse", "ticket": "tab-a-1"})
    assert response.status_code == 200
    assert seen == [("expand", "tab-a-1")]
    # Let go with the gate; a press with no ticket holds it anonymously.
    status = client.get("/api/status").json()
    assert status["card_holder"] is None and status["card_ticket"] is None
    assert client.post("/api/prompt/expand", json={"prompt": "a lighthouse"}).status_code == 200
    assert seen[-1] == ("expand", None)
    # A ticket is a short name, not a payload.
    long = client.post("/api/prompt/expand", json={"prompt": "a lighthouse", "ticket": "x" * 65})
    assert long.status_code == 422


def test_prompt_expansion_refuses_an_unsupported_checkpoint(client):
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 422 and "ERNIE-Image" in response.json()["detail"]


def test_prompt_expansion_does_not_cut_ahead_of_the_queue(client, fake, monkeypatch):
    fake.prompt_expander_supported = True
    monkeypatch.setattr(main.jobs, "busy", lambda: True)
    response = client.post("/api/prompt/expand", json={"prompt": "a lighthouse"})
    assert response.status_code == 409 and "queued or running" in response.json()["detail"]


def test_status_says_whether_the_pipeline_takes_a_negative_prompt(client, fake, monkeypatch):
    # The profile's guess until a pipeline is loaded, then the parameter list.
    # Derived, not a literal: it is the default checkpoint's profile that answers,
    # and klein's says False.
    guess = defaults_for(settings.model_id)["negative_prompt_supported"]
    assert client.get("/api/status").json()["defaults"]["negative_prompt_supported"] is guess
    described = dict(fake.describe(), negative_prompt_supported=not guess)
    monkeypatch.setattr(fake, "describe", lambda: described)
    assert client.get("/api/status").json()["defaults"]["negative_prompt_supported"] is not guess


def test_the_first_generate_loads_the_weights_exactly_once(client, fake):
    fake.loaded = False
    first = client.post("/api/generate", json={"prompt": "x", "width": 256, "height": 256}).json()
    second = client.post("/api/generate", json={"prompt": "y", "width": 256, "height": 256}).json()
    assert stream_job(client, first["job_id"])[-1]["status"] == "done"
    assert stream_job(client, second["job_id"])[-1]["status"] == "done"
    # Two back-to-back requests share one load, and the status agrees.
    assert fake.loads == 1
    assert client.get("/api/status").json()["state"] == "ready"


def test_a_batch_that_multiplies_past_the_budget_is_refused(client):
    response = client.post(
        "/api/generate", json={"prompt": "x", "width": 2048, "height": 2048, "num_images": 8}
    )
    assert response.status_code == 422
    assert "use Repeat instead of Batch" in response.json()["detail"]
    # 3:4 is the largest nominal-1-MP preset. The old two-at-4-MP default
    # rejected eight of these by 75,776 pixels even though Batch permits eight.
    assert client.post(
        "/api/generate", json={"prompt": "x", "width": 896, "height": 1200, "num_images": 8}
    ).status_code == 200


def test_the_origin_check_understands_a_default_port(client, monkeypatch):
    import dataclasses

    monkeypatch.setattr(main, "settings", dataclasses.replace(settings, port=80))
    # A browser serialises an origin on port 80 without the port.
    assert client.post("/api/model/unload", headers={"Origin": "http://127.0.0.1"}).status_code != 403
    assert client.post("/api/model/unload", headers={"Origin": "http://127.0.0.1:7860"}).status_code == 403


def test_an_explicit_null_mu_is_not_filled_in(client, fake):
    # What the UI sends to mean "no shift of ours"; filling it from the profile
    # would put Turbo's 1.15 back on and leave the record unable to reproduce.
    run_one(client, mu=None)
    assert fake.requests[-1].mu is None


def test_explicit_values_win(client, fake):
    run_one(client, steps=3, guidance_scale=7.5, mu=0.5)
    request = fake.requests[-1]
    assert (request.steps, request.guidance_scale, request.mu) == (3, 7.5, 0.5)


# -------------------------------------------------------------------- guards


def test_unload_is_refused_while_a_job_is_live(client, fake):
    fake.step_seconds = 0.02
    job_id = client.post(
        "/api/generate", json={"prompt": "x", "width": 256, "height": 256, "steps": 30}
    ).json()["job_id"]
    response = client.post("/api/model/unload")
    assert response.status_code == 409
    assert fake.loaded  # 200 here used to free nothing and reload mid-sweep

    stream_job(client, job_id)
    assert client.post("/api/model/unload").status_code == 200
    assert not fake.loaded


def test_a_cross_origin_write_is_refused(client):
    refused = client.post("/api/model/unload", headers={"Origin": "http://evil.example"})
    assert refused.status_code == 403
    # The page's own origin is exactly what a same-origin fetch announces.
    assert client.post("/api/model/unload", headers={"Origin": ORIGIN}).status_code == 200
    # Reads are not writes: this middleware is not a CORS policy.
    assert client.get("/api/status", headers={"Origin": "http://evil.example"}).status_code == 200


def test_a_rebound_host_header_is_refused(client):
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 400
    allowed = {"Host": f"localhost:{settings.port}"}
    assert client.get("/api/status", headers=allowed).status_code == 200
