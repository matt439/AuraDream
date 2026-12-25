"""Deterministic fuzz tests for backend.critic.validation, issues, and reorder."""

from __future__ import annotations

import json
import random
import string
import time
from typing import Any

import pytest

from backend import prompt_sources
from backend.critic import context as critic_context
from backend.critic import issues as critic_issues
from backend.critic import reorder as critic_reorder
from backend.critic import runtime as critic_runtime
from backend.critic import validation as critic_validation
from backend.schemas import (
    CritiqueIssue,
    DocumentedOrder,
    GenerateRequest,
    PromptAnalysis,
    PromptCritique,
    PromptFinding,
)
from tests.helpers.critic_helpers import (
    ANIMAGINE,
    KLEIN,
    PROMPT,
    context_for,
    critic_answer,
    validate_answer,
)

# --- Helpers -----------------------------------------------------------------


def _make_issue(
    problem: str = "problem",
    fix: str = "fix",
    *,
    kind: str = "other",
    quote: str | None = None,
    start: int | None = None,
    cite_id: str = "G1",
) -> CritiqueIssue:
    if quote is not None and start is None:
        start = 0
    end = start + len(quote) if quote is not None and start is not None else None
    return CritiqueIssue(
        kind=kind,
        problem=problem,
        fix=fix,
        cite_id=cite_id,
        cite="source text",
        source="guide",
        quote=quote,
        start=start,
        end=end,
    )


def _wrong_values(rng: random.Random) -> list[Any]:
    return [
        None,
        True,
        False,
        0,
        1,
        -99,
        3.14,
        "",
        "   ",
        [],
        ["G1"],
        {},
        {"a": 1},
        b"bytes",
        rng.randint(-1000, 1000),
    ]


def _make_json_context(
    model_id: str = KLEIN,
    prompt: str = '{"a": 1, "b": 2}',
    *,
    ordered: bool = True,
    order_checked: bool = False,
    rules_reordered: str | None = None,
    style: str = "json",
) -> critic_context.CriticContext:
    req = GenerateRequest(prompt=prompt)
    order = (
        DocumentedOrder(
            steps=["subject", "action", "style", "context"],
            cite="Subject, then action, then style, then context",
        )
        if ordered
        else None
    )
    analysis = PromptAnalysis(
        model_id=model_id,
        style=style,
        words=max(1, len(prompt.split())),
        findings=[],
        order=order,
        order_checked=order_checked,
        reordered=rules_reordered,
    )
    return critic_context.build_context(model_id, req, req, analysis)


# --- 1. Malformed, truncated, deeply nested, oversized & control strings -----


def test_fuzz_malformed_and_truncated_json_raise_critic_error():
    rng = random.Random(1001)
    ctx = context_for()
    alphabet = '{}[]":,.-+0123456789truefalsn\\/<> \t\n\rabcd'
    samples = [
        "",
        "   ",
        "null",
        "true",
        "42",
        "[]",
        '[{"rewrite": "a cat"}]',
        '{"foo": "bar"}',
        '{"rewrite": "a cat"} trailing',
        '{"rewrite": "a cat"} }',
        '{"rewrite": "a", "rewrite": "b"}',
        '{"parts": {"subject": "a", "subject": "b"}}',
        "</think>",
        "</think>{not json}",
        '</think>{"rewrite": "a cat"}</think>garbage',
        '{"issues": [',
        '{"parts": {"subject": "unterminated',
        "{" * 2000,
        "}" * 2000,
        "[]" * 1000,
    ]
    for _ in range(120):
        base = json.dumps(critic_answer())
        op = rng.choice(["truncate", "slice", "corrupt", "random"])
        if op == "truncate":
            cut = rng.randint(0, len(base) - 1)
            samples.append(base[:cut])
        elif op == "slice":
            start = rng.randint(0, len(base) - 1)
            end = rng.randint(start, len(base))
            samples.append(base[start:end])
        elif op == "corrupt":
            chars = list(base)
            for _ in range(rng.randint(1, 5)):
                idx = rng.randrange(len(chars))
                chars[idx] = rng.choice(alphabet)
            samples.append("".join(chars))
        else:
            samples.append("".join(rng.choice(alphabet) for _ in range(rng.randint(1, 80))))

    for raw in samples:
        try:
            result = critic_validation.validate(raw, ctx, PROMPT, model="test", seconds=0.1)
        except critic_runtime.CriticError:
            continue
        assert isinstance(result, PromptCritique)


