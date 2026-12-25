"""Every un-fallback'd CSS var(--token) in web/style.css and web/styles/*.css is defined."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_DEF_RE = re.compile(r"(?<![\w-])(--[A-Za-z0-9_-]+)\s*:")
_VAR_RE = re.compile(r"\bvar\(\s*(--[A-Za-z0-9_-]+)\s*([,)])")
_JS_SET_PROP_RE = re.compile(r"""\.setProperty\(\s*['"](--[A-Za-z0-9_-]+)['"]""")


def _strip_comments(css: str) -> str:
    # Keep newlines so reported line numbers match the original stylesheet.
    return _COMMENT_RE.sub(lambda match: "\n" * match.group(0).count("\n"), css)


def _css_files() -> list[Path]:
    return [ROOT / "web" / "style.css", *sorted((ROOT / "web" / "styles").glob("*.css"))]


def _defined_tokens(css_files: list[Path], js_files: list[Path]) -> set[str]:
    defined: set[str] = set()
    for path in css_files:
        text = _strip_comments(path.read_text(encoding="utf-8"))
        defined.update(_DEF_RE.findall(text))
    for path in js_files:
        text = path.read_text(encoding="utf-8")
        defined.update(_JS_SET_PROP_RE.findall(text))
    return defined


def _missing_unfallback_vars(css_files: list[Path], defined: set[str], root: Path = ROOT) -> list[str]:
    missing: list[str] = []
    for path in css_files:
        text = _strip_comments(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        for match in _VAR_RE.finditer(text):
            name, delim = match.group(1), match.group(2)
            if delim == ")" and name not in defined:
                line = text.count("\n", 0, match.start()) + 1
                missing.append(f"{rel}:{line} var({name}) has no definition or fallback")
    return missing


def test_every_unfallback_css_token_is_defined():
    css_files = _css_files()
    assert len(css_files) > 1, "expected web/style.css and web/styles/*.css"
    js_files = sorted((ROOT / "web" / "scripts").glob("*.js"))
    assert js_files, "expected web/scripts/*.js"

    defined = _defined_tokens(css_files, js_files)
    assert defined, "expected CSS custom property definitions"
    missing = _missing_unfallback_vars(css_files, defined)
    assert not missing, "Undefined CSS custom properties without fallback:\n  " + "\n  ".join(missing)


def test_css_token_scanner_rules(tmp_path):
    css = tmp_path / "sample.css"
    css.write_text(
        ":root { --ok: 1px; /* --commented: 2px; */ }\n"
        ".a { color: var(--ok); border: var(--maybe, 0); }\n"
        ".b { width: var(--maybe, var(--nested-missing)); }\n"
        ".c { height: var(--js-set); }\n"
        ".d { margin: var(--commented); }\n"
        ".e { /* padding: var(--ignored); */ }\n",
        encoding="utf-8",
    )
    js = tmp_path / "sample.js"
    js.write_text("el.style.setProperty('--js-set', '4px');\n", encoding="utf-8")

    defined = _defined_tokens([css], [js])
    assert defined == {"--ok", "--js-set"}
    missing = _missing_unfallback_vars([css], defined, root=tmp_path)
    assert missing == [
        "sample.css:3 var(--nested-missing) has no definition or fallback",
        "sample.css:5 var(--commented) has no definition or fallback",
    ]
