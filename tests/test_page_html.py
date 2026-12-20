"""Tests for server-side HTML partial assembly (`backend/page_html.py`)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main, page_html

WEB = Path(__file__).resolve().parent.parent / "web"


def test_assembled_index_has_no_unresolved_includes_and_matches_root_route():
    assembled = page_html.render_index_bytes(WEB)
    assert b"@include " not in assembled
    assert b'id="ui-icons"' in assembled
    assert b'id="lightbox"' in assembled
    assert b'id="edit-dialog"' in assembled
    assert b'id="bundles-dialog"' in assembled
    assert b'id="shortcuts-dialog"' in assembled

    client = TestClient(main.app, base_url="http://127.0.0.1")
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.content == assembled


def test_render_index_rejects_path_traversal(tmp_path):
    partials = tmp_path / "partials"
    partials.mkdir()
    (tmp_path / "secret.html").write_text("SECRET", encoding="utf-8")
    (tmp_path / "index.html").write_text("<!-- @include partials/../secret.html -->\n", encoding="utf-8")
    with pytest.raises(ValueError, match="escapes partials directory"):
        page_html.render_index_bytes(tmp_path)


def test_render_index_rejects_missing_partial(tmp_path):
    (tmp_path / "partials").mkdir()
    (tmp_path / "index.html").write_text("<!-- @include partials/missing.html -->\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="missing.html"):
        page_html.render_index_bytes(tmp_path)


def test_render_index_invalidates_cache_when_partial_changes(tmp_path):
    partials = tmp_path / "partials"
    partials.mkdir()
    frag = partials / "box.html"
    frag.write_text("<div>v1</div>\n", encoding="utf-8", newline="\n")
    (tmp_path / "index.html").write_text("<!-- @include partials/box.html -->\n", encoding="utf-8", newline="\n")
    assert page_html.render_index(tmp_path) == "<div>v1</div>\n"

    frag.write_text("<div>version-two</div>\n", encoding="utf-8", newline="\n")
    st = frag.stat()
    os.utime(frag, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert page_html.render_index(tmp_path) == "<div>version-two</div>\n"