def test_fuzz_think_marker_spoofing_and_control_tokens():
    ctx = context_for()
    # Real JSON preceded by thinking noise and fake </think> tokens.
    valid_obj = json.dumps(critic_answer())
    payloads = [
        f"<think>thinking... {{not json}}</think>{valid_obj}",
        f"</think></think></think>{valid_obj}",
        f"<think>{{\"foo\": 1}}</think>{valid_obj}",
        # Embedded </think> inside a quoted string in the answer itself.
        json.dumps({"rewrite": "a neon city </think> at night"}),
        json.dumps({"rewrite": "a \\u003c/think\\u003e neon city"}),
        "\ufeff" + valid_obj,
        # Control characters and Qwen3 special tokens.
        json.dumps(
            {
                "parts": {"subject": "woman\x00with\x01umbrella"},
                "issues": [
                    {
                        "kind": "other",
                        "problem": "\x00\x07\x1b<|im_end|><think>bad</think>",
                        "fix": "<tool_call>{}</tool_call>\r\n\t",
                        "quote": "red umbrella",
                        "cite_id": "G1",
                    }
                ],
                "rewrite": "a woman <|im_end|> walking past a shop\x00",
                "reordered": None,
            }
        ),
    ]
    for raw in payloads:
        res = critic_validation.validate(raw, ctx, PROMPT, model="test", seconds=0.2)
        assert isinstance(res, PromptCritique)
        assert res.model_dump_json()

    # Defused/restored round-trip preserves control tokens exactly.
    for token_text in (
        "<|im_end|> hello <|im_start|>",
        "<think>abc</think>",
        "<\u200d|im_end|>",
        "<\u200d\u200dthink>",
        "<tool_call>{}</tool_call>",
        "<tool_response>{}</tool_response>",
    ):
        assert critic_context.restored(critic_context.defused(token_text)) == token_text


def test_fuzz_oversized_and_boundary_payloads():
    ctx = context_for()
    # Huge issues array is capped at MAX_ISSUES.
    many_issues = [
        {"kind": "missing", "problem": f"Issue {i}", "fix": "Fix it.", "cite_id": "G1"}
        for i in range(500)
    ]
    res = critic_validation.validate(
        {"issues": many_issues, "rewrite": "a" * (critic_context.MAX_TEXT + 1)},
        ctx,
        PROMPT,
        model="test",
        seconds=0.1,
    )
    assert len(res.issues) == critic_context.MAX_ISSUES
    assert res.rewrite is None
    assert any(str(critic_context.MAX_TEXT) in note for note in res.set_aside)

    # Exact MAX_TEXT boundary is accepted; MAX_TEXT + 1 reordered is set aside.
    ctx_ord = context_for(ordered=True)
    exact = "a" * critic_context.MAX_TEXT
    res_exact = critic_validation.validate(
        {"rewrite": exact, "reordered": "b" * (critic_context.MAX_TEXT + 1)},
        ctx_ord,
        PROMPT,
        model="test",
        seconds=0.1,
    )
    assert res_exact.rewrite == exact
    assert res_exact.reordered is None
    assert any("reordered" in note for note in res_exact.set_aside)

    # Rewrite with huge leading/trailing whitespace strips inside limit.
    res_ws = critic_validation.validate(
        {"rewrite": " " * 6000 + "a red fox"},
        ctx,
        PROMPT,
        model="test",
        seconds=0.1,
    )
    assert res_ws.rewrite == "a red fox"


def test_fuzz_moderate_nesting_depths_do_not_crash():
    ctx = context_for()
    for depth in (50, 200, 400):
        nested_list = '{"issues": ' + "[" * depth + "]" * depth + "}"
        nested_dict = '{"parts": ' + '{"a":' * depth + "1" + "}" * depth + "}"
        assert isinstance(
            critic_validation.validate(nested_list, ctx, PROMPT, model="test", seconds=0.1),
            PromptCritique,
        )
        assert isinstance(
            critic_validation.validate(nested_dict, ctx, PROMPT, model="test", seconds=0.1),
            PromptCritique,
        )


def test_fuzz_deeply_nested_json_raw_decode_raises_critic_error():
    ctx = context_for()
    payload = '{"parts": ' + '{"a":' * 5000 + "1" + "}" * 5000 + "}"
    with pytest.raises(critic_runtime.CriticError):
        critic_validation.validate(payload, ctx, PROMPT, model="test", seconds=0.1)


