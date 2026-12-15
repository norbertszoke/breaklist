from datetime import date, datetime
from pathlib import Path

import pytest

from breaklist.importers.access_roster import parse_access_roster
from breaklist.importers.roster_xlsm import RosterFormatError

SRC = Path("EVALUATION_TOOL_NICOSIA.accdb")


def test_wide_layout_like_the_xlsm():
    columns = ["Position", "Name", "Month", "1", "2", "3", "Texas"]
    rows = [
        ["EXP", "NICOS, Anna ## 2000001", "Aug-26", 7.1, "R", 15, 1],
        ["SUP", "PAPAS, Petros 0090002", "Aug-26", "S", 11, 11, None],
        [None, None, None, None, None, None, None],  # empty row is ignored
    ]
    (roster,) = parse_access_roster(columns, rows, source=SRC)
    assert roster.month == date(2026, 8, 1) and roster.sheet_name == "ROSTER"
    anna, petros = roster.rows
    assert anna.name.staff_no == "2000001" and anna.role == "EXP" and anna.can_deal_texas
    assert anna.shifts == {date(2026, 8, 1): "7.1", date(2026, 8, 2): "R", date(2026, 8, 3): "15"}
    assert petros.role == "SUP" and not petros.can_deal_texas


def test_long_layout_with_separate_name_and_id_and_two_months():
    columns = ["StaffNo", "FullName", "Role", "WorkDate", "ShiftCode"]
    rows = [
        [2000001, "NICOS, Anna", "EXP", datetime(2026, 8, 31), "7"],
        [2000001, "NICOS, Anna", "EXP", datetime(2026, 9, 1), "TH19"],
        ["2000003", "LOUKA, Eleni", "HD", "2026-09-01", "R"],
    ]
    august, september = parse_access_roster(columns, rows, source=SRC)
    assert august.month == date(2026, 8, 1) and len(august.rows) == 1
    assert {r.name.full_name for r in september.rows} == {"NICOS, Anna", "LOUKA, Eleni"}
    eleni = next(r for r in september.rows if r.name.staff_no == "2000003")
    assert eleni.role == "HD" and eleni.shifts == {date(2026, 9, 1): "R"}


def test_wide_layout_without_month_uses_the_hint():
    columns = ["Employee", "D1", "D2"]
    rows = [["NICOS, Anna 2000001", 12, 12]]
    (roster,) = parse_access_roster(columns, rows, source=SRC, month_hint=date(2026, 2, 10))
    assert roster.month == date(2026, 2, 1) and roster.rows[0].shifts[date(2026, 2, 2)] == "12"


def test_unknown_layout_explains_what_is_missing():
    with pytest.raises(RosterFormatError, match="who is who"):
        parse_access_roster(["A", "B"], [["x", "y"]], source=SRC)
    with pytest.raises(RosterFormatError, match="shifts"):
        parse_access_roster(["Name"], [["NICOS, Anna 2000001"]], source=SRC)


def test_nicosia_import_is_kept_apart_from_limassol(services, sample_roster):
    from breaklist.schemas import LIST_PIT1, LIST_PIT6

    services.roster.import_file(sample_roster)  # Limassol
    limassol = len(services.employees.list_employees())

    services.switch_site("NICOSIA")
    assert services.employees.list_employees() == []
    assert services.stations.list_stations()  # Nicosia got its own default stations
    columns = ["Position", "Name", "Month", "3"]
    rows = [["EXP", "NICOS, Anna ## 2000001", "Aug-26", 7]]
    for parsed in parse_access_roster(columns, rows, source=SRC):
        services.roster.import_parsed(parsed)
    grid = services.breaklist.build_day(date(2026, 8, 3), LIST_PIT6)  # Nicosia = PIT 6
    assert [r.full_name for r in grid.rows] == ["NICOS, Anna"]
    assert grid.list_counts[LIST_PIT1] == 0

    services.switch_site("LIMASSOL")
    assert len(services.employees.list_employees()) == limassol
    names = {r.full_name for r in services.breaklist.build_day(date(2026, 8, 3), LIST_PIT1).rows}
    assert "NICOS, Anna" not in names
