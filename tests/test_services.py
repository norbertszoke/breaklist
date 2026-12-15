from datetime import date

import pytest

from breaklist.domain.coloring import CellKind
from breaklist.schemas import LIST_PIT1, LIST_PIT4, StationInput
from breaklist.services.station_service import StationError


def test_default_stations_seeded(services):
    codes = [s.code for s in services.stations.list_stations()]
    assert "BD346" in codes and "UT110" in codes
    # natural order: BD32 < BD37 < BD339
    assert codes.index("BD32") < codes.index("BD37") < codes.index("BD339")


def test_category_and_override_colors(services):
    services.stations.set_category_color("BD", "#00aa00")
    station = next(s for s in services.stations.list_stations() if s.code == "BD347")
    assert station.effective_color == "#00AA00" and station.color_source == "category"

    services.stations.set_station_color(station.id, "#ff0000")
    colors = services.stations.color_map()
    assert colors["BD347"] == "#FF0000"
    assert colors["BD346"] == "#00AA00"

    services.stations.set_station_color(station.id, None)  # back to inheriting
    assert services.stations.color_map()["BD347"] == "#00AA00"


def test_station_crud(services):
    added = services.stations.add_station(StationInput(code="bd 400"))
    assert added.code == "BD400" and added.category == "BD"
    with pytest.raises(StationError):
        services.stations.add_station(StationInput(code="BD400"))
    updated = services.stations.update_station(
        added.id, StationInput(code="XX1", category="NEW", color="#112233")
    )
    assert updated.category == "NEW" and updated.own_color == "#112233"
    services.stations.delete_station(added.id)
    assert all(s.code != "XX1" for s in services.stations.list_stations())


def test_station_input_rejects_break_code():
    with pytest.raises(ValueError):
        StationInput(code="BR")


def test_import_and_build_day(services, sample_roster):
    result = services.roster.import_file(sample_roster)
    assert result.employees_total == 30 and result.employees_new == 30
    assert result.working_entries > 0

    # re-importing does not duplicate
    again = services.roster.import_file(sample_roster)
    assert again.employees_new == 0

    day = date(2026, 8, 3)
    grid1 = services.breaklist.build_day(day, LIST_PIT1)
    grid4 = services.breaklist.build_day(day, LIST_PIT4)
    total = grid1.list_counts[LIST_PIT1] + grid1.list_counts[LIST_PIT4]
    assert len(grid1.rows) + len(grid4.rows) == total
    assert grid1.rows, "the sample must contain employees"
    assert all(len(r.cells) == len(grid1.slots) for r in grid1.rows)
    # supervisors are on PIT1 only if their shift starts before 15:00 (automatic move)
    assert all(not r.is_supervisor or r.shift_window[0].hour < 15 for r in grid1.rows)
    assert all(r.is_supervisor and r.shift_window[0].hour >= 15 for r in grid4.rows)


def test_assign_history_and_move(services, sample_roster):
    services.roster.import_file(sample_roster)
    day = date(2026, 8, 3)
    grid = services.breaklist.build_day(day, LIST_PIT1)
    row = grid.rows[0]
    start = row.shift_window[0]

    step = grid.slots[1] - grid.slots[0]
    services.breaklist.fill_range(day, row.employee_id, start, 5, "BD346")
    services.breaklist.fill_range(day, row.employee_id, start + 5 * step, 2, "BR")

    rebuilt = services.breaklist.build_row(day, row.employee_id, grid.slots)
    idx = grid.slots.index(start)
    cells = rebuilt.cells[idx : idx + 7]
    assert [c.code for c in cells] == ["BD346"] * 5 + ["BR", "BR"]
    assert cells[4].bgcolor == services.settings.load().color_orange
    assert cells[5].kind is CellKind.BREAK
    assert rebuilt.double_break

    # clearing
    services.breaklist.set_assignment(day, row.employee_id, start, None)
    assert services.breaklist.build_row(day, row.employee_id, grid.slots).cells[idx].code is None

    # moving to the other list
    services.breaklist.move_employee(day, row.employee_id, LIST_PIT4)
    pit4 = services.breaklist.build_day(day, LIST_PIT4)
    assert row.employee_id in {r.employee_id for r in pit4.rows}
    assert day in services.breaklist.days_with_data()


