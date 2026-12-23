"""Scratch cache fixtures, fake backend, detector, translator, tag vocabulary
and planted gallery rows for `tools/fake_server.py`.

All `/api/fake/*` route declarations and CLI `add_argument` calls stay in
`tools/fake_server.py` so `tests/tools/test_docs_maps.py` continues to scan them.
"""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _scratch_hf_home(data: Path) -> Path:
    """`HF_HOME` and `HF_HUB_CACHE` for the whole process, under the fake's
    data: set before any backend (or huggingface_hub) import, so the Hub
    cache, `legacy_names.hf_home_dir` (the converted root, its locks and
    work directories) and the Models cache facts all resolve there, never to
    this machine's caches. A checkpoint delete on a fake deletes only here."""
    home = data / "model-cache"
    os.environ["HF_HOME"] = str(home)
    os.environ["HF_HUB_CACHE"] = str(home / "hub")
    return home


def _plant_model_cache(data: Path) -> None:
    """Plant the On disk inventory's scratch Hub cache (`GET
    /api/models/storage`), in the scratch home `_scratch_hf_home` set: a
    few bytes of one catalogue checkpoint's selected files, another's at an
    unrecorded commit, Krea 2 Turbo's two Nunchaku lite rows (one under its
    renamed repository), a repository no entry names and a partial
    download. Same answers on every machine; the real scan reads them."""
    import huggingface_hub.constants as constants

    from backend import model_info
    from backend.legacy_names import hf_home_dir

    home = data / "model-cache"
    hub = home / "hub"
    # The process reads the scratch home, or nothing here runs: a delete
    # must never reach this machine's own cache.
    if (Path(constants.HF_HOME), Path(constants.HF_HUB_CACHE)) != (home, hub):
        raise SystemExit("the fake's HF_HOME is not its scratch home; refusing to start")
    hf_home_dir("converted").mkdir(parents=True, exist_ok=True)
    references = model_info.download_references()
    recipe = references["models"]["cagliostrolab/animagine-xl-4.0"]["sources"][0]
    source = references["sources"][recipe["source"]]
    commit = source.get("commit") or source["revision"]
    planted = {
        f"models--cagliostrolab--animagine-xl-4.0/snapshots/{commit}/model_index.json": 671,
        f"models--cagliostrolab--animagine-xl-4.0/snapshots/{commit}/unet/config.json": 1830,
        "models--cagliostrolab--animagine-xl-4.0/refs/main": None,
        # Kohaku cached only at a commit no reference records (GEN#71).
        f"models--KBlueLeaf--Kohaku-XL-Zeta/snapshots/{'5' * 40}/model_index.json": 3000,
        f"models--someone--unlisted-model/snapshots/{'4' * 40}/weights.safetensors": 6000,
        "models--someone--unlisted-model/blobs/partial.incomplete": 2048,
    }
    # Krea 2 Turbo's Nunchaku lite ids (GEN#72 stage 0): the nvfp4 one's
    # tokenizer files at its recorded commit, as a Windows Check fetches
    # them, and the int4 one under lite-infer's renamed repository, which no
    # recipe names: both rows read under the entry, the alias never an other
    # repository or unreferenced.
    krea2 = model_info.catalogue_entry("krea/Krea-2-Turbo")
    assert krea2 is not None
    nvfp4, alias = krea2.lite_repo("nvfp4"), krea2.lite_alias("int4")
    assert nvfp4 is not None and alias is not None
    lite = references["sources"][references["models"][nvfp4]["sources"][0]["source"]]
    lite_commit = lite.get("commit") or lite["revision"]
    planted.update({
        f"models--{nvfp4.replace('/', '--')}/snapshots/{lite_commit}/tokenizer/tokenizer_config.json": 664,
        f"models--{nvfp4.replace('/', '--')}/snapshots/{lite_commit}/tokenizer/chat_template.jinja": 5292,
        f"models--{alias.replace('/', '--')}/snapshots/{'6' * 40}/tokenizer/tokenizer_config.json": 1024,
    })
    for name, size in planted.items():
        path = hub / name
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(commit.encode() if size is None else b"x" * size)


