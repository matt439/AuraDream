"""The search box's grammar: `key:value` terms as SQL predicates, the rest as text.

Pure functions over strings, shared by the gallery's `list_images`, the
resume prune, `clear --where` and `stats` through `storage`. Nothing here
touches the database; `storage` owns the queries these clauses go into.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import (
    MAX_EMAX, MIN_EMIN, ROUND_CEILING, ROUND_FLOOR, Context, Decimal, InvalidOperation,
)
from typing import Any, NamedTuple

# `schemas_generate.effective_true_cfg` in SQL, for the filter and the
# grouping that run in the database: the scale the negative prompt ran at,
# which on a row from before the column was `guidance_scale` whenever there
# was one.
TRUE_CFG_SQL = (
    "COALESCE(true_cfg, CASE WHEN negative_prompt IS NOT NULL AND negative_prompt <> '' "
    "THEN guidance_scale END)"
)
REFINE_SOURCE_SQL = (
    "COALESCE(refine, CASE WHEN json_valid(tiled_refine) THEN json_extract(tiled_refine, '$.source') END)"
)

# `key:value` in the search box. The column, and what a bare value means.
FILTERS: dict[str, tuple[str, Any]] = {
    # One image by the number the page names it by ("#12"), or a span of them:
    # "refine of #4" and the Refine dialog's title name ids the grid never
    # showed, and a pass's source could not be found from them.
    "id": ("id", int),
    "seed": ("seed", int),
    "steps": ("steps", int),
    "cfg": ("guidance_scale", float),
    # The scale the negative prompt ran at, through the same reading of older
    # rows the records get; `tcfg:none` is the images that ran without one.
    "tcfg": (TRUE_CFG_SQL, float),
    "mu": ("mu", float),
    "model": ("model_id", str),
    "quant": ("quantization", str),
    # The adapter by name - `lora:none` is everything rendered without one.
    "lora": ("lora", str),
    # A refine pass by the gallery id it started from - `refine:none` is the
    # direct renders - and by how far it was re-denoised.
    "refine": (REFINE_SOURCE_SQL, int),
    "strength": ("strength", float),
    # An inpaint by its mask's hash - a substring, so the 16 digits the A1111
    # line prints find it - and `mask:none` everything that is no inpaint.
    "mask": ("mask", str),
    # Handled by inpaint_clause: `inpaint:yes` / `inpaint:no`, the passes
    # that had a mask and the ones that did not, without a hash to type.
    "inpaint": ("mask", None),
    # Handled by outpaint_clause: `outpaint:yes` / `outpaint:no`. An outpaint
    # has a mask too, so `inpaint:yes outpaint:no` is the painted ones.
    "outpaint": ("outpaint", None),
    # Handled by maskcrop_clause: `maskcrop:yes` / `maskcrop:no`, the
    # inpaints and outpaints that ran only the masked area, and the rest.
    "maskcrop": ("mask_crop", None),
    "edit": ("edit", None),
    "job": ("job_id", str),
    "run": ("run_id", str),
    # Every image with these pixels - a substring, so a prefix of one is enough.
    "hash": ("content_hash", str),
    # Handled by date_clause: local calendar days, not a column with a cast.
    "date": ("created_at", None),
    # Handled by size_clause: `size:1024x1024`, the width and the height as
    # the facts list says them - the lightbox's search buttons write it.
    "size": ("width", None),
}
COMPARISONS = ("<=", ">=", "<", ">")
NULL_TOKENS = {"none", "null", "off"}
# Text keys whose `none` is NULL rather than a substring: `quant:none` is a
# stored mode (an unquantised load), so only `lora` reads it as "without".
NULLABLE_TEXT = {"lora", "mask"}
# SQLite's INTEGER: a number past it raises OverflowError at the query, not
# ValueError, and the routes answered 500.
SQLITE_INT = (-(2**63), 2**63 - 1)

# Actual megapixels use a million pixels. Build the binding limit by a tuple
# exponent shift, without division under a caller's Decimal context.
_MAX_AREA_MP = Decimal((0, tuple(int(digit) for digit in str(SQLITE_INT[1])), -6))


def date_clause(raw: str) -> tuple[str, list[Any]]:
    """One local day or an inclusive `date:YYYY-MM-DD..YYYY-MM-DD` range.

    Single days also accept `today` and `yesterday`; ranges use two ordered
    absolute calendar dates. Every resulting SQL interval stays half-open.

    A *local* day: `created_at` is UTC, and an overnight run crosses midnight
    in every timezone, so the day the user means is the one on their clock,
    converted here. Both bounds are local calendar midnights: a clock-change
    day can be shorter or longer than 24 hours. A half-open `>= start AND < end`
    rather than a LIKE prefix
    - the prefix cannot use the index and would need the UTC date, which is
    the wrong one for anything made after about 4 pm in the Americas or before
    breakfast east of Greenwich. The bounds are formatted the way the rows are
    (`isoformat()` of an aware datetime), so the string comparison is the
    time comparison.
    """
    from datetime import date, timedelta

    if ".." in raw:
        first, _separator, last = raw.partition("..")
        try:
            first_day = date.fromisoformat(first)
            last_day = date.fromisoformat(last)
            if first_day.isoformat() != first or last_day.isoformat() != last or first_day > last_day:
                raise ValueError
        except ValueError:
            raise ValueError(f"date: {raw!r} is not an ordered YYYY-MM-DD..YYYY-MM-DD range") from None
    else:
        lowered = raw.lower()
        if lowered == "today":
            day = date.today()
        elif lowered == "yesterday":
            day = date.today() - timedelta(days=1)
        else:
            try:
                day = date.fromisoformat(raw)
            except ValueError:
                raise ValueError(f"date: {raw!r} is not YYYY-MM-DD, today or yesterday") from None
        first_day = last_day = day
    try:
        midnight = datetime.combine(first_day, datetime.min.time())
        next_midnight = datetime.combine(last_day + timedelta(days=1), datetime.min.time())
        start = midnight.astimezone(timezone.utc)
        end = next_midnight.astimezone(timezone.utc)
    except (OverflowError, OSError):
        raise ValueError(f"date: {raw!r} is out of range") from None
    return "created_at >= ? AND created_at < ?", [start.isoformat(), end.isoformat()]


def _area_clause(raw: str, operator: str, number: str) -> tuple[str, list[Any]]:
    """An exact actual-MP comparison, without multiplying stored dimensions."""
    context = Context(
        prec=len(str(SQLITE_INT[1])), rounding=ROUND_FLOOR, Emin=MIN_EMIN, Emax=MAX_EMAX,
        capitals=1, clamp=0, flags=[], traps=[InvalidOperation],
    )
    try:
        amount = Decimal(number, context=context)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError(f"size: {raw!r} needs a finite nonnegative MP threshold") from None
    if not amount.is_finite() or (amount.is_signed() and not amount.is_zero()):
        raise ValueError(f"size: {raw!r} needs a finite nonnegative MP threshold")
    if amount > _MAX_AREA_MP:
        raise ValueError(f"size: {raw!r} is out of range")
    try:
        if amount.is_zero():
            pixels = Decimal(0, context=context)
        else:
            parts = amount.as_tuple()
            assert isinstance(parts.exponent, int)  # finite values have integer exponents
            pixels = Decimal((0, parts.digits, parts.exponent + 6), context=context)
        rounding = ROUND_FLOOR if operator in {">", "<="} else ROUND_CEILING
        bound = int(pixels.to_integral_value(rounding=rounding, context=context))
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError(f"size: {raw!r} is out of range") from None
    if operator in {">=", "<"}:
        bound -= 1  # Python integer subtraction, independent of Decimal precision
    comparison = ">" if operator in {">", ">="} else "<="
    return (
        "(typeof(width) = 'integer' AND typeof(height) = 'integer' "
        f"AND width > 0 AND height > 0 AND width {comparison} (? / height))",
        [bound],
    )


def size_clause(raw: str) -> tuple[str, list[Any]]:
    """Exact dimensions, orientation or a comparison against actual MP area."""
    orientation = {
        "portrait": "width < height",
        "landscape": "width > height",
        "square": "width = height",
    }.get(raw.lower())
    if orientation is not None:
        return orientation, []

    if raw.lower().endswith("mp"):
        for operator in COMPARISONS:
            if raw.startswith(operator):
                return _area_clause(raw, operator, raw[len(operator):-2])

    width, sep, height = raw.lower().replace("×", "x").partition("x")
    if not sep or not width.isdigit() or not height.isdigit():
        raise ValueError(f"size: {raw!r} is not WIDTHxHEIGHT")
    return "(width = ? AND height = ?)", [_in_range("size", raw, int(width)), _in_range("size", raw, int(height))]


def _yes_no_clause(key: str, column: str, raw: str) -> tuple[str, list[Any]]:
    lowered = raw.lower()
    if lowered in {"yes", "true", "1"}:
        return f"{column} IS NOT NULL", []
    if lowered in {"no", "false", "0"} or lowered in NULL_TOKENS:
        return f"{column} IS NULL", []
    raise ValueError(f"{key}: {raw!r} is not yes or no")


def outpaint_clause(raw: str) -> tuple[str, list[Any]]:
    """`outpaint:yes` and `outpaint:no`: an outpaint's spec on the row or
    none. Every outpaint is an inpaint too (`inpaint:yes`), mechanically."""
    return _yes_no_clause("outpaint", "outpaint", raw)


def maskcrop_clause(raw: str) -> tuple[str, list[Any]]:
    """`maskcrop:yes` and `maskcrop:no`: a pass that denoised only the
    masked area (its spec on the row), or none. Only ever an inpaint or an
    outpaint, so `maskcrop:no inpaint:yes` is the whole-picture inpaints."""
    return _yes_no_clause("maskcrop", "mask_crop", raw)


def inpaint_clause(raw: str) -> tuple[str, list[Any]]:
    """`inpaint:yes` (or `true`, `1`) and `inpaint:no` (`false`, `0`, `none`):
    a mask on the row or none. The mask is only ever set beside a source, so
    `inpaint:no refine:>0` is the ordinary and tiled Refine passes."""
    lowered = raw.lower()
    if lowered in {"yes", "true", "1"}:
        return "mask IS NOT NULL", []
    if lowered in {"no", "false", "0"} or lowered in NULL_TOKENS:
        return "mask IS NULL", []
    raise ValueError(f"inpaint: {raw!r} is not yes or no")


def filter_clause(key: str, raw: str) -> tuple[str, list[Any]]:
    """One `key:value` term as SQL. Raises ValueError on a value that is not one.

    Exact (`cfg:0.5`), comparison (`steps:>=8`), range (`cfg:0-1`) or `none`,
    which is the only way to ask for the images that ran without a mu at all -
    `mu:0` is a different image and SQL will not match NULL with either. A
    text key matches a substring, or with a leading `=` the whole value;
    `lora:none` is the images rendered without an adapter (`lora:=none` is
    one named "none").
    """
    if key == "date":
        return date_clause(raw)
    if key == "size":
        return size_clause(raw)
    if key == "inpaint":
        return inpaint_clause(raw)
    if key == "outpaint":
        return outpaint_clause(raw)
    if key == "maskcrop":
        return maskcrop_clause(raw)
    if key == "edit":
        return _yes_no_clause("edit", "edit", raw)
    if key == "refine" and raw.lower() in NULL_TOKENS:
        # An unresolved tiled source still describes a pass.
        return "(refine IS NULL AND tiled_refine IS NULL)", []
    column, cast = FILTERS[key]
    if cast is str:
        # `model:=<id>` is the whole id, exactly - the gallery's own checkpoint
        # scope in the box's words, where `model:circlestone-labs/Anima` is a
        # substring of Anima@aesthetic-v1.1 too. The Models picker's See all
        # writes it, so the grid it opens is the strip it came from.
        if raw.startswith("="):
            if raw == "=":
                raise ValueError(f"{key}: '=' names no value")
            return f"{column} = ?", [raw[1:]]
        if key in NULLABLE_TEXT and raw.lower() in NULL_TOKENS:
            return f"{column} IS NULL", []
        return rf"{column} LIKE ? ESCAPE '\'", [f"%{like_escape(raw)}%"]
    if raw.lower() in NULL_TOKENS:
        return f"{column} IS NULL", []
    for operator in COMPARISONS:
        if raw.startswith(operator):
            return f"{column} {operator} ?", [_cast(cast, key, raw[len(operator):])]
    # A whole float may contain an exponent sign: the Sampling facts write
    # `cfg:1e-7` and `mu:1e-7`. Try that scalar before interpreting a hyphen
    # as a range; failed casts retain the existing range/error grammar below.
    if cast is float:
        try:
            scalar = _cast(cast, key, raw)
        except ValueError:
            pass
        else:
            return f"{column} = ?", [scalar]
    # A range borrows the grid's own spelling, so `cfg:0-1` reads the same in
    # the search box as it does in the axis that produced those images.
    low, dash, high = raw.partition("-")
    if dash and low and high:
        return f"{column} BETWEEN ? AND ?", [_cast(cast, key, low), _cast(cast, key, high)]
    return f"{column} = ?", [_cast(cast, key, raw)]


def _cast(cast: type[int] | type[float], key: str, raw: str) -> int | float:
    try:
        value = cast(raw)
    except ValueError:
        raise ValueError(f"{key}: {raw!r} is not a number") from None
    return _in_range(key, raw, value) if isinstance(value, int) else value


def _in_range(key: str, raw: str, value: int) -> int:
    if not SQLITE_INT[0] <= value <= SQLITE_INT[1]:
        raise ValueError(f"{key}: {raw!r} is out of range")
    return value


class SearchTerms(NamedTuple):
    """The box read whole: SQL predicates with their parameters, the words
    left for the full-text index, and the words excluded from it."""

    clauses: list[str]
    params: list[Any]
    words: list[str]
    excluded: list[str]


def exclusion(token: str) -> str | None:
    """The operand of an exclusion (`-word`, `-key:value`), or None.

    One leading `-` and at least one more character that is not a `-`: a lone
    `-` and `--ar` stay free text, as a quoted `"-x"` does, and a `-` inside a
    value (`cfg:0-1`, `seed:-5`) is the value grammar's.
    """
    if len(token) > 1 and token[0] == "-" and token[1] != "-":
        return token[1:]
    return None


def _filter_term(token: str) -> tuple[str, list[Any]] | None:
    key, sep, raw = token.partition(":")
    if sep and raw and key.lower() in FILTERS:
        return filter_clause(key.lower(), raw)
    return None


def parse_search(search: str) -> SearchTerms:
    """Split the box into SQL predicates, free words and excluded words.

    Anything that is not a known `key:value` stays free text, so a prompt that
    happens to contain a colon still searches for itself. `-key:value` is the
    complement of `key:value`, read by the same `filter_clause` (so the same
    values are refused): a row whose clause is NULL - `lora LIKE ?` on a row
    without a LoRA - did not match the term, so it is kept, and under the same
    other terms `X` and `-X` count every row exactly once. Any other `-word`
    is an excluded word for the full-text index.
    """
    clauses: list[str] = []
    params: list[Any] = []
    words: list[str] = []
    excluded: list[str] = []
    for token in search.split():
        operand = exclusion(token)
        term = _filter_term(token if operand is None else operand)
        if term is not None:
            clause, values = term
            clauses.append(clause if operand is None else f"COALESCE(({clause}), 0) = 0")
            params.extend(values)
        elif operand is None:
            words.append(token)
        else:
            excluded.append(operand)
    return SearchTerms(clauses, params, words, excluded)


def split_search(search: str) -> tuple[list[str], list[Any], str]:
    """`parse_search`'s predicates and its free words as one string; the
    excluded words are left out, so read the box through `parse_search`
    wherever they matter."""
    terms = parse_search(search)
    return terms.clauses, terms.params, " ".join(terms.words)


def _word_char(c: str) -> bool:
    return c.isalnum()


def word_match(prompt: str | None, word: str, prefix: int) -> int:
    """Whether `prompt` holds `word` literally (case aside) where a word
    starts, and - unless `prefix` - where one ends too: a free word from its
    first letters (`drag` finds dragon, not snapdragon), an exclusion whole
    (`-drag` leaves out "drag race", not dragon). An edge that is itself
    punctuation (`26"`) needs no boundary; the quote stays literal.

    The search's fallback when a word's odd double quote breaks the MATCH
    (`list_images`), as near the index's prefix and exact matches as a
    literal search gets: a LIKE substring there turned `-drag` into a
    leave-out of every dragon too (GAL#25).
    """
    if not prompt or not word:
        return 0
    text, want = prompt.lower(), word.lower()
    start_bound, end_bound = _word_char(want[0]), not prefix and _word_char(want[-1])
    at = text.find(want)
    while at >= 0:
        end = at + len(want)
        if not (start_bound and at > 0 and _word_char(text[at - 1])) and not (
                end_bound and end < len(text) and _word_char(text[end])):
            return 1
        at = text.find(want, at + 1)
    return 0


def like_escape(term: str) -> str:
    r"""Neutralise LIKE wildcards, for use with ESCAPE '\'."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def strict_scope(search: str | None) -> tuple[list[str], list[Any]]:
    """The search box's `key:value` terms and their exclusions as predicates,
    and nothing else.

    For the paths where a fuzzy match is a hazard - a delete, a statistic.
    `list_images`' fallback changes the predicate's semantics on any
    token with an odd quote, and a destructive filter resolved through a fuzzy
    index should not be confirmed blind: free text is refused, not matched,
    and so is an excluded word, which goes through the same index. A
    `-key:value` is exact SQL and is taken (Matt, 2026-10-29: option A of
    docs/maintainer/plans/plan-search-exclusion.md).
    """
    return _strict_terms(search, free_words=False)


def fts_prefix_match(words: list[str]) -> str:
    """The full-text MATCH of the gallery's free words: each a quoted phrase
    with FTS5's prefix star (GAL#25), so `fox` also takes foxglove and foxes.
    `storage.list_images` and Delete unstarred's scope share it."""
    return " ".join('"' + t.replace('"', '""') + '"*' for t in words)


def unstarred_scope(search: str | None) -> tuple[list[str], list[Any]]:
    """The page's Delete unstarred scope (GAL#31, Matt 2026-11-13):
    `strict_scope`'s terms and exclusions plus positive free words, matched
    as the gallery matches them (`fts_prefix_match`), so the count the dialog
    shows is of the images the grid listed. A word with an odd double quote,
    which the gallery matches through its literal fallback instead, and an
    excluded word stay refused; `clear --where` stays `strict_scope`.
    """
    return _strict_terms(search, free_words=True)


def _strict_terms(search: str | None, *, free_words: bool) -> tuple[list[str], list[Any]]:
    if not search or not search.strip():
        return [], []
    if "\x00" in search:
        raise ValueError("search query cannot contain a NUL byte")
    terms = parse_search(search)
    if terms.words and not free_words:
        raise ValueError(f"key:value terms only; {' '.join(terms.words)!r} is free text")
    quoted = [word for word in terms.words if '"' in word]
    if quoted:
        raise ValueError(
            f"{' '.join(quoted)!r} contains a double quote, which the gallery matches literally, "
            "not through its index; take the quote out"
        )
    if terms.excluded:
        said = " ".join(f"-{word}" for word in terms.excluded)
        if free_words:
            raise ValueError(f"{said!r} is an excluded word, which a delete's scope never takes")
        raise ValueError(f"{said!r} is free text; strict scopes take key:value terms and their exclusions")
    clauses, params = list(terms.clauses), list(terms.params)
    if terms.words:
        clauses.append("id IN (SELECT rowid FROM images_fts WHERE images_fts MATCH ?)")
        params.append(fts_prefix_match(terms.words))
    return clauses, params
