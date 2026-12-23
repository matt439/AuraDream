"""Shared stale temporary work-directory matching and best-effort cleanup."""
from __future__ import annotations

import logging
import re
import shutil
from collections.abc import Callable, Collection
from pathlib import Path


def is_work_dir(
    path: Path,
    target: Path,
    *,
    entry_ok: Callable[[str], bool],
    excluded: Collection[str] = (),
) -> bool:
    """True when ``path`` is one of ``target``'s ``tempfile`` sibling work dirs."""
    if not re.fullmatch(re.escape(target.name) + r"-[a-z0-9_]{8}", path.name):
        return False
    if path.name in excluded:
        return False
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        return False
    try:
        return all(entry_ok(entry.name) for entry in path.iterdir())
    except OSError:
        return False


def sweep_work_dirs(
    target: Path,
    *,
    is_work: Callable[[Path, Path], bool],
    label: str,
    logger: logging.Logger,
) -> None:
    """Best-effort removal of stale work directories left beside ``target``."""
    try:
        found = [path for path in target.parent.iterdir() if is_work(path, target)]
    except OSError:
        return
    for stale in found:
        shutil.rmtree(stale, ignore_errors=True)
        if stale.exists():
            logger.warning("could not remove an interrupted %s yet: %s", label, stale)
        else:
            logger.warning("removed an interrupted %s: %s", label, stale)
