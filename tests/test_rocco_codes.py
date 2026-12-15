"""Rocco codes from the roster code file → shown after the names on the break list."""

import os

from openpyxl import Workbook

from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo
from breaklist.importers.roster_codes import (
    normalize_name,
    parse_rocco_rows,
    read_rocco_codes,
)
from breaklist.schemas import LIST_PIT1, LIST_PIT4

HEADER = ["FULL NAME", "IDE", "ROCCO CODE", "LAST UPDATE", "CONCATENATED"]


def _row(name: str, ide: str, code: str) -> list[str]:
    spaced = f"( {' '.join(code)} )"
    return [name, ide, spaced, "September", f"{name} {ide} {spaced}"]


def _write_xlsx(path, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def test_normalize_name_ignores_commas_dots_case_and_accents():
    assert normalize_name("ABELLO, Janine Fleur P.") == "ABELLO JANINE FLEUR P"
    assert normalize_name("  abello   janine fleur p ") == "ABELLO JANINE FLEUR P"
    assert normalize_name("PÉTROVA Lílyana") == "PETROVA LILYANA"


def test_real_layout_by_id_and_by_name():
    codes = parse_rocco_rows([HEADER, _row("SMITH Anna", "7742", "667737"), ["", "", "", "", ""]])
    assert len(codes) == 1
    assert codes.lookup("7742", "SMITH, Anna") == "667737"
    assert codes.lookup("0007742", "Smith Anna") == "667737"  # leading zeros
    assert codes.lookup("9999999", "SMITH, Anna") == "667737"  # other ID system → by name
    assert codes.lookup("7742", "JONES, Peter") is None  # same ID, another person
    assert codes.lookup(None, "NOBODY, Here") is None


def test_columns_in_another_order_and_only_the_concatenated_column():
    shuffled = parse_rocco_rows(
        [["IDE", "CONCATENATED", "ROCCO CODE", "FULL NAME"], ["15", "", "(8 8 8 8 3 7)", "DOE J"]]
    )
    assert shuffled.lookup("15", "DOE J") == "888837"

    only_joined = parse_rocco_rows([["CONCATENATED"], ["DOE Jane Mary 91057 ( 7 7 7 7 3 7 )"]])
    assert only_joined.lookup("91057", "DOE, Jane Mary") == "777737"
    assert only_joined.lookup(None, "DOE Jane Mary") == "777737"

    no_header = parse_rocco_rows([["DOE Jane 12 ( 6 6 6 6 3 6 )", "x"]])
    assert no_header.lookup("12", "Doe Jane") == "666636"


def test_read_xlsx_and_csv(tmp_path):
    xlsx = _write_xlsx(tmp_path / "codes.xlsx", [HEADER, _row("SMITH Anna", "7742", "667737")])
    assert read_rocco_codes(xlsx).lookup("7742", "SMITH Anna") == "667737"

    csv_path = tmp_path / "codes.csv"
    csv_path.write_text(
        "FULL NAME;IDE;ROCCO CODE\nSMITH Anna;7742;( 7 7 6 7 3 7 )\n", encoding="utf-8"
    )
    assert read_rocco_codes(csv_path).lookup("7742", "SMITH Anna") == "776737"


def test_service_rereads_the_file_when_it_is_overwritten(services, tmp_path):
    path = _write_xlsx(tmp_path / "codes.xlsx", [HEADER, _row("SMITH Anna", "7742", "667737")])
    assert services.roster_codes.status().people == 0  # no file set yet
    services.settings.update(roster_code_path=str(path))
    assert services.roster_codes.codes().lookup("7742", "SMITH Anna") == "667737"

    _write_xlsx(
        path,
        [HEADER, _row("SMITH Anna", "7742", "888857"), _row("DOE Jane", "91057", "777737")],
    )
    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 5))  # make sure the change is seen
    assert services.roster_codes.codes().lookup("7742", "SMITH Anna") == "888857"
    assert services.roster_codes.status().people == 2

    path.unlink()
    status = services.roster_codes.status()
    assert status.people == 0 and status.error


def test_break_list_shows_the_rocco_code_after_the_name(services, tmp_path):
    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    rows = [
        row
        for list_name in (LIST_PIT1, LIST_PIT4)
        for row in services.breaklist.build_day(DEMO_DAY, list_name).visible_rows
    ]
    assert rows and all(row.rocco_code for row in rows)
    row = rows[0]
    spaced = " ".join(row.rocco_code)
    assert row.display_name == (f"{row.full_name} {row.staff_no} {row.hours_label} ( {spaced} )")
    assert len(row.rocco_code) == 6 and row.rocco_code.isdigit()

    # a hand-edited name still finds the code (matched by the roster name / staff ID)
    services.employees.set_name_override(row.employee_id, "Someone Else")
    edited = services.breaklist.build_row(DEMO_DAY, row.employee_id, [])
    assert edited.rocco_code == row.rocco_code

    services.settings.update(show_rocco_codes=False)
    plain = services.breaklist.build_day(DEMO_DAY, row.list_name).visible_rows[0]
    assert plain.rocco_code is None and "(" not in plain.display_name


def test_working_time_label_after_the_name(services, tmp_path):
    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    markers = {e.id: e.markers for e in services.employees.list_employees()}
    rows = [
        r
        for name in (LIST_PIT1, LIST_PIT4)
        for r in services.breaklist.build_day(DEMO_DAY, name).rows
    ]
    for row in rows:
        expected = (
            "10hr"
            if "##" in markers[row.employee_id]
            else "32hr"
            if "#%" in markers[row.employee_id]
            else "8hr"
        )
        assert row.hours_label == expected
        assert f" {expected} (" in row.display_name or not row.rocco_code
    assert {"10hr", "8hr"} <= {r.hours_label for r in rows}
    ten = next(r for r in rows if r.hours_label == "10hr")
    assert ten.no_overtime  # ## = 10 hours = no overtime

    services.settings.update(marker_labels={"##": "10H"}, default_hours_label="")
    again = services.breaklist.build_row(DEMO_DAY, ten.employee_id, [])
    assert again.hours_label == "10H"
