"""Daily summaries of the break list – pure logic.

Every cell is a 15-minute slot, so time on a kind of position = number of its cells × 15 min.
HD time = cells whose station category is one of the HD categories (``HD10`` → ``HD``).
"""

from __future__ import annotations

from collections.abc import Iterable

from breaklist.domain.shifts import SLOT
from breaklist.domain.stations import BREAK_CODE, category_prefix

SLOT_MINUTES = int(SLOT.total_seconds() // 60)


def is_category(code: str | None, categories: Iterable[str]) -> bool:
    """``HD10`` belongs to ``HD``; BR and empty cells belong to nothing."""
    if not code or code == BREAK_CODE:
        return False
    wanted = {c.strip().upper() for c in categories if c and c.strip()}
    return category_prefix(code).upper() in wanted


def category_minutes(codes: Iterable[str | None], categories: Iterable[str]) -> int:
    """Minutes spent on positions of the given categories (e.g. HD)."""
    categories = list(categories)
    return sum(SLOT_MINUTES for code in codes if is_category(code, categories))


def position_minutes(codes: Iterable[str | None]) -> int:
    """Minutes on any position (every filled cell except BR)."""
    return sum(SLOT_MINUTES for code in codes if code and code != BREAK_CODE)


def break_minutes(codes: Iterable[str | None]) -> int:
    return sum(SLOT_MINUTES for code in codes if code == BREAK_CODE)


def format_hours(minutes: int) -> str:
    """``225`` → ``"3:45"``; ``0`` → ``"0:00"``."""
    return f"{minutes // 60}:{minutes % 60:02d}"


def excel_time(minutes: int) -> float:
    """Minutes as an Excel time value (fraction of a day): shown as ``3:45`` with the
    ``[h]:mm`` number format, and SUM still works (also beyond 24 hours)."""
    return minutes / (24 * 60)


EXCEL_HOURS_FORMAT = "[h]:mm"
