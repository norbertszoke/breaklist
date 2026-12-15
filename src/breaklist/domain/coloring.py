"""Break list cell coloring rules – pure logic, no UI or database.

Priority (strongest first):

1. Continuous work since the last BR:
   positions 1–4  → the station's own / category color
   positions 5–8  → orange
   position 9+    → dark brown, until the next BR
2. The station's own color
3. The station category's color
4. No color

Other markers:

* BR cell → break color (yellow)
* slot before the shift → green start marker, end of shift → orange end marker
* overtime: anything written into the end marker (the first overtime quarter) keeps the orange
  end color; later overtime quarters follow the normal rules. Every slot from the shift end on
  is flagged ``overtime``.
* two consecutive BRs (double break) → the shift cell turns yellow
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from breaklist.domain.shifts import SLOT
from breaklist.domain.stations import BREAK_CODE


class CellKind(StrEnum):
    OFF = "off"  # outside the shift
    START_MARKER = "start"  # green: slot before the shift
    END_MARKER = "end"  # orange: end of the shift
    EMPTY = "empty"  # within the shift, not assigned yet
    BREAK = "break"
    STATION = "station"


@dataclass(frozen=True, slots=True)
class ColorRules:
    orange_after: int = 4
    brown_after: int = 8
    color_orange: str = "#FB8C00"
    color_brown: str = "#6D4C41"
    color_break: str = "#FFE45C"
    color_start_marker: str = "#43A047"
    color_end_marker: str = "#F4511E"
    color_double_break: str = "#FFE45C"


@dataclass(frozen=True, slots=True)
class CellStyle:
    kind: CellKind
    code: str | None = None
    bgcolor: str | None = None
    color: str | None = None
    run_length: int = 0  # position number since the last break (STATION only)
    overtime: bool = False  # a station written at / after the end of the shift


def is_overtime_slot(slot: datetime, shift_window: tuple[datetime, datetime] | None) -> bool:
    """The slot lies at or after the end of the shift (the end marker is the first one)."""
    return shift_window is not None and slot >= shift_window[1]


def needs_overtime_warning(
    slot: datetime,
    shift_window: tuple[datetime, datetime] | None,
    new_code: str | None,
    old_code: str | None,
    no_overtime: bool,
) -> bool:
    """Ask before giving overtime to someone who may no longer do overtime officially.

    Only for a new working position (not BR, not clearing) after the shift ended, and only if
    the cell did not hold a position already (that one was confirmed before).
    """
    if not no_overtime or not new_code or new_code == BREAK_CODE:
        return False
    if not is_overtime_slot(slot, shift_window):
        return False
    return not old_code or old_code == BREAK_CODE


def text_color_for(bgcolor: str | None) -> str | None:
    """Readable text color for a background (white on dark backgrounds)."""
    if not bgcolor or not bgcolor.startswith("#") or len(bgcolor) not in (7, 9):
        return None
    hex_part = bgcolor[-6:]
    try:
        r, g, b = (int(hex_part[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None
    luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    return "#000000" if luminance > 0.55 else "#FFFFFF"


def _station_style(
    code: str, run: int, station_color: Callable[[str], str | None], rules: ColorRules
) -> CellStyle:
    if run > rules.brown_after:
        bg = rules.color_brown
    elif run > rules.orange_after:
        bg = rules.color_orange
    else:
        bg = station_color(code)
    return CellStyle(
        kind=CellKind.STATION, code=code, bgcolor=bg, color=text_color_for(bg), run_length=run
    )


def compute_row_styles(
    slots: Sequence[datetime],
    assignments: Mapping[datetime, str],
    shift_window: tuple[datetime, datetime] | None,
    station_color: Callable[[str], str | None],
    rules: ColorRules | None = None,
) -> list[CellStyle]:
    """All cell styles of one employee for one day.

    ``assignments``: slot start → station code (or ``"BR"``).
    ``shift_window``: (shift start, shift end) or ``None``.
    An empty (not yet assigned) slot neither counts towards continuous work nor
    resets it – only a BR resets the counter.
    """
    rules = rules or ColorRules()
    styles: list[CellStyle] = []
    run = 0
    for slot in slots:
        code = assignments.get(slot)
        if code == BREAK_CODE:
            run = 0
            styles.append(
                CellStyle(
                    kind=CellKind.BREAK,
                    code=BREAK_CODE,
                    bgcolor=rules.color_break,
                    color=text_color_for(rules.color_break),
                )
            )
            continue
        if code:
            run += 1
            style = _station_style(code, run, station_color, rules)
            if is_overtime_slot(slot, shift_window):
                if slot == shift_window[1]:  # first overtime quarter: keeps the end color
                    bg = rules.color_end_marker
                    style = replace(style, bgcolor=bg, color=text_color_for(bg))
                style = replace(style, overtime=True)
            styles.append(style)
            continue
        styles.append(_empty_style(slot, shift_window, rules))
    return styles


def _empty_style(
    slot: datetime, shift_window: tuple[datetime, datetime] | None, rules: ColorRules
) -> CellStyle:
    if shift_window is None:
        return CellStyle(kind=CellKind.OFF)
    start, end = shift_window
    if slot == start - SLOT:
        return CellStyle(kind=CellKind.START_MARKER, bgcolor=rules.color_start_marker)
    if slot == end:
        return CellStyle(kind=CellKind.END_MARKER, bgcolor=rules.color_end_marker)
    if start <= slot < end:
        return CellStyle(kind=CellKind.EMPTY)
    return CellStyle(kind=CellKind.OFF)


def has_double_break(slots: Sequence[datetime], assignments: Mapping[datetime, str]) -> bool:
    """Whether there are two consecutive BR slots."""
    previous_was_break = False
    for slot in slots:
        is_break = assignments.get(slot) == BREAK_CODE
        if is_break and previous_was_break:
            return True
        previous_was_break = is_break
    return False
