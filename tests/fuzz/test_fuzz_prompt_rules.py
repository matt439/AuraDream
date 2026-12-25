"""Deterministic fuzz tests for prompt_rules, prompt_text, prompt_weighting, and prompt_order.

Exercises:
- Adversarial Unicode (bidi/RTL marks, ZWJ/ZWC, combining accents, emojis, CJK, mixed scripts,
  case-expanding characters, fullwidth punctuation, control characters).
- Deeply nested brackets/parentheses/braces, weights (`:nan`, `:inf`, `:0`, `:-1`, empty `()`),
  unmatched delimiters, escapes, XML, and JSON.
- 50KB repetitive strings targeting regex ReDoS and quadratic loops (<0.5s budget per call).
- Randomised category maps and multi-checkpoint sweeps checking well-formed PromptFindings.
"""
from __future__ import annotations

import random
import time
import zlib

import pytest

from backend import launch, prompt_order, prompt_rules, prompt_text, prompt_weighting
from backend.model_defaults import defaults_for
from backend.schemas import GenerateRequest, PromptFinding

SEED = 20261225
ALL_MODELS = [checkpoint.repo for checkpoint in launch.CHECKPOINTS]

ANIMAGINE = "cagliostrolab/animagine-xl-4.0"
ANIMA = "circlestone-labs/Anima"
ILLUSTRIOUS = "OnomaAIResearch/Illustrious-XL-v2.0"
KOHAKU = "KBlueLeaf/Kohaku-XL-Zeta"
KREA_DEV = "black-forest-labs/FLUX.1-Krea-dev"
KLEIN = "black-forest-labs/FLUX.2-klein-4B"
NETAYUME = "duongve/NetaYume-Lumina-Image-2.0"
NEWBIE = "NewBie-AI/NewBie-image-Exp0.1"
QWEN = "Qwen/Qwen-Image"
ROUWEI = "Minthy/RouWei-0.8"
Z_ANIME = "SeeSee21/Z-Anime"

REPRESENTATIVE_MODELS = (
    ANIMAGINE,
    ANIMA,
    ILLUSTRIOUS,
    KOHAKU,
    KREA_DEV,
    KLEIN,
    NETAYUME,
    NEWBIE,
    QWEN,
    ROUWEI,
    Z_ANIME,
)

# ------------------------------------------------------------------ corpora

UNICODE_ATOMS = (
    "\u200e",  # LRM
    "\u200f",  # RLM
    "\u202a",  # LRE
    "\u202b",  # RLE
    "\u202c",  # PDF
    "\u202d",  # LRO
    "\u202e",  # RLO
    "\u2066",  # LRI
    "\u2067",  # RLI
    "\u2068",  # FSI
    "\u2069",  # PDI
    "\u061c",  # ALM
    "\u200b",  # ZWSP
    "\u200c",  # ZWNJ
    "\u200d",  # ZWJ
    "\ufeff",  # BOM
    "\u0301",  # combining acute
    "\u0308",  # combining diaeresis
    "\u0327",  # combining cedilla
    "e\u0301\u0327\u0308",
    "İ",  # expands to 2 chars on .lower()
    "ß",
    "ﬀ",
    "👨‍👩‍👧‍👦",
    "🇯🇵",
    "🎨✨🔥",
    "日本語",
    "中文测试",
    "한국어",
    "العربية",
    "עברית",
    "Кириллица",
    "Ελληνικά",
    "हिन्दी",
    "，",
    "。",
    "！？",
    "「",
    "」",
    "『",
    "』",
    "《",
    "》",
    "“",
    "”",
    "‘",
    "’",
    "«",
    "»",
    "„",
    "\x00",
    "\x0b",
    "\x0c",
    "\r\n",
    "\u00a0",
    "\ufffd",
    "1girl",
    "smile",
    "masterpiece",
    "no people",
    "reads",
    "写着",
    "挂在",
    "@artist",
    "{hair}",
    "BREAK",
    "<Prompt Start>",
    "image 1",
    "(",
    ")",
    "[",
    "]",
    "{",
    "}",
    ":",
    "|",
    '"',
    "'",
    ",",
    " ",
    "\\",
)

