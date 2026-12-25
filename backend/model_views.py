"""Read-only model view helpers and Hub load-refusal classification for
`backend/main.py`.

Globals that tests rebind on `backend.main` (`backend`, `settings`,
`defaults_for`, `log`) are read from `backend.main` at call time.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import gallery_lock, gallery_reports, hub_access, loras
from .instruction_edit import INSTRUCTION_EDIT_UNAVAILABLE
from .schemas import ExpanderDownload, ExpanderStatus


def _main():
    from . import main

    return main


# huggingface_hub's errors a load can end in, by class name: the user can do
# something about each, and their own text is a status line, a request id and
# a URL to a JSON file rather than to the page with the Agree button. A bare
# 401/403 is read by status instead, as "denied" (`_hub_failure`).
_HUB_FAILURES = (
    "GatedRepoError", "RepositoryNotFoundError", "OfflineModeIsEnabled", "LocalEntryNotFoundError",
)


def _hub_failure(exc: BaseException) -> str | None:
    """The first of `_HUB_FAILURES` this exception is, or was raised from or
    during - a loader re-raising the Hub's error as an OSError of its own still
    has the gate behind it. By class name over each one's MRO, as
    prompt_encoding._reason reads a tokenizer's: GatedRepoError is a
    RepositoryNotFoundError, and the narrower name wins.

    Except that OfflineModeIsEnabled wins wherever it is in the chain:
    huggingface_hub raises LocalEntryNotFoundError ("cannot be reached")
    *from* it when HF_HUB_OFFLINE is set, and the outer one sent the user to
    a network that was up rather than to the variable.

    A bare HfHubHTTPError answering 401 or 403 - a token that is invalid,
    expired or lacks the permission - is "denied", as `hub_access` reads a
    switch's answer."""
    seen: set[int] = set()
    found: list[str] = []
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        kind = next((k.__name__ for k in type(current).__mro__ if k.__name__ in _HUB_FAILURES), None)
        if kind is None and hub_access.refused_kind(current) == "denied":
            kind = "denied"
        if kind is not None:
            found.append(kind)
        current = current.__cause__ or current.__context__
    if "OfflineModeIsEnabled" in found:
        return "OfflineModeIsEnabled"
    return found[0] if found else None



def _expander_status() -> ExpanderStatus | None:
    """Expand before it is pressed: whether the expander is loaded, and what
    a first use downloads - the backend's expander before the expansion,
    then, for ERNIE's, the translator after it - for the page to say so,
    each at its own step, and why it is held where it is. A few file
    checks, as the critic's `describe()` is."""
    state = _main().backend.prompt_expander_status() if _main().backend.prompt_expansion_supported() else None
    if state is None:
        return None
    fetch = [
        ExpanderDownload(name=name, bytes=size, step="expand") for name, size in state.get("fetch", [])
    ]
    translates = bool(state.get("translate", True))
    if translates and not _main().prompt_translator.cached():
        fetch.append(
            ExpanderDownload(name="the opus-mt-zh-en translator", bytes=_main().TRANSLATOR_BYTES, step="translate")
        )
    return ExpanderStatus(
        name=str(state.get("name") or "ERNIE's prompt rewriter"),
        translates=translates,
        loaded=bool(state.get("loaded")),
        fetch=fetch,
        fetch_bytes=sum(item.bytes for item in fetch),
        held=_main().backend.prompt_expansion_refusal(),
    )


