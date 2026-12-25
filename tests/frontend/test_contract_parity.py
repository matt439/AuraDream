"""Cross-layer Python/JS contract parity and single-source capability prose."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, get_args, get_origin

from fastapi.routing import APIRoute

from backend import (
    controlnet_contract,
    mask_crop,
    model_defaults,
    outpaint,
    passcode,
    refusal_codes,
)
from backend.bundles import crypto as bundle_crypto
from backend.schemas import (
    assistant as schemas_assistant,
    preset_portability,
    prompt as schemas_prompt,
    rerun as schemas_rerun,
    snippet_portability,
)
from backend.spatial_conditioning import PromptRegion, RegionalPrompts

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "web" / "scripts"


def _read(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8")


def _js_const(source: str, name: str) -> str:
    match = re.search(rf"\bconst {re.escape(name)} = ([^;]+);", source)
    assert match is not None, f"missing JS constant {name}"
    return match.group(1).strip()


def _field_meta(model, field_name: str, attr: str):
    for meta in model.model_fields[field_name].metadata:
        if hasattr(meta, attr):
            return getattr(meta, attr)
    raise AssertionError(f"{model.__name__}.{field_name} missing metadata {attr}")


def test_bundle_header_contract_parity():
    src = _read("bundles.js")
    assert _js_const(src, "BUNDLE_MAGIC") == repr(bundle_crypto.MAGIC.decode("ascii"))
    assert int(_js_const(src, "BUNDLE_HEADER_BYTES")) == bundle_crypto.HEADER_SIZE == 56


def test_controlnet_and_regional_prompts_contract_parity():
    cn = _read("controlnet.js")
    rp = _read("regional-prompts.js")
    w, h = controlnet_contract.SIZE
    assert f"=== {w}" in cn and f"=== {h}" in cn
    assert f"steps !== {controlnet_contract.STEPS}" in cn
    assert f"cfg !== {int(controlnet_contract.CFG)}" in cn
    assert "els.steps.value.trim() === '' ? lastDefaults?.steps" in cn
    assert "els.cfg.value.trim() === '' ? lastDefaults?.guidance_scale" in cn
    strength_ge = _field_meta(_strength_holder(), "strength", "ge")
    strength_le = _field_meta(_strength_holder(), "strength", "le")
    assert f"from {strength_ge} to {int(strength_le)}" in cn

    assert f"!== {w}" in rp and f"!== {h}" in rp
    assert f"steps !== {controlnet_contract.STEPS}" in rp
    assert f"cfg !== {int(controlnet_contract.CFG)}" in rp
    max_regions = _field_meta(RegionalPrompts, "regions", "max_length")
    assert max_regions == 3
    prompt_max = _field_meta(PromptRegion, "prompt", "max_length")
    assert f"length > {prompt_max}" in rp
    assert "right - left >= 5 && bottom - top >= 5" in rp


def _strength_holder():
    from pydantic import BaseModel

    class _Holder(BaseModel):
        strength: controlnet_contract.ControlStrength

    return _Holder


def test_mask_crop_and_outpaint_contract_parity():
    rules = _read("refine-rules.js")
    assert _js_const(rules, "MASK_CROP_RULE") == repr(mask_crop.RULE)
    assert int(_js_const(rules, "MASK_CROP_PAD")) == mask_crop.PAD
    assert int(_js_const(rules, "MASK_CROP_TIER")) == mask_crop.TIER

    op = _read("outpaint.js")
    assert int(_js_const(op, "OUTPAINT_GRID")) == outpaint.GRID
    assert int(_js_const(op, "OUTPAINT_BAND_GRID")) == outpaint.BAND_GRID


def test_prompt_and_swap_limits_contract_parity():
    tags = _read("tags.js")
    assert int(_js_const(tags, "TAG_LOOKUP_CAP")) == _field_meta(
        schemas_prompt.TagValidationRequest, "tags", "max_length"
    )

    swap = _read("tag-swap.js")
    assert int(_js_const(swap, "SWAP_MAX_ROWS")) == _field_meta(
        schemas_rerun.SwapTagsRequest, "swaps", "max_length"
    )
    assert int(_js_const(swap, "SWAP_MAX_TEXT")) == _field_meta(
        schemas_rerun.TagSwap, "find", "max_length"
    )
    assert int(_js_const(swap, "SWAP_MAX_TEXT")) == _field_meta(
        schemas_rerun.TagSwap, "replace", "max_length"
    )

    pa = _read("prompt-assistant.js")
    assert int(_js_const(pa, "ASSISTANT_INPUT_LIMIT")) == schemas_assistant.INPUT_MAX_CHARS
    assert int(_js_const(pa, "ASSISTANT_HISTORY_LIMIT")) == _field_meta(
        schemas_assistant.PromptAssistantRequest, "history", "max_length"
    )
    instr_max = _field_meta(schemas_assistant.PromptAssistantRequest, "instruction", "max_length")
    prompt_max = _field_meta(schemas_assistant.PromptAssistantRequest, "prompt", "max_length")
    assert f"> {instr_max}" in pa
    assert f"> {prompt_max}" in pa


def test_portability_limits_contract_parity():
    setups = _read("setup-import.js")
    assert _js_const(setups, "SETUP_FILE_LIMIT") == "8 * 1024 * 1024"
    assert preset_portability.MAX_PORTABLE_BYTES == 8 * 1024 * 1024
    assert _js_const(setups, "SETUP_EXPORT_NAME") == repr(preset_portability.PORTABLE_FILENAME)

    snippets = _read("snippet-import.js")
    assert _js_const(snippets, "SNIPPET_FILE_LIMIT") == "8 * 1024 * 1024"
    assert snippet_portability.MAX_PORTABLE_BYTES == 8 * 1024 * 1024


def test_capability_prose_is_served_from_model_defaults():
    defaults = model_defaults.defaults_for("cagliostrolab/animagine-xl-4.0")
    assert defaults["inpaint_families"] == model_defaults.INPAINT_FAMILIES_SENTENCE
    assert defaults["refine_unavailable"] == model_defaults.REFINE_UNAVAILABLE_SENTENCE
    assert defaults["reference_unavailable"] == model_defaults.REFERENCES_UNAVAILABLE_SENTENCE

    refine_rules = _read("refine-rules.js")
    gallery = _read("gallery.js")
    assert "FLUX.1, SDXL" not in refine_rules
    assert "FLUX.1, SDXL" not in gallery
    assert "FLUX.2 [klein]" not in gallery
    assert "lastDefaults?.inpaint_families" in refine_rules
    assert "lastDefaults?.refine_unavailable" in gallery
    assert "lastDefaults?.reference_unavailable" in gallery


def _strip_js_comments(source: str) -> str:
    """Drop // and /* */ comments while preserving quoted and template strings."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            while i < n and source[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and source[i + 1] == "*":
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
        elif ch in ("'", '"', "`"):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                if source[i] == "\\" and i + 1 < n:
                    out.append(source[i : i + 2])
                    i += 2
                elif quote == "`" and source[i : i + 2] == "${":
                    out.append("${")
                    i += 2
                    depth = 1
                    while i < n and depth > 0:
                        inner = source[i]
                        if inner in ("'", '"', "`"):
                            q_inner = inner
                            out.append(inner)
                            i += 1
                            while i < n:
                                if source[i] == "\\" and i + 1 < n:
                                    out.append(source[i : i + 2])
                                    i += 2
                                elif source[i] == q_inner:
                                    out.append(q_inner)
                                    i += 1
                                    break
                                else:
                                    out.append(source[i])
                                    i += 1
                        elif inner == "{":
                            depth += 1
                            out.append(inner)
                            i += 1
                        elif inner == "}":
                            depth -= 1
                            out.append(inner)
                            i += 1
                        else:
                            out.append(inner)
                            i += 1
                elif source[i] == quote:
                    out.append(quote)
                    i += 1
                    break
                else:
                    out.append(source[i])
                    i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _read_js_literal(source: str, start: int) -> tuple[str, int]:
    """Read a JS single-, double- or backtick-quoted literal starting at `start`."""
    quote = source[start]
    i = start + 1
    n = len(source)
    while i < n:
        if source[i] == "\\" and i + 1 < n:
            i += 2
        elif quote == "`" and source[i : i + 2] == "${":
            i += 2
            depth = 1
            while i < n and depth > 0:
                if source[i] == "{":
                    depth += 1
                elif source[i] == "}":
                    depth -= 1
                i += 1
        elif source[i] == quote:
            return source[start + 1 : i], i + 1
        else:
            i += 1
    return source[start + 1 : n], n