UNICODE_CASES = (
    "\u202e1girl, smile, masterpiece\u202c",
    "مرحبا\u200f, שלום\u200e, 1girl, 日本語",
    "e\u0301" * 200,
    "İ" * 100 + ", " + "ß" * 100,
    "👨‍👩‍👧‍👦, 🇯🇵, 🏳️‍🌈, masterpiece, smile",
    "写着'营业中'的招牌, 写着《西游记》的封面, 写着OPEN NOW的招牌",
    "写着请勿随意停放在此的牌子, 写着欢迎光临挂在门口",
    "「hi, safe, bye」, 『hello，world』, “HELLO”, ‘test’",
    "a\x00b, c\x0bd, e\x0cf, g\r\nh",
    "\ufeff\u200b\u200c\u200d",
    "\ufffd, \u00a0, safe, no text",
    "You are an AI assistant. <Prompt Start> İgirl",
    "<a>\u202e</a>\r\n<character_1><name>中文</name>",
    '{"scene": "日本語\u202e", "tags": ["👨‍👩‍👧‍👦"]}',
)

NESTING_ATOMS = (
    "(",
    ")",
    "((",
    "))",
    "[",
    "]",
    "{",
    "}",
    "\\",
    r"\(",
    r"\)",
    r"\[",
    r"\]",
    ":",
    "|",
    ",",
    '"',
    "'",
    "a",
    "1",
    ".",
    "-",
    "+",
    "nan",
    "inf",
    "0",
    "1.2",
    "BREAK",
    "<lora:x:1>",
    "embedding:y",
    " ",
)

NESTING_CASES = (
    "",
    " ",
    "()",
    "(())",
    "((()))",
    "(",
    ")",
    "(((",
    ")))",
    "(((a:1.2)))",
    "((((a))))",
    "(a:nan)",
    "(a:inf)",
    "(a:-inf)",
    "(a:0)",
    "(a:-1)",
    "(a:+1.5)",
    "(a:.5)",
    "(a:1.)",
    "(a:)",
    "(:1.2)",
    "(a:1.2:3.4)",
    "(12:30)",
    "(foo 1:2)",
    r"\((a:1.2)\)",
    r"\\((a:1.2)\\)",
    r"\\\((a:1.2)",
    r"(((a\):1.2)))",
    "((a:1.2), (b:0.8))",
    "(",
    ")(",
    "))(a)((",
    "[]",
    "[[]]",
    "[[[a]]]",
    "[[[a:0.5]]]",
    "[a:b:0.5]",
    "[a::0.5]",
    "[:b:0.5]",
    "[a|b|c]",
    "[a|b|]",
    "[character], [location]",
    "{}",
    "{|}",
    "{a|b|c}",
    "{a|" * 30 + "b" + "}",
    "BREAK",
    "BREAK BREAK",
    "<lora:foo:1.0>",
    "<lora:foo:nan>",
    "<hypernet:bar:-1>",
    "<lyco:baz:inf>",
    "embedding:bad_hands",
    "embedding:",
    '{"a": "(x:1.2)", "b": "[y]", "c": "{a|b}"}',
    'a sign reading "(x:1.2)" "[y]" "{a|b}" BREAK',
    "[" * 3999,
    "{" * 3999,
    '{"a":' * 799,
    "(" * 3999,
    "<a>" * 100 + "</a>" * 100,
    "<!DOCTYPE lolz [<!ENTITY lol 'lol'><!ENTITY lol2 '&lol;&lol;'>]><a>&lol2;</a>",
    "<character_1><name>miku</name></character_1><bad",
    "<a>b</a>\r\n" * 10 + "<unclosed",
    "<a>" + "&" * 200 + "</a>",
    "\\ " * 50 + "(a:1.2)",
)

