"""Smoke test: every screen builds and passes Flet's field validation.

Runs without a real window: the views are built with a minimal stand-in "page",
then the whole control tree is walked and Flet's own validation is run on it
(the same validation Flet runs before rendering).
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

ft = pytest.importorskip("flet")
from flet.controls.base_control import BaseControl  # noqa: E402
from flet.utils.validation import validate  # noqa: E402

from breaklist.ui.shell import NAV_ITEMS  # noqa: E402
from breaklist.ui.views.breaklist_view import BreakListView  # noqa: E402


class FakeWindow:
    width = height = min_width = min_height = None

    async def center(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def destroy(self) -> None:
        return None


class FakePage:
    def __init__(self) -> None:
        self.dialogs: list = []
        self.title = ""
        self.window = FakeWindow()

    def update(self, *controls) -> None:
        return None

    def add(self, *controls) -> None:
        self.controls = list(controls)

    def show_dialog(self, dialog) -> None:
        self.dialogs.append(dialog)

    def pop_dialog(self):
        return self.dialogs.pop() if self.dialogs else None


def walk(control, seen=None):
    seen = seen if seen is not None else set()
    if id(control) in seen:
        return
    seen.add(id(control))
    yield control
    for field in dataclasses.fields(control):
        if field.name.startswith("_") or field.name in {"parent", "data"}:
            continue
        value = getattr(control, field.name, None)
        children = value if isinstance(value, list) else [value]
        for child in children:
            if isinstance(child, BaseControl):
                yield from walk(child, seen)


def assert_layout_safe(control) -> None:
    """Layout rules Flet does not validate but Flutter breaks on (grey error box)."""
    children = getattr(control, "controls", None)
    if isinstance(control, ft.Row | ft.Column) and control.wrap and children:
        bad = [type(c).__name__ for c in children if getattr(c, "expand", None)]
        assert not bad, f"expand child inside a wrap={control.wrap} {type(control).__name__}: {bad}"


def assert_scroll_bounded(root) -> None:
    """A scrolling Column needs a bounded height (expand, height or a fixed-height Row)."""
    parents: dict[int, object] = {}
    for control in walk(root):
        for field in dataclasses.fields(control):
            if field.name.startswith("_") or field.name in {"parent", "data"}:
                continue
            value = getattr(control, field.name, None)
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, BaseControl):
                    parents[id(child)] = control
    for control in walk(root):
        if isinstance(control, ft.Column) and control.scroll and control.visible:
            parent = parents.get(id(control))
            bounded = (
                control.expand
                or control.height
                or (isinstance(parent, ft.Row) and parent.height)
                or isinstance(parent, ft.AlertDialog)
            )
            assert bounded, "scrolling Column without a bounded height"


def assert_valid(root) -> int:
    count = 0
    for control in walk(root):
        control.before_update()
        validate(control)
        assert_layout_safe(control)
        count += 1
    assert_scroll_bounded(root)
    return count


def test_layout_rule_catches_expand_in_wrap():
    with pytest.raises(AssertionError):
        assert_valid(ft.Row(wrap=True, controls=[ft.Container(expand=True)]))


@pytest.mark.parametrize("item", NAV_ITEMS, ids=lambda i: i.label)
def test_view_builds_and_validates(item, services, sample_roster):
    services.roster.import_file(sample_roster)
    page = FakePage()
    view = item.view(page, services)
    if isinstance(view, BreakListView):
        view.day = date(2026, 8, 3)
    view.refresh()
    assert assert_valid(view.control) > 5
    for dialog in page.dialogs:
        assert_valid(dialog)


def _pos(x: float = 5.0, y: float = 5.0):
    return SimpleNamespace(x=x, y=y)


def _event(control=None, **kwargs):
    return SimpleNamespace(control=control, **kwargs)


def _cell_of(table, row_index: int, col_index: int):
    """Scroll the cell into view and return its pool control."""
    table._scroll_into_view(row_index, col_index)
    table.paint()
    return table.pool[row_index - table.view.row_offset].cells[col_index - table.view.col_offset]


def _key(view, key: str, **mods):
    view.on_page_key(_event(key=key, shift=mods.get("shift", False),
                            ctrl=mods.get("ctrl", False), meta=False))  # fmt: skip


def _type(view, text: str) -> None:
    for char in text:
        _key(view, char)


def test_typing_into_cells_and_moving_with_arrows(services, sample_roster):
    from breaklist.ui.grid.frozen_grid import FrozenGrid

    services.roster.import_file(sample_roster)
    page = FakePage()
    view = BreakListView(page, services)
    view.day = date(2026, 8, 3)
    view.refresh()
    table: FrozenGrid = view.table
    row = table.rows[0]
    col = view.grid.slots.index(row.shift_window[0])

    # ONE click makes it the active cell – no text field, no second click needed
    table._on_cell_click(_event(_cell_of(table, 0, col)))
    assert table.active == (0, col) and table.buffer is None
    assert _cell_of(table, 0, col).border.top.width == 3  # highlighted
    assert not table.suggest_box.visible

    # typing goes straight into the cell and offers the matching stations
    _type(view, "in")
    assert table.buffer == "IN" and table.editing == (0, col)
    assert _cell_of(table, 0, col).content.controls[0].content.value == "IN▏"
    assert table.suggest_box.visible
    offered = [c.content.controls[1].value for c in table.suggest_list.controls]
    assert offered[:3] == ["IN1", "IN5", "IN9"] and all("IN" in c for c in offered)
    assert_valid(view.control)

    # Enter saves what was typed (no need to pick from the list) and moves DOWN a cell
    _type(view, "10")
    _key(view, "Enter")
    assert table.rows[0].cells[col].code == "IN10"
    assert table.active == (1, col) and table.buffer is None

    # Arrow Down walks INTO the suggestion list only on purpose; Enter takes the highlighted one
    _type(view, "ar1")
    assert [c.content.controls[1].value for c in table.suggest_list.controls] == [
        "AR11", "AR12", "AR19",
    ]  # fmt: skip
    assert table.highlight is None
    _key(view, "Arrow Down")
    _key(view, "Arrow Down")
    assert table.highlight == 1 and table.active == (1, col)  # still the same cell
    assert table.suggest_list.controls[1].bgcolor == ft.Colors.PRIMARY
    _key(view, "Enter")
    assert table.rows[1].cells[col].code == "AR12"
    assert table.active == (2, col) and table.highlight is None

    # Arrow Up above the first suggestion leaves the list; typing on resets the highlight
    _type(view, "ar")
    _key(view, "Arrow Down")
    _key(view, "Arrow Up")
    assert table.highlight is None
    _key(view, "Arrow Down")
    _type(view, "19")
    assert table.highlight is None
    _key(view, "Enter")
    assert table.rows[2].cells[col].code == "AR19"
    _key(view, "Arrow Up")
    _key(view, "Arrow Up")
    assert table.active == (1, col)

    # arrows never walk the suggestion list – they walk the break list
    _type(view, "bd")
    _key(view, "Arrow Right")
    assert table.rows[1].cells[col].code == "BD"  # free text is allowed
    assert table.active == (1, col + 1)
    _key(view, "Arrow Up")
    assert table.active == (0, col + 1)
    _key(view, "Tab", shift=True)
    assert table.active == (0, col)

    # clicking a suggestion fills the cell and goes to the next row
    _type(view, "br")
    table.suggest_list.controls[0].on_click(None)
    assert table.rows[0].cells[col].code == "BR"
    assert table.active == (1, col)

    # just walking over a cell with the arrows never changes it
    before = table.rows[1].cells[col].code
    _key(view, "Arrow Down")
    _key(view, "Arrow Up")
    assert table.rows[1].cells[col].code == before

    # Backspace corrects a typo, Enter saves and goes down
    _type(view, "ux")
    _key(view, "Backspace")
    _key(view, "Enter")
    assert table.rows[1].cells[col].code == "U"
    assert table.active == (2, col)

    # Delete clears a cell right away; Escape cancels typing, a second Escape leaves the grid
    _key(view, "Arrow Up")
    _key(view, "Delete")
    assert table.rows[1].cells[col].code is None
    _type(view, "XYZ")
    _key(view, "Escape")
    assert table.active == (1, col) and table.buffer is None
    assert table.rows[1].cells[col].code is None
    _key(view, "Escape")
    assert table.active is None

    # Ctrl + key is never typed into a cell
    table._on_cell_click(_event(_cell_of(table, 0, col)))
    _key(view, "A", ctrl=True)
    assert table.buffer is None
    assert_valid(view.control)


def test_name_selection_and_move(services, sample_roster):
    from breaklist.ui.grid.frozen_grid import ROW_H

    services.roster.import_file(sample_roster)
    page = FakePage()
    view = BreakListView(page, services)
    view.day = date(2026, 8, 3)
    view.refresh()
    table = view.table

    table._on_name_tap(_event(local_position=_pos(y=ROW_H * 0 + 3)))
    view._on_key_down(_event(key="Control Left"))
    table._on_name_tap(_event(local_position=_pos(y=ROW_H * 1 + 3)))
    view._on_key_up(_event(key="Control Left"))
    chosen = table.selected_ids()
    assert len(chosen) == 2 and view.selection_bar.visible
    assert view.move_button.content == "Move to…"
    view.move_rows(None)  # Limassol has 8 pits → a picker
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    labels = [b.content for b in dialog.content.controls]
    assert labels[0].startswith("PIT 2") and any(
        t.startswith("PIT 4 – Supervisors") for t in labels
    )
    assert not any(t.startswith("PIT 6") for t in labels) and len(labels) == 7
    dialog.content.controls[1].on_click(None)  # PIT 3
    assert not set(chosen) & {r.employee_id for r in table.rows}
    pit3 = services.breaklist.build_day(date(2026, 8, 3), "PIT3")
    assert {r.employee_id for r in pit3.rows} == set(chosen)
    assert not view.selection_bar.visible


def test_breaklist_scrolling_keeps_frozen_names(services, sample_roster):
    from breaklist.ui.grid.frozen_grid import CELL_W, FROZEN_W, HEADER_H, ROW_H, THICKNESS

    services.roster.import_file(sample_roster)
    view = BreakListView(FakePage(), services)
    view.day = date(2026, 8, 3)
    view.refresh()
    table = view.table

    # a small window: 5 rows × 6 columns
    table._on_resize(_event(width=FROZEN_W + 2 * THICKNESS + 6 * CELL_W,
                            height=HEADER_H + THICKNESS + 5 * ROW_H))  # fmt: skip
    assert (table.view.visible_rows, table.view.visible_cols) == (5, 6)
    assert len(table.pool) == 5 and len(table.pool[0].cells) == 6
    first_slot_label = table.header_cells[0].content.value

    # wheel down 1 notch = 3 rows; the name column follows the rows
    table._on_wheel(_event(scroll_delta=_pos(0, 100)))
    assert table.view.row_offset == 3
    assert table.pool[0].name_text.value == table.rows[3].display_name

    # drag the cells to the left by 2 columns → later times, names unchanged
    table._on_cells_drag_start(None)
    table._on_cells_drag(_event(local_delta=_pos(-2 * CELL_W - 5, 0)))
    assert table.view.col_offset == 2
    assert table.header_cells[0].content.value != first_slot_label
    assert table.pool[0].name_text.value == table.rows[3].display_name

    # the scrollbars follow and can drive the grid
    table.vbar.on_change(0)
    assert table.view.row_offset == 0
    table.hbar.on_change(10_000)
    assert table.view.col_offset == table.view.max_col_offset
    assert_valid(view.control)


def test_breaklist_drag_select_hide_and_restore(services, sample_roster):
    from breaklist.ui.grid.frozen_grid import ROW_H

    services.roster.import_file(sample_roster)
    page = FakePage()
    view = BreakListView(page, services)
    view.day = date(2026, 8, 3)
    view.refresh()
    table = view.table
    before = len(table.rows)

    # drag from the 1st to the 3rd name → 3 rows selected
    table._on_name_drag_start(_event(local_position=_pos(y=2)))
    table._on_name_drag(_event(local_position=_pos(y=ROW_H * 2 + 4)))
    table._on_name_drag_end(None)
    assert len(table.selected_ids()) == 3
    # selected rows get a frame but keep their own colors
    assert table.pool[0].name.border.left.width == 6
    assert table.pool[0].name.bgcolor == table.rows[0].name_bgcolor

    labels = [item.content for item in table._menu_items()]
    assert "Hide 3 people" in labels

    view.hide_rows(None)
    assert len(table.rows) == before - 3
    assert view.hidden_button.content == "Hidden (3)"
    assert table.selected_ids() == []

    view.open_hidden_dialog()
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    dialog.actions[-1].on_click(None)  # "Show all"
    assert len(table.rows) == before

    # Ctrl+A selects everyone, Escape clears
    _key(view, "A", ctrl=True)
    assert len(table.selected_ids()) == before
    _key(view, "Escape")
    assert table.selected_ids() == []


def test_dialogs_build_and_validate(services):
    from breaklist.ui.views.colors_view import ColorsView
    from breaklist.ui.views.stations_view import StationsView
    from breaklist.ui.widgets import confirm, open_color_dialog, toast

    page = FakePage()
    toast(page, "hello")
    toast(page, "error", error=True)
    confirm(page, "Title", "Sure?", lambda: None, danger=True)
    picked = []
    open_color_dialog(page, "Color", "#FB8C00", picked.append)

    class Event:
        def __init__(self, control):
            self.control = control

    stations = StationsView(page, services)
    stations.refresh()
    station = services.stations.list_stations()[0]
    stations._on_edit(Event(type("C", (), {"data": station})()))
    stations._on_delete(Event(type("C", (), {"data": station})()))

    colors = ColorsView(page, services)
    colors.refresh()
    colors._edit_category("BD", None)
    colors._edit_system("color_orange", "Orange")

    assert len(page.dialogs) == 8
    for dialog in page.dialogs:
        assert_valid(dialog)

    # saving the color picker returns the chosen color
    color_dialog = page.dialogs[3]
    save_button = color_dialog.actions[-1]
    save_button.on_click(None)
    assert picked == ["#FB8C00"]


def test_app_main_wires_everything(tmp_path, monkeypatch):
    import asyncio

    from breaklist import app

    monkeypatch.setenv("BREAKLIST_DATA_DIR", str(tmp_path))
    page = FakePage()
    asyncio.run(app.main(page))
    assert page.title.startswith("Break List")
    assert (tmp_path / "breaklist.db").exists()
    assert_valid(page.controls[0])


def test_exit_asks_for_confirmation(services):
    from breaklist.ui.shell import AppShell

    page = FakePage()
    closed = []
    page.run_task = lambda handler, *args: closed.append(handler)
    shell = AppShell(page, services)
    shell._on_exit(None)
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    dialog.actions[-1].on_click(None)  # "Exit"
    assert closed == [shell._close_window]


def test_demo_button_and_jump_to_day(services, tmp_path, monkeypatch):
    from breaklist.devtools.demo_data import DEMO_DAY
    from breaklist.ui.views.roster_view import RosterView

    monkeypatch.setenv("BREAKLIST_DATA_DIR", str(tmp_path))
    page = FakePage()
    roster = RosterView(page, services)
    roster.refresh()
    roster._load_demo(None)
    assert (tmp_path / "demo_roster_aug26.xlsm").exists()

    view = BreakListView(page, services)
    view.day = date(2026, 10, 14)  # no roster data on this day
    view.refresh()
    jump = view.active_pane.body.content.content.controls[-1]
    assert_valid(view.control)
    jump.on_click(None)
    assert view.day == DEMO_DAY
    assert view.grid is not None and len(view.grid.rows) > 20
    assert_valid(view.control)


def test_active_count_monitor_and_missing_double_break(services, tmp_path):
    from datetime import datetime

    from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    page = FakePage()
    view = BreakListView(page, services)
    view.day = DEMO_DAY
    view.refresh()
    assert view.active_text.value.startswith("Active: –")  # not today, not sent yet

    view.send_to_monitor()  # no monitor time chosen yet (not today) → nothing is sent
    assert services.breaklist.last_monitor_send(DEMO_DAY, view.list_name) is None

    # click 07:15 in the header → that slot is what gets sent
    table = view.table
    slot = datetime(2026, 8, 5, 7, 15)
    col = view.grid.slots.index(slot)
    table.view.ensure_col_visible(col)
    table.paint()
    header = table.header_cells[col - table.view.col_offset]
    header.on_click(_event(header))
    assert view.monitor_time == slot and header.bgcolor == ft.Colors.PRIMARY
    assert view.monitor_text.value == "Monitor time: 07:15"
    view.send_to_monitor()  # a summary of every pit with the time it will send
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    lines = [c for c in dialog.content.controls if isinstance(c, ft.Row)]
    pits = {line.controls[0].label.split(" (")[0]: line.controls[1] for line in lines}
    assert "PIT 1 – Dealers" in pits and "PIT 4 – Supervisors" in pits
    assert all(time.value == slot.isoformat() for time in pits.values())  # the marked time
    earlier = slot - timedelta(minutes=15)
    pits["PIT 4 – Supervisors"].value = earlier.isoformat()  # PIT 4 sends an earlier slot
    dialog.actions[-1].on_click(None)  # Send
    assert not view._dialog_open
    sent = services.breaklist.last_monitor_send(DEMO_DAY, view.list_name)
    assert sent == slot
    assert services.breaklist.last_monitor_send(DEMO_DAY, "PIT4") == earlier
    reference = slot
    expected = sum(1 for r in view.grid.visible_rows if r.is_active_at(reference))
    assert view.active_text.value == f"Active at {reference:%H:%M}: {expected}"

    missing = [r for r in view.grid.visible_rows if not r.double_break]
    assert view.active_pane.missing_text.value == f"Missing double break: {len(missing)}"
    view.open_missing_double_break()
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    assert len(dialog.content.controls) == len(missing)

    # reopening the day restores the last sent time
    view.go_to(DEMO_DAY)
    assert view.monitor_time == slot


def test_head_dealer_name_is_light_grey(services, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws["I2"] = "Aug-26"
    ws["J1"], ws["J2"] = "Wed", 5
    for i, (role, name, texas) in enumerate(
        [("HD", "HEAD, Hanna 1000001", 1), ("SUP", "SUPER, Sam 0090002", 0),
         ("EXP", "TEXAS, Tom 1000003", 1)], start=3):  # fmt: skip
        ws[f"A{i}"], ws[f"I{i}"], ws[f"J{i}"], ws[f"AS{i}"] = role, name, 7, texas
    wb.save(tmp_path / "hd.xlsm")
    services.roster.import_file(tmp_path / "hd.xlsm")
    settings = services.settings.load()
    rows = {r.full_name: r for r in services.breaklist.build_day(date(2026, 8, 5)).rows}
    assert rows["HEAD, Hanna"].name_bgcolor == settings.color_head_dealer  # not Texas green
    assert rows["SUPER, Sam"].name_bgcolor == settings.color_supervisor
    assert rows["TEXAS, Tom"].name_bgcolor == settings.color_texas


def test_split_view_shows_both_lists_and_adapts_to_width(services, tmp_path):
    from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo
    from breaklist.schemas import LIST_PIT1, LIST_PIT4

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    page = FakePage()
    view = BreakListView(page, services)
    view.day = DEMO_DAY
    view.refresh()
    left, right = view.panes["left"], view.panes["right"]
    assert view.body.content is left.control and left.list_name == LIST_PIT1  # single list
    options = [o.key for o in left.title.options]
    assert options == ["PIT1", "PIT2", "PIT3", "PIT4", "PIT5", "PIT7", "PIT8", "PIT9"]
    assert left.title.options[0].text.startswith("PIT 1 – Dealers (")
    assert left.title.options[1].text == "PIT 2 (0)"

    view.set_split(True)
    assert services.settings.load().split_view  # remembered
    layout = view.body.content
    assert isinstance(layout, ft.Row)  # always side by side
    assert layout.controls[0] is left.control and layout.controls[2] is right.control
    assert right.list_name == LIST_PIT4 and right.grid.rows  # both lists loaded
    assert_valid(view.control)

    # working in the PIT4 pane makes it the target of the toolbar
    right.table._on_name_tap(_event(local_position=_pos(y=3)))
    assert view.list_name == LIST_PIT4 and view.selection_bar.visible

    # the pit picker above a pane shows another pit there
    right.title.value = "PIT2"
    right._on_pick_list(_event(right.title))
    assert right.list_name == "PIT2" and right.grid.is_empty
    right.title.value = "PIT6"  # not a Limassol pit → ignored
    right._on_pick_list(_event(right.title))
    assert right.list_name == "PIT2"

    view.set_split(False)
    assert view.body.content is right.control


def test_missing_double_break_blinks_in_the_last_hour(services, tmp_path):
    from datetime import datetime

    from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    view = BreakListView(FakePage(), services)
    view.day = DEMO_DAY
    view.refresh()
    pane = view.active_pane

    # pretend the list was sent to the monitor at 14:30: shift-7 people without a
    # double break are in their last hour
    services.breaklist.record_monitor_send(DEMO_DAY, pane.list_name, datetime(2026, 8, 5, 14, 30))
    pane.update_summary()
    assert pane.urgent_rows() and pane.attention
    view.blink_step()
    first = pane.missing_button.bgcolor
    view.blink_step()
    assert pane.missing_button.bgcolor != first  # it blinks

    services.settings.update(double_break_attention=False)  # switched off in Settings
    pane.update_summary()
    view.blink_step()
    assert not pane.attention and pane.missing_button.bgcolor is None


def test_edit_name_and_shift_from_the_right_click_menu(services, tmp_path):
    from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    page = FakePage()
    view = BreakListView(page, services)
    view.day = DEMO_DAY
    view.refresh()
    table = view.table
    row = table.rows[0]

    # right-click → single selection → the menu offers "Edit name / shift…"
    table.selection.select_only(row.employee_id)
    labels = [item.content for item in table._menu_items()]
    assert labels[0] == "Edit name / shift…"
    table._menu_items()[0].on_click(None)
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    name_field, shift_field = dialog.content.controls[:2]
    assert view._dialog_open

    _key(view, "A", ctrl=True)  # typing in the dialog never reaches the break list
    assert table.selected_ids() == [row.employee_id]

    name_field.value = "NEW, Name"
    shift_field.value = "14"
    dialog.actions[-1].on_click(None)  # Save
    assert not view._dialog_open
    edited = next(r for r in view.grid.rows if r.employee_id == row.employee_id)
    assert edited.full_name == "NEW, Name" and edited.name_edited
    assert edited.shift_code == "14" and edited.shift_edited
    assert edited.shift_window[0].hour == 14

    # survives a roster re-import
    services.roster.import_file(services.settings.load().last_roster_path)
    view.refresh()
    again = next(r for r in view.grid.rows if r.employee_id == row.employee_id)
    assert (again.full_name, again.shift_code) == ("NEW, Name", "14")

    # "Back to roster"
    view.open_edit_dialog(row.employee_id)
    page.dialogs[-1].actions[0].on_click(None)
    back = next(r for r in view.grid.rows if r.employee_id == row.employee_id)
    assert not back.name_edited and not back.shift_edited

    # R (day off) removes the person from this day's list
    view.open_edit_dialog(row.employee_id)
    page.dialogs[-1].content.controls[1].value = "r"
    page.dialogs[-1].actions[-1].on_click(None)
    assert row.employee_id not in {r.employee_id for r in view.grid.rows}


def test_keyboard_stays_in_the_break_list(services, sample_roster):
    services.roster.import_file(sample_roster)
    page = FakePage()
    focused = []
    page.run_task = lambda handler, *args: focused.append(handler)
    view = BreakListView(page, services)
    view.day = date(2026, 8, 3)
    view.refresh()
    focused.clear()  # (the blinking loop was started)
    table = view.table

    # clicking a cell takes the keyboard focus into the invisible sink (not the menu)
    table._on_cell_click(_event(_cell_of(table, 0, 5)))
    assert focused == [view._focus_sink]
    assert view.key_sink.shift_enter and view.key_sink.ignore_up_down_keys

    # if something else steals the focus while a cell is active, it is taken back
    view._on_sink_blur(None)
    assert len(focused) == 2

    # leaving the page deactivates the grid → no more grabbing
    view.on_hide()
    assert table.active is None
    view._on_sink_blur(None)
    assert len(focused) == 2


def test_login_chooses_the_casino_and_the_pits(services, sample_roster):
    from breaklist.ui.shell import AppShell

    services.roster.import_file(sample_roster)
    page = FakePage()
    shell = AppShell(page, services)
    shell.start()
    login = shell.login_fields
    assert shell.root.content is not shell.main and "log in" in page.title
    assert login.site.value == "LIMASSOL"  # the default
    assert_valid(shell.root)
    _key_count = len(page.dialogs)
    shell._on_page_key(_event(key="Enter"))  # keys never reach the hidden break list
    assert len(page.dialogs) == _key_count

    # the Nicosia account does not work for Limassol
    login.user.value, login.password.value = "tgnic", "tgnicosia"
    login.submit(None)
    assert shell.session is None and "Limassol" in login.error.value
    login.user.value, login.password.value = "tglim", "tglimassol"
    login.password.on_submit(None)
    assert shell.session.user == "tglim" and not shell.unlocked
    assert shell.root.content is shell.main and shell.site_text.value == "Limassol"
    shown = [c.value for c in walk(shell.rail) if isinstance(c, ft.Text)]
    assert "tglim" not in shown  # no user name under the casino
    view = shell._current
    assert isinstance(view, BreakListView)
    assert "PIT6" not in view.visible_lists() and len(view.visible_lists()) == 8
    assert view.split_button.visible

    # log out → Nicosia: only PIT 6
    shell.logout()
    assert shell.root.content is not shell.main and shell.session is None
    login = shell.login_fields
    login.site.value = "NICOSIA"
    login.user.value, login.password.value = "tgnic", "tgnicosia"
    login.submit(None)
    assert services.settings.load().site == "NICOSIA" and shell.site_text.value == "Nicosia"
    view = shell._current
    assert view.visible_lists() == ("PIT6",)
    assert [p.list_name for p in view.panes.values()] == ["PIT6", "PIT6"]
    assert [o.key for o in view.active_pane.title.options] == ["PIT6"]
    assert not view.split_button.visible and not view.split

    # admin may log in at start too and has the admin pages unlocked
    shell.logout()
    login = shell.login_fields
    login.user.value, login.password.value = "admin", "melco"
    login.submit(None)
    assert shell.session.is_admin and shell.unlocked and shell.session.site == "LIMASSOL"
    shell.show(1)  # Roster: both casinos can be imported, whichever one is logged in
    roster = shell._current
    assert roster.roster_card.visible and roster.access_card.visible
    assert "Limassol" in roster.site_info.value
    assert_valid(roster.control)
    roster._show_access_table(None)  # no database chosen → a hint, no crash


def test_imports_go_to_their_own_site_whatever_is_shown(services, sample_roster):
    from breaklist.db.models import SITE_LIMASSOL, SITE_NICOSIA

    services.switch_site(SITE_NICOSIA)
    services.roster.import_file(sample_roster, site=SITE_LIMASSOL)
    assert services.roster.imported_months() == []  # Nicosia still empty
    assert services.roster.imported_months(SITE_LIMASSOL)
    services.switch_site(SITE_LIMASSOL)
    assert services.roster.imported_months()
    assert services.roster.imported_months(SITE_NICOSIA) == []


# ------------------------------------------------------------------ overtime / added people
def _demo_view(services, tmp_path):
    from breaklist.devtools.demo_data import DEMO_DAY, build_demo_roster, load_demo

    load_demo(services, build_demo_roster(tmp_path / "demo.xlsm"))
    page = FakePage()
    view = BreakListView(page, services)
    view.day = DEMO_DAY
    view.refresh()
    return page, view


def test_overtime_for_a_no_overtime_person_asks_first(services, tmp_path):
    page, view = _demo_view(services, tmp_path)
    pane = view.active_pane
    row = next(r for r in pane.grid.rows if r.no_overtime and r.shift_window)
    col = pane.grid.slots.index(row.shift_window[1])  # the orange end-of-shift cell

    pane._on_cell_edit(row, col, "AR19")
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    assert "overtime" in dialog.title.value.lower() and view._dialog_open
    dialog.actions[0].on_click(None)  # No
    assert not view._dialog_open
    current = next(r for r in pane.grid.rows if r.employee_id == row.employee_id)
    assert current.cells[col].code is None

    pane._on_cell_edit(current, col, "AR19")
    page.dialogs[-1].actions[-1].on_click(None)  # Yes
    saved = next(r for r in pane.grid.rows if r.employee_id == row.employee_id)
    assert saved.cells[col].code == "AR19" and saved.cells[col].overtime
    assert saved.cells[col].bgcolor == services.settings.load().color_rules().color_end_marker

    # someone without the marker: no question
    other = next(r for r in pane.grid.rows if not r.no_overtime and r.shift_window)
    other_col = pane.grid.slots.index(other.shift_window[1])
    count = len(page.dialogs)
    pane._on_cell_edit(other, other_col, "AR20")
    assert len(page.dialogs) == count
    assert (
        next(r for r in pane.grid.rows if r.employee_id == other.employee_id)
        .cells[other_col]
        .overtime
    )


def test_add_person_row_dialog_and_remove(services, tmp_path):
    page, view = _demo_view(services, tmp_path)
    table = view.table
    assert table.view.total_rows == len(table.rows) + 1  # the "+ Add person…" row
    table.view.row_offset = max(0, len(table.rows) + 1 - table.view.visible_rows)
    table.paint()
    add_row = table.pool[len(table.rows) - table.view.row_offset]
    assert "Add person" in add_row.name_text.value

    from breaklist.ui.grid.frozen_grid import ROW_H

    y = (len(table.rows) - table.view.row_offset) * ROW_H + 5
    table._on_name_tap(_event(local_position=SimpleNamespace(x=5, y=y)))
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    name, suggestions, shift_row, _target, found = dialog.content.controls[:5]
    shift, _staff = shift_row.controls

    # suggestions come from the employees and the roster code file
    name.value = "andre"
    name.on_change(None)
    assert suggestions.controls
    name.value = "BRAND NEW, Person"
    name.on_change(None)
    assert not suggestions.controls and "new person" in found.value
    shift.value = "bad"
    dialog.actions[-1].on_click(None)
    assert "not a shift" in found.value and page.dialogs[-1] is dialog
    shift.value = "16"
    dialog.actions[-1].on_click(None)
    assert not view._dialog_open
    row = next(r for r in view.grid.rows if r.full_name == "BRAND NEW, Person")
    assert row.is_added and row.shift_code == "16"

    # right-click → Remove added person (only for added rows)
    table.selection.select_only(row.employee_id)
    labels = [item.content for item in table._menu_items()]
    assert "Remove added person…" in labels and "Add person…" in labels
    remove = next(i for i in table._menu_items() if i.content == "Remove added person…")
    remove.on_click(None)
    assert_valid(page.dialogs[-1])
    page.dialogs[-1].actions[-1].on_click(None)  # Remove
    assert row.employee_id not in {r.employee_id for r in view.grid.rows}

    other = view.grid.rows[0]
    table.selection.select_only(other.employee_id)
    assert "Remove added person…" not in [i.content for i in table._menu_items()]


def test_admin_lock_guards_every_page_but_the_break_list(services):
    from breaklist.ui.shell import NAV_ITEMS, AppShell

    page = FakePage()
    shell = AppShell(page, services)
    shell.show(0)
    assert [item.label for item in NAV_ITEMS if not item.locked] == ["Break list"]

    shell._on_nav(_event(SimpleNamespace(selected_index=1)))  # Roster
    assert shell.rail.selected_index == 0 and shell._index_of_current() == 0
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    user, password, error = dialog.content.controls[1:4]
    user.value, password.value = "admin", "wrong"
    dialog.actions[-1].on_click(None)
    assert error.value and not shell.unlocked and page.dialogs[-1] is dialog
    password.value = "melco"
    password.on_submit(None)  # Enter works too
    assert shell.unlocked and shell.rail.selected_index == 1
    assert shell.lock_text.value == "Unlocked"

    shell._on_nav(_event(SimpleNamespace(selected_index=5)))  # no second login
    assert shell.rail.selected_index == 5

    shell.lock()  # back to the break list
    assert not shell.unlocked and shell.rail.selected_index == 0

    # the casino picker needs the login too
    before = len(page.dialogs)
    shell.require_admin(lambda: shell.switch_site("NICOSIA"))
    assert len(page.dialogs) == before + 1
    assert services.settings.load().site == "LIMASSOL"


def test_daily_refresh_tick_refreshes_the_view(services, sample_roster, monkeypatch):
    from breaklist.ui.shell import AppShell

    page = FakePage()
    tasks = []
    page.run_task = lambda handler, *args: tasks.append(handler)
    shell = AppShell(page, services)
    shell.show(0)
    shell.start_background_tasks()
    shell.start_background_tasks()  # only once
    assert tasks.count(shell._refresh_loop) == 1

    services.settings.update(last_roster_path=str(sample_roster))
    refreshed = []
    monkeypatch.setattr(shell._current, "refresh", lambda: refreshed.append(True))
    shell.daily_refresh_tick()
    assert refreshed and services.settings.load().last_auto_refresh == date.today()
    assert services.roster.imported_months()
    shell.daily_refresh_tick()  # already done today
    assert len(refreshed) == 1


def test_missing_double_break_lists_only_started_shifts_without_one(services, tmp_path):
    from breaklist.devtools.demo_data import DEMO_DAY

    page, view = _demo_view(services, tmp_path)
    rows = view.grid.visible_rows
    at_13 = datetime.combine(DEMO_DAY, datetime.min.time()).replace(hour=13)
    missing_13 = [r for r in rows if r.lacks_double_break_at(at_13)]
    assert missing_13 and all(r.shift_window[0] <= at_13 for r in missing_13)
    assert not any(r.double_break for r in missing_13)
    later = [r for r in rows if r.shift_window and r.shift_window[0] > at_13]
    assert later and not set(map(id, later)) & set(map(id, missing_13))  # not started yet

    # a past day: everyone who worked that day without a double break
    pane = view.active_pane
    expected = {r.employee_id for r in rows if not r.double_break and r.shift_window}
    assert {r.employee_id for r in pane.missing_rows()} == expected
    pane.update_summary()
    assert pane.missing_text.value == f"Missing double break: {len(expected)}"

    view.open_missing_double_break()
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    lines = [(line.controls[0].value, line.controls[1].value) for line in dialog.content.controls]
    by_id = {r.employee_id: r for r in rows}
    assert {name for _, name in lines} == {by_id[i].display_name for i in expected}
    by_name = {r.display_name: r for r in rows}
    assert all(shift == by_name[name].shift_code for shift, name in lines)  # shift shown
    starts = [by_name[name].shift_window[0] for _, name in lines]
    assert starts == sorted(starts)  # earliest start on top
    assert starts[0] < starts[-1]

    # a future day: nobody can have missed it yet
    view.day = date(2099, 1, 1)
    assert pane.missing_rows() == []


# ------------------------------------------------------------------ fill handle / divider
def test_fill_handle_copies_a_position_sideways(services, tmp_path):
    from breaklist.ui.grid.frozen_grid import CELL_W, HANDLE_ZONE, ROW_H

    _page, view = _demo_view(services, tmp_path)
    pane = view.active_pane
    table = pane.table
    row_index, row = next(
        (i, r) for i, r in enumerate(table.rows) if r.shift_window and not r.no_overtime
    )
    start = next(i for i, s in enumerate(pane.grid.slots) if s == row.shift_window[0])
    services.breaklist.set_assignment(view.day, row.employee_id, pane.grid.slots[start], "AR19")
    view._load_all(keep_position=True)
    table.view.row_offset = row_index
    table.view.col_offset = start
    table.activate_cell(row_index, start)
    table.paint()
    pool = table.pool[0]
    assert pool.handles[0].visible  # the small square on the active, filled cell

    def pos(x, y):
        return _event(local_position=SimpleNamespace(x=x, y=y))

    corner = (CELL_W - HANDLE_ZONE / 2, ROW_H - HANDLE_ZONE / 2)
    table._on_cells_drag_start(pos(*corner))
    assert table._fill is not None
    table._on_cells_drag(pos(CELL_W * 3 + 5, ROW_H / 2))  # over 3 more cells
    table.paint()
    assert pool.texts[3].value == "AR19"  # preview while dragging
    table._on_cells_drag_end(_event())
    assert table._fill is None
    updated = next(r for r in table.rows if r.employee_id == row.employee_id)
    assert [c.code for c in updated.cells[start : start + 4]] == ["AR19"] * 4

    # a drag that does not start on the handle scrolls as before
    table._on_cells_drag_start(pos(CELL_W / 2, ROW_H / 2))
    assert table._fill is None
    table._on_cells_drag_end(_event())


def test_fill_into_overtime_asks_once_for_no_overtime_people(services, tmp_path):
    page, view = _demo_view(services, tmp_path)
    pane = view.active_pane
    row = next(r for r in pane.grid.rows if r.no_overtime and r.shift_window)
    end = pane.grid.slots.index(row.shift_window[1])
    count = len(page.dialogs)
    pane._on_fill(row, [end - 1, end, end + 1], "AR21")
    assert len(page.dialogs) == count + 1  # one question for the whole fill
    page.dialogs[-1].actions[-1].on_click(None)  # Yes
    saved = next(r for r in pane.grid.rows if r.employee_id == row.employee_id)
    assert [c.code for c in saved.cells[end - 1 : end + 2]] == ["AR21"] * 3


def test_split_divider_can_be_dragged(services, tmp_path):
    _page, view = _demo_view(services, tmp_path)
    view.set_split(True)
    left, right = view.panes["left"].control, view.panes["right"].control
    assert (left.expand, right.expand) == (500, 500)
    view._on_body_size(_event(width=1000))
    view._on_divider_drag(_event(primary_delta=200.0, local_delta=None))
    assert (left.expand, right.expand) == (700, 300)
    view._on_divider_drag(_event(primary_delta=900.0, local_delta=None))  # limited
    assert left.expand == 850
    view._on_divider_drag_end(None)
    assert services.settings.load().split_ratio == 0.85
    view.refresh()  # remembered
    assert view.panes["left"].control.expand == 850
    view.divider.on_double_tap(None)  # back to half and half
    assert view.panes["left"].control.expand == 500
    view.set_split(False)
    assert view.active_pane.control.expand is True


def test_settings_marker_labels_field(services):
    from breaklist.ui.views.settings_view import SettingsView, parse_marker_labels

    assert parse_marker_labels("## = 10hr, #% = 32hr, bad, = x") == {"##": "10hr", "#%": "32hr"}
    page = FakePage()
    view = SettingsView(page, services)
    view.refresh()
    assert view.marker_labels.value == "## = 10hr, #% = 32hr"
    assert view.default_hours.value == "8hr"
    view.marker_labels.value = "## = 10hr, ** = 39hr"
    view._save(None)
    assert services.settings.load().marker_labels == {"##": "10hr", "**": "39hr"}


def test_day_summary_dialog_and_export_button(services, tmp_path):
    import asyncio

    page, view = _demo_view(services, tmp_path)
    row = view.grid.visible_rows[0]
    services.breaklist.set_assignment(view.day, row.employee_id, row.shift_window[0], "HD10")
    view.open_day_summary()
    dialog = page.dialogs[-1]
    assert_valid(dialog)
    texts = [c.value for c in walk(dialog) if isinstance(c, ft.Text)]
    total = services.reports.day_summary(view.day).hd_minutes
    assert total >= 15
    assert f"HD hours: {total // 60}:{total % 60:02d}" in texts
    assert row.display_name in texts  # listed among the HD people
    assert any(str(t).startswith("PIT 1 – Dealers:") for t in texts)

    tasks = []
    page.run_task = lambda handler, *args: tasks.append(handler)
    dialog.actions[-1].on_click(None)  # Export to Excel → the save dialog
    assert tasks == [view._export_day]

    target = tmp_path / "exported.xlsx"
    view.export_to(str(target))
    assert target.exists()

    class Picker:
        async def save_file(self, **kwargs):
            assert kwargs["file_name"].endswith(".xlsx")
            return str(tmp_path / "picked.xlsx")

    original = ft.FilePicker
    ft.FilePicker = Picker
    try:
        asyncio.run(view._on_export(None))
    finally:
        ft.FilePicker = original
    assert (tmp_path / "picked.xlsx").exists()


def test_roster_page_asks_which_tab_to_read(services, tmp_path):
    from breaklist.devtools.demo_data import build_demo_roster
    from breaklist.ui.views.roster_view import RosterView
    from test_roster_import import _two_tab_roster

    path, roster_tab = _two_tab_roster(tmp_path)
    page = FakePage()
    view = RosterView(page, services)
    view.refresh()

    def alerts():
        return [d for d in page.dialogs if isinstance(d, ft.AlertDialog)]

    view._ask_tab_then_import(str(path))
    dialog = alerts()[-1]
    assert_valid(dialog)
    choice = dialog.content.controls[1]
    assert [r.value for r in choice.content.controls] == ["Notes", roster_tab]
    assert choice.value == roster_tab  # the tab with the roster is offered first
    dialog.actions[-1].on_click(None)  # Import
    settings = services.settings.load()
    assert settings.last_roster_path == str(path) and settings.roster_sheet == roster_tab
    assert f"tab: {roster_tab}" in view.roster_path.value

    # re-import uses the remembered tab without asking
    page.dialogs.clear()
    view._reimport_last(None)
    assert alerts() == []
    # "Choose tab…" asks again
    view._choose_tab_of_last()
    assert len(alerts()) == 1
    page.dialogs.clear()

    # the remembered tab was renamed in the new file → asked again
    services.settings.update(roster_sheet="Renamed")
    view._reimport_last(None)
    assert len(alerts()) == 1
    page.dialogs.clear()

    # a file with a single tab is read straight away
    single = build_demo_roster(tmp_path / "single.xlsm")
    view._ask_tab_then_import(str(single))
    assert alerts() == []
    assert services.settings.load().last_roster_path == str(single)