# What `POST /api/fake/model-cache` plants for a checkpoint delete's smoke
# (`GEN#72`): the selected FLUX.1 Krea [dev]'s files (its row's Delete held),
# Anima Turbo and Anima Preview sharing Anima-Base's files (a delete of
# either keeps them while the other is present, and the last takes them;
# Turbo's own file sits in the repository Aesthetic's recipe names too, so
# its delete goes file by file, stage 4), Preview's converted copy, and
# ERNIE with its prompt rewriter, after Preview in the table.
_DELETE_FIXTURES = (
    "black-forest-labs/FLUX.1-Krea-dev", "circlestone-labs/Anima", "Gazingstars123/Anima-2.9B",
    "baidu/ERNIE-Image-Turbo",
)


def _plant_delete_fixtures(hub: Path) -> list[str]:
    from backend import model_info
    from backend.backends.single_file import CONVERSION_MARKER

    references = model_info.download_references()
    planted = []
    for model in _DELETE_FIXTURES:
        for choice in references["models"][model]["sources"]:
            source = references["sources"][choice["source"]]
            commit = source.get("commit") or source["revision"]
            names = list(choice["files"] or [])[:12]
            if model == "baidu/ERNIE-Image-Turbo":
                names.append("pe/model.safetensors")
            folder = hub / ("models--" + source["repo_id"].replace("/", "--"))
            if source["revision"] != commit:
                # A branch the download resolved, as the Hub's own client records it.
                ref = folder / "refs" / source["revision"]
                ref.parent.mkdir(parents=True, exist_ok=True)
                ref.write_text(commit, encoding="utf-8")
            for name in names:
                path = folder / "snapshots" / commit / name
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(f"{source['repo_id']}:{name}".encode() * 64)
            planted.append(source["repo_id"])
    conversion = model_info._conversion_target("Gazingstars123/Anima-2.9B")
    assert conversion is not None
    target, marker, recipe = conversion
    if not target.exists():
        (target / "transformer").mkdir(parents=True)
        (target / "model_index.json").write_text("{}", encoding="utf-8")
        (target / "transformer" / "diffusion_pytorch_model.safetensors").write_bytes(b"converted" * 2048)
        marker.write_text(recipe, encoding="utf-8")  # the loader's own record (CONVERSION_MARKER)
        assert marker.name == CONVERSION_MARKER
    return sorted(set(planted))