def test_settings_roundtrip(services):
    services.settings.update(roster_code_path="C:/roster/codes.xlsx", orange_after=3, brown_after=6)
    services.settings._cache = None
    loaded = services.settings.load()
    assert loaded.roster_code_path == "C:/roster/codes.xlsx"
    assert loaded.color_rules().orange_after == 3


def test_settings_validation(services):
    with pytest.raises(ValueError):
        services.settings.update(color_orange="narancs")


def test_vip_flag(services, sample_roster):
    services.roster.import_file(sample_roster)
    emp = services.employees.list_employees()[0]
    services.employees.set_vip(emp.id, True)
    assert [e.id for e in services.employees.list_employees(only_vip=True)] == [emp.id]
    # re-importing keeps the VIP flag
    services.roster.import_file(sample_roster)
    assert services.employees.list_employees(only_vip=True)[0].id == emp.id


def _sup_grid(services, tmp_path):
    """A tiny roster: one dealer, a supervisor at 13:00 and one at 19:00."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws["I2"] = "Aug-26"
    ws["J1"], ws["J2"] = "Wed", 5
    rows = [("EXP", "DEALER, Dan 1000001", 13), ("SUP", "EARLY, Sue 0090002", 13),
            ("SUP", "LATE, Sam 0090003", 19)]  # fmt: skip
    for i, (role, name, shift) in enumerate(rows, start=3):
        ws[f"A{i}"], ws[f"I{i}"], ws[f"J{i}"] = role, name, shift
    path = tmp_path / "sup.xlsm"
    wb.save(path)
    services.roster.import_file(path)
    return date(2026, 8, 5)


def names(grid):
    return sorted(r.full_name for r in grid.rows)


def test_auto_move_early_supervisors_toggle(services, tmp_path):
    day = _sup_grid(services, tmp_path)
    assert names(services.breaklist.build_day(day, LIST_PIT1)) == ["DEALER, Dan", "EARLY, Sue"]
    assert names(services.breaklist.build_day(day, LIST_PIT4)) == ["LATE, Sam"]

    services.settings.update(auto_move_early_supervisors=False)
    assert names(services.breaklist.build_day(day, LIST_PIT1)) == ["DEALER, Dan"]
    assert names(services.breaklist.build_day(day, LIST_PIT4)) == ["EARLY, Sue", "LATE, Sam"]

    services.settings.update(auto_move_early_supervisors=True, early_supervisor_cutoff_hour=20)
    assert names(services.breaklist.build_day(day, LIST_PIT4)) == []


def test_manual_move_survives_the_automatic_rule(services, tmp_path):
    day = _sup_grid(services, tmp_path)
    sam = next(r for r in services.breaklist.build_day(day, LIST_PIT4).rows)
    services.breaklist.move_employees(day, [sam.employee_id], LIST_PIT1)
    services.settings.update(auto_move_early_supervisors=False)
    assert "LATE, Sam" in names(services.breaklist.build_day(day, LIST_PIT1))

    services.breaklist.reset_to_automatic(day, [sam.employee_id])
    assert names(services.breaklist.build_day(day, LIST_PIT4)) == ["EARLY, Sue", "LATE, Sam"]


def test_hide_and_show_rows(services, tmp_path):
    day = _sup_grid(services, tmp_path)
    grid = services.breaklist.build_day(day, LIST_PIT1)
    dan = next(r for r in grid.rows if r.full_name == "DEALER, Dan")
    services.breaklist.set_hidden(day, [dan.employee_id], True)

    grid = services.breaklist.build_day(day, LIST_PIT1)
    assert [r.full_name for r in grid.visible_rows] == ["EARLY, Sue"]
    assert [r.full_name for r in grid.hidden_rows] == ["DEALER, Dan"]
    assert grid.list_counts[LIST_PIT1] == 2  # hidden people still belong to the list

    services.breaklist.set_hidden(day, [dan.employee_id], False)
    assert len(services.breaklist.build_day(day, LIST_PIT1).visible_rows) == 2