def _merged_defaults(info: dict[str, Any]) -> dict[str, Any]:
    """The checkpoint's profile, with what a loaded pipeline actually exposes
    replacing each guess.

    The profile answers from the id alone, which is all there is before a load;
    every capability it guesses at is settled by the pipeline's parameter list
    once there is one. `lora_supported` is the exception in both directions: no
    profile guesses it, and the backend can answer it cold, because what decides
    it is peft and the quantization mode rather than the checkpoint.
    """
    # The backend's own edit answer words the profile's holds from the start
    # (`defaults_for`'s `edit_reason`), and replaces them below as before.
    defaults = _main().defaults_for(
        info["model_id"], edit_reason=info.get("instruction_edit_reason", INSTRUCTION_EDIT_UNAVAILABLE),
    )
    for key in (
        "cfg_threshold",
        "mu_supported",
        "negative_prompt_supported",
        "true_cfg_supported",
        "reference_supported",
        "refine_supported",
        "inpaint_supported",
        "instruction_edit_supported",
    ):
        if info.get(key) is not None:
            defaults[key] = info[key]
    # The backend's own answer replaces the profile's held reason (None
    # where an edit can queue), as its `instruction_edit_supported` does.
    if "instruction_edit_reason" in info:
        defaults["instruction_edit_reason"] = info["instruction_edit_reason"]
    defaults["refine_reason"] = info.get("refine_reason")
    # And Generate's hold on an edit-only checkpoint, which names that gate.
    if defaults.get("text_to_image_supported") is False and isinstance(info.get("text_to_image_reason"), str):
        defaults["text_to_image_reason"] = info["text_to_image_reason"]
    defaults["lora_supported"] = bool(info.get("lora_supported"))
    # Whether `refine_supported` is final: the loaded pipeline's class has
    # answered, or the profile's pipeline is one diffusers has no sibling for.
    # The Refine dialog's "a load answers for certain" is for the rest.
    defaults["refine_settled"] = (
        bool(defaults.get("refine_settled")) or info.get("refine_supported") is not None
    )
    # The same for an inpaint, whose False is final before a load anyway
    # (`model_defaults.inpaint_settled`).
    defaults["inpaint_settled"] = (
        bool(defaults.get("inpaint_settled")) or info.get("inpaint_supported") is not None
    )
    # Where the Strength box starts: the loaded backend's answer (a profile's
    # own measured start, else the inpaint class's library default), and
    # before a load the profile's own start where it has one
    # (`model_defaults.inpaint_start`, known from the id alone) - or None.
    loaded = info.get("inpaint_strength")
    defaults["inpaint_strength"] = (
        (loaded if loaded is not None else defaults.get("inpaint_start"))
        if defaults["inpaint_supported"] else None
    )
    if not defaults["inpaint_supported"]:
        defaults["inpaint_start"] = None
    # Whose the strength is: the profile's own, or the general default filled
    # in below for an unprofiled pipeline that has a pass. The Refine dialog
    # names it as the checkpoint's own only where it is.
    defaults["refine_strength_profiled"] = defaults.get("refine_strength") is not None
    if defaults["refine_supported"] and defaults.get("refine_strength") is None:
        from .refine import DEFAULT_STRENGTH

        defaults["refine_strength"] = DEFAULT_STRENGTH
    return defaults


def _listed_loras() -> list[dict[str, Any]]:
    """The directory, each adapter carrying why it does not fit, if it does not.

    A `detail` is what the page hides an entry on and shows in the tooltip;
    its absence means the adapter fits or nothing here could tell. Skipped
    where no adapter can be applied at all - the reason is the listing's.
    """
    found = loras.available()
    if _main().backend.lora_supported():
        for entry in found:
            entry["detail"] = _main().backend.lora_mismatch(entry["name"])
    return found



def _disk_free_mb() -> int | None:
    """Free space where the images land. One syscall; None if the directory is gone."""
    import shutil

    try:
        return shutil.disk_usage(_main().settings.outputs_dir).free // (1024 * 1024)
    except OSError:
        return None



def _gallery_timing(quantization: str) -> dict[str, Any]:
    """`gallery_reports.gallery_timing`, or nothing while the gallery is
    busy or unreadable: the picker's catalogue waits no longer than
    `gallery_reports.TIMING_WAIT` on, and never fails for, a line it can
    leave out."""
    try:
        return gallery_reports.gallery_timing(quantization)
    except (gallery_lock.GalleryBusy, sqlite3.Error, OSError):
        _main().log.warning("gallery timing for the model picker not read", exc_info=True)
        return {}

