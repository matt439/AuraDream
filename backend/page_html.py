"""Server-side HTML partial assembly for `web/index.html`.

Keeps `web/index.html` small and modular without introducing a frontend build
step or delaying DOM availability before `state.js` runs: whole-line
`<!-- @include partials/<name>.html -->` directives are expanded in memory and
cached against `(index, *partials)` mtime/size tuples.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

_INCLUDE_RE = re.compile(rb"^<!-- @include (partials/[A-Za-z0-9._/-]+\.html) -->\r?(?:\n|\Z)", re.MULTILINE)

_cache_lock = threading.Lock()
_cache: dict[Path, tuple[tuple[tuple[Path, int, int], ...], bytes]] = {}


def _resolve_partial(partials_root: Path, rel: str) -> Path:
    target = (partials_root.parent / rel).resolve()
    try:
        target.relative_to(partials_root)
    except ValueError as exc:
        raise ValueError(f"HTML partial path escapes partials directory: {rel}") from exc
    if not target.is_file():
        raise FileNotFoundError(f"HTML partial not found: {rel}")
    return target


def _assemble(index_path: Path, partials_root: Path) -> tuple[tuple[tuple[Path, int, int], ...], bytes]:
    raw = index_path.read_bytes()
    stat = index_path.stat()
    fingerprint: list[tuple[Path, int, int]] = [(index_path, stat.st_mtime_ns, stat.st_size)]

    def _replace(match: re.Match[bytes]) -> bytes:
        rel = match.group(1).decode("utf-8")
        partial = _resolve_partial(partials_root, rel)
        pstat = partial.stat()
        fingerprint.append((partial, pstat.st_mtime_ns, pstat.st_size))
        return partial.read_bytes()

    assembled = _INCLUDE_RE.sub(_replace, raw)
    return tuple(fingerprint), assembled


def render_index_bytes(web_dir: Path) -> bytes:
    """Return the assembled UTF-8 bytes of `web_dir / 'index.html'`."""
    index_path = (web_dir / "index.html").resolve()
    partials_root = (web_dir / "partials").resolve()
    with _cache_lock:
        cached = _cache.get(index_path)
        if cached is not None:
            fingerprint, body = cached
            try:
                if all(
                    (p.stat().st_mtime_ns, p.stat().st_size) == (mtime_ns, size)
                    for p, mtime_ns, size in fingerprint
                ):
                    return body
            except OSError:
                pass
        fingerprint, body = _assemble(index_path, partials_root)
        _cache[index_path] = (fingerprint, body)
        return body


def render_index(web_dir: Path) -> str:
    """Return the assembled UTF-8 text of `web_dir / 'index.html'`."""
    return render_index_bytes(web_dir).decode("utf-8")