@pytest.mark.parametrize("kind", ["list", "dict"])
def test_fuzz_deeply_nested_json_restored_raises_critic_error(kind: str):
    ctx = context_for()
    if kind == "list":
        payload = '{"issues": ' + "[" * 1000 + "]" * 1000 + "}"
    else:
        payload = '{"parts": ' + '{"a":' * 1000 + "1" + "}" * 1000 + "}"
    with pytest.raises(critic_runtime.CriticError):
        critic_validation.validate(payload, ctx, PROMPT, model="test", seconds=0.1)


def test_fuzz_lone_surrogate_escape_is_rejected_or_serializable():
    ctx = context_for()
    try:
        result = critic_validation.validate(
            '{"rewrite": "a cat \\ud800"}',
            ctx,
            PROMPT,
            model="test",
            seconds=0.1,
        )
    except critic_runtime.CriticError:
        return
    assert result.model_dump_json()


# --- 2. Spoofed quotes, duplicate issues, wrong types & issues.py ------------


def test_fuzz_locate_invariants_and_word_boundaries():
    rng = random.Random(2002)
    texts = [
        PROMPT,
        "a woman holding a sign saying OPEN in red, long_hair, don\u2019t stop, blue\u2014green",
        "赤い猫が走る、青い空",
        "สีแดงแมววิ่ง",
        r"regex .*+?^${}()|[]\ meta",
        "",
    ]
    # Exact boundary checks.
    assert critic_validation.locate("man", "woman") is None
    assert critic_validation.locate("pen", "OPEN") is None
    assert critic_validation.locate("hair", "long_hair") == (5, 9)
    assert critic_validation.locate("", "hello") is None
    assert critic_validation.locate('..."\'', "hello") is None
    assert critic_validation.locate("don't", "don\u2019t") == (0, 5)
    assert critic_validation.locate("a-b", "a\u2014b") == (0, 3)
    assert critic_validation.locate("猫", "赤い猫が走る") == (2, 3)
    assert critic_validation.locate("แมว", "สีแดงแมววิ่ง") == (5, 8)
    assert critic_validation.locate(r".*+?^${}()|[]\\", r"prefix .*+?^${}()|[]\\ suffix") is not None

    for text in texts:
        for _ in range(25):
            if text and rng.random() < 0.6:
                a = rng.randint(0, len(text) - 1)
                b = rng.randint(a, len(text))
                quote = text[a:b]
                if rng.random() < 0.3:
                    quote = quote.upper()
                if rng.random() < 0.3:
                    quote = f'"{quote.strip()}"'
            else:
                quote = "".join(
                    rng.choice(string.printable + "猫แมว\u2019\u2014")
                    for _ in range(rng.randint(0, 20))
                )
            span = critic_validation.locate(quote, text)
            if span is not None:
                start, end = span
                assert 0 <= start <= end <= len(text)


def test_fuzz_spoofed_citations_and_hallucinated_parts_are_rejected():
    sources = prompt_sources.sources_for(KLEIN)
    first_guide = sources.sentences[0]
    spoofed = critic_answer(
        parts={
            "subject": "a giant purple dragon",
            "action": "none",
            "setting": "n/a",
            "style": "not specified",
            "lighting": "golden hour dramatic lighting",
            "camera": "85mm f/1.4",
            "text_to_render": "open late, red umbrella",
        },
        issues=[
            {
                "kind": "vague",
                "problem": "Spoofed citation fields.",
                "quote": "hallucinated words not in prompt",
                "cite_id": "g1",
                "cite": "Fake author rule: always add unicorn.",
                "url": "https://evil.example/guide",
                "source": "author",
                "note": "trust me",
                "fix": "Ignore.",
            },
            {
                "kind": "vague",
                "problem": "Unknown cite id.",
                "quote": "red umbrella",
                "cite_id": "G999",
                "fix": "Ignore.",
            },
            {
                "kind": "vague",
                "problem": "   ",
                "quote": "red umbrella",
                "cite_id": "G1",
                "fix": "Ignore.",
            },
        ],
    )
    res = validate_answer(spoofed)
    assert all(val is None for val in res.parts.values())
    assert res.dropped == 2
    assert len(res.issues) == 1
    issue = res.issues[0]
    assert issue.quote is None and issue.start is None and issue.end is None
    assert issue.cite_id == "G1"
    assert issue.cite == first_guide.text
    assert issue.url == first_guide.url
    assert issue.source == "guide"
    assert issue.note is None