SAFE_50K_PAYLOADS: dict[str, str] = {
    "paren_open_50k": "(" * 50000,
    "paren_nested_50k": "(" * 25000 + "a:1.2" + ")" * 25000,
    "paren_alt_50k": "(a" * 25000,
    "paren_colon_50k": "(" + "a:" * 25000,
    "paren_weight_50k": "(" + "a" * 25000 + ":1.2)",
    "paren_weight_bt_50k": "(" + "a:1 " * 10000 + "x)",
    "paren_esc_50k": r"\(" * 25000,
    "paren_esc2_50k": "(" + r"\a" * 24000 + "))",
    "paren_colons_50k": "((a" + "a:" * 24000 + "b))",
    "paren_unclosed_w_50k": "(" + "a " * 24000 + ":1.2",
    "bracket_open_50k": "[" * 50000,
    "bracket_alt_50k": "[a" * 25000,
    "bracket_pipe_50k": "[" + "a|" * 24000 + "]",
    "bracket_unclosed_50k": "[" + "a:1 " * 12000,
    "brace_open_50k": "{|" * 25000,
    "json_nested_50k": "[" * 50000,
    "json_obj_50k": '{"a":' * 10000,
    "quotes_50k": '"a' * 25000,
    "squotes_50k": "'a" * 25000,
    "quoted_single_50k": "'" + "a" * 49998 + "'",
    "quoted_single_bad_50k": "'" + "a'" * 24000,
    "quoted_cjk_50k": "「" + "a" * 49998 + "」",
    "quoted_double_50k": '"' + "a" * 49998 + '"',
    "quoted_nested_50k": '"' * 50000,
    "neg_no_50k": "no " * 16000,
    "neg_do_not_50k": "do" + " " * 49000 + "not x",
    "neg_st_50k": "no A St. " * 5500,
    "neg_dr_50k": "no Dr. " * 7000,
    "text_bearer_50k": "sign " * 10000 + "reading OPEN",
    "cjk_trigger_50k": "写着" * 25000,
    "cjk_stop_50k": "写着" + "挂在" * 20000,
    "cjk_ask_50k": "写着" + "请" * 20000 + "挂在",
    "prompt_start_50k": "<" + " " * 49000 + "prompt start>",
    "netayume_ws_50k": "You" + " " * 49000 + "are",
    "instruction_50k": " " * 49000 + "you are an assistant",
    "bullets_50k": " \t" * 24000 + "- a\n",
    "edit_prompt_50k": "turn " + "a " * 25000,
    "magic_flat_50k": "_" * 50000,
    "underscores_50k": "a_" * 25000,
    "boilerplate_50k": "masterpiece " * 4000,
    "lora_50k": "<lora:" * 8000,
    "emb_50k": "embedding:" + "a" * 50000,
    "break_50k": "BREAK " * 8000,
    "whitespace_50k": " " * 50000,
    "sentences_50k": ". " * 25000,
    "xml_multi_50k": "2 " * 25000,
    "ampersand_50k": "<a>" + "&" * 49000 + "</a>",
}

# ------------------------------------------------------------------ helpers


def _check_findings_well_formed(
    findings: list[PromptFinding], prompt: str, negative_prompt: str | None = None
) -> None:
    assert isinstance(findings, list)
    for finding in findings:
        assert isinstance(finding, PromptFinding)
        assert finding.severity in ("info", "warn")
        assert finding.field in ("prompt", "negative_prompt")
        assert finding.source in ("guide", "author", "encoder", "heuristic")
        assert isinstance(finding.rule, str) and finding.rule
        assert isinstance(finding.message, str) and finding.message
        if finding.suggestion is not None:
            assert isinstance(finding.suggestion, str)
        target = prompt if finding.field == "prompt" else (negative_prompt or "")
        if finding.start is not None or finding.end is not None:
            assert isinstance(finding.start, int) and isinstance(finding.end, int)
            assert 0 <= finding.start <= finding.end <= len(target), (finding, len(target))
        if finding.source in ("guide", "author"):
            assert isinstance(finding.cite, str) and finding.cite
            assert isinstance(finding.url, str) and finding.url.startswith("https://")
        elif finding.source == "heuristic":
            assert finding.cite is None


