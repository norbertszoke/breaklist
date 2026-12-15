"""Overtime, people added by hand, the admin login and the daily roster refresh."""

from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook

from breaklist.db.models import SITE_LIMASSOL, SITE_NICOSIA
from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo
from breaklist.domain.coloring import (
    CellKind,
    ColorRules,
    compute_row_styles,
    is_overtime_slot,
    needs_overtime_warning,
)
from breaklist.domain.schedule import daily_refresh_due
from breaklist.domain.slots import slot_range
from breaklist.schemas import LIST_PIT1, LIST_PIT4, AppSettings

DAY = date(2026, 8, 5)
START = datetime(2026, 8, 5, 12, 0)
END = datetime(2026, 8, 5, 20, 0)
WINDOW = (START, END)
RULES = ColorRules()


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 8, 5, hour, minute)


# --------------------------------------------------------------------------- overtime (domain)
def test_end_marker_holds_the_first_overtime_quarter_and_keeps_its_color():
    slots = list(slot_range(_at(11, 30), _at(21, 0)))
    styles = compute_row_styles(
        slots,
        {_at(19, 45): "AR19", _at(20, 0): "AR20", _at(20, 15): "AR21"},
        WINDOW,
        lambda code: "#123456",
    )
    by_slot = dict(zip(slots, styles, strict=True))
    first = by_slot[_at(20, 0)]
    assert first.kind is CellKind.STATION and first.code == "AR20"
    assert first.bgcolor == RULES.color_end_marker and first.overtime
    assert by_slot[_at(20, 15)].overtime and by_slot[_at(20, 15)].bgcolor == "#123456"
    assert not by_slot[_at(19, 45)].overtime
    # nothing written → still the plain orange end marker
    empty = compute_row_styles(slots, {}, WINDOW, lambda c: None)
    assert dict(zip(slots, empty, strict=True))[END].kind is CellKind.END_MARKER


def test_block_length_keeps_counting_into_overtime():
    slots = list(slot_range(_at(17, 0), _at(21, 0)))
    assignments = {slot: f"BJ{i}" for i, slot in enumerate(slots)}
    computed = compute_row_styles(slots, assignments, WINDOW, lambda c: None)
    styles = dict(zip(slots, computed, strict=True))
    assert styles[_at(20, 0)].bgcolor == RULES.color_end_marker  # the end color wins
    assert styles[_at(20, 15)].bgcolor == RULES.color_brown  # 14th position without a break


def test_overtime_warning_rule():
    assert is_overtime_slot(END, WINDOW) and not is_overtime_slot(
        END - timedelta(minutes=15), WINDOW
    )
    assert needs_overtime_warning(END, WINDOW, "AR19", None, True)
    assert needs_overtime_warning(_at(21, 0), WINDOW, "AR19", "BR", True)
    assert not needs_overtime_warning(END, WINDOW, "AR19", None, False)  # no ## marker
    assert not needs_overtime_warning(_at(19, 45), WINDOW, "AR19", None, True)  # in the shift
    assert not needs_overtime_warning(END, WINDOW, "BR", None, True)
    assert not needs_overtime_warning(END, WINDOW, None, "AR19", True)  # clearing
    assert not needs_overtime_warning(END, WINDOW, "AR20", "AR19", True)  # confirmed before
    assert not needs_overtime_warning(END, None, "AR19", None, True)


def test_no_overtime_markers_setting():
    settings = AppSettings()
    assert settings.is_no_overtime("##") and settings.is_no_overtime("## *")
    assert not settings.is_no_overtime("#@") and not settings.is_no_overtime("")
    assert AppSettings(no_overtime_markers=["**"]).is_no_overtime("**")


def test_demo_rows_know_who_may_not_do_overtime(services, tmp_path):
    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    rows = [
        r
        for name in (LIST_PIT1, LIST_PIT4)
        for r in services.breaklist.build_day(DEMO_DAY, name).rows
    ]
    markers = {e.id: e.markers for e in services.employees.list_employees()}
    assert any(r.no_overtime for r in rows)
    for row in rows:
        assert row.no_overtime == ("##" in markers[row.employee_id])


# --------------------------------------------------------------------------- adding people
def _codes_file(tmp_path, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["FULL NAME", "IDE", "ROCCO CODE", "LAST UPDATE", "CONCATENATED"])
    for name, ide, code in rows:
        spaced = f"( {' '.join(code)} )"
        ws.append([name, ide, spaced, "September", f"{name} {ide} {spaced}"])
    path = tmp_path / "codes.xlsx"
    wb.save(path)
    return path


def _row(services, day, employee_id):
    for name in (LIST_PIT1, LIST_PIT4):
        for row in services.breaklist.build_day(day, name).rows:
            if row.employee_id == employee_id:
                return row
    return None