def _normalize_api_route(raw: str) -> str:
    """Strip query strings and replace template `${expr}` segments with `{param}`."""
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        if raw[i] == "?":
            break
        if raw[i : i + 2] == "${":
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if raw[j] == "{":
                    depth += 1
                elif raw[j] == "}":
                    depth -= 1
                j += 1
            expr = raw[i + 2 : j - 1]
            # Optional query suffixes such as `${days ? `?older_than_days=${days}` : ''}`.
            if any(marker in expr for marker in ("'?", '"?', "`?")):
                break
            out.append("{param}")
            i = j
        else:
            out.append(raw[i])
            i += 1
    return "".join(out).rstrip("/") if "".join(out) != "/api/" else "/api/"


def _collect_backend_routes() -> dict[str, set[str]]:
    """Map every FastAPI route path (including included routers and passcode routes) to methods."""
    from backend import main as backend_main

    routes: dict[str, set[str]] = {}

    def walk(entries: list[Any], prefix: str = "") -> None:
        for route in entries:
            if isinstance(route, APIRoute):
                path = prefix + route.path
                methods = routes.setdefault(path, set())
                methods.update(m for m in route.methods if m != "HEAD")
            elif type(route).__name__ == "_IncludedRouter":
                ctx = route.include_context
                sub_prefix = prefix + getattr(ctx, "prefix", "")
                walk(route.original_router.routes, sub_prefix)

    walk(backend_main.app.routes)
    # Handled directly by PasscodeMiddleware rather than FastAPI's route table.
    routes.setdefault(passcode.SIGN_IN_PATH, set()).add("POST")
    routes.setdefault(passcode.SIGN_OUT_PATH, set()).add("POST")
    return routes


