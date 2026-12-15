"""Daily summary (HD hours) and the Excel export of a day's break list."""

from datetime import datetime, timedelta

from openpyxl import load_workbook

from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo
from breaklist.domain.summary import (
    EXCEL_HOURS_FORMAT,
    break_minutes,
    category_minutes,
    excel_time,
    format_hours,
    is_category,
    position_minutes,
)


def test_summary_rules():
    codes = ["HD10", "HD10", "BR", "AR12", None, "hd3", "BR"]
    assert is_category("HD10", ["HD"]) and is_category("hd3", ["hd"])
    assert not is_category("BR", ["HD"]) and not is_category(None, ["HD"])
    assert not is_category("AR12", ["HD"])
    assert category_minutes(codes, ["HD"]) == 45
    assert position_minutes(codes) == 60
    assert break_minutes(codes) == 30
    assert format_hours(225) == "3:45" and format_hours(0) == "0:00"
    assert excel_time(225) * 24 * 60 == 225  # an Excel time value
    assert EXCEL_HOURS_FORMAT == "[h]:mm"


def _demo(services, tmp_path):
    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    return services.breaklist.build_day(DEMO_DAY, "PIT1")


def test_day_summary_counts_hd_time(services, tmp_path):
    grid = _demo(services, tmp_path)
    row = grid.visible_rows[3]
    start = row.shift_window[0]
    for i in range(6):  # 1.5 hours on HD10
        services.breaklist.set_assignment(
            DEMO_DAY, row.employee_id, start + timedelta(minutes=15 * i), "HD10"
        )
    summary = services.reports.day_summary(DEMO_DAY)
    person = next(p for _, p in summary.hd_people if p.name.startswith(row.full_name))
    assert person.hd_minutes >= 90
    assert summary.hd_minutes == sum(p.hd_minutes for _, p in summary.hd_people)
    assert [p.pit for p in summary.pits][:2] == ["PIT1", "PIT4"]
    assert summary.hd_people == sorted(
        summary.hd_people, key=lambda item: (-item[1].hd_minutes, item[1].name)
    )

    # another category can count as HD too (Settings)
    services.settings.update(hd_categories=["HD", "AR"])
    assert services.reports.day_summary(DEMO_DAY).hd_minutes > summary.hd_minutes


def test_export_any_day_to_excel(services, tmp_path):
    grid = _demo(services, tmp_path)
    target = tmp_path / "out" / "day"  # no extension → .xlsx is added
    saved = services.reports.export_day(DEMO_DAY, target)
    assert saved.name == "day.xlsx" and saved.exists()
    assert services.settings.load().last_export_dir == str(saved.parent)
    assert services.reports.default_file_name(DEMO_DAY) == "Break list Limassol 2026-08-05.xlsx"

    wb = load_workbook(saved)
    assert wb.sheetnames[0] == "Summary"
    assert "PIT 1 Dealers" in wb.sheetnames and "PIT 4 Supervisors" in wb.sheetnames
    ws = wb["PIT 1 Dealers"]
    assert ws.freeze_panes == "C2"
    assert ws["A1"].value == "Name" and ws["C1"].value == f"{grid.slots[0]:%H:%M}"
    assert ws.max_row == len(grid.visible_rows) + 1
    first = grid.visible_rows[0]
    assert ws["A2"].value == first.display_name and ws["B2"].value == first.shift_code
    # a filled cell keeps its text and color
    r, row = next(
        (i, r)
        for i, r in enumerate(grid.visible_rows, start=2)
        if any(c.code and c.bgcolor for c in r.cells)
    )
    c, style = next((i, s) for i, s in enumerate(row.cells, start=3) if s.code and s.bgcolor)
    cell = ws.cell(row=r, column=c)
    assert cell.value == style.code
    assert cell.fill.fgColor.rgb.endswith(style.bgcolor[-6:].upper())

    summary = wb["Summary"]
    assert summary["D2"].value == "HD hours total"
    headers = [summary.cell(row=4, column=i).value for i in range(1, 8)]
    assert headers[:5] == ["Pit", "Name", "Shift", "Double break", "HD hours"]
    totals = [
        summary.cell(row=i, column=5).value
        for i in range(5, summary.max_row + 1)
        if str(summary.cell(row=i, column=2).value).endswith(" total")
    ]
    assert totals and all(str(t).startswith("=SUM(E") for t in totals)
    # hours are shown as h:mm (e.g. 3:45), never as decimal hours
    assert summary["E2"].number_format == "[h]:mm"
    for i in range(5, summary.max_row + 1):
        for col in (5, 6, 7):
            cell = summary.cell(row=i, column=col)
            if cell.value is not None:
                assert cell.number_format == "[h]:mm"
    names = {str(summary.cell(row=i, column=2).value): i for i in range(5, summary.max_row)}
    jevtic = next(i for name, i in names.items() if name.startswith("JEVTIC"))
    value = summary.cell(row=jevtic, column=6).value  # read back as a duration
    assert value == timedelta(hours=1, minutes=45)  # shown as 1:45 on positions


def test_export_an_empty_day(services, tmp_path):
    saved = services.reports.export_day(datetime(2030, 1, 1).date(), tmp_path / "empty.xlsx")
    ws = load_workbook(saved)["Summary"]
    assert ws["A4"].value.startswith("Pit") or ws["A4"].value.startswith("Nobody")