def test_add_a_new_person_and_remove_it(services, sample_roster, sample_month):
    services.roster.import_file(sample_roster)
    day = sample_month.replace(day=3)
    added = services.breaklist.add_person(day, "  NEWMAN,  Paul ", "14", list_name=LIST_PIT4)
    assert added.matched == "new" and added.staff_no == "" and added.rocco_code is None
    row = _row(services, day, added.employee_id)
    assert row.is_added and row.list_name == LIST_PIT4 and row.shift_code == "14"
    assert row.display_name == "NEWMAN, Paul 8hr" and not row.shift_edited
    assert row.shift_window[0].hour == 14

    # kept when the roster is re-imported
    services.roster.import_file(sample_roster)
    assert _row(services, day, added.employee_id) is not None
    # "back to roster" never drops an added person; a shift change is kept
    services.breaklist.set_shift_override(day, added.employee_id, None)
    services.breaklist.set_shift_override(day, added.employee_id, "15")
    assert _row(services, day, added.employee_id).shift_code == "15"
    # only that day
    assert _row(services, day + timedelta(days=1), added.employee_id) is None

    services.breaklist.set_assignment(
        day, added.employee_id, datetime.combine(day, datetime.min.time()).replace(hour=15), "AR19"
    )
    services.breaklist.remove_added_person(day, added.employee_id)
    assert _row(services, day, added.employee_id) is None
    # the employee created only for this is gone too
    assert services.employees.find_by_staff_no("ADD-0001") is None


def test_add_person_finds_staff_id_and_rocco_code_in_the_roster_code_file(services, tmp_path):
    services.settings.update(
        roster_code_path=str(_codes_file(tmp_path, [("DOE Jane", "91057", "777737")]))
    )
    added = services.breaklist.add_person(DAY, "Doe, Jane", "7.1")
    assert added.matched == "roster code file"
    assert (added.staff_no, added.rocco_code) == ("91057", "777737")
    row = _row(services, DAY, added.employee_id)
    assert row.display_name == "Doe, Jane 91057 8hr ( 7 7 7 7 3 7 )"
    assert row.shift_window[1] - row.shift_window[0] == timedelta(hours=10)

    assert [s.name for s in services.breaklist.person_suggestions("ja")] == ["Doe, Jane"]
    assert services.breaklist.person_suggestions("oe") == []  # only word beginnings
    suggestions = services.breaklist.person_suggestions("d")
    assert suggestions[0].name == "Doe, Jane" and suggestions[0].employee_id == added.employee_id
    # a second add for the same day is refused
    with pytest.raises(ValueError, match="already on the break list"):
        services.breaklist.add_person(DAY, "DOE Jane", "15")


def test_add_a_known_employee_on_a_day_off(services, sample_roster, sample_month):
    services.roster.import_file(sample_roster)
    day = sample_month.replace(day=3)
    working = {r.employee_id for r in services.breaklist.build_day(day).rows}
    resting = [e for e in services.employees.list_employees() if e.id not in working]
    assert resting, "the sample roster has someone off on that day"
    person = resting[0]
    added = services.breaklist.add_person(day, person.full_name, "7")
    assert added.employee_id == person.id and added.matched == "employee"
    services.breaklist.remove_added_person(day, person.id)
    assert services.employees.find_by_staff_no(person.staff_no) is not None  # roster person kept


def test_add_person_validation(services, sample_roster, sample_month):
    services.roster.import_file(sample_roster)
    day = sample_month.replace(day=3)
    with pytest.raises(ValueError, match="name"):
        services.breaklist.add_person(day, " ", "7")
    with pytest.raises(ValueError, match="not a shift"):
        services.breaklist.add_person(day, "X Y", "R")
    someone = services.breaklist.build_day(day).rows[0]
    with pytest.raises(ValueError, match="already"):
        services.breaklist.add_person(day, someone.full_name, "7", staff_no=someone.staff_no)
    with pytest.raises(ValueError, match="by hand"):
        services.breaklist.remove_added_person(day, someone.employee_id)


# --------------------------------------------------------------------------- admin login
def test_admin_login(services):
    assert services.auth.check("admin", "melco")
    assert services.auth.check(" Admin ", "melco")
    assert not services.auth.check("admin", "Melco")
    assert not services.auth.check("root", "melco")
    assert not services.auth.check("", "")


# --------------------------------------------------------------------------- daily refresh
def test_daily_refresh_due():
    night = datetime(2026, 8, 6, 0, 1)
    assert daily_refresh_due(night, None)
    assert daily_refresh_due(night, date(2026, 8, 5))
    assert not daily_refresh_due(night, date(2026, 8, 6))
    assert not daily_refresh_due(night, date(2026, 8, 5), enabled=False)


def test_auto_refresh_reimports_once_a_day(services, sample_roster, sample_month, tmp_path):
    first_night = datetime(2026, 8, 6, 0, 1)
    # nothing chosen yet → marked done, nothing imported
    report = services.auto_refresh.run_if_due(first_night)
    assert report.imported == [] and "Nothing to refresh" in report.message
    assert services.auto_refresh.run_if_due(first_night.replace(hour=9)) is None  # same day

    services.roster.import_file(sample_roster, site=SITE_LIMASSOL)
    services.settings.update(
        last_roster_path=str(sample_roster), nicosia_db_path=str(tmp_path / "missing.accdb")
    )
    services.switch_site(SITE_NICOSIA)  # whatever is shown, Limassol goes to Limassol
    report = services.auto_refresh.run_if_due(first_night + timedelta(days=1))
    assert report.imported == [f"Limassol: {sample_month:%B %Y}"]
    assert report.problems == ["Nicosia: the database is not available"]
    assert services.settings.load().last_auto_refresh == date(2026, 8, 7)
    assert services.roster.imported_months(SITE_NICOSIA) == []

    services.settings.update(auto_refresh_daily=False)
    assert services.auto_refresh.run_if_due(first_night + timedelta(days=2)) is None