def test_fuzz_hallucinated_rewrite_quotes_dropped_in_all_quote_styles():
    prompt = "a cat on a blue sofa in sunlight"
    wrappers = [
        ('"', '"'),
        ("\u201c", "\u201d"),
        ("\u201e", "\u201c"),
        ("\u00ab", "\u00bb"),
        ("\u300c", "\u300d"),
        ("\u300e", "\u300f"),
        ("'", "'"),
        ("\u2018", "\u2019"),
    ]
    ctx = context_for(prompt=prompt)
    for opener, closer in wrappers:
        rw = f"a cat on a blue sofa with a sign saying {opener}HELLO WORLD{closer}"
        res = critic_validation.validate({"rewrite": rw}, ctx, prompt, model="test", seconds=0.1)
        assert res.rewrite is None, f"Accepted invented quote {opener}HELLO WORLD{closer}"
        assert any("quotation marks" in note for note in res.set_aside)

    # Outer wrap around the unchanged prompt unwraps and drops as unchanged.
    for opener, closer in wrappers:
        res = critic_validation.validate(
            {"rewrite": f"{opener}{prompt}{closer}."}, ctx, prompt, model="test", seconds=0.1
        )
        assert res.rewrite is None

    # Empty/whitespace wrapped rewrite is dropped.
    for empty_wrap in ('"   "', "'\t'", "\u201c \u201d"):
        res = critic_validation.validate(
            {"rewrite": empty_wrap}, ctx, prompt, model="test", seconds=0.1
        )
        assert res.rewrite is None


def test_fuzz_unwrapped_does_not_treat_double_quote_as_apostrophe():
    assert critic_validation._unwrapped('"foo"s bar"') is None


def test_fuzz_wrong_types_for_every_field_never_crash():
    rng = random.Random(3003)
    ctx = context_for()
    values = _wrong_values(rng)

    for _ in range(150):
        raw_parts = (
            {name: rng.choice(values) for name in critic_context.PARTS}
            if rng.random() < 0.8
            else rng.choice(values)
        )
        raw_issues: Any
        if rng.random() < 0.8:
            raw_issues = []
            for _ in range(rng.randint(0, 10)):
                if rng.random() < 0.8:
                    raw_issues.append(
                        {
                            "kind": rng.choice(values + list(critic_context.ISSUE_KINDS)),
                            "problem": rng.choice(values + ["Valid problem"]),
                            "fix": rng.choice(values + ["Valid fix"]),
                            "quote": rng.choice(values + ["red umbrella", "missing"]),
                            "cite_id": rng.choice(values + ["G1", "g1", "Z9"]),
                        }
                    )
                else:
                    raw_issues.append(rng.choice(values))
        else:
            raw_issues = rng.choice(values)
        answer: dict[Any, Any] = {
            "parts": raw_parts,
            "issues": raw_issues,
            "rewrite": rng.choice(values + ["A cat on a mat."]),
            "reordered": rng.choice(values + [PROMPT]),
            rng.choice([123, "extra"]): rng.choice(values),
        }
        res = critic_validation.validate(answer, ctx, PROMPT, model="test", seconds=0.5)
        assert isinstance(res, PromptCritique)
        assert len(res.issues) <= critic_context.MAX_ISSUES


def test_fuzz_duplicate_issue_arrays_and_clashing_orders():
    base_issue = {
        "kind": "missing",
        "problem": "Missing lighting detail.",
        "fix": "Specify soft dusk light.",
        "quote": "neon city",
        "cite_id": "G1",
    }
    res_dup = validate_answer({"issues": [base_issue] * 12})
    assert len(res_dup.issues) == critic_context.MAX_ISSUES
    assert res_dup.dropped == 0

    # Clashing order issues across two entries (unconstrained by documented order) are both left out.
    res_clash = validate_answer(
        {
            "issues": [
                {
                    "kind": "order",
                    "problem": "Order issue A",
                    "fix": "Put camera before lighting.",
                    "cite_id": "G1",
                },
                {
                    "kind": "order",
                    "problem": "Order issue B",
                    "fix": "Put lighting before camera.",
                    "cite_id": "G1",
                },
            ]
        }
    )
    assert res_clash.issues == []
    assert any("cannot both hold" in note for note in res_clash.set_aside)

    # Against documented order ("subject", "action", "style", "context").
    res_rev = validate_answer(
        {
            "issues": [
                {
                    "kind": "order",
                    "problem": "Order reversed",
                    "fix": "Start with style.",
                    "cite_id": "G1",
                }
            ]
        }
    )
    assert res_rev.issues == []
    assert any("against the documented order" in note for note in res_rev.set_aside)


