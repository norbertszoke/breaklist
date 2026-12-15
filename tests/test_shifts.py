from datetime import date, datetime

import pytest

from breaklist.domain.shifts import normalize_code, parse_shift

DAY = date(2026, 8, 10)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (7, "7"),
        (7.0, "7"),
        (7.1, "7.1"),
        (13.1, "13.1"),
        ("r", "R"),
        (" TH19 ", "TH19"),
        ("7,1", "7.1"),
        (None, None),
        ("", None),
    ],
)
def test_normalize_code(raw, expected):
    assert normalize_code(raw) == expected


def test_eight_hour_shift_markers():
    shift = parse_shift("12")
    assert shift is not None and shift.hours == 8
    assert shift.start_marker(DAY) == datetime(2026, 8, 10, 11, 45)
    assert shift.end_marker(DAY) == datetime(2026, 8, 10, 20, 0)


def test_ten_hour_shift():
    shift = parse_shift("7.1")
    assert shift is not None and shift.is_long
    assert shift.end_on(DAY) == datetime(2026, 8, 10, 17, 0)


def test_night_shift_crosses_midnight():
    shift = parse_shift("23")
    assert shift.end_on(DAY) == datetime(2026, 8, 11, 7, 0)


def test_texas_shift():
    shift = parse_shift("TH19")
    assert shift is not None and shift.is_texas and shift.start_hour == 19


@pytest.mark.parametrize("code", ["R", "S", "H", "EX", "FEMG", "7.5", "25", None])
def test_non_working_codes(code):
    assert parse_shift(code) is None
