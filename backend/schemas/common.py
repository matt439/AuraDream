"""Shared pure validators used across sidecar schema modules."""
from __future__ import annotations

import unicodedata


def has_control_chars(value: str) -> bool:
    """True when ``value`` contains any Unicode C0/C1 control character (``Cc``)."""
    return any(unicodedata.category(char) == "Cc" for char in value)