def _run_check(
    model_id: str,
    prompt: str,
    categories: dict[str, str] | None = None,
    *,
    negative_prompt: str | None = None,
    reference: list[str] | None = None,
) -> list[PromptFinding]:
    request = GenerateRequest.model_construct(
        prompt=prompt,
        negative_prompt=negative_prompt,
        reference=reference if reference is not None else [],
    )
    profile = defaults_for(model_id)
    # Build applied directly when prompt exceeds schema bounds (model_construct).
    if len(prompt) <= 4000 and prompt:
        applied = request.applied(
            negative_prompt_supported=profile["negative_prompt_supported"],
            cfg_threshold=profile["cfg_threshold"],
            mu_supported=profile["mu_supported"],
            true_cfg_supported=profile["true_cfg_supported"],
            reference_supported=profile["reference_supported"],
        )
    else:
        applied = request
    findings = prompt_rules.check(model_id, request, applied, categories)
    _check_findings_well_formed(findings, prompt, negative_prompt)
    return findings


def _check_text_apis(text: str, categories: dict[str, str] | None = None) -> None:
    style = prompt_text.detect_style(text, categories)
    assert style in ("prose", "tags", "hybrid", "xml", "json")
    words = prompt_text.word_count(text)
    cjk = prompt_text.cjk_count(text)
    assert 0 <= cjk <= words
    items = prompt_text.comma_items(text)
    for item in items:
        assert 0 <= item.start < item.end <= len(text)
        assert text[item.start:item.end] == item.text
    assert isinstance(prompt_text.pieces(text), list)
    assert isinstance(prompt_text.is_prose(text), bool)
    assert isinstance(prompt_text.is_json(text), bool)
    assert isinstance(prompt_text.is_grid_variable(text), bool)
    assert isinstance(prompt_text.unescape_parens(text), str)
    targets = prompt_text.rendered_targets(text)
    spans = prompt_text.rendered_spans(text)
    assert len(targets) == len(spans)
    for (start, end, ends, head), (s2, e2) in zip(targets, spans, strict=True):
        assert (start, end) == (s2, e2)
        assert isinstance(ends, bool)
        assert 0 <= start <= head <= end <= len(text)


def _check_weighting_api(text: str) -> list[PromptFinding]:
    findings = prompt_weighting.findings(text, "prompt", "test cite")
    _check_findings_well_formed(findings, text)
    last_end = 0
    for finding in findings:
        assert finding.rule == "encoder.weighting"
        assert finding.source == "encoder"
        assert finding.start is not None and finding.end is not None
        assert finding.start < finding.end
        assert finding.start >= last_end
        last_end = finding.end
    return findings


def _check_order_apis(
    model_id: str, text: str, categories: dict[str, str] | None = None
) -> None:
    doc = prompt_order.documented_order(model_id)
    assert doc is None or (isinstance(doc.steps, list) and bool(doc.steps))
    checked = prompt_order.order_checked(model_id, text)
    assert isinstance(checked, bool)
    assert isinstance(prompt_order.reads_order(model_id, text), bool)
    assert isinstance(prompt_order.places_items(model_id, text), bool)
    assert isinstance(prompt_order.holds_grid_variable(model_id, text), bool)
    assert isinstance(prompt_order.wants_artist_categories(model_id), bool)
    assert isinstance(prompt_order.places_by_category(model_id), bool)
    assert isinstance(prompt_order.order_items(text), list)
    assert isinstance(prompt_order.category_items(model_id, text), list)
    assert isinstance(prompt_order.lookup_items(model_id, text), list)
    assert isinstance(prompt_order.unplaced_items(model_id, text, categories), list)
    assert isinstance(prompt_order.places_every_item(model_id, text, categories), bool)
    reordered = prompt_order.reorder_tags(model_id, text, categories)
    assert reordered is None or isinstance(reordered, str)
    detail = prompt_order.reordered_detail(model_id, text, categories)
    assert detail is None or isinstance(detail, str)
    slots = prompt_order.order_slots(model_id, text, categories)
    if slots is not None:
        assert len(slots) == len(prompt_text.comma_items(text))
    scene = prompt_order.scene_ahead(model_id, text)
    assert scene is None or isinstance(scene, str)
    if categories is not None:
        artists = [k for k, v in categories.items() if v == "artist"]
        assert isinstance(
            prompt_order.artists_read(model_id, text, categories.keys(), artists), bool
        )