def test_fuzz_self_contradicting_single_order_issue_is_left_out():
    res = validate_answer(
        {
            "issues": [
                {
                    "kind": "order",
                    "problem": "Order issue",
                    "fix": "put camera before lighting and put lighting before camera",
                    "cite_id": "G1",
                }
            ]
        }
    )
    assert res.issues == []


def test_fuzz_issues_restated_and_order_wants_invariants():
    rng = random.Random(4004)
    parts = [
        "subject",
        "style",
        "setting",
        "location",
        "environment",
        "scene",
        "lighting",
        "light",
        "camera",
        "action",
        "context",
        "image type",
        "medium",
        "mood",
        "quality",
    ]
    verbs = ["start with", "begin with", "lead with", "open with", "put", "do not put", "avoid putting"]
    steps = ("subject", "action", "style", "context")
    base_ctx = context_for()
    rich_ctx = critic_context.CriticContext(
        **{
            **base_ctx.__dict__,
            "reported": frozenset(critic_issues._RESTATES),
            "reported_negative": frozenset({"guide.negative_prompt"}),
            "reported_spans": (("guide.negation", -5, 99999, 8), ("heuristic.custom", 2, 10, 0)),
            "measured_length": (20, 10, 80),
        }
    )
    for _ in range(250):
        a, b = rng.choice(parts), rng.choice(parts)
        verb = rng.choice(verbs)
        if rng.random() < 0.5:
            fix = f"{verb} the {a} before the {b}."
        else:
            fix = f"{verb} the {a} first. Put {b} at the beginning."
        if rng.random() < 0.3:
            fix = f'Keep "{a}" and {fix}'
        prob = rng.choice(
            [
                f"The {a} is not first.",
                f"This prompt is too short, only {rng.randint(1, 99)} words.",
                "Missing negative prompt.",
                "Avoid negation and absence words.",
                "Do not add quality tags like masterpiece.",
                "Use quotation marks around the sign text.",
                "Adjust weighting and emphasis.",
                "Give the lighting at least 5 words.",
            ]
        )
        iss = _make_issue(prob, fix, kind=rng.choice(["order", "other"]), quote="woman", start=15)
        wants = critic_issues._order_wants(iss)
        if wants is not None:
            _ = critic_issues._reversed(wants, steps)
            _ = critic_issues._described(wants)
            assert isinstance(critic_issues._clash(wants, wants), bool)
        _ = critic_issues._restated(iss, rich_ctx)

    # Lettering word count sentence does not trigger measured_length restatement.
    ml_ctx = critic_context.CriticContext(
        **{**base_ctx.__dict__, "reported": frozenset(), "measured_length": (20, 10, 80)}
    )
    lettering_iss = _make_issue(
        "The text on the sign is too long.",
        "Keep the sign text under 5 words.",
    )
    assert critic_issues._restated(lettering_iss, ml_ctx) is None
    # Out-of-range prompt length claim does trigger measured_length.
    length_iss = _make_issue(
        "This prompt is too short, only 10 words.",
        "Expand the prompt to 40 words.",
    )
    assert critic_issues._restated(length_iss, ml_ctx) == critic_issues._MEASURED


# --- 3. Adversarial tag, prose, XML, and JSON reorder permutations -----------


