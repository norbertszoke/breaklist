from datetime import date

import pytest
from openpyxl import Workbook

from breaklist.importers.roster_xlsm import RosterFormatError, parse_month, read_roster


def test_parse_month_variants():
    assert parse_month("Aug-26") == date(2026, 8, 1)
    assert parse_month("August 2026") == date(2026, 8, 1)
    assert parse_month(None) is None


def test_reads_sample_roster(sample_roster, sample_month):
    roster = read_roster(sample_roster)
    assert roster.month == sample_month
    assert len(roster.days) == 31
    assert roster.days[0] == date(2026, 8, 1)
    assert len(roster.rows) == 30
    first = roster.rows[0]
    assert first.excel_row == 3
    assert first.role in {"EXP", "SUP", "HD", "TH"}
    assert len(first.name.staff_no) == 7
    assert len(first.shifts) == 31


def test_texas_column_and_text_month(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["I2"] = "Aug-26"
    ws["J1"], ws["J2"] = "Sat", 1
    ws["K1"], ws["K2"] = "Sun", 2
    ws["A3"], ws["I3"], ws["J3"], ws["K3"], ws["AS3"] = "EXP", "TEST, Alex ## 1000001", 7.1, "R", 1
    ws["A4"], ws["I4"], ws["J4"] = "SUP", "SAMPLE, Anna 0091234", 15
    path = tmp_path / "mini.xlsm"
    wb.save(path)

    roster = read_roster(path)
    assert roster.days == [date(2026, 8, 1), date(2026, 8, 2)]
    alex, anna = roster.rows
    assert alex.can_deal_texas and not anna.can_deal_texas
    assert alex.shifts == {date(2026, 8, 1): "7.1", date(2026, 8, 2): "R"}
    assert anna.name.staff_no == "0091234" and anna.role == "SUP"


def test_rejects_wrong_layout(tmp_path):
    wb = Workbook()
    wb.active["A1"] = "something else"
    path = tmp_path / "bad.xlsx"
    wb.save(path)
    with pytest.raises(RosterFormatError):
        read_roster(path)


# ------------------------------------------------------------------ choosing the tab
def _two_tab_roster(tmp_path):
    """The demo roster with an extra "Notes" tab in front, open when saved."""
    from openpyxl import load_workbook

    from breaklist.devtools.demo_data import build_demo_roster

    source = build_demo_roster(tmp_path / "demo.xlsm")
    wb = load_workbook(source)
    roster_tab = wb.worksheets[0].title
    notes = wb.create_sheet("Notes", 0)
    notes["A1"] = "not a roster"
    wb.active = 0
    path = tmp_path / "two_tabs.xlsx"
    wb.save(path)
    return path, roster_tab


def test_list_and_choose_the_roster_tab(tmp_path):
    import pytest

    from breaklist.importers.roster_xlsm import (
        RosterFormatError,
        guess_sheet,
        list_sheets,
        read_roster,
    )

    path, roster_tab = _two_tab_roster(tmp_path)
    sheets = list_sheets(path)
    assert [s.name for s in sheets] == ["Notes", roster_tab]
    assert sheets[0].is_active and not sheets[0].looks_like_roster
    assert sheets[1].month is not None
    assert guess_sheet(sheets) == roster_tab  # the roster tab, not the open "Notes"
    assert guess_sheet(sheets, remembered="Notes") == "Notes"
    assert guess_sheet(sheets, remembered="gone") == roster_tab

    assert read_roster(path).sheet_name == roster_tab  # automatic
    assert read_roster(path, sheet_name=roster_tab).rows
    with pytest.raises(RosterFormatError, match="no month"):
        read_roster(path, sheet_name="Notes")
    with pytest.raises(RosterFormatError, match="no tab named"):
        read_roster(path, sheet_name="Missing")


def test_auto_refresh_falls_back_when_the_tab_was_renamed(services, tmp_path):
    path, _roster_tab = _two_tab_roster(tmp_path)
    services.settings.update(last_roster_path=str(path), roster_sheet="Old name")
    report = services.auto_refresh.run()
    assert report.imported and not report.problems