def _route_regex(path: str) -> re.Pattern[str]:
    pattern = re.escape(path).replace(r"\{", "{").replace(r"\}", "}")
    pattern = re.sub(r"\{[^}]+\}", r"[^/]+", pattern)
    return re.compile(f"^{pattern}$")


def _js_scripts_clean() -> list[tuple[str, str]]:
    return [
        (path.name, _strip_js_comments(path.read_text(encoding="utf-8")))
        for path in sorted(SCRIPTS.glob("*.js"))
    ]


def _js_path_constants(scripts: list[tuple[str, str]]) -> dict[str, str]:
    """Resolve simple `const FOO_PATH = '/api/...'` and `FOO_PATH + '/suffix'` constants."""
    constants: dict[str, str] = {}
    literal_re = re.compile(r"\bconst\s+([A-Z][A-Z0-9_]*_PATH)\s*=\s*(['\"])(/api/[^'\"]+)\2")
    concat_re = re.compile(r"\bconst\s+([A-Z][A-Z0-9_]*_PATH)\s*=\s*([A-Z][A-Z0-9_]*_PATH)\s*\+\s*(['\"])(/[^'\"]+)\3")
    for _, src in scripts:
        for name, _, val in literal_re.findall(src):
            constants[name] = val
    for _ in range(3):
        changed = False
        for _, src in scripts:
            for name, base, _, suffix in concat_re.findall(src):
                if base in constants and name not in constants:
                    constants[name] = constants[base] + suffix
                    changed = True
        if not changed:
            break
    return constants


def _extract_js_api_refs(scripts: list[tuple[str, str]]) -> list[tuple[str, int, str]]:
    """Return `(filename, lineno, normalized_path)` for every `/api/...` reference in JS code."""
    constants = _js_path_constants(scripts)
    refs: list[tuple[str, int, str]] = []
    # Match constant-based concatenations such as `BUNDLE_BROWSE_PATH + '/images'`.
    const_concat_re = re.compile(
        r"\b(" + "|".join(re.escape(k) for k in sorted(constants, key=len, reverse=True)) + r")"
        r"(?:\s*\+\s*(['\"])(/[^'\"]+)\2(\s*\+\s*[^,);\n]+)?)?",
    ) if constants else None
    ternary_suffix_re = re.compile(r"^\s*\+\s*\([^?]+\?\s*(['\"])(/[^'\"]+)\1\s*:\s*(['\"])([^'\"]*)\3\s*\)")

    for name, src in scripts:
        if const_concat_re is not None:
            for match in const_concat_re.finditer(src):
                lineno = src.count("\n", 0, match.start()) + 1
                base = constants[match.group(1)]
                suffix = match.group(3) or ""
                extra = match.group(4) or ""
                if suffix.endswith("/") and extra:
                    suffix += "{param}"
                refs.append((name, lineno, _normalize_api_route(base + suffix)))

        i = 0
        n = len(src)
        while i < n:
            if src[i] in ("'", '"', "`"):
                start = i
                raw, end = _read_js_literal(src, i)
                i = end
                if not raw.startswith("/api/") or raw == "/api/" or raw.startswith("/api/fake/"):
                    continue
                lineno = src.count("\n", 0, start) + 1
                tail = src[end : end + 80]
                ternary = ternary_suffix_re.match(tail)
                if ternary:
                    refs.append((name, lineno, _normalize_api_route(raw + ternary.group(2))))
                    refs.append((name, lineno, _normalize_api_route(raw + ternary.group(4))))
                else:
                    refs.append((name, lineno, _normalize_api_route(raw)))
            else:
                i += 1
    return refs