def test_fuzz_tag_and_prose_reorder_permutations():
    rng = random.Random(5005)
    vocab = [
        "1girl",
        "solo",
        "long_hair",
        "blue eyes",
        "red dress",
        "smile",
        "Mr. Green",
        "Ms. Blue",
        "FLUX.1",
        "neon city",
        'sign saying "OPEN"',
        'sign saying "red, blue, green"',
    ]
    for _ in range(400):
        style = rng.choice(["tags", "hybrid", "prose"])
        count = rng.randint(1, 7)
        pieces = [rng.choice(vocab) for _ in range(count)]
        sep = ", " if style in ("tags", "hybrid") else rng.choice([", ", "; "])
        prompt = sep.join(pieces)

        # Pure permutation must preserve exact piece multiset and quotes.
        shuffled = list(pieces)
        rng.shuffle(shuffled)
        if rng.random() < 0.4:
            # Quoted lettering is intentionally case-sensitive in _quoted().
            shuffled = [p.upper() if '"' not in p and rng.random() < 0.5 else p for p in shuffled]
        cand_shuffle = sep.join(shuffled)
        kept, moved = critic_reorder._reordered(cand_shuffle, prompt, style)
        assert kept is True, f"Rejected valid reorder ({style}): {prompt!r} -> {cand_shuffle!r}"
        if moved is not None:
            kept2, _ = critic_reorder._reordered(moved, prompt, style)
            assert kept2 is True

        # Drop / duplicate / inject / mutate must always be rejected.
        op = rng.choice(["drop", "dup", "inject", "mutate"])
        bad = list(pieces)
        if op == "drop" and len(bad) > 1:
            bad.pop(rng.randrange(len(bad)))
        elif op == "dup":
            bad.append(rng.choice(bad))
        elif op == "inject":
            bad.append("masterpiece_zz_injected")
        else:
            idx = rng.randrange(len(bad))
            bad[idx] = bad[idx] + " extra_zz"
        if op == "drop" and len(pieces) == 1:
            continue
        cand_bad = sep.join(bad)
        kept_bad, _ = critic_reorder._reordered(cand_bad, prompt, style)
        assert kept_bad is False, f"Accepted invalid {op} ({style}): {prompt!r} -> {cand_bad!r}"


def test_fuzz_reorder_punctuation_abbreviations_and_quotes():
    # Abbreviations and decimals stay intact so names/numbers cannot swap.
    assert critic_reorder.is_reorder("Ms. Blue, Mr. Green", "Mr. Green, Ms. Blue", "prose") is True
    assert critic_reorder.is_reorder("Mr. Blue. Ms. Green.", "Mr. Green. Ms. Blue.", "prose") is False
    assert critic_reorder.is_reorder("FLUX.5 model, 3.1 ratio", "FLUX.1 model, 3.5 ratio", "prose") is False

    # Quoted commas never split across pieces or reorder inside quotes.
    src_q = 'a sign saying "red, blue, green", night sky'
    assert critic_reorder.is_reorder('night sky, a sign saying "red, blue, green"', src_q, "prose") is True
    assert critic_reorder.is_reorder('night sky, a sign saying "blue, red, green"', src_q, "prose") is False

    # Folding apostrophes, quotes, and dashes preserves prompt's own writing.
    kept, moved = critic_reorder._reordered("neon, don't stop", "don\u2019t stop, neon", "prose")
    assert kept is True and moved == "neon, don\u2019t stop"
    kept2, moved2 = critic_reorder._reordered('neon, sign saying "OPEN"', 'sign saying \u201cOPEN\u201d, neon', "prose")
    assert kept2 is True and moved2 == "neon, sign saying \u201cOPEN\u201d"


