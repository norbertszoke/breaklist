import re
from datetime import datetime

from breaklist.devtools.demo_data import (
    BREAKLIST_PHOTO,
    DEMO_DAY,
    DEMO_MONTH,
    PHOTO_ASSIGNMENTS,
    ROSTER_PHOTO,
    build_demo_roster,
    load_demo,
)
from breaklist.domain.coloring import CellKind
from breaklist.importers.roster_xlsm import read_roster
from breaklist.schemas import LIST_PIT1


def test_demo_roster_has_the_real_layout(tmp_path):
    path = build_demo_roster(tmp_path / "demo.xlsm")
    roster = read_roster(path)
    assert roster.month == DEMO_MONTH
    assert roster.sheet_name == "Aug_roster"
    assert len(roster.days) == 31
    assert len(roster.rows) == len(ROSTER_PHOTO) + len(BREAKLIST_PHOTO)
    assert not roster.warnings

    by_no = {r.name.staff_no: r for r in roster.rows}
    first = by_no["1090101"]  # first row of the photo
    assert first.role == "EXP" and first.name.markers == "##"
    assert [first.shifts[DEMO_MONTH.replace(day=d)] for d in range(1, 9)] == [
        "R", "R", "7.1", "7", "EX", "EX", "EX", "R",
    ]  # fmt: skip
    assert by_no["1090104"].can_deal_texas  # TH row with AS = 1
    assert by_no["1090115"].name.markers == "#@ **"


def test_load_demo_fills_the_photographed_day(services, tmp_path):
    path = build_demo_roster(tmp_path / "demo.xlsm")
    result = load_demo(services, path)
    assert result.day == DEMO_DAY
    assert result.assignments == sum(
        1 for line in PHOTO_ASSIGNMENTS.values() for code in line.split() if code != "-"
    )

    grid = services.breaklist.build_day(DEMO_DAY, LIST_PIT1)
    rows = {r.staff_no: r for r in grid.rows}
    assert set(PHOTO_ASSIGNMENTS) <= set(rows)  # everyone from the photo is on PIT1

    def cells(staff_no: str, start: str, count: int):
        idx = grid.slots.index(datetime.combine(DEMO_DAY, datetime.strptime(start, "%H:%M").time()))
        return rows[staff_no].cells[idx : idx + count]

    # JEVTIC: UT110 UT110 BR BR … → double break, shift cell yellow
    assert rows["1090201"].double_break
    assert [c.kind for c in cells("1090201", "13:00", 2)] == [CellKind.BREAK, CellKind.BREAK]

    # SIMONOVSKA: MP35 six times in a row → 5th and 6th are orange
    settings = services.settings.load()
    mp35 = cells("1090209", "12:30", 6)
    assert [c.bgcolor for c in mp35[4:]] == [settings.color_orange] * 2

    # Shift 7 (8 hours): orange end marker at 15:00
    assert cells("1090201", "15:00", 1)[0].kind is CellKind.END_MARKER

    # VIP flag set for the two red names of the photo
    vips = {e.staff_no for e in services.employees.list_employees(only_vip=True)}
    assert vips == {"1090209", "1090223"}


def test_generated_files_are_real_xlsm(tmp_path):
    import zipfile

    from breaklist.devtools.sample_roster import build_sample_roster
    from breaklist.devtools.xlsm import XLSM_MAIN, XLSX_MAIN

    for path in (
        build_demo_roster(tmp_path / "demo.xlsm"),
        build_sample_roster(tmp_path / "random.xlsm", employees=5),
    ):
        with zipfile.ZipFile(path) as archive:
            content_types = archive.read("[Content_Types].xml").decode()
        assert XLSM_MAIN in content_types and XLSX_MAIN not in content_types


def test_demo_roster_code_file(services, tmp_path):
    from openpyxl import load_workbook

    from breaklist.importers.roster_codes import preview_roster_codes

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    path = services.settings.load().roster_code_path
    assert path and path.endswith("demo_roster_codes.xlsx")

    ws = load_workbook(path).active
    assert ws.title == "Sheet1"
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == ("FULL NAME", "IDE", "ROCCO CODE", "LAST UPDATE", "CONCATENATED")
    people = rows[1:]
    assert len(people) == len(services.employees.list_employees())
    by_id = {str(r[1]): r for r in people}
    name, ide, code, month, joined = by_id["1090102"]
    assert name == "ABELLO Janine Fleur P" and ide == 1090102 and month == "August"
    assert re.fullmatch(r"\( (\d ){6}\)", code)
    assert joined == f"{name} {ide} {code}"
    assert [r[1] for r in people] == sorted(r[1] for r in people)

    preview = preview_roster_codes(path)
    assert preview.rows[0][0] == "FULL NAME" and preview.sheet_name == "Sheet1"