def install_fake_environment(app_main: Any, data: Path, args: Any, stranger_name: str) -> tuple[Any, dict[str, Any], list[Any], Any, Any]:
    """Attach the fake backend, CPU detector fixture, translator, tag lookup
    and planted gallery rows to `app_main`, returning
    `(fake, detailer_fixture, claimed_card, critic, translator)`."""
    from PIL import Image, ImageDraw

    # No card, whatever this machine has: a smoke sees an unknown card's
    # defaults (nvfp4 for Nunchaku) on a 3070 as on CI, until it claims one
    # (`/api/fake/card`).
    claimed_card: list = [None]

    def no_card(device: str = "cuda"):
        return claimed_card[0]

    app_main.card_facts.card = no_card
    from backend import prompt_encoding
    from backend.jobs import JobManager
    from tests.fakes import FakeBackend, FakeCritic, fake_tokenizer

    # CPU detector fixtures belong to this fake alone. The real detailer
    # adapter is replaced below before it can import runtimes or read assets.
    detailer_fixture: dict[str, Any] = {
        "empty": False, "fail": False, "prepared": False, "seconds": 0.0, "fail_pass": None,
    }

    class DrawingBackend(FakeBackend):
        """A fake whose images carry their seed and steps as pixels."""

        load_seconds = 0.0
        load_failure: str | None = None
        # Held (`hold`), a load waits after its seconds until the next
        # `POST /api/fake/load` lets it go, or 30 s, so a smoke's steps during
        # the load's wait never race its end however slow the machine.
        load_gate: threading.Event | None = None

        def load(self) -> None:
            # On the load's own daemon thread (detached.detached), as the real one.
            import time

            time.sleep(self.load_seconds)
            if self.load_gate is not None:
                self.load_gate.wait(timeout=30)
            if self.load_failure == "gated":
                from huggingface_hub.errors import GatedRepoError

                gated = GatedRepoError.__new__(GatedRepoError)
                gated.args = (
                    f"Cannot access gated repo for url https://huggingface.co/{args.model}"
                    "/resolve/main/model_index.json. Access to model is restricted. You must "
                    "have access to it and be authenticated to access it. Please log in.",
                )
                raise gated
            super().load()

        # Expand (ERNIE's or FLUX 3's), slowed, held or failing on request
        # (`POST /api/fake/expand`): a first use's minutes and the route's
        # failures, on the server's side. Held, an expansion waits - inside
        # the generation gate, as a real one runs - until the next call lets
        # it go, or 30 s, so a smoke's steps under a running Expand never race
        # its end however slow the machine.
        expand_seconds = 0.0
        expand_gate: threading.Event | None = None

        def expand_prompt(self, prompt, width, height, should_cancel=None):
            import time

            time.sleep(self.expand_seconds)
            if self.expand_gate is not None:
                self.expand_gate.wait(timeout=30)
            return super().expand_prompt(prompt, width, height, should_cancel)

        def generate(self, request, seed, on_progress=None, should_cancel=None, on_preview=None):
            self._last_peak = None
            if "[fail]" in request.prompt:
                raise RuntimeError("a [fail] cell, as the prompt asked")
            if request.detailer is not None and request.detailer.pass_index == detailer_fixture["fail_pass"]:
                raise RuntimeError("the requested fake detailer pass failed")
            # Drawn first, so the steps can hand out ever-sharper previews of
            # it the way the real backend hands out latent previews.
            out = self._draw(request, seed)

            def progress(step, total):
                if on_progress is not None:
                    on_progress(step, total)
                if step == total and "[fail-after-preview]" in request.prompt:
                    raise RuntimeError("the fake render failed after its preview")
                if on_preview is not None and request.tiled_refine is None and step < total:
                    import io

                    from PIL import ImageFilter

                    small = out[0].copy()
                    small.thumbnail((256, 256))
                    small = small.filter(ImageFilter.GaussianBlur(4 * (total - step) / total))
                    buffer = io.BytesIO()
                    small.save(buffer, format="JPEG", quality=70)
                    on_preview(buffer.getvalue(), step, total)

            ran = super().generate(request, seed, progress, should_cancel)
            if request.edit is not None or request.tiled_refine is not None:
                # The tests' fake hands back the prepared source it proved;
                # the drawing above is what this fake saves.
                for image in ran:
                    image.close()
            return out

        def describe(self) -> dict:
            # Where an inpaint starts, as the real backend says it (the profile's
            # own `inpaint_start`, else `refine.library_strength`), so the Inpaint dialog
            # opens where the real one would on this fake too.
            return {**super().describe(), "inpaint_strength": inpaint_strength if self.inpaint_supported else None}

        def _draw(self, request, seed):
            # An instruction edit starts from its source as the real branch
            # does: the gate asked again, the pixels proved again and prepared
            # at the working size (`load_bound_source`), then tinted and
            # stamped with whose edit it is, so a smoke can tell it from its
            # source by eye and by pixel. One image, at the output size.
            if request.edit is not None:
                return [self._edit_image(request, seed)]
            if request.tiled_refine is not None:
                from backend.tiled_refine_admission import load_bound_source
                from backend.tiled_refine_contract import bound_spec

                stored = bound_spec(request.validate_tiled_refine(require_bound=True))
                canvas = load_bound_source(stored)
                draw = ImageDraw.Draw(canvas)
                draw.rectangle([10, 10, 300, 40], fill=(0, 0, 0))
                draw.text((16, 16), f"tiled refine of #{stored.source} seed {seed}", fill=(255, 255, 255))
                return [canvas]
            # An inpaint changes only what its mask covers, through the real
            # composite (the tests' fake fill by seed): no stamp, so a smoke
            # can read every unmasked pixel against the source's.
            if request.refine is not None and request.mask is not None and self.inpaint_supported:
                return self._inpaint(request, seed)
            # A refine pass starts from its source, as the real one does: the
            # gallery image at the requested size - cropped where the shape
            # differs - under a stamp saying whose refinement it is and at
            # what strength, so a strength sweep's cells can be told apart.
            refining = request.refine is not None and self.refine_supported
            out = []
            for offset in range(request.num_images):
                if refining:
                    from backend import refine

                    image = refine.source_image(request.refine, request.width, request.height).copy()
                    draw = ImageDraw.Draw(image)
                else:
                    image = Image.new("RGB", (request.width, request.height))
                    draw = ImageDraw.Draw(image)
                    w, h = image.size
                    base = (seed * 37 + request.steps * 11) % 255
                    band = max(1, h // 64)
                    for y in range(0, h, band):
                        shade = (base + y * 255 // h) % 255
                        draw.rectangle([0, y, w, y + band], fill=(shade, (shade * 3) % 255, 255 - shade))
                    for x in range(0, w, max(8, w // 16)):
                        draw.line([x, 0, x, h], fill=(255, 255, 255), width=1)
                draw.rectangle([10, 10, 260, 70 + 20 * refining], fill=(0, 0, 0))
                draw.text((16, 16), f"seed {seed + offset}", fill=(255, 255, 255))
                draw.text((16, 36), f"steps {request.steps} cfg {request.guidance_scale}", fill=(255, 255, 255))
                if refining:
                    draw.text(
                        (16, 56), f"refine of {request.refine} @ {request.strength:g}", fill=(255, 255, 255)
                    )
                out.append(image)
            return out

        def _edit_image(self, request, seed):
            from backend.instruction_edit import require_execution_available
            from backend.instruction_edit_admission import load_bound_source

            require_execution_available(request.validate_edit(), qualified=self.instruction_edit_qualified())
            stored, resolved, prepared = load_bound_source(request.validate_edit(require_bound=True))
            with prepared:
                tint = Image.new("RGB", prepared.size, (255, 140, 0))
                image = Image.blend(prepared, tint, 0.35)
                tint.close()
            if image.size != resolved.output_size:
                raise RuntimeError("the fake edit's image is not at the recipe's output size")
            draw = ImageDraw.Draw(image)
            draw.rectangle([10, 10, 260, 50], fill=(0, 0, 0))
            draw.text((16, 16), f"edit of #{stored.source} · seed {seed}", fill=(255, 255, 255))
            draw.text((16, 32), f"steps {request.steps} cfg {request.guidance_scale}", fill=(255, 255, 255))
            return image

    fake = DrawingBackend(step_seconds=args.step)
    fake.tiled_refine_qualified = True
    # Behave as the claimed checkpoint's profile predicts: drop the negative
    # prompt below the threshold, keep real CFG apart where FLUX.1 does. The
    # drawing ignores the negative prompt anyway, so a grid that varies only
    # it renders identical images - which is what the duplicate warning and
    # the distinct count exist to show.
    from backend.model_defaults import defaults_for

    profile = defaults_for(args.model)
    fake.cfg_threshold = profile["cfg_threshold"]
    fake.true_cfg_supported = profile["true_cfg_supported"]
    # klein takes reference images and nothing else here does, so the greyed-out
    # panel the browser check drives is the one the real checkpoint would show.
    fake.reference_supported = profile["reference_supported"]
    # And a refine pass only where diffusers has an image-to-image pipeline for
    # the claimed checkpoint: greyed on a Krea 2 or klein fake, live on a
    # FLUX.1, SDXL, Z-Image or Qwen-Image one.
    fake.refine_supported = profile["refine_supported"]
    # And an inpaint only where the profile enables one (SDXL, Z-Image and
    # FLUX.1), starting where the real backend does: the profile's own
    # measured start (FLUX.1's 0.95), else the strength the installed
    # inpaint class of the profile's family defaults to.
    fake.inpaint_supported = profile["inpaint_supported"]
    inpaint_strength = None
    if fake.inpaint_supported:
        import diffusers

        from backend import refine
        from backend.model_defaults import inpaint_family, inpaint_start

        inpaint_strength = inpaint_start(args.model)
        if inpaint_strength is None:
            family = inpaint_family(args.model)
            assert family is not None, "an inpaint-capable profile requires a pipeline family"
            sibling = refine.sibling(getattr(diffusers, family), "Inpaint")
            assert sibling is not None, "an inpaint-capable profile requires its inpaint pipeline"
            inpaint_strength = refine.library_strength(sibling)
    # A Mu only where the claimed checkpoint's schedule can take one: on an
    # Anima or SDXL fake the row drops it, as the real applied() does.
    fake.mu_supported = profile["mu_supported"]
    # And no adapter where the real backend refuses one by the id alone
    # (Anima Turbo, NewBie): the same sentence, from the same function, so
    # /api/loras, the greyed select and a submit's refusal are the real ones.
    from backend.backends import flux3_loading
    from backend.backends.loading import lora_refusal
    from tests.fakes import expands

    fake.lora_reason = lora_refusal(args.model)
    # ERNIE's browser check drives the real button and endpoint without the
    # multi-GB rewriter. FakeBackend's deterministic sentence makes it clear
    # that the chosen canvas size reached the operation.
    # FLUX 3's checks press the same button for its prompt upsampler.
    fake.prompt_expander_supported = expands(args.model)
    fake.prompt_upsampler = flux3_loading.matches(args.model)
    fake.lora_mismatches = {
        stranger_name: f"{stranger_name} attaches to 494 modules the fake's denoiser "
        "has not got, such as single_transformer_blocks.0.attn.to_k",
    }
    # Instruction editing: qualified on a fake claiming FLUX.1 Kontext [dev]
    # alone, so the edit route, queue and dialog run end to end there while
    # every other fake holds them with the reason (the real backend answers
    # the literal True; its envelope holds the rest). `POST
    # /api/fake/instruction-edit` closes and reopens the gate.
    from backend.instruction_edit import KONTEXT_V1

    fake.edit_qualified = args.model == KONTEXT_V1.model_id
    app_main.backend = fake
    app_main.jobs = JobManager(fake, app_main.ensure_loaded)

    from backend.api import detailer as api_detailer
    from backend.detailer import DetectorFacts, Region
    from backend.detailer.detectors import DetailerDetectors

    class FakeDetailerDetectors(DetailerDetectors):
        """Deterministic CPU boxes; no detector imports, files or network."""

        _ids = (
            ("anime-face-lbp-v1", "Fake anime faces", ["face"]),
            ("photo-face-yunet-v1", "Fake photographic faces", ["face"]),
            ("photo-hands-opencv-v1", "Fake photographic hands", ["hand"]),
        )

        def status(self):
            return [
                {"id": name, "label": label, "classes": classes,
                 "available": bool(detailer_fixture["prepared"]), "prepare_available": True,
                 "download_bytes": 0 if detailer_fixture["prepared"] else 1024, "asset_bytes": 1024,
                 "reason": "" if detailer_fixture["prepared"] else "Download the fake detector assets first."}
                for name, label, classes in self._ids
            ]

        def prepare(self, detector_id, should_cancel: Callable[[], bool] = lambda: False):
            self._check(detector_id, should_cancel)
            detailer_fixture["prepared"] = True

        @staticmethod
        def _check(detector, should_cancel):
            if detector not in {row[0] for row in FakeDetailerDetectors._ids}:
                raise ValueError("Unknown fake detailer detector.")
            if should_cancel and should_cancel():
                from backend.backends import Cancelled

                raise Cancelled()

        def detect(self, detector_id, image, should_cancel: Callable[[], bool] = lambda: False):
            self._check(detector_id, should_cancel)
            end = time.monotonic() + float(detailer_fixture["seconds"])
            while time.monotonic() < end:
                self._check(detector_id, should_cancel)
                time.sleep(0.02)
            if detailer_fixture["fail"]:
                raise ValueError("The fake detailer detector failed.")
            if not detailer_fixture["prepared"]:
                raise ValueError("Download the fake detector assets first.")
            proof = DetectorFacts(
                id=detector_id, runtime="fake-cpu", version="1", asset_revision="fake-detailer-v1",
                asset_sha256="d" * 64, preprocessing="RGB pixels; deterministic fractional fixture boxes; CPU only",
            )
            if detailer_fixture["empty"]:
                return [], [proof]
            w, h = image.size
            kind = "hand" if "hands" in detector_id else "face"
            boxes = ((w // 10, h // 10, 2 * w // 5, 2 * h // 5),
                     (3 * w // 10, h // 5, 3 * w // 5, h // 2))
            return [
                Region(id=f"fake-{i + 1}", kind=kind, box=box, confidence=0.9 - i * 0.1, detector=detector_id)
                for i, box in enumerate(boxes)
            ], [proof]

    detailer_detectors = FakeDetailerDetectors(data / "detector-cache")
    api_detailer.detectors_for = lambda services: detailer_detectors

    # Not "downloaded" until a first translation, as the fake's rewriter is not
    # until a first expansion (FakeBackend), so Expand's first-use line is on
    # show on a newly started server and gone after its first expansion.
    class FakeTranslator:
        downloaded = False

        def translate(self, text: str, should_cancel=None) -> str:
            if should_cancel is not None and should_cancel():
                from backend.backends.base import Cancelled

                raise Cancelled("prompt expansion stopped")
            self.downloaded = True
            return f"English translation of: {text}"

        def cached(self) -> bool:
            return self.downloaded

        def unload(self) -> None:
            pass

    translator = FakeTranslator()
    app_main.prompt_translator = translator

    # The critic without llama.cpp or 4 GB of model: the real route, gate and
    # busy refusals around a deterministic answer. Not "downloaded" until the
    # first critique prepares it, so the page's first-use line is on show
    # before and its timing line after, as they would be on a new install.
    critic = FakeCritic(delay=args.critic_delay)
    critic.available = not args.no_critic
    app_main.prompt_critic = critic
    # And the check's tokenizers without the Hub: realistic counts and real
    # offsets, so a long prompt on a FLUX-claiming fake shows its CLIP cut.
    prompt_encoding._load_tokenizer = fake_tokenizer

    # Deterministic stand-in for Danbooru's live tag API. Browser smoke tests
    # exercise autocomplete, caret replacement and per-item validation without
    # making the test suite depend on the network or the current tag database.
    from backend.tags import alias_verdict, display_tag, is_model_tag, normalize_tag

    class FakeTagVocabulary:
        records = {
            "1girl": ("general", 8_000_000),
            "green_hair": ("general", 590_000),
            "green_hat": ("general", 41_000),
            "green_eyes": ("general", 900_000),
            "firefly_(honkai:_star_rail)": ("character", 16_000),
            "honkai:_star_rail": ("copyright", 160_000),
            # Artists, for Anima's "put @ before an artist name".
            "kantoku": ("artist", 9_000),
            "wlop": ("artist", 31_000),
            "twintails": ("general", 1_300_000),
            "ahoge": ("general", 994_000),
        }
        # Danbooru's alias table: the antecedent answers as its consequent
        # (PA#17), as `DanbooruTagVocabulary` resolves it.
        aliases = {"twin_tails": "twintails"}

        def suggest(self, query, cutoff, limit=20):
            wanted = normalize_tag(query)
            return [
                {
                    "text": display_tag(name),
                    "canonical": name,
                    "category": category,
                    "post_count": count,
                }
                for name, (category, count) in self.records.items()
                if wanted in name
            ][:limit]

        # The finder's wiki: each tag's page text, searched for the words
        # typed as the real one is (a tag named them is asked for too), and
        # its first sentence. "fake offline" is the index unreachable.
        wiki = {
            "ahoge": ("general", 994_000, 'Literally "stupid hair", an ahoge is a single long lock '
                      "of hair that sticks out of a character's head.", ""),
            "cowlick": ("general", 11_000, "An unruly tuft of hair that sticks out from the head; "
                        "use ahoge for a single long lock.", ""),
            "flipped_hair": ("general", 43_000, None, "See also: ahoge, cowlick, hair flaps."),
        }

        def describe(self, query, cutoff, limit=12):
            from backend.tags import TagLookupUnavailable

            wanted = " ".join(query.split()).lower()
            if wanted == "fake offline":
                raise TagLookupUnavailable("fake Danbooru offline")
            found = [
                (name, category, count, definition)
                for name, (category, count, definition, rest) in self.wiki.items()
                if wanted in f"{definition or ''} {rest}".lower() or name == normalize_tag(wanted)
            ]
            found.sort(key=lambda row: (row[0] != normalize_tag(wanted), -row[2]))
            return [
                {
                    "text": display_tag(name),
                    "canonical": name,
                    "category": category,
                    "post_count": count,
                    "definition": definition,
                }
                for name, category, count, definition in found
            ][:limit]

        def validate(self, tags, special_tags, cutoff, allow_year_tag=True):
            results = []
            for tag in tags:
                name = normalize_tag(tag)
                if is_model_tag(tag, special_tags, allow_year_tag):
                    results.append(
                        {
                            "tag": tag,
                            "valid": True,
                            "canonical": tag,
                            "source": "model",
                        }
                    )
                elif name in self.records:
                    category, count = self.records[name]
                    results.append(
                        {
                            "tag": tag,
                            "valid": True,
                            "canonical": display_tag(name),
                            "source": "danbooru",
                            "category": category,
                            "post_count": count,
                        }
                    )
                elif name in self.aliases:
                    consequent = self.aliases[name]
                    category, count = self.records[consequent]
                    results.append(alias_verdict(tag, {
                        "tag": display_tag(consequent), "valid": True, "canonical": display_tag(consequent),
                        "source": "danbooru", "category": category, "post_count": count,
                        "reason": None, "code": None,
                    }))
                else:
                    results.append(
                        {
                            "tag": tag,
                            "valid": False,
                            "reason": "not found in Danbooru",
                        }
                    )
            return results

    from backend import tag_lookup, tag_snapshot, tags

    tag_lookup.tag_vocabulary = FakeTagVocabulary()

    def snapshot_page(path, params):
        assert path == "/tags.json" and params["page"] == "1"
        return [
            {
                "name": "silver_hair_ribbon", "category": 0, "post_count": 500,
                "created_at": "2020-01-01", "is_deprecated": False,
                "consequent_aliases": [{"antecedent_name": "platinum_hair_ribbon", "status": "active"}],
            },
            {
                "name": "smile", "category": 0, "post_count": 490,
                "created_at": "2020-01-01", "is_deprecated": False, "consequent_aliases": [],
            },
        ]

    # Any request to the fake's installer uses only these deterministic rows.
    tag_snapshot.PAGES = 1
    tag_snapshot.PAGE_SIZE = 2
    tags.request_json = snapshot_page

    # Two images made on another checkpoint, so the gallery's scope has
    # something to hide: by default the page shows the claimed checkpoint's
    # images alone, and the All models tick reads "(+2)". Planted once per
    # throwaway gallery, under the id the fake is not claiming, and one of
    # them starred so Delete unstarred has a keeper it must not count.
    from backend import storage
    from backend.schemas import GenerateRequest

    storage.init_db()
    other = "krea/Krea-2-Turbo" if args.model != "krea/Krea-2-Turbo" else "Tongyi-MAI/Z-Image-Turbo"
    # Planted once, the recycle bin's included: a smoke that binned them must
    # not find a second pair on the next start.
    if not any(storage.list_images(limit=1, model_id=other, binned=binned)[1] for binned in (False, True)):
        request = GenerateRequest(prompt="a lighthouse on another checkpoint", width=256, height=256)
        planted = [
            storage.save_image(
                fake._draw(request, seed)[0], request, seed=seed, duration_ms=1,
                model_id=other, job_id="planted", run_id="planted",
            )
            for seed in (1, 2)
        ]
        storage.set_favorite(planted[0].id, True)
    # And on a Kontext fake, two more sources for Edit by instruction…, under
    # the same other id: a 3:2 one (768x512, which would edit at 576x384 but
    # is held, unmeasured) and a 2:1 one (512x256), whose aspect the recipe
    # refuses. The 256x256 pair above are the 1:1 sources (edited at
    # 512x512, the one qualified size). Planted once, binned rows counted.
    if fake.edit_qualified:
        with storage._session() as conn:
            edit_sources = conn.execute("SELECT 1 FROM images WHERE job_id = 'planted-edit' LIMIT 1").fetchone()
        if edit_sources is None:
            for width, height in ((768, 512), (512, 256)):
                request = GenerateRequest(
                    prompt=f"a harbour at {width}x{height} on another checkpoint", width=width, height=height,
                )
                storage.save_image(
                    fake._draw(request, 3)[0], request, seed=3, duration_ms=1,
                    model_id=other, job_id="planted-edit", run_id="planted-edit",
                )

    _plant_model_cache(data)

    return fake, detailer_fixture, claimed_card, critic, translator