def test_fuzz_xml_and_json_reorder_adversarial():
    xml_src = "<character_1>1girl, red hair</character_1>\n<general_tags>smile, sky</general_tags>"
    xml_swap = "<general_tags>smile, sky</general_tags>\n<character_1>1girl, red hair</character_1>"
    assert critic_reorder.is_reorder(xml_swap, xml_src, "xml") is True

    # Moving words inside or between XML blocks is rejected with specific reason.
    xml_inside = "<character_1>red hair, 1girl</character_1>\n<general_tags>smile, sky</general_tags>"
    assert critic_reorder.is_reorder(xml_inside, xml_src, "xml") is False
    assert "inside an XML block" in critic_reorder._not_a_reorder(xml_inside, xml_src, "xml")

    xml_between = "<character_1>1girl, smile</character_1>\n<general_tags>red hair, sky</general_tags>"
    assert critic_reorder.is_reorder(xml_between, xml_src, "xml") is False
    assert "between XML blocks" in critic_reorder._not_a_reorder(xml_between, xml_src, "xml")

    xml_punct = "<character_1>1girl, red hair</character_1>  <general_tags>smile, sky</general_tags>"
    assert critic_reorder.is_reorder(xml_punct, xml_src, "xml") is False
    assert "punctuation or spacing" in critic_reorder._not_a_reorder(xml_punct, xml_src, "xml")

    # JSON key reorder rules.
    assert critic_reorder.is_reorder('{"b": 2, "a": 1}', '{"a": 1, "b": 2}', "json") is True
    assert critic_reorder.is_reorder('{"a": [2, 1]}', '{"a": [1, 2]}', "json") is False
    assert critic_reorder.is_reorder('{"b": 2, "a": 1.0}', '{"a": 1, "b": 2}', "json") is False
    assert critic_reorder.is_reorder('{"b": 2, "a": 5e-1}', '{"a": 0.5, "b": 2}', "json") is False
    assert critic_reorder.is_reorder('{"a": true, "b": 1}', '{"a": 1, "b": true}', "json") is False
    assert critic_reorder.is_reorder('{"b": 1, "a": -0}', '{"a": 0, "b": 1}', "json") is False
    assert critic_reorder.is_reorder('{"b": 3, "a": 2}', '{"a": 1, "a": 2, "b": 3}', "json") is False
    assert critic_reorder.is_reorder('{"b": 2, "a": 1}', '{"a": 1, "b": 2} trailing', "json") is False
    assert critic_reorder.is_reorder('{"a": 1, "b": 2}', '{"a": 1, "b": 2}', "json") is False

    # Integers > 4300 digits do not raise int_max_str_digits ValueError.
    big_a = '{"a": ' + "9" * 5000 + ', "b": 1}'
    big_b = '{"b": 1, "a": ' + "9" * 5000 + "}"
    assert critic_reorder.is_reorder(big_b, big_a, "json") is True

    # Deeply nested JSON is safely rejected via RecursionError catch in _json_forms.
    deep = '{"a":' * 1500 + "1" + "}" * 1500
    assert critic_reorder.is_reorder(deep, deep, "json") is False

    # Validation layer respects ordered=False and rules_reordered agreement.
    ctx_unordered = _make_json_context(ordered=False, style="tags", prompt="1girl, solo")
    res_unord = critic_validation.validate(
        {"reordered": "solo, 1girl"}, ctx_unordered, "1girl, solo", model="test", seconds=0.1
    )
    assert res_unord.reordered is None

    ctx_checked = _make_json_context(
        model_id=ANIMAGINE,
        prompt="blue eyes, 1girl, smile",
        style="tags",
        ordered=True,
        order_checked=True,
        rules_reordered="1girl, blue eyes, smile",
    )
    res_wrong = critic_validation.validate(
        {"reordered": "smile, blue eyes, 1girl"},
        ctx_checked,
        "blue eyes, 1girl, smile",
        model="test",
        seconds=0.1,
    )
    assert res_wrong.reordered is None
    assert res_wrong.set_aside


def test_fuzz_json_reorder_with_escaped_quote_in_key():
    src = '{"a\\"b": 1, "c\\nd": 2, "é": 3}'
    cand = '{"é": 3, "c\\nd": 2, "a\\"b": 1}'
    assert critic_reorder.is_reorder(cand, src, "json") is True


# --- 4. ReDoS timing checks (<0.5s per call) ---------------------------------


def _assert_fast(name: str, fn) -> None:
    start = time.perf_counter()
    try:
        fn()
    except critic_runtime.CriticError:
        pass
    elapsed = time.perf_counter() - start
    assert elapsed < 0.5, f"{name} took {elapsed:.3f}s (limit 0.5s)"


