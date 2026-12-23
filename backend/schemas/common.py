"""Shared pure validators used across sidecar schema modules."""
from __future__ import annotations

import unicodedata

from pydantic_core import PydanticCustomError


def has_control_chars(value: str) -> bool:
    """True when ``value`` contains any Unicode C0/C1 control character (``Cc``)."""
    return any(unicodedata.category(char) == "Cc" for char in value)


def positive_gallery_ids(value: list[int] | None) -> list[int] | None:
    """Refuse non-positive gallery ids in rerun selection requests."""
    if value is not None and any(image_id < 1 for image_id in value):
        raise ValueError("gallery ids start at 1")
    return value


def validate_strength_fraction(v: float | None) -> float | None:
    """Require a refine strength in ``(0, 1]`` (rejecting NaN)."""
    # A custom error, not a ValueError: pydantic prefixes those with "Value error, ".
    if v is not None and not 0.0 < v <= 1.0:
        raise PydanticCustomError(
            "strength_fraction",
            "{value} is not a fraction between 0 and 1: a strength is more than 0, "
            "and at 1 keeps nothing of the source",
            {"value": f"{v:g}"},
        )
    return v


def validate_multiple_of_16(v: int) -> int:
    """Require a dimension aligned to the VAE's 16-pixel grid."""
    if v % 16:
        below = v - v % 16
        raise PydanticCustomError(
            "multiple_of_16",
            "{value} is not a multiple of 16: {below} or {above}",
            {"value": v, "below": below, "above": below + 16},
        )
    return v