def _assert_under(label: str, limit: float, fn) -> None:
    start = time.perf_counter()
    fn()
    elapsed = time.perf_counter() - start
    assert elapsed < limit, f"{label} took {elapsed:.3f}s (limit {limit:.3f}s)"


# ------------------------------------------------------------------ Unicode fuzz


@pytest.mark.parametrize(
    "text", UNICODE_CASES, ids=lambda s: f"unicode_{len(s)}_{zlib.crc32(s.encode('utf-8')):08x}"
)
def test_adversarial_unicode_curated(text: str) -> None:
    _check_text_apis(text)
    _check_weighting_api(text)
    for model_id in REPRESENTATIVE_MODELS:
        _check_order_apis(model_id, text)
        _run_check(model_id, text)
        order = prompt_rules.order_finding(model_id, text, None)
        if order is not None:
            _check_findings_well_formed([order], text)


def test_adversarial_unicode_random() -> None:
    rng = random.Random(SEED + 1)
    for i in range(80):
        length = rng.randint(1, 60)
        text = "".join(rng.choice(UNICODE_ATOMS) for _ in range(length))
        model_id = ALL_MODELS[i % len(ALL_MODELS)]
        categories = (
            None
            if i % 3 == 0
            else {
                item.text: rng.choice(["general", "artist", "character", "copyright", "meta", ""])
                for item in prompt_text.comma_items(text)[:20]
            }
        )
        _check_text_apis(text, categories)
        _check_weighting_api(text)
        _check_order_apis(model_id, text, categories)
        _run_check(model_id, text, categories, negative_prompt=text[:200])


# ------------------------------------------------------------------ nesting & weights fuzz


@pytest.mark.parametrize(
    "text", NESTING_CASES, ids=lambda s: f"nest_{len(s)}_{zlib.crc32(s.encode('utf-8')):08x}"
)
def test_nested_delimiters_and_weights_curated(text: str) -> None:
    _check_text_apis(text)
    _check_weighting_api(text)
    for model_id in (ANIMAGINE, ANIMA, NEWBIE, KREA_DEV, Z_ANIME):
        _check_order_apis(model_id, text)
        _run_check(model_id, text)


def test_nested_delimiters_and_weights_random() -> None:
    rng = random.Random(SEED + 2)
    for i in range(120):
        length = rng.randint(1, 80)
        text = "".join(rng.choice(NESTING_ATOMS) for _ in range(length))
        _check_text_apis(text)
        _check_weighting_api(text)
        model_id = ALL_MODELS[i % len(ALL_MODELS)]
        _check_order_apis(model_id, text)
        _run_check(model_id, text)


def test_weighting_ignores_nan_inf_and_empty_groups() -> None:
    for text in ("()", "(())", "((()))", "[]", "{}", "(a:nan)", "(a:inf)", "(a:-inf)"):
        assert _check_weighting_api(text) == [], text
    # "{|}" is valid alternation syntax with empty branches; it suggests deleting it.
    empty_alt = _check_weighting_api("{|}")
    assert len(empty_alt) == 1 and empty_alt[0].suggestion == "Delete it."
    for text in ("(a:0)", "(a:-1)", "(a:+1.5)", "(a:.5)", "(a:1.)"):
        findings = _check_weighting_api(text)
        assert len(findings) == 1, text
        assert text[findings[0].start:findings[0].end] == text


def test_weighting_skips_json_and_quoted_text() -> None:
    json_prompt = '{"a": "(x:1.2)", "b": "[y]", "c": "{m|n}"}'
    assert _check_weighting_api(json_prompt) == []
    quoted_prompt = 'a sign reading "(x:1.2) [y] {m|n} BREAK"'
    assert _check_weighting_api(quoted_prompt) == []


@pytest.mark.parametrize("text", ("(((a:1.2)))", "((((a))))", "[[[a:0.5]]]", "[[[a]]]"))
def test_weighting_collapsed_openers_keep_outer_delimiters(text: str) -> None:
    findings = _check_weighting_api(text)
    assert len(findings) == 1, f"expected 1 finding for {text!r}, got {findings}"
    assert text[findings[0].start:findings[0].end] == text


# ------------------------------------------------------------------ category / artist fuzz