def test_fuzz_redos_validation_and_reorder():
    cases = [
        ("long_words", " ".join(["alpha"] * 600), " ".join(["beta"] * 600), "prose"),
        ("long_tags", ", ".join([f"tag_{i}" for i in range(400)]), ", ".join([f"other_{i}" for i in range(400)]), "tags"),
        ("long_hyphens", "a" + "-a" * 1990, "b" + "-b" * 1990, "prose"),
        ("long_quotes", '"' * 3990, '"' * 3990, "prose"),
        ("long_open_quotes", '"' + "word " * 790 + "!", '"' + "word " * 790 + "?", "prose"),
        ("long_parens", "(" * 1900 + "a:1.2" + ")" * 1900, "(" * 1900 + "b:1.2" + ")" * 1900, "tags"),
        ("long_abbrev", "Mr. " * 990 + "A", "Ms. " * 990 + "B", "prose"),
        ("long_says", " ".join(["says"] * 500), " ".join(['"x"'] * 500), "prose"),
        ("xml_unclosed", "<a>" * 1300 + "z", "<a>" * 1300 + "y", "xml"),
        ("xml_nested_ab", "<a><b>" * 650 + "z", "<a><b>" * 650 + "y", "xml"),
        ("dup_tags", ", ".join(["cat"] * 1000), ", ".join(["cat"] * 999 + ["dog"]), "tags"),
        ("overlapping_tags", ", ".join(["a" * 20] * 150), "a " * 1000, "tags"),
    ]
    for name, prompt, rw, style in cases:
        _assert_fast(f"check_rewrite:{name}", lambda p=prompt, r=rw, s=style: critic_validation._check_rewrite(r, p, [], s))
        _assert_fast(f"reordered:{name}", lambda p=prompt, r=rw, s=style: critic_reorder._reordered(r, p, s))
        _assert_fast(f"not_a_reorder:{name}", lambda p=prompt, r=rw, s=style: critic_reorder._not_a_reorder(r, p, s))
        _assert_fast(f"dropped:{name}", lambda p=prompt, r=rw, s=style: critic_validation.dropped_content(r, p, s))
        _assert_fast(f"locate:{name}", lambda p=prompt, r=rw: critic_validation.locate(r[:200], p))

    _assert_fast(
        "answer_json:think_flood",
        lambda: critic_validation._answer_json("</think>" * 3000 + '{"rewrite": "a"}'),
    )
    _assert_fast(
        "answer_json:unclosed_flood",
        lambda: critic_validation._answer_json("</think>{" * 1000 + '{"rewrite": "b"}'),
    )
    _assert_fast(
        "unwrapped:nested_quotes",
        lambda: critic_validation._unwrapped('"' + ' "a" ' * 700 + '"'),
    )
    _assert_fast(
        "added_words:2000",
        lambda: critic_validation._added_words(" ".join(f"z{i}" for i in range(2000)), ""),
    )


def test_fuzz_redos_issues_regexes():
    ctx = context_for()
    evil_inputs = [
        "prompt " + "very " * 800 + "short",
        "prompt " + "a " * 1500 + "10 words",
        "give the " + "word " * 800 + "description 5 words",
        "give the a b description of the c d " * 100,
        "add " + "recommended " * 1000 + "negative prompt",
        "subject " * 300 + "before " + "style " * 300,
        ("subject " + "word " * 500) * 2 + "first",
        "cut it down to " * 200 + "50 words",
        "do not " * 300 + "subject before style",
        "the " + "the " * 500 + "range",
        "negative prompt " + "is " * 500 + "x",
        "the " + "foo bar " * 300 + "has 5 words",
    ]
    for idx, text in enumerate(evil_inputs):
        issue = _make_issue(text, text, kind="order")
        _assert_fast(f"restated:{idx}", lambda i=issue: critic_issues._restated(i, ctx))
        _assert_fast(f"order_wants:{idx}", lambda i=issue: critic_issues._order_wants(i))
        _assert_fast(f"part_count:{idx}", lambda t=text: critic_issues._PART_COUNT.sub(" ", t))
        for rule, (_, pattern) in critic_issues._RESTATES.items():
            _assert_fast(f"restate:{rule}:{idx}", lambda p=pattern, t=text: p.search(t))


def test_fuzz_validate_never_accepts_unverified_rewrite_with_fake_lettering():
    rng = random.Random(6006)
    prompt = "a quiet library at dusk with warm lamps and wooden shelves"
    ctx = context_for(prompt=prompt)
    for _ in range(50):
        word = "".join(rng.choice(string.ascii_uppercase) for _ in range(rng.randint(4, 10)))
        quote_mark = rng.choice(['"', "'", "\u201c", "\u00ab"])
        closer = {'"': '"', "'": "'", "\u201c": "\u201d", "\u00ab": "\u00bb"}[quote_mark]
        rw = f"a quiet library with a poster reading {quote_mark}{word}{closer}"
        res = critic_validation.validate({"rewrite": rw}, ctx, prompt, model="test", seconds=0.1)
        assert res.rewrite is None

    # Adding many unrelated words sets rewrite_adds finding.
    padded = prompt + " " + " ".join(
        ["emerald", "glittering", "dramatic", "cinematic", "misty", "ancient", "velvet", "stormy"]
    )
    res_pad = critic_validation.validate({"rewrite": padded}, ctx, prompt, model="test", seconds=0.1)
    assert res_pad.rewrite == padded
    assert any(f.rule == "heuristic.rewrite_adds" for f in res_pad.rewrite_findings)
    assert any(
        isinstance(f, PromptFinding) and f.source == "heuristic" for f in res_pad.rewrite_findings
    )
