"""Shift code parsing.

A day cell in the roster can be:

* a numeric shift:  ``7``    → starts 07:00, 8 hours
                    ``7.1``  → starts 07:00, 10 hours (the ``.1`` suffix marks a 10-hour day)
* a Texas shift:    ``TH19`` / ``TH19.1`` → starts 19:00 (assumption: same rules as above)
* a day off:        ``R`` (rest), ``S``, ``H``, ``EX``, ``FEMG`` …  → no shift

On the break list the 15-minute slot before the shift is green (start marker) and
the slot at the end time is orange (no new position from there).
Example: shift 12 → 11:45 green, 20:00 orange.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

SLOT = timedelta(minutes=15)
NORMAL_HOURS = 8
LONG_HOURS = 10
LONG_SUFFIX = "1"

_NUMERIC = re.compile(r"^(?P<hour>\d{1,2})(?:\.(?P<suffix>\d))?$")
_TEXAS = re.compile(r"^TH(?P<hour>\d{1,2})(?:\.(?P<suffix>\d))?$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Shift:
    """A parsed working shift."""

    code: str
    start_hour: int
    hours: int
    is_texas: bool = False

    @property
    def is_long(self) -> bool:
        return self.hours == LONG_HOURS

    def start_on(self, day: date) -> datetime:
        return datetime.combine(day, time(hour=self.start_hour))

    def end_on(self, day: date) -> datetime:
        return self.start_on(day) + timedelta(hours=self.hours)

    def start_marker(self, day: date) -> datetime:
        """The green marker slot (the 15 minutes before the shift)."""
        return self.start_on(day) - SLOT

    def end_marker(self, day: date) -> datetime:
        """The orange marker slot (the end of the shift)."""
        return self.end_on(day)


def normalize_code(raw: object) -> str | None:
    """Excel cell value → normalized text code.

    Excel returns numbers as floats (``7.1``, ``20.0``); these become
    ``"7.1"`` and ``"20"``.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return str(raw)
    if isinstance(raw, float):
        if raw.is_integer():
            return str(int(raw))
        return f"{raw:.1f}"
    text = str(raw).strip()
    if not text:
        return None
    # a decimal comma ("7,1") also occurs
    if re.fullmatch(r"\d{1,2},\d", text):
        text = text.replace(",", ".")
    return text.upper()


def parse_shift(code: str | None) -> Shift | None:
    """Code → :class:`Shift`, or ``None`` for a day off / unknown code."""
    if not code:
        return None
    code = code.strip().upper()
    is_texas = False
    match = _NUMERIC.match(code)
    if match is None:
        match = _TEXAS.match(code)
        is_texas = match is not None
    if match is None:
        return None

    hour = int(match["hour"])
    if not 0 <= hour <= 23:
        return None

    suffix = match["suffix"]
    if suffix is None:
        hours = NORMAL_HOURS
    elif suffix == LONG_SUFFIX:
        hours = LONG_HOURS
    else:
        return None
    return Shift(code=code, start_hour=hour, hours=hours, is_texas=is_texas)