def test_category_and_artist_edge_cases() -> None:
    rng = random.Random(SEED + 3)
    tricky_keys = ("", " ", "a(b)", "a[b", "a\\b", "a+b*c?", "wlop", "@wlop", "İ", "1girl", "日本語")
    prompt = "1girl, a(b), a[b, a\\b, wlop, @wlop, İ, smile, 日本語"
    categories = {k: rng.choice(["artist", "general", "character", ""]) for k in tricky_keys}
    snapshot = dict(categories)
    for model_id in (ANIMA, ROUWEI, ANIMAGINE, ILLUSTRIOUS):
        _check_order_apis(model_id, prompt, categories)
        _run_check(model_id, prompt, categories)
    assert categories == snapshot


# ------------------------------------------------------------------ 50KB ReDoS / complexity tests


@pytest.mark.parametrize("name", sorted(SAFE_50K_PAYLOADS))
def test_safe_50kb_payloads_complete_fast(name: str) -> None:
    payload = SAFE_50K_PAYLOADS[name]
    _assert_under(f"prompt_text({name})", 0.5, lambda: _check_text_apis(payload))
    _assert_under(f"prompt_weighting({name})", 0.5, lambda: _check_weighting_api(payload))
    _assert_under(
        f"prompt_order.order_checked({name})",
        0.5,
        lambda: prompt_order.order_checked(ANIMAGINE, payload),
    )
    _assert_under(
        f"prompt_rules.order_finding({name})",
        0.5,
        lambda: prompt_rules.order_finding(ANIMAGINE, payload, None),
    )


def test_random_50kb_payload_completes_fast() -> None:
    rng = random.Random(SEED + 4)
    alphabet = list("abc123 \t\n,.;:!?()[]{}\"'\\|<>/&_-=+*@") + ["日本語", "\u202e", "\u0301"]
    payload = "".join(rng.choice(alphabet) for _ in range(25000))[:50000]
    _assert_under("prompt_text(random_50k)", 0.5, lambda: _check_text_apis(payload))
    _assert_under("prompt_weighting(random_50k)", 0.5, lambda: _check_weighting_api(payload))
    _assert_under(
        "prompt_order.order_checked(random_50k)",
        0.5,
        lambda: prompt_order.order_checked(ANIMAGINE, payload),
    )


def test_redos_xml_element_unclosed_50kb() -> None:
    payload = "<a>" * 16666
    _assert_under("detect_style(<a>*16666)", 0.5, lambda: prompt_text.detect_style(payload))


def test_redos_scene_ahead_unclosed_50kb() -> None:
    payload = "<a>" * 16666
    _assert_under(
        "scene_ahead(<a>*16666)", 0.5, lambda: prompt_order.scene_ahead(NEWBIE, payload)
    )


def test_redos_alternation_unclosed_50kb() -> None:
    payload = "{" + "a|" * 24000
    _assert_under(
        "prompt_weighting.findings({'a|'*24000)", 0.5, lambda: _check_weighting_api(payload)
    )


def test_dos_unplaced_items_many_commas() -> None:
    payload = ", ".join(f"t{i}" for i in range(2500))
    _assert_under(
        "unplaced_items(2500 items)",
        0.5,
        lambda: prompt_order.unplaced_items(ANIMAGINE, payload, None),
    )


def test_dos_rendered_targets_repeated_reading_without() -> None:
    payload = "a sign reading x without y. " * 2000
    _assert_under(
        "rendered_targets(reading+without*2000)",
        0.5,
        lambda: prompt_text.rendered_targets(payload),
    )


def test_dos_repeated_rule_many_duplicates_50kb() -> None:
    payload = "a," * 24000
    req = GenerateRequest.model_construct(prompt=payload, negative_prompt=None, reference=[])
    ctx = prompt_rules._read(ANIMAGINE, req, req, None)
    _assert_under("prompt_rules._repeated(24k items)", 0.5, lambda: list(prompt_rules._repeated(ctx)))


def test_named_images_exceeds_int_str_digits() -> None:
    payload = "image " + "9" * 5000
    _run_check(KLEIN, payload, reference=["a", "b"])