def _extract_js_api_methods(scripts: list[tuple[str, str]]) -> list[tuple[str, int, str, str]]:
    """Return `(filename, lineno, method, normalized_path)` for direct calls with explicit methods."""
    calls: list[tuple[str, int, str, str]] = []
    call_re = re.compile(r"\b(api|fetch|startJob|startBundleOperation|startBundleClear)\s*\(")
    ternary_suffix_re = re.compile(r"^\s*\+\s*\([^?]+\?\s*(['\"])(/[^'\"]+)\1\s*:\s*(['\"])([^'\"]*)\3\s*\)")

    for name, src in scripts:
        for match in call_re.finditer(src):
            fn = match.group(1)
            pos = match.end()
            while pos < len(src) and src[pos].isspace():
                pos += 1
            if pos >= len(src) or src[pos] not in ("'", '"', "`"):
                continue
            raw, end = _read_js_literal(src, pos)
            if not raw.startswith("/api/") or raw.startswith("/api/fake/"):
                continue
            depth = 1
            k = match.end()
            while k < len(src) and depth > 0:
                if src[k] == "(":
                    depth += 1
                elif src[k] == ")":
                    depth -= 1
                k += 1
            body = src[end : k - 1]
            # Ternary path+method pairs (e.g. automatic-backup.js reload) cannot be checked statically.
            if ternary_suffix_re.match(body):
                continue
            method_match = re.search(r"""\bmethod\s*:\s*['"]([A-Z]+)['"]""", body)
            if method_match:
                method = method_match.group(1)
            elif fn == "startJob":
                method = "POST"
            else:
                continue
            lineno = src.count("\n", 0, match.start()) + 1
            calls.append((name, lineno, method, _normalize_api_route(raw)))
    return calls


def test_js_api_routes_match_backend_routes():
    routes = _collect_backend_routes()
    route_patterns = [(path, _route_regex(path), methods) for path, methods in routes.items()]
    scripts = _js_scripts_clean()

    refs = _extract_js_api_refs(scripts)
    assert len(refs) >= 150, f"expected >=150 /api/ refs in web/scripts, found {len(refs)}"

    unmatched: list[str] = []
    for filename, lineno, norm in refs:
        probe = re.sub(r"\{[^}]+\}", "PLACEHOLDER", norm)
        if not any(regex.match(probe) for _, regex, _ in route_patterns):
            unmatched.append(f"{filename}:{lineno}: {norm}")
    assert not unmatched, "JS references unknown backend API route(s):\n" + "\n".join(sorted(set(unmatched)))

    method_mismatches: list[str] = []
    calls = _extract_js_api_methods(scripts)
    assert len(calls) >= 25, f"expected >=25 method-checked API calls, found {len(calls)}"
    for filename, lineno, method, norm in calls:
        probe = re.sub(r"\{[^}]+\}", "PLACEHOLDER", norm)
        matching_methods: set[str] = set()
        for _, regex, methods in route_patterns:
            if regex.match(probe):
                matching_methods.update(methods)
        if matching_methods and method not in matching_methods:
            method_mismatches.append(
                f"{filename}:{lineno}: {method} {norm} (backend allows {sorted(matching_methods)})"
            )
    assert not method_mismatches, "JS/backend HTTP method mismatch(es):\n" + "\n".join(method_mismatches)


def _tag_validation_codes() -> frozenset[str]:
    annotation = schemas_prompt.TagValidationItem.model_fields["code"].annotation
    codes: set[str] = set()
    for arg in get_args(annotation):
        if get_origin(arg) is not None:
            codes.update(str(v) for v in get_args(arg))
    return frozenset(codes)


