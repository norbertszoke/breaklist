"""Station categories and color inheritance."""

from __future__ import annotations

import re

BREAK_CODE = "BR"
_PREFIX = re.compile(r"^[A-Za-z]+")


def normalize_station_code(code: str) -> str:
    return "".join(code.split()).upper()


def category_prefix(code: str) -> str:
    """``BD346`` → ``BD``, ``SRX290`` → ``SRX``, ``PIT`` → ``PIT``."""
    code = normalize_station_code(code)
    match = _PREFIX.match(code)
    return match.group(0) if match else code


def resolve_station_color(own_color: str | None, category_color: str | None) -> str | None:
    """Own color > category color > no color."""
    return own_color or category_color or None
