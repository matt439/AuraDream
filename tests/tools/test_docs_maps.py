"""The module maps against the files they map.

`docs/rules.md`'s Layout is the full map, and `CLAUDE.md` only imports
`AGENTS.md` (its first line is `@AGENTS.md`); the maps drifted by hand before
(`backend/metadata.py` was in neither), so they are held here rather than by
review. So is `AGENTS.md`'s smoke/port table: a smoke run against the port its row names
finds the fake that row says to start. And the fake server's knobs and flags:
`AGENTS.md` once lacked `/api/fake/model`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _layout() -> str:
    text = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    return text[text.index("## Layout"):text.index("## Rules")]


def _smoke_table() -> dict[str, list[int]]:
    """Each smoke the port table names (`-rewrite` is `smoke-rewrite`) and
    the ports of the rows naming it."""
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    table: dict[str, list[int]] = {}
    for port, smokes in re.findall(r"^\| (\d{4}) \|[^|\n]*\|([^|\n]*)\|$", text, re.M):
        for name in re.findall(r"`([^`]+)`", smokes):
            stem = name.removesuffix(".json")
            stem = "smoke" + stem if stem.startswith("-") else stem
            table.setdefault(stem, []).append(int(port))
    return table


def _first_navigate_port(path: Path) -> int | None:
    for step in json.loads(path.read_text(encoding="utf-8")):
        if isinstance(step, dict) and "navigate" in step:
            found = re.match(r"https?://127\.0\.0\.1:(\d+)/", step["navigate"])
            return int(found.group(1)) if found else None
    return None


def test_claude_imports_agents():
    first = (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()[:1]
    assert first == ["@AGENTS.md"]


def test_every_backend_module_and_page_script_is_in_the_layout():
    layout = _layout()
    page_section = layout[layout.index("### The page"):layout.index("### Tools, tests")]
    assert "`web/scripts/`" in page_section
    missing: list[str] = []
    for p in sorted((ROOT / "backend").rglob("*.py")):
        if p.name == "__init__.py":
            continue
        rel = p.relative_to(ROOT / "backend").as_posix()
        if not re.search(rf"(?<![\w/.-])(?:backend/)?{re.escape(rel)}(?![\w/.-])", layout):
            missing.append(p.relative_to(ROOT).as_posix())
    for p in sorted((ROOT / "web").rglob("*.js")):
        if p.parent == ROOT / "web" / "scripts":
            if f"`{p.name}`" not in page_section and f"web/scripts/{p.name}" not in page_section:
                missing.append(p.relative_to(ROOT).as_posix())
        elif p.relative_to(ROOT).as_posix() not in layout:
            missing.append(p.relative_to(ROOT).as_posix())
    for p in sorted((ROOT / "tools").rglob("*.py")):
        if p.name == "__init__.py":
            continue
        rel = p.relative_to(ROOT / "tools").as_posix()
        if not re.search(rf"(?<![\w/.-])(?:tools/)?{re.escape(rel)}(?![\w/.-])", layout):
            missing.append(p.relative_to(ROOT).as_posix())
    assert missing == []


def test_explicit_repo_paths_in_agents_and_rules_exist():
    pattern = re.compile(
        r"(?<![\w/.-])((?:backend|web|tests|tools)/[A-Za-z0-9_./-]+"
        r"\.(?:py|js|mjs|css|html|json|patch|sh|ps1|cmd))(?![\w/.-])"
    )
    missing: list[str] = []
    for doc in ("AGENTS.md", "docs/rules.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in pattern.finditer(line):
                ref = match.group(1)
                if not (ROOT / ref).is_file():
                    missing.append(f"{doc}:{lineno}: {ref}")
    assert missing == []


def test_every_stylesheet_is_in_the_layout_in_link_order():
    layout = _layout()
    links = re.findall(
        r'<link rel="stylesheet" href="/static/styles/([^"]+)">',
        (ROOT / "web" / "index.html").read_text(encoding="utf-8"),
    )
    on_disk = sorted(p.name for p in (ROOT / "web" / "styles").glob("*.css"))
    assert sorted(links) == on_disk
    # The Layout's list of what each sheet holds runs in the link order.
    listing = layout[layout.index("explicit link order"):]
    assert [name for name in on_disk if f"`{name}`" not in listing] == []
    assert sorted(links, key=lambda name: listing.index(f"`{name}`")) == links


def test_every_web_partial_is_included_and_in_the_layout():
    layout = _layout()
    page_section = layout[layout.index("### The page"):layout.index("### Tools, tests")]
    includes = re.findall(
        r'<!--\s*@include\s+partials/([^ ]+)\s*-->',
        (ROOT / "web" / "index.html").read_text(encoding="utf-8"),
    )
    on_disk = sorted(p.name for p in (ROOT / "web" / "partials").glob("*.html"))
    assert sorted(includes) == on_disk
    assert [name for name in on_disk if f"`{name}`" not in page_section and f"web/partials/{name}" not in page_section] == []


def test_the_layout_counts_the_page_scripts():
    scripts = re.findall(
        r'<script src="/static/[^"]+\.js"></script>',
        (ROOT / "web" / "index.html").read_text(encoding="utf-8"),
    )
    assert f"`index.html` loads {len(scripts)} classic" in _layout()


def test_agents_layout_points_at_every_part_of_the_full_map():
    # AGENTS.md's Layout is one line per area (DEV#63); the files are mapped
    # only in rules.md's. Each part of that map keeps a line pointing at it,
    # and the short Layout does not grow back into a second map.
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    short = text[text.index("## Layout\n"):text.index("## Rules that break")]
    parts = re.findall(r"^### (.+)$", _layout(), re.M)
    slugs = [re.sub(r"[^\w\- ]", "", p.lower()).replace(" ", "-") for p in parts]
    assert slugs and [s for s in slugs if f"docs/rules.md#{s})" not in short] == []
    bullets = [line for line in short.splitlines() if line.startswith("- ")]
    assert len(bullets) <= len(parts) + 2
    assert len(short.splitlines()) <= len(bullets) + 8
    # Lines alone would let the map return as long single-line bullets: cap
    # the section's size too (about 1.9 KB when it was cut).
    assert len(short) <= 2500


def test_every_smoke_is_in_the_port_table_on_its_port():
    table = _smoke_table()
    smokes = {p.stem: p for p in (ROOT / "tools" / "smokes").glob("smoke*.json")}
    assert sorted(set(table) - set(smokes)) == []
    assert sorted(set(smokes) - set(table)) == []
    wrong = {
        stem: (table[stem], _first_navigate_port(path))
        for stem, path in smokes.items()
        if table[stem] != [_first_navigate_port(path)]
    }
    assert wrong == {}


def test_every_smoke_is_described_under_tests():
    rules = (ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    tests = rules[rules.index("## Tests"):]
    missing = [p.name for p in (ROOT / "tools" / "smokes").glob("smoke*.json") if p.name not in tests]
    assert missing == []


def _fake_routes_and_flags() -> tuple[list[str], list[str]]:
    """The fake server's `/api/fake/...` routes and command-line flags, read
    from its source as text: importing it would import the app."""
    text = (ROOT / "tools" / "fake_server.py").read_text(encoding="utf-8")
    routes = re.findall(r'@app_main\.app\.post\("(/api/fake/[\w-]+)"', text)
    flags = re.findall(r'add_argument\(\s*"(--[\w-]+)"', text)
    return routes, flags


def test_every_fake_route_and_flag_is_in_agents_and_rules():
    routes, flags = _fake_routes_and_flags()
    # A renamed decorator or parser call must not pass by finding nothing.
    assert routes and flags
    missing = [
        f"{name} missing from {doc}"
        for doc in ("AGENTS.md", "docs/rules.md")
        for text in [(ROOT / doc).read_text(encoding="utf-8")]
        for name in (*routes, *flags)
        if not re.search(rf"(?<![\w/-]){re.escape(name)}(?![\w/-])", text)
    ]
    assert missing == []


def test_no_retired_flat_module_references_in_agents_and_rules():
    retired = (
        "backup_settings", "backup_retention", "backup_receipts",
        "api_presets", "api_snippets", "api_bundles", "api_prompt",
        "api_rerender", "api_png", "api_swap", "api_refine_batch", "api_more_seeds",
        "schemas_generate", "schemas_prompt",
        "bundle_images", "bundle_recovery", "bundle_archive", "bundle_crypto",
        "bundle_leases", "bundle_delete", "bundle_common",
    )
    allowed = {"api_helpers", "backup_credential"}
    pattern = re.compile(
        r"(?<![\w/-])(" + "|".join(sorted(retired, key=len, reverse=True)) + r")(\.py|\.[A-Za-z_]\w*)?(?![\w/-])"
    )
    stale: list[str] = []
    for doc in ("AGENTS.md", "docs/rules.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            for match in pattern.finditer(line):
                stem = match.group(1)
                if stem in allowed:
                    continue
                stale.append(f"{doc}:{lineno}: {match.group(0)}")
    assert stale == []