def test_js_refusal_codes_match_backend():
    known_refusal_codes = refusal_codes.CODES | {passcode.REQUIRED_CODE}
    known_tag_codes = _tag_validation_codes()
    assert known_tag_codes, "expected tag validation codes from TagValidationItem.code"

    scripts = _js_scripts_clean()
    # Match `err?.code === 'foo'`, `error.code !== 'bar'`, `body.code === 'baz'`, etc.
    obj_code_re = re.compile(
        r"(?<!typeof\s)\b(err|error|e|reason|exc|body|answer|result)\??\.code\s*[!=]==?\s*(['\"])([^'\"]+)\2"
    )
    # Match bare `code === 'passcode_required'` (not preceded by `.` or `typeof `).
    bare_code_re = re.compile(
        r"(?<!\.)(?<!typeof\s)\bcode\s*[!=]==?\s*(['\"])([^'\"]+)\1"
    )
    # Match `['foo', 'bar'].includes(err?.code)` or `new Set(['foo']).has(err?.code)`.
    list_code_re = re.compile(
        r"\[([^\]]*)\]\.includes\s*\(\s*(?:\w+\??\.)?code\s*\)"
    )

    refusal_refs: list[tuple[str, int, str]] = []
    tag_refs: list[tuple[str, int, str]] = []
    for filename, src in scripts:
        for match in obj_code_re.finditer(src):
            obj, _, value = match.group(1), match.group(2), match.group(3)
            # Guard against `typeof body?.code === 'string'`.
            prefix = src[max(0, match.start() - 10) : match.start()]
            if "typeof" in prefix:
                continue
            lineno = src.count("\n", 0, match.start()) + 1
            if obj == "result":
                tag_refs.append((filename, lineno, value))
            else:
                refusal_refs.append((filename, lineno, value))
        for match in bare_code_re.finditer(src):
            prefix = src[max(0, match.start() - 10) : match.start()]
            if "typeof" in prefix:
                continue
            lineno = src.count("\n", 0, match.start()) + 1
            refusal_refs.append((filename, lineno, match.group(2)))
        for match in list_code_re.finditer(src):
            lineno = src.count("\n", 0, match.start()) + 1
            for lit in re.findall(r"['\"]([^'\"]+)['\"]", match.group(1)):
                refusal_refs.append((filename, lineno, lit))

    assert refusal_refs, "expected refusal code checks in web/scripts"
    assert tag_refs, "expected tag validation code checks in web/scripts"

    unknown_refusals = [
        f"{fn}:{line}: {code!r}"
        for fn, line, code in refusal_refs
        if code not in known_refusal_codes
    ]
    assert not unknown_refusals, (
        "JS checks unknown refusal code(s) missing from backend/refusal_codes.py "
        "(and passcode.REQUIRED_CODE):\n" + "\n".join(unknown_refusals)
    )

    unknown_tags = [
        f"{fn}:{line}: {code!r}"
        for fn, line, code in tag_refs
        if code not in known_tag_codes
    ]
    assert not unknown_tags, (
        "JS checks unknown tag validation code(s) missing from TagValidationItem.code:\n"
        + "\n".join(unknown_tags)
    )


def test_no_branching_on_backend_refusal_messages():
    # Client-side sentinel thrown by inflate() in png-settings.js, never from the backend.
    allowed = {("png-settings.js", "PNG_TEXT_TOO_LARGE")}
    msg_method_re = re.compile(
        r"\b(err|error|e|reason|exc)\??\.message\s*\.\s*(includes|startsWith|endsWith|match|indexOf)\s*\("
    )
    msg_eq_re = re.compile(
        r"\b(err|error|e|reason|exc)\??\.message\s*[!=]==?\s*(['\"`])([^'\"`]*)\2"
    )
    detail_branch_re = re.compile(
        r"\b(err|error|e|reason|exc)\??\.body\??\.detail\s*"
        r"(?:\.\s*(includes|startsWith|endsWith|match|indexOf)\s*\(|[!=]==?\s*['\"`])"
    )

    violations: list[str] = []
    for filename, src in _js_scripts_clean():
        for match in msg_method_re.finditer(src):
            lineno = src.count("\n", 0, match.start()) + 1
            violations.append(f"{filename}:{lineno}: {match.group(0)}")
        for match in msg_eq_re.finditer(src):
            if (filename, match.group(3)) in allowed:
                continue
            lineno = src.count("\n", 0, match.start()) + 1
            violations.append(f"{filename}:{lineno}: {match.group(0)}")
        for match in detail_branch_re.finditer(src):
            lineno = src.count("\n", 0, match.start()) + 1
            violations.append(f"{filename}:{lineno}: {match.group(0)}")

    assert not violations, (
        "Frontend branches on backend refusal message text instead of refusal `code` "
        "(see AGENTS.md / backend/refusal_codes.py):\n" + "\n".join(violations)
    )
