from datetime import date, datetime

from breaklist.domain.coloring import (
    CellKind,
    ColorRules,
    compute_row_styles,
    has_double_break,
    text_color_for,
)
from breaklist.domain.shifts import parse_shift
from breaklist.domain.slots import slot_range

DAY = date(2026, 8, 10)
RULES = ColorRules()
SHIFT = parse_shift("12")
WINDOW = (SHIFT.start_on(DAY), SHIFT.end_on(DAY))
SLOTS = slot_range(SHIFT.start_marker(DAY), SHIFT.end_marker(DAY))


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 10, hour, minute)


def fill(start: datetime, codes: list[str]) -> dict[datetime, str]:
    return {slot: code for slot, code in zip(slot_range(start, at(23)), codes, strict=False)}


def colors(code: str) -> str | None:
    return {"BD346": "#00FF00", "UT6": None}.get(code, "#123456")


def styles_for(assignments):
    return compute_row_styles(SLOTS, assignments, WINDOW, colors, RULES)


def test_markers_for_empty_shift():
    styles = styles_for({})
    assert styles[0].kind is CellKind.START_MARKER  # 11:45
    assert styles[-1].kind is CellKind.END_MARKER  # 20:00
    assert all(s.kind is CellKind.EMPTY for s in styles[1:-1])


def test_first_four_use_station_color_then_orange_then_brown():
    styles = styles_for(fill(at(12), ["BD346"] * 10))
    worked = styles[1:11]
    assert [s.bgcolor for s in worked[:4]] == ["#00FF00"] * 4
    assert [s.bgcolor for s in worked[4:8]] == [RULES.color_orange] * 4
    assert [s.bgcolor for s in worked[8:10]] == [RULES.color_brown] * 2


def test_break_resets_run():
    codes = ["BD346"] * 5 + ["BR"] + ["BD346"] * 2
    styles = styles_for(fill(at(12), codes))
    assert styles[5].bgcolor == RULES.color_orange  # 5th position
    assert styles[6].kind is CellKind.BREAK
    assert styles[7].bgcolor == "#00FF00"  # 1st again after BR


def test_empty_slot_does_not_reset_run():
    assignments = fill(at(12), ["BD346"] * 4)
    assignments[at(13, 15)] = "BD346"  # 13:00 empty, 13:15 is the 5th
    styles = styles_for(assignments)
    assert styles[SLOTS.index(at(13))].kind is CellKind.EMPTY
    assert styles[SLOTS.index(at(13, 15))].bgcolor == RULES.color_orange


def test_station_without_color():
    styles = styles_for(fill(at(12), ["UT6"]))
    assert styles[1].kind is CellKind.STATION and styles[1].bgcolor is None


def test_double_break_detection():
    assert has_double_break(SLOTS, fill(at(15), ["BR", "BR"]))
    assert not has_double_break(SLOTS, fill(at(15), ["BR", "UT6", "BR"]))


def test_text_color_for_contrast():
    assert text_color_for("#6D4C41") == "#FFFFFF"
    assert text_color_for("#FFE45C") == "#000000"
    assert text_color_for(None) is None
