"""Choose the checkpoint, quantization and offload before the settings freeze.

`settings` (backend/config.py) reads AURADREAM_* at import time, so the
server launcher restores browser preferences and applies flags before config
is imported. Explicit environment values override remembered preferences,
and flags override both. A bare launch opens the server without any questions;
the browser owns normal setup. `--defaults` skips remembered preferences.

`--open` asks `main.run` to open the browser once the server listens, or
at the one already running on the port.

`--menu` retains the optional terminal picker. It uses the resolved settings
as its defaults, including `wsl/env.sh`'s explicit Nunchaku choices. The CLI
shares the model flags but does not restore browser preferences.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TextIO

from backend.instruction_edit import (
    INSTRUCTION_EDIT_EXACT_ID, INSTRUCTION_EDITOR_UNSUPPORTED, KONTEXT_V1, installed_diffusers_version,
    is_edit_only, loader_refusal,
)
from backend import card_facts  # cold: torch only when a card is asked for
from backend.loader_choices import FORMATS, OFFLOADS, QUANTIZATIONS, default_format
# What config.py falls back to, from the one module both may import - importing
# config itself is the one thing this module must not do.
from backend.model_defaults import (
    ANIMA_TURBO_V12_MODEL_ID,
    DEFAULT_MODEL_ID,
    DEFAULT_OFFLOAD,
    DEFAULT_QUANT,
    KREA2_ANIME_TURBO_MODEL_ID,
    MOSSYUME_MODEL_ID,
    NOVA_MODEL_ID,
    Z_ANIME_DISTILL_MODEL_ID,
    defaults_for,
)
from backend.startup_preferences import (
    OVERRIDES_VARIABLE,
    LOADER_EXECUTION_ERROR_VARIABLE,
    apply_saved_environment,
    explicit_sources,
)


@dataclass(frozen=True)
class Checkpoint:
    name: str
    repo: str
    gate: str
    # The Nunchaku Lite re-upload, with `{fmt}` standing for nvfp4 or int4.
    # None where lite-infer has not published one.
    lite: str | None = None

    def lite_repo(self, fmt: str) -> str | None:
        """The lite id the app writes (settings, PNGs, keys, recipes)."""
        return self.lite.format(fmt=fmt) if self.lite else None

    def lite_alias(self, fmt: str) -> str | None:
        """lite-infer's renamed repository for `lite_repo(fmt)`, read only
        (`written_id`); None without a lite build."""
        repo = self.lite_repo(fmt)
        return _renamed(repo) if repo else None

    def lite_format(self, model_id: str) -> str | None:
        """The 4-bit format `model_id` names among this entry's lite ids,
        written or renamed, or None."""
        return next((fmt for fmt, _ in FORMATS if self.lite and model_id in (
            self.lite_repo(fmt), self.lite_alias(fmt))), None)

    def names(self, model_id: str) -> bool:
        """Whether `model_id` is this entry: its repo or a lite id, either name."""
        return model_id == self.repo or self.lite_format(model_id) is not None

    def summary(self) -> str:
        profile = defaults_for(self.repo)
        # An editor's guidance is not CFG, and it never generates from text.
        if is_edit_only(self.repo):
            return f"edit only, {profile['steps']} steps"
        return f"{profile['steps']} steps, CFG {profile['guidance_scale']:g}"


_LITE = "lite-infer/{stem}-nunchaku-lite-{{fmt}}_r32-bnb4-text-encoder"
# lite-infer renamed its re-uploads (seen 2026-11-09; every one checked
# 2026-11-12): the Hub answers an old id with a 307 to a name without the
# encoder suffix, `_r32` turned `-r32` (ERNIE's has no rank). The app keeps
# writing the old ids, which settings, PNG metadata, `CellKey` and run ids
# already hold, and reads a new name as an alias of the same entry
# (`written_id`; docs/design-notes.md, "Newer checkpoints").
_RENAMES = (("_r32-bnb4-text-encoder", "-r32"), ("-bnb4-text-encoder", ""))


def _renamed(repo: str) -> str:
    for old, new in _RENAMES:
        if repo.endswith(old):
            return repo[: -len(old)] + new
    return repo

CHECKPOINTS: tuple[Checkpoint, ...] = (
    Checkpoint(
        "FLUX.1 Krea [dev]",
        "black-forest-labs/FLUX.1-Krea-dev",
        "click-through gate",
        _LITE.format(stem="flux.1-krea-dev"),
    ),
    Checkpoint(
        "Krea 2 Turbo", "krea/Krea-2-Turbo", "manual approval", _LITE.format(stem="krea-2-turbo")
    ),
    Checkpoint("Krea 2 Raw", "krea/Krea-2-Raw", "manual approval"),
    # Anime-specific SDXL finetune. The repo's Diffusers component tree was
    # replaced with the Opt UNet in its 2025-02-13 update, so the ordinary
    # from_pretrained path loads the optimized checkpoint without needing the
    # duplicate single-file checkpoint at the repo root.
    Checkpoint(
        "Animagine XL 4.0 Opt",
        "cagliostrolab/animagine-xl-4.0",
        "open",
    ),
    Checkpoint(
        "Kohaku XL Zeta",
        "KBlueLeaf/Kohaku-XL-Zeta",
        "open; anime, tags or natural-language prompts",
    ),
    Checkpoint(
        "Illustrious XL v2.0-STABLE",
        "OnomaAIResearch/Illustrious-XL-v2.0",
        "open; single file, converted locally on first load",
    ),
    Checkpoint(
        "WAI Illustrious v17",
        "LyliaEngine/waiIllustriousSDXL_v170",
        "open; community mirror, single file converted locally on first load",
    ),
    Checkpoint(
        "RouWei 0.8 epsilon",
        "Minthy/RouWei-0.8",
        "open; official epsilon single file, converted locally on first load",
    ),
    Checkpoint(
        "NoobAI-XL V-pred 1.0",
        "Laxhar/noobai-XL-Vpred-1.0",
        "open; official SDXL tree, V-prediction Euler",
    ),
    Checkpoint(
        "Z-Anime Base",
        "SeeSee21/Z-Anime",
        "open; experimental anime model, natural-language prompts",
    ),
    Checkpoint(
        "Anima Turbo v1.1",
        "circlestone-labs/Anima",
        "open; official split files",
    ),
    Checkpoint(
        "Anima Aesthetic v1.1",
        "circlestone-labs/Anima@aesthetic-v1.1",
        "open; official split files",
    ),
    Checkpoint(
        "Anima 2.9B Preview v1",
        "Gazingstars123/Anima-2.9B",
        "open; community expansion, single file converted locally on first load",
    ),
    Checkpoint(
        "NetaYume Lumina v4",
        "duongve/NetaYume-Lumina-Image-2.0",
        "open; split denoiser, converted locally on first load",
    ),
    Checkpoint(
        "NewBie image Exp0.1",
        "NewBie-AI/NewBie-image-Exp0.1",
        "open; experimental anime model, XML or natural-language prompts",
    ),
    # The same pipeline as FLUX.1 Krea; dev is the base the LoRA ecosystem
    # targets, schnell its 4-step Apache-licensed sibling.
    Checkpoint(
        "FLUX.1 [dev]",
        "black-forest-labs/FLUX.1-dev",
        "click-through gate",
        _LITE.format(stem="flux.1-dev"),
    ),
    Checkpoint(
        "FLUX.1 [schnell]",
        "black-forest-labs/FLUX.1-schnell",
        "open",
        _LITE.format(stem="flux.1-schnell"),
    ),
    Checkpoint(
        "FLUX.2 [klein] 4B",
        "black-forest-labs/FLUX.2-klein-4B",
        "open",
        _LITE.format(stem="flux.2-klein-4b"),
    ),
    Checkpoint(
        "FLUX.2 [klein] 9B",
        "black-forest-labs/FLUX.2-klein-9B",
        "click-through gate",
        _LITE.format(stem="flux.2-klein-9b"),
    ),
    Checkpoint("FLUX.2 [klein] base 4B", "black-forest-labs/FLUX.2-klein-base-4B", "open"),
    Checkpoint("FLUX.2 [klein] base 9B", "black-forest-labs/FLUX.2-klein-base-9B", "click-through gate"),
    # 6B, 8 steps, guides from zero like Krea 2; the FLUX VAE, so the live
    # preview's matrix applies.
    Checkpoint(
        "Z-Image Turbo",
        "Tongyi-MAI/Z-Image-Turbo",
        "open",
        _LITE.format(stem="z-image-turbo"),
    ),
    # 20B, Krea 2's parent; 50 steps with true CFG. Only the 4-bit re-upload
    # fits this card, and only just: ~12 GiB peak and about 80 s per 1 MP image.
    Checkpoint(
        "Qwen-Image",
        "Qwen/Qwen-Image",
        "open",
        _LITE.format(stem="Qwen-Image"),
    ),
    # 8B single-stream DiT from Baidu, distilled like Z-Image Turbo: 8 steps
    # at guidance 1.0 under the classic `> 1` gate. Its repo carries a 7.7 GB
    # prompt rewriter ordinary loading leaves out; the UI's explicit Expand
    # action loads it on first use. FLUX.2's VAE, so no preview map yet.
    # lite-infer's name has no rank suffix, hence not `_LITE`.
    Checkpoint(
        "ERNIE-Image Turbo",
        "baidu/ERNIE-Image-Turbo",
        "open",
        "lite-infer/ERNIE-Image-Turbo-nunchaku-lite-{fmt}-bnb4-text-encoder",
    ),
    # FLUX 3 Image Klein: a 5.6B flow-map transformer with a Qwen3-VL-4B
    # encoder, distilled to 16 steps without guidance; Base is its undistilled
    # 50-step sibling with CFG. diffusers runs them only as modular blocks and
    # the repos carry no model_index.json, so the app's own pipeline loads
    # their pinned folders (`backends/flux3_loading.py`). Measured on the 5080
    # 2026-11-10 (docs/verified.md); no Nunchaku Lite build is wired in.
    Checkpoint("FLUX 3 [Klein]", "black-forest-labs/flux-3-image-klein", "click-through gate"),
    Checkpoint("FLUX 3 [Klein] Base", "black-forest-labs/flux-3-image-klein-base", "click-through gate"),
    Checkpoint("Nova Anime AL v8.0 (2.9B)", NOVA_MODEL_ID, "open; single file, converted locally on first load"),
    Checkpoint("Anima Turbo v1.2", ANIMA_TURBO_V12_MODEL_ID, "open; official split files"),
    Checkpoint(
        "Z-Anime Distill-8-Step",
        Z_ANIME_DISTILL_MODEL_ID,
        "open; official split denoiser, converted locally on first load",
    ),
    Checkpoint(
        "Krea 2 Anime-tuned Turbo",
        KREA2_ANIME_TURBO_MODEL_ID,
        "manual approval on krea/Krea-2-Turbo + click-through gate",
    ),
    Checkpoint(
        "MossYume v0.2",
        MOSSYUME_MODEL_ID,
        "open; single file, converted locally on first load",
    ),
    # 12B instruction editor: it edits a gallery image and never generates
    # from text. Last, so the menu's numbers do not move. Listed is not
    # loadable: its loads are held by the backend's gate and the measured
    # envelope (`instruction_edit.QUALIFIED_ENVELOPE`). No Lite re-upload.
    Checkpoint("FLUX.1 Kontext [dev]", KONTEXT_V1.model_id, "click-through gate"),
)


@dataclass(frozen=True)
class Choice:
    model_id: str
    quantization: str
    offload: str

    def environ(self) -> dict[str, str]:
        return {
            "AURADREAM_MODEL_ID": self.model_id,
            "AURADREAM_QUANT": self.quantization,
            "AURADREAM_OFFLOAD": self.offload,
        }

    def command(self, prog: str = "uv run python -m backend.main") -> str:
        return (
            f"{prog} --model {self.model_id} --quant {self.quantization} "
            f"--offload {self.offload}"
        )


# --- command line ------------------------------------------------------------


def add_model_arguments(parser: argparse.ArgumentParser) -> None:
    """The --model/--quant/--offload trio, shared by the server and the CLI."""
    group = parser.add_argument_group("model (equivalent to AURADREAM_* variables)")
    group.add_argument("--model", metavar="ID", help="checkpoint id, e.g. krea/Krea-2-Turbo")
    group.add_argument(
        "--quant",
        choices=[key for key, _ in QUANTIZATIONS],
        help="weight quantization; nunchaku = a pre-quantized Nunchaku Lite repo, Linux only",
    )
    group.add_argument(
        "--offload", choices=[key for key, _ in OFFLOADS], help="offload strategy"
    )
    group.add_argument("--compilation", choices=("eager", "regional-v1"),
                       help="loader compilation selection; experimental recipes remain unavailable")
    group.add_argument("--attention", choices=("native", "cudnn-v1"),
                       help="loader attention selection; experimental recipes remain unavailable")


def apply_env(args: argparse.Namespace) -> None:
    """Push the flags into the environment, where config.py will read them."""
    for value, name in (
        (args.model, "AURADREAM_MODEL_ID"),
        (args.quant, "AURADREAM_QUANT"),
        (args.offload, "AURADREAM_OFFLOAD"),
        (getattr(args, "compilation", None), "AURADREAM_COMPILATION"),
        (getattr(args, "attention", None), "AURADREAM_ATTENTION"),
    ):
        if value is not None:
            os.environ[name] = value


def _edit_host() -> tuple[str, str | None]:
    """The platform and installed diffusers version, as the backend reads them."""
    return sys.platform, installed_diffusers_version()


def edit_checkpoint_refusal(env: Mapping[str, str] | None = None) -> str | None:
    """Why the settled AURADREAM_* choice is an edit-only checkpoint this
    start cannot load, in the server's own words, or None.

    The words `instruction_edit.require_model_available` gives at every load:
    Qwen-Image-Edit has no recipe, Kontext loads only by its exact id and
    inside the measured loader envelope. The gate itself is the backend
    instance's, answered when it loads; nothing here opens it.
    """
    from backend.execution import loader_execution_from_choices

    env = os.environ if env is None else env
    model_id = env.get("AURADREAM_MODEL_ID") or DEFAULT_MODEL_ID
    if not is_edit_only(model_id):
        return None
    if model_id.casefold() != KONTEXT_V1.model_id.casefold():
        return INSTRUCTION_EDITOR_UNSUPPORTED
    if model_id != KONTEXT_V1.model_id:
        return INSTRUCTION_EDIT_EXACT_ID
    try:
        execution: object = loader_execution_from_choices(
            env.get("AURADREAM_COMPILATION") or "eager", env.get("AURADREAM_ATTENTION") or "native",
        )
    except (TypeError, ValueError):
        execution = {"unreadable": True}  # loader_refusal names it unreadable
    platform, diffusers_version = _edit_host()
    return loader_refusal(
        model_id, quantization=env.get("AURADREAM_QUANT") or DEFAULT_QUANT,
        offload=env.get("AURADREAM_OFFLOAD") or DEFAULT_OFFLOAD,
        device=env.get("AURADREAM_DEVICE") or "cuda", platform=platform,
        loader_execution=execution, diffusers_version=diffusers_version,
    )


# The project was Local Diffusion. Its LOCAL_DIFFUSION_* variables are not read
# at all since the rename (a clean break), so one left in a shell profile is
# named at start rather than going quietly unused.
LEGACY_ENV_PREFIX = "LOCAL_DIFFUSION_"
_legacy_env_warned = False


def legacy_env_names(env: Mapping[str, str] | None = None) -> list[str]:
    """The ignored LOCAL_DIFFUSION_* variables set in `env` (default os.environ)."""
    env = os.environ if env is None else env
    return sorted(name for name in env if name.upper().startswith(LEGACY_ENV_PREFIX))


def legacy_env_message(names: list[str]) -> str:
    renamed = ", ".join("AURADREAM_" + name[len(LEGACY_ENV_PREFIX):] for name in names)
    return (
        f"ignored {', '.join(names)}: Local Diffusion is now AuraDream and reads "
        f"only AURADREAM_* variables; set {renamed} instead"
    )


def warn_legacy_env(logger: logging.Logger | None = None, env: Mapping[str, str] | None = None) -> bool:
    """Log one warning naming any legacy variables, once a process; True if it did."""
    global _legacy_env_warned
    names = legacy_env_names(env)
    if _legacy_env_warned or not names:
        return False
    _legacy_env_warned = True
    (logger or logging.getLogger("auradream")).warning("%s", legacy_env_message(names))
    return True


# Whether this start's --open asked for the browser (`main.run`). A flag of the
# start only, like --menu: no AURADREAM_* variable, nothing saved.
_open_browser = False


def open_browser_requested() -> bool:
    """Whether the last `configure` was given --open."""
    return _open_browser


def configure(
    argv: list[str] | None = None,
    *,
    ask: Callable[[str], str] = input,
    out: TextIO | None = None,
) -> Choice | None:
    """Settle the AURADREAM_* model variables for a server start.

    Returns the optional menu's choice, else None; only an explicit --menu can
    ask questions.
    """
    if argv is None:
        argv = sys.argv[1:]
    parser = argparse.ArgumentParser(
        prog="python -m backend.main",
        description="Serve the generator without terminal questions. Restore the "
        "browser's saved settings; AURADREAM_* and command-line flags override them.",
    )
    add_model_arguments(parser)
    parser.add_argument(
        "--defaults",
        action="store_true",
        help="ignore saved browser settings; use environment and built-in defaults",
    )
    parser.add_argument("--menu", action="store_true", help="use the optional terminal settings menu")
    parser.add_argument(
        "--open",
        action="store_true",
        help="open the page in the default browser once the server is listening",
    )
    args = parser.parse_args(argv)
    global _open_browser
    _open_browser = args.open
    # A diagnostic belongs to this launch's preference read, not a previous
    # in-process configure call. Explicit malformed environment is checked by
    # cold config independently and still cannot be hidden by --defaults.
    os.environ.pop(LOADER_EXECUTION_ERROR_VARIABLE, None)
    # Recorded before saved values fill the environment, for the page to say
    # which of its saved choices this start (and one like it) overrides.
    overrides = explicit_sources(flags={
        "AURADREAM_MODEL_ID": args.model,
        "AURADREAM_QUANT": args.quant,
        "AURADREAM_OFFLOAD": args.offload,
        "AURADREAM_COMPILATION": args.compilation,
        "AURADREAM_ATTENTION": args.attention,
    })
    saved = None
    if args.defaults:
        overrides = dict.fromkeys(("model_id", "quantization", "offload", "load_on_startup", "compilation", "attention_backend"), "--defaults") | overrides
    else:
        saved = apply_saved_environment(model=args.model)
    apply_env(args)
    # The Linux browser can choose Nunchaku later, after diffusers has already
    # read this flag at import. Its loader still requires an explicit supported
    # Nunchaku choice; retain an operator's explicit false.
    if sys.platform == "linux":
        os.environ.setdefault("DIFFUSERS_TRUST_REMOTE_KERNELS", "true")
    if args.menu:
        # The saved choice fills the menu's marked defaults; its quantization
        # and offload are then the menu's own answers.
        choice = prompt(ask=ask, out=out or sys.stdout)
        os.environ.update(choice.environ())
        overrides |= dict.fromkeys(("model_id", "quantization", "offload"), "--menu")
        if saved is not None and choice.model_id != saved.model_id and "load_on_startup" not in overrides:
            # Another checkpoint than the saved one: its auto-load is set aside,
            # as an explicit --model sets it aside, so the menu's pick does not
            # start loading under the other model's settings, and the menu's
            # printed command starts the same way.
            os.environ.pop("AURADREAM_PRELOAD", None)
            overrides["load_on_startup"] = "--menu"
        if saved is not None and choice.model_id != saved.model_id:
            for name, key in (("AURADREAM_COMPILATION", "compilation"),
                              ("AURADREAM_ATTENTION", "attention_backend")):
                if key not in overrides:
                    os.environ.pop(name, None)
                    if saved.loader_execution is not None:
                        overrides[key] = "--menu"
    else:
        choice = None
    # An explicit flag or the menu naming an edit-only checkpoint this start
    # cannot load stops here, in the load's own words. A saved choice is not
    # refused here: its load fails as any load does, and the file stays.
    if args.menu or any(value is not None for value in (
        args.model, args.quant, args.offload, args.compilation, args.attention,
    )):
        reason = edit_checkpoint_refusal()
        if reason is not None:
            parser.error(reason)
    os.environ[OVERRIDES_VARIABLE] = json.dumps(overrides)
    return choice


# --- the menu ----------------------------------------------------------------


def _pick(
    title: str,
    options: list[tuple[str, str]],
    default: int,
    *,
    ask: Callable[[str], str],
    out: TextIO,
    free: str | None = None,
) -> str:
    """Number a list, take a number or an option's own key, Enter for the default.

    `free`, when given, names a trailing option that accepts typed text - the
    return value is then either an option key or whatever was typed. An answer
    containing "/" is taken as typed text straight away, so a repo id can be
    pasted at the checkpoint prompt without choosing "another" first.
    """
    out.write(f"\n{title}\n")
    width = max(len(key) for key, _ in options)
    for index, (key, note) in enumerate(options, 1):
        marker = "*" if index == default + 1 else " "
        out.write(f" {marker}{index:>2}  {key:<{width}}  {note}\n")
    if free:
        out.write(f"  {len(options) + 1:>2}  {free}\n")
    out.flush()
    count = len(options) + (1 if free else 0)
    while True:
        try:
            answer = ask(f"> [{default + 1}] ").strip()
        except EOFError:
            answer = ""
        if not answer:
            return options[default][0]
        if free and "/" in answer:
            return answer
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1][0]
        if free and answer == str(count):
            while True:
                try:
                    typed = ask("repo id: ").strip()
                except EOFError:
                    # Stdin is gone - a dropped SSH session, a closed console.
                    # Take the default, as the outer prompt does; looping here
                    # spun at 100% CPU with no server ever started.
                    return options[default][0]
                if typed:
                    return typed
        for key, _ in options:
            if answer.lower() == key.lower():
                return key
        out.write(f"  pick 1-{count}\n")
        out.flush()


def _index(options: list[tuple[str, str]], key: str | None, fallback: str) -> int:
    keys = [k for k, _ in options]
    if key in keys:
        return keys.index(key)
    return keys.index(fallback)


def _match(model_id: str) -> tuple[Checkpoint | None, str | None]:
    """The catalogue entry an id names, and the 4-bit format if it is a lite
    repo (lite-infer's renamed one included)."""
    for checkpoint in CHECKPOINTS:
        if model_id == checkpoint.repo:
            return checkpoint, None
        if (fmt := checkpoint.lite_format(model_id)) is not None:
            return checkpoint, fmt
    return None, None


def catalogue_entry(model_id: str) -> Checkpoint | None:
    """The entry `model_id` names, a renamed lite id included; exact ids only."""
    return _match(model_id)[0]


def written_id(model_id: str) -> str:
    """The id the app writes for `model_id`: a renamed lite-infer repository
    read as the old id of the same entry, every other id unchanged. The
    entry points (config's AURADREAM_MODEL_ID, a switch) pass ids through
    it, so a new name never reaches settings, metadata or keys."""
    checkpoint, fmt = _match(model_id)
    if checkpoint is None or fmt is None:
        return model_id
    return checkpoint.lite_repo(fmt) or model_id


def _card_format(env: Mapping[str, str]) -> str:
    """The menu's Nunchaku default for this card: int4 below compute
    capability 10.0, nvfp4 otherwise or when unknown. Asked only once
    Nunchaku is chosen, on Linux, so only that menu imports torch (a few
    seconds, before config and never diffusers); the server's own reads
    reuse the answer (`card_facts` keeps one per device)."""
    return default_format(card_facts.capability(env.get("AURADREAM_DEVICE", "cuda")))


def prompt(
    *,
    ask: Callable[[str], str] = input,
    out: TextIO | None = None,
    env: Mapping[str, str] | None = None,
    linux: bool | None = None,
) -> Choice:
    """Run the menu and return what was chosen. Ctrl-C exits with status 130."""
    stream = out or sys.stdout
    environment = os.environ if env is None else env
    linux = sys.platform == "linux" if linux is None else linux
    try:
        return _prompt(ask, stream, environment, linux)
    except KeyboardInterrupt:
        stream.write("\n")
        raise SystemExit(130) from None


def _prompt(ask: Callable[[str], str], out: TextIO, env: Mapping[str, str], linux: bool) -> Choice:
    current_model = env.get("AURADREAM_MODEL_ID", DEFAULT_MODEL_ID)
    current_checkpoint, current_fmt = _match(current_model)

    out.write(
        "AuraDream. Enter keeps the marked default. Omit --menu next "
        "time to choose settings in the browser.\n"
    )

    # Quantization first: it decides which family of repos the checkpoint list
    # shows. Nunchaku Lite's kernels ship for Linux only, so off Linux the
    # option is not offered rather than offered and refused at load.
    quants = [(k, note) for k, note in QUANTIZATIONS if linux or k != "nunchaku"]
    quant = _pick(
        "Quantization",
        quants,
        _index(quants, env.get("AURADREAM_QUANT"), DEFAULT_QUANT),
        ask=ask,
        out=out,
    )

    fmt = None
    if quant == "nunchaku":
        formats = list(FORMATS)
        fmt = _pick(
            "4-bit format",
            formats,
            _index(formats, current_fmt, _card_format(env)),
            ask=ask,
            out=out,
        )

    # The checkpoint list: official repos, or the lite-infer re-uploads for
    # nunchaku, where only the families with a published build appear.
    entries: list[tuple[str, str]] = []
    repos: dict[str, str] = {}
    for checkpoint in CHECKPOINTS:
        repo = checkpoint.lite_repo(fmt) if fmt else checkpoint.repo
        if repo is None:
            continue
        gate = "not gated" if fmt else checkpoint.gate
        # 19: the editor's "edit only, 28 steps", the longest summary.
        entries.append((checkpoint.name, f"{checkpoint.summary():<19}  {gate:<18}  {repo}"))
        repos[checkpoint.name] = repo
    default = 0
    if current_checkpoint and current_checkpoint.name in repos:
        default = [name for name, _ in entries].index(current_checkpoint.name)
    elif not fmt and current_model:
        # An id the catalogue does not know - one typed at the "another repo
        # id" prompt last time, a local directory, a community re-upload. It
        # gets a real row so that Enter keeps it, as the header promises;
        # without one three bare Enters silently started FLUX instead.
        name = "current AURADREAM_MODEL_ID"
        profile = defaults_for(current_model)
        summary = f"{profile['steps']} steps, CFG {profile['guidance_scale']:g}"
        entries.append((name, f"{summary:<19}  {'unrecognised id':<18}  {current_model}"))
        repos[name] = current_model
        default = len(entries) - 1
    answer = _pick(
        "Checkpoint",
        entries,
        default,
        ask=ask,
        out=out,
        free="another repo id",
    )
    model_id = repos.get(answer, answer)

    offloads = list(OFFLOADS)
    offload = _pick(
        "Offload",
        offloads,
        _index(offloads, env.get("AURADREAM_OFFLOAD"), DEFAULT_OFFLOAD),
        ask=ask,
        out=out,
    )

    choice = Choice(model_id=model_id, quantization=quant, offload=offload)
    out.write(
        f"\nStarting {model_id} with {quant} quantization, offload {offload}.\n"
        f"The same start without the menu:\n  {choice.command()}\n\n"
    )
    out.flush()
    return choice
