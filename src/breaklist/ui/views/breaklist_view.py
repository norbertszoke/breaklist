"""The break list page.

One pane per list (PIT1 / PIT4). Normally one pane is shown and the segmented button switches
between them; with *Split view* both are shown side by side, each taking half of the width.
Each pane has its own header (active count, missing double break, hidden people) and its own
frozen-pane grid.

The monitor time is chosen by clicking a time in a grid's header; "Send to monitor" sends the
assignments of that time slot.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta

import flet as ft

from breaklist.domain.coloring import needs_overtime_warning
from breaklist.domain.pits import LISTS, default_pair, list_title, short_title, visible_lists
from breaklist.domain.shifts import normalize_code, parse_shift
from breaklist.domain.stations import BREAK_CODE
from breaklist.domain.summary import format_hours
from breaklist.services.breaklist_service import DayGrid, GridRow
from breaklist.ui.grid.frozen_grid import FrozenGrid, GridCallbacks
from breaklist.ui.views.base import View
from breaklist.ui.widgets import confirm, empty_state, swatch

log = logging.getLogger(__name__)

LEFT, RIGHT = "left", "right"  # the two panes (split view: side by side)
SPLIT_MIN, SPLIT_MAX = 0.15, 0.85  # how far the divider can be dragged
SPLIT_SCALE = 1000  # expand factors: left = ratio × 1000, right = the rest
BLINK_SECONDS = 0.6
REFRESH_TICKS = 50  # ≈ 30 s: re-count "active" / attention as the clock moves on


def pit_of(summary, title: str) -> str:
    """The pit key (PIT1 …) of a pit title in a day summary."""
    return next((p.pit for p in summary.pits if p.title == title), LISTS[0])


def format_day(day: date) -> str:
    return day.strftime("%a, %d %b %Y")


def nearest_day(days: list[date], target: date) -> date | None:
    if not days:
        return None
    return min(days, key=lambda d: (abs((d - target).days), d < target))


class ListPane:
    """Header + grid of one list."""

    def __init__(self, view: BreakListView, key: str, list_name: str) -> None:
        self.view = view
        self.key = key
        self.list_name = list_name
        self.grid: DayGrid | None = None
        self.attention = False
        self._blink_on = False
        self.table = FrozenGrid(
            view.page,
            GridCallbacks(
                on_cell_edit=self._on_cell_edit,
                on_hide=lambda ids: view.hide_rows(ids, pane=self),
                on_move=lambda ids: view.move_rows(ids, pane=self),
                on_auto=lambda ids: view.auto_rows(ids, pane=self),
                on_show_hidden=lambda: view.open_hidden_dialog(pane=self),
                on_selection_change=lambda count: view.on_selection_change(self, count),
                on_activate=lambda: view.activate(self),
                on_header_click=view.set_monitor_time,
                on_edit=lambda employee_id: view.open_edit_dialog(employee_id, pane=self),
                on_add=lambda: view.open_add_dialog(pane=self),
                on_remove=lambda employee_id: view.remove_added_person(employee_id, pane=self),
                on_fill=self._on_fill,
            ),
        )
        # Which pit this pane shows (PIT 1 – Dealers, PIT 2 … PIT 9 – those of this casino).
        self.title = ft.Dropdown(
            value=list_name,
            width=230,
            dense=True,
            text_style=ft.TextStyle(size=15, weight=ft.FontWeight.W_700),
            tooltip="Which list (pit) to show here",
            options=[ft.DropdownOption(key=list_name, text=list_title(list_name))],
            on_select=self._on_pick_list,
        )
        self.active_text = ft.Text(
            size=13,
            weight=ft.FontWeight.W_600,
            tooltip="Not hidden and between shift start and end at the time of the last "
            "“Send to monitor” (before the first send: now, if this is today)",
        )
        self.missing_text = ft.Text("Missing double break: 0", size=13)
        self.missing_icon = ft.Icon(ft.Icons.FREE_BREAKFAST, size=18)
        self.missing_button = ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
            border_radius=ft.BorderRadius.all(16),
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            tooltip="People who already started their shift and have had no double break "
            "(two BRs in a row) yet – click for the list",
            on_click=lambda _: view.open_missing_double_break(pane=self),
            content=ft.Row(tight=True, spacing=6, controls=[self.missing_icon, self.missing_text]),
        )
        self.hidden_button = ft.TextButton(
            "Hidden (0)",
            icon=ft.Icons.VISIBILITY,
            visible=False,
            on_click=lambda _: view.open_hidden_dialog(pane=self),
        )
        self.body = ft.Container(expand=True)
        self.header = ft.Row(
            wrap=True,
            spacing=12,
            run_spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.title,
                self.active_text,
                self.missing_button,
                self.hidden_button,
            ],
        )
        self.control = ft.Column(expand=True, spacing=6, controls=[self.header, self.body])

    # ---------------------------------------------------------------- data
    def set_options(self, lists: tuple[str, ...], counts: dict[str, int]) -> None:
        self.title.options = [
            ft.DropdownOption(key=name, text=f"{list_title(name)} ({counts.get(name, 0)})")
            for name in lists
        ]
        self.title.value = self.list_name

    def _on_pick_list(self, e) -> None:
        name = e.control.value
        if not name or name == self.list_name:
            return
        self.view.show_list(self, name)

    def load(self, *, keep_position: bool = False) -> None:
        view = self.view
        try:
            self.grid = view.services.breaklist.build_day(view.day, self.list_name)
        except Exception as exc:
            self.grid = None
            view.fail("Could not load the day", exc)
            return
        hidden = len(self.grid.hidden_rows)
        self.hidden_button.content = f"Hidden ({hidden})"
        self.hidden_button.visible = bool(hidden)
        if self.grid.is_empty:
            self.table.set_data(None)
            self.body.content = view.empty_body()
        else:
            self.body.content = self.table.control
            self.table.set_data(self.grid, keep_position=keep_position)
        self.update_summary()

    def reference(self) -> datetime | None:
        return self.view.services.breaklist.active_reference(
            self.view.day, self.list_name, datetime.now()
        )

    def missing_moment(self) -> datetime | None:
        """Up to when "missing double break" is counted: now on today's list, the whole day
        on a past day, nothing on a future day."""
        now = datetime.now()
        if self.view.day == now.date():
            return now
        if self.view.day < now.date():
            return datetime.combine(self.view.day, datetime.max.time())
        return None

    def missing_rows(self) -> list[GridRow]:
        """Only people who already started their shift and had no double break."""
        moment = self.missing_moment()
        if moment is None or not self.grid:
            return []
        return [r for r in self.grid.visible_rows if r.lacks_double_break_at(moment)]

    def urgent_rows(self) -> list[GridRow]:
        reference = self.reference()
        if reference is None:
            return []
        return [r for r in self.missing_rows() if r.needs_double_break_attention(reference)]

    def update_summary(self) -> None:
        grid = self.grid
        if not grid or grid.is_empty:
            self.active_text.value = ""
            self.missing_button.visible = False
            self.attention = False
            return
        reference = self.reference()
        if reference is None:
            self.active_text.value = "Active: – (not sent to monitor yet)"
        else:
            active = sum(1 for r in grid.visible_rows if r.is_active_at(reference))
            self.active_text.value = f"Active at {reference:%H:%M}: {active}"
        missing = self.missing_rows()
        self.missing_button.visible = True
        self.missing_text.value = f"Missing double break: {len(missing)}"
        settings = self.view.services.settings.load()
        self.attention = settings.double_break_attention and bool(self.urgent_rows())
        self.paint_blink(self._blink_on and self.attention)

    def paint_blink(self, on: bool) -> None:
        self._blink_on = on
        if on:
            self.missing_button.bgcolor = ft.Colors.ERROR
            self.missing_text.color = ft.Colors.ON_ERROR
            self.missing_icon.color = ft.Colors.ON_ERROR
            self.missing_text.weight = ft.FontWeight.W_700
        else:
            self.missing_button.bgcolor = ft.Colors.ERROR_CONTAINER if self.attention else None
            color = ft.Colors.ON_ERROR_CONTAINER if self.attention else None
            self.missing_text.color = color
            self.missing_icon.color = color
            self.missing_text.weight = ft.FontWeight.W_700 if self.attention else None

    # ---------------------------------------------------------------- typing
    def _on_cell_edit(self, row: GridRow, col_index: int, code: str | None) -> None:
        """The in-cell editor saved a value (``None`` = the cell was emptied)."""
        view = self.view
        if self.grid is None:
            return
        slot = self.grid.slots[col_index]
        if needs_overtime_warning(
            slot, row.shift_window, code, row.cells[col_index].code, row.no_overtime
        ):
            view.confirm_overtime(row, slot, lambda: self._save_cell(row, col_index, code))
            return
        self._save_cell(row, col_index, code)

    def _on_fill(self, row: GridRow, columns: list[int], code: str) -> None:
        """Fill handle dragged: the same position into every cell passed (one question if any
        of them is overtime for someone with the no-overtime marker)."""
        if self.grid is None or not columns:
            return
        slots = self.grid.slots
        overtime = [
            c
            for c in columns
            if needs_overtime_warning(
                slots[c], row.shift_window, code, row.cells[c].code, row.no_overtime
            )
        ]
        if overtime:
            self.view.confirm_overtime(
                row, slots[overtime[0]], lambda: self._save_cells(row, columns, code)
            )
            return
        self._save_cells(row, columns, code)

    def _save_cells(self, row: GridRow, columns: list[int], code: str) -> None:
        view = self.view
        if self.grid is None:
            return
        try:
            for c in columns:
                view.services.breaklist.set_assignment(
                    view.day, row.employee_id, self.grid.slots[c], code
                )
        except Exception as exc:
            view.fail("Could not copy the position", exc)
        self._refresh_row(row)

    def _refresh_row(self, row: GridRow) -> None:
        view = self.view
        if self.grid is None:
            return
        updated = view.services.breaklist.build_row(view.day, row.employee_id, self.grid.slots)
        if updated is not None:
            self.table.replace_row(updated)
        self.update_summary()
        for other in view.panes.values():  # split view showing the same pit twice
            if other is not self and other.list_name == self.list_name and updated is not None:
                other.table.replace_row(updated)
                other.update_summary()
        with contextlib.suppress(RuntimeError):  # not mounted (tests)
            self.header.update()

    def _save_cell(self, row: GridRow, col_index: int, code: str | None) -> None:
        view = self.view
        if self.grid is None:
            return
        try:
            view.services.breaklist.set_assignment(
                view.day, row.employee_id, self.grid.slots[col_index], code
            )
        except Exception as exc:
            view.fail("Could not save the cell", exc)
            return
        self._refresh_row(row)


class BreakListView(View):
    title = "Break list"

    def __init__(self, page, services) -> None:
        self.day = date.today()
        self.active_key = LEFT
        self.split = False
        self.monitor_time: datetime | None = None
        self._dialog_open = False
        self._blink_task_started = False
        super().__init__(page, services)

    # ---------------------------------------------------------------- compatibility helpers
    @property
    def active_pane(self) -> ListPane:
        return self.panes[self.active_key]

    @property
    def list_name(self) -> str:
        """The list (pit) of the pane the user works in."""
        return self.active_pane.list_name

    def visible_lists(self) -> tuple[str, ...]:
        return visible_lists(self.services.settings.load().site)

    @property
    def table(self) -> FrozenGrid:
        return self.active_pane.table

    @property
    def grid(self) -> DayGrid | None:
        return self.active_pane.grid

    @property
    def hidden_button(self) -> ft.TextButton:
        return self.active_pane.hidden_button

    @property
    def active_text(self) -> ft.Text:
        return self.active_pane.active_text

    @property
    def missing_button(self) -> ft.Container:
        return self.active_pane.missing_button

    # ================================================================ layout
    def build(self) -> ft.Control:
        first, second = default_pair(self.services.settings.load().site)
        self.panes = {LEFT: ListPane(self, LEFT, first), RIGHT: ListPane(self, RIGHT, second)}
        self.date_button = ft.OutlinedButton(
            content=format_day(self.day),
            icon=ft.Icons.CALENDAR_MONTH,
            on_click=self._open_date_picker,
        )
        self.split_button = ft.OutlinedButton(
            "Split view",
            icon=ft.Icons.VERTICAL_SPLIT,
            tooltip="Show two lists side by side (choose the pit above each one)",
            on_click=lambda _: self.set_split(not self.split),
        )
        self.monitor_button = ft.FilledButton(
            "Send to monitor",
            icon=ft.Icons.CAST,
            tooltip="Click a time in the header to choose which slot is sent",
            on_click=lambda _: self.send_to_monitor(),
        )
        self.monitor_text = ft.Text(size=13, weight=ft.FontWeight.W_600)
        self.summary_button = ft.OutlinedButton(
            "Day summary",
            icon=ft.Icons.SUMMARIZE,
            tooltip="HD hours and other totals of this day",
            on_click=lambda _: self.open_day_summary(),
        )
        self.export_button = ft.OutlinedButton(
            "Export",
            icon=ft.Icons.TABLE_VIEW,
            tooltip="Save this day's break list (every pit + the summary) as an Excel file",
            on_click=self._on_export,
        )
        self.selection_text = ft.Text(size=13, weight=ft.FontWeight.W_600)
        self.hide_button = ft.OutlinedButton(
            "Hide", icon=ft.Icons.VISIBILITY_OFF, on_click=lambda _: self.hide_rows(None)
        )
        self.move_button = ft.OutlinedButton(
            "Move to…", icon=ft.Icons.SWAP_HORIZ, on_click=lambda _: self.move_rows(None)
        )
        self.clear_button = ft.TextButton(
            "Clear", icon=ft.Icons.DESELECT, on_click=lambda _: self.table.clear_selection()
        )

        toolbar = ft.Row(
            wrap=True,
            spacing=10,
            run_spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.IconButton(
                    ft.Icons.CHEVRON_LEFT,
                    tooltip="Previous day",
                    on_click=lambda _: self.shift_day(-1),
                ),
                self.date_button,
                ft.IconButton(
                    ft.Icons.CHEVRON_RIGHT,
                    tooltip="Next day",
                    on_click=lambda _: self.shift_day(1),
                ),
                ft.TextButton(
                    "Today", icon=ft.Icons.TODAY, on_click=lambda _: self.go_to(date.today())
                ),
                ft.Container(width=8),
                self.split_button,
                self.monitor_button,
                self.monitor_text,
                self.summary_button,
                self.export_button,
            ],
        )
        # Only shown while names are selected.
        # NOTE: never put an ``expand`` child into a ``wrap=True`` Row – Flutter cannot
        # expand inside a Wrap and draws a huge grey error box instead (release mode).
        self.selection_bar = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=6,
            visible=False,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.CHECKLIST, color=ft.Colors.PRIMARY),
                self.selection_text,
                self.hide_button,
                self.move_button,
                self.clear_button,
            ],
        )
        self.legend = ft.Row(spacing=14, run_spacing=6, wrap=True)
        self.body = ft.Container(expand=True, on_size_change=self._on_body_size)
        self.body_width = 0.0
        self.split_ratio = 0.5
        self.divider = ft.GestureDetector(
            mouse_cursor=ft.MouseCursor.RESIZE_LEFT_RIGHT,
            drag_interval=16,
            on_horizontal_drag_update=self._on_divider_drag,
            on_horizontal_drag_end=self._on_divider_drag_end,
            on_double_tap=lambda _: self.set_split_ratio(0.5, save=True),
            content=ft.Container(
                width=17,
                tooltip="Drag to make one list wider · double-click: half and half",
                content=ft.VerticalDivider(width=17, thickness=3),
            ),
        )
        content = ft.Container(
            expand=True,
            padding=ft.Padding.only(left=16, right=16, top=12, bottom=10),
            content=ft.Column(
                expand=True,
                spacing=8,
                controls=[toolbar, self.selection_bar, self.legend, self.body],
            ),
        )
        # Tracks Shift for Shift + wheel (sideways scrolling).
        self.keys = ft.KeyboardListener(
            content=content,
            autofocus=True,
            on_key_down=self._on_key_down,
            on_key_up=self._on_key_up,
        )
        # The "keyboard sink": an invisible text field that holds the keyboard focus while a
        # break list cell is active. It swallows Enter / arrows, so they can never activate
        # or move between other buttons (e.g. the menu on the left). What is typed is read
        # from the window's key events, not from this field.
        self.key_sink = ft.TextField(
            multiline=True,
            shift_enter=True,
            ignore_up_down_keys=True,
            dense=True,
            border=ft.NoInputBorder(),
            enable_suggestions=False,
            autocorrect=False,
            on_blur=self._on_sink_blur,
        )
        sink_box = ft.Container(
            width=1, height=1, opacity=0.0, clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=self.key_sink, left=0, top=0,
        )  # fmt: skip
        return ft.Container(
            expand=True,
            content=ft.Stack(fit=ft.StackFit.EXPAND, controls=[sink_box, self.keys]),
        )

    # ---------------------------------------------------------------- keyboard focus
    def grab_keyboard(self) -> None:
        """Take the keyboard focus away from buttons / the menu while working in the grid."""
        if hasattr(self.page, "run_task"):
            self.page.run_task(self._focus_sink)

    async def _focus_sink(self) -> None:
        try:
            await self.key_sink.focus()
        except Exception:  # not on screen any more
            log.debug("key sink focus failed", exc_info=True)

    def _on_sink_blur(self, _) -> None:
        # Tab / a click elsewhere moved the focus: take it back while a cell is active
        # (but never from an open dialog).
        if self._dialog_open:
            return
        if any(pane.table.active is not None for pane in self.panes.values()):
            self.grab_keyboard()

    def is_busy(self) -> bool:
        return self._dialog_open or any(
            pane.table.active is not None for pane in self.panes.values()
        )

    def on_hide(self) -> None:
        for pane in self.panes.values():
            pane.table.finish_edit()

    def _layout_body(self) -> None:
        """One pane, or both side by side (each half of the width, divided in the middle)."""
        if not self.split:
            self.active_pane.control.expand = True
            self.body.content = self.active_pane.control
            return
        self._apply_split_ratio()
        self.body.content = ft.Row(
            expand=True,
            spacing=0,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[self.panes[LEFT].control, self.divider, self.panes[RIGHT].control],
        )

    # ---------------------------------------------------------------- draggable divider
    def _on_body_size(self, e) -> None:
        self.body_width = float(e.width or 0)

    def _apply_split_ratio(self) -> None:
        left = round(self.split_ratio * SPLIT_SCALE)
        self.panes[LEFT].control.expand = left
        self.panes[RIGHT].control.expand = SPLIT_SCALE - left

    def set_split_ratio(self, ratio: float, *, save: bool = False) -> None:
        self.split_ratio = min(max(ratio, SPLIT_MIN), SPLIT_MAX)
        self._apply_split_ratio()
        if save:
            self.services.settings.update(split_ratio=round(self.split_ratio, 3))
        self.update()

    def _on_divider_drag(self, e) -> None:
        """Like Total Commander: drag the middle line left / right."""
        width = self.body_width or 1200.0
        delta = e.primary_delta
        if delta is None and e.local_delta is not None:
            delta = e.local_delta.x
        if delta:
            self.set_split_ratio(self.split_ratio + delta / width)

    def _on_divider_drag_end(self, _) -> None:
        self.services.settings.update(split_ratio=round(self.split_ratio, 3))

    # ================================================================ data
    def refresh(self) -> None:
        settings = self.services.settings.load()
        lists = visible_lists(settings.site)
        self.split = settings.split_view and len(lists) > 1
        self.split_ratio = settings.split_ratio
        # e.g. after logging in at the other casino: only that casino's pits
        pair = default_pair(settings.site)
        for pane, fallback in zip(self.panes.values(), pair, strict=True):
            if pane.list_name not in lists:
                pane.list_name = fallback
        self._load_codes()
        self._render_legend()
        self._load_all()
        self.update()
        self._start_blinking()

    def _visible_panes(self) -> list[ListPane]:
        return list(self.panes.values()) if self.split else [self.active_pane]

    def _load_all(self, *, keep_position: bool = False) -> None:
        self.date_button.content = format_day(self.day)
        for pane in self.panes.values():
            pane.load(keep_position=keep_position)
        lists = self.visible_lists()
        loaded = next((p.grid for p in self.panes.values() if p.grid), None)
        counts = loaded.list_counts if loaded else {}
        for pane in self.panes.values():
            pane.set_options(lists, counts)
        self.split_button.visible = len(lists) > 1
        self.split_button.content = "Single list" if self.split else "Split view"
        self.split_button.icon = ft.Icons.VIEW_AGENDA if self.split else ft.Icons.VERTICAL_SPLIT
        self._update_move_button()
        self._layout_body()
        self._init_monitor_time()

    def _load_codes(self) -> None:
        stations = self.services.stations.list_stations(only_active=True)
        settings = self.services.settings.load()
        colors = {s.code: s.effective_color for s in stations}
        colors[BREAK_CODE] = settings.color_break
        codes = [BREAK_CODE, *(s.code for s in stations)]
        for pane in self.panes.values():
            pane.table.set_codes(codes, colors)
            pane.table.double_break_color = settings.color_double_break

    def _render_legend(self) -> None:
        s = self.services.settings.load()
        items = [
            (s.color_start_marker, "shift start"),
            (s.color_end_marker, "shift end"),
            (s.color_break, "BR / double break"),
            (s.color_orange, f"position {s.orange_after + 1}–{s.brown_after}"),
            (s.color_brown, f"position {s.brown_after + 1}+"),
            (s.color_supervisor, "supervisor"),
            (s.color_head_dealer, "HD"),
            (s.color_texas, "Texas dealer"),
        ]
        self.legend.controls = [
            ft.Row(
                spacing=6,
                tight=True,
                controls=[swatch(color, 14), ft.Text(label, size=12)],
            )
            for color, label in items
        ]

    def empty_body(self) -> ft.Control:
        state = empty_state(
            ft.Icons.EVENT_BUSY,
            "Nobody on this list for this day",
            "Import a roster on the Roster page, or switch day / list.",
        )
        # Prefer a day that already has assignments, otherwise the nearest roster day.
        target = nearest_day(
            self.services.breaklist.days_with_assignments(), self.day
        ) or nearest_day(self.services.breaklist.days_with_data(), self.day)
        if target is not None and target != self.day:
            state.content.controls.append(
                ft.FilledButton(
                    f"Go to {format_day(target)}",
                    icon=ft.Icons.EVENT,
                    on_click=lambda _: self.go_to(target),
                )
            )
        return state

    # ================================================================ split view
    def set_split(self, split: bool) -> None:
        for pane in self.panes.values():
            pane.table.finish_edit()
        self.split = split
        self.services.settings.update(split_view=split)
        self._load_all(keep_position=True)
        self.update()

    def activate(self, pane: ListPane) -> None:
        """The user works in this pane: it becomes the target of the toolbar / keyboard."""
        if pane.table.active is not None:
            self.grab_keyboard()
        if pane.key == self.active_key:
            return
        self.active_pane.table.finish_edit()  # only one active cell in the whole window
        self.active_key = pane.key
        self._update_move_button()

    def show_list(self, pane: ListPane, list_name: str) -> None:
        """The pit picker of a pane: show another list there."""
        if list_name not in self.visible_lists():
            return
        for each in self.panes.values():
            each.table.finish_edit()
        pane.table.selection.clear()
        pane.list_name = list_name
        self.active_key = pane.key
        self.selection_bar.visible = False
        pane.load()
        pane.set_options(self.visible_lists(), pane.grid.list_counts if pane.grid else {})
        self._update_move_button()
        self._layout_body()
        self.update()

    def _update_move_button(self) -> None:
        others = [n for n in self.visible_lists() if n != self.list_name]
        self.move_button.content = (
            f"Move to {short_title(others[0])}" if len(others) == 1 else "Move to…"
        )
        self.move_button.visible = bool(others)

    # ================================================================ blinking attention
    def _start_blinking(self) -> None:
        if self._blink_task_started or not hasattr(self.page, "run_task"):
            return
        self._blink_task_started = True
        self.page.run_task(self._blink_loop)

    async def _blink_loop(self) -> None:
        tick = 0
        while True:
            await asyncio.sleep(BLINK_SECONDS)
            tick += 1
            try:
                self.blink_step(refresh=tick % REFRESH_TICKS == 0)
            except Exception:  # never let the loop die (e.g. view not mounted right now)
                log.debug("blink step failed", exc_info=True)

    def blink_step(self, *, refresh: bool = False) -> None:
        changed = []
        for pane in self._visible_panes():
            if refresh:
                pane.update_summary()
                changed.append(pane)
            if pane.attention:
                pane.paint_blink(not pane._blink_on)
                changed.append(pane)
            elif pane._blink_on:
                pane.paint_blink(False)
                changed.append(pane)
        for pane in dict.fromkeys(changed):
            with contextlib.suppress(RuntimeError):  # not on screen
                pane.header.update()

    # ================================================================ status / monitor
    def open_missing_double_break(self, pane: ListPane | None = None) -> None:
        """The people who have not had their double break that day, with their shift –
        earliest start first (they should get it first)."""
        pane = pane or self.active_pane
        missing = pane.missing_rows()
        if not missing:
            self.notify("Everyone has had a double break.")
            return
        urgent = {r.employee_id for r in pane.urgent_rows()}  # red, like the blinking button

        def start(row: GridRow) -> datetime:
            return row.shift_window[0] if row.shift_window else datetime.max

        names = [
            ft.Row(
                spacing=12,
                controls=[
                    ft.Text(row.shift_code, width=48, weight=ft.FontWeight.W_700),
                    ft.Text(
                        row.display_name,
                        no_wrap=True,
                        color=ft.Colors.ERROR if row.employee_id in urgent else None,
                    ),
                ],
            )
            for row in sorted(missing, key=lambda r: (start(r), r.display_name))
        ]
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(
                    f"No double break – {short_title(pane.list_name)}, {format_day(self.day)}"
                ),
                content=ft.Column(
                    width=420,
                    height=min(440, 26 * len(names) + 8),
                    scroll=ft.ScrollMode.AUTO,
                    spacing=6,
                    controls=names,
                ),
                actions=[ft.TextButton("Close", on_click=lambda _: self.page.pop_dialog())],
            )
        )

    # ---------------------------------------------------------------- day summary / export
    def open_day_summary(self) -> None:
        """HD hours of the day: everybody who was on an HD position, and the totals."""
        for pane in self.panes.values():
            pane.table.finish_edit()
        try:
            summary = self.services.reports.day_summary(self.day)
        except Exception as exc:
            self.fail("Could not make the summary", exc)
            return
        hd_lines = [
            ft.Row(
                spacing=12,
                controls=[
                    ft.Text(format_hours(person.hd_minutes), width=48, weight=ft.FontWeight.W_700),
                    ft.Text(person.shift, width=44),
                    ft.Text(person.name, no_wrap=True, expand=True),
                    ft.Text(short_title(pit_of(summary, title)), size=12, width=48),
                ],
            )
            for title, person in summary.hd_people
        ] or [ft.Text("Nobody was on an HD position this day.", italic=True)]
        pit_lines = [
            ft.Text(
                f"{pit.title}: {len(pit.people)} people · HD {format_hours(pit.hd_minutes)} · "
                f"positions {format_hours(pit.position_minutes)}",
                size=13,
            )
            for pit in summary.pits
        ]

        def close() -> None:
            self.page.pop_dialog()

        def export(_) -> None:
            close()
            if hasattr(self.page, "run_task"):
                self.page.run_task(self._export_day)

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Day summary – {format_day(self.day)}"),
                content=ft.Column(
                    width=560,
                    height=min(480, 30 * len(hd_lines) + 30 * len(pit_lines) + 120),
                    scroll=ft.ScrollMode.AUTO,
                    spacing=6,
                    controls=[
                        ft.Text(
                            f"HD hours: {format_hours(summary.hd_minutes)}",
                            size=18,
                            weight=ft.FontWeight.W_700,
                        ),
                        *hd_lines,
                        ft.Divider(),
                        *pit_lines,
                    ],
                ),
                actions=[
                    ft.TextButton("Close", on_click=lambda _: close()),
                    ft.FilledButton("Export to Excel", icon=ft.Icons.TABLE_VIEW, on_click=export),
                ],
            )
        )

    async def _on_export(self, _) -> None:
        await self._export_day()

    async def _export_day(self) -> None:
        """Ask where to save, then write this day's break list as .xlsx."""
        for pane in self.panes.values():
            pane.table.finish_edit()
        reports = self.services.reports
        settings = self.services.settings.load()
        try:
            path = await ft.FilePicker().save_file(
                dialog_title="Save the break list as Excel",
                file_name=reports.default_file_name(self.day),
                initial_directory=settings.last_export_dir,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["xlsx"],
            )
        except Exception as exc:
            self.fail("Could not open the save dialog", exc)
            return
        if not path:
            return
        self.export_to(path)

    def export_to(self, path: str) -> None:
        try:
            saved = self.services.reports.export_day(self.day, path)
        except PermissionError:
            self.fail("Could not save – is the file open in Excel? Close it and try again.")
            return
        except Exception as exc:
            self.fail("Could not export the break list", exc)
            return
        self.notify(f"Saved: {saved}")
        self.update()

    # ---------------------------------------------------------------- editing a person
    def open_edit_dialog(self, employee_id: int, pane: ListPane | None = None) -> None:
        """Right-click → Edit: change the name and / or the shift of this day by hand."""
        pane = pane or self.active_pane
        rows = pane.grid.rows if pane.grid else []
        row = next((r for r in rows if r.employee_id == employee_id), None)
        if row is None:
            return
        for each in self.panes.values():
            each.table.finish_edit()
        name = ft.TextField(
            label="Name",
            value=row.full_name,
            helper=f"Roster: {row.roster_name}",
            width=380,
            autofocus=True,
        )
        shift = ft.TextField(
            label=f"Shift on {format_day(self.day)}",
            value=row.shift_code,
            helper=f"Roster: {row.roster_shift or '–'} · e.g. 7, 7.1, 14, TH19 · R = day off",
            width=380,
            capitalization=ft.TextCapitalization.CHARACTERS,
        )

        def close() -> None:
            self._dialog_open = False
            self.page.pop_dialog()

        def save(_) -> None:
            code = normalize_code(shift.value)
            if not code:
                shift.error = "Enter a shift code (or R for a day off)"
                self.update()
                return
            self.services.employees.set_name_override(employee_id, name.value)
            self.services.breaklist.set_shift_override(self.day, employee_id, code)
            close()
            working = parse_shift(code) is not None
            self._load_all(keep_position=True)
            self.notify(
                "Saved."
                if working
                else f"Saved – {code} is not a working shift, "
                "so the person is no longer on the break list for this day."
            )
            self.update()

        def reset(_) -> None:
            self.services.employees.set_name_override(employee_id, None)
            self.services.breaklist.set_shift_override(self.day, employee_id, None)
            close()
            self._load_all(keep_position=True)
            self.notify("Back to the roster's name and shift.")
            self.update()

        name.on_submit = save
        shift.on_submit = save
        self._dialog_open = True
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Edit {row.shown_staff_no or row.full_name}"),
                on_dismiss=lambda _: setattr(self, "_dialog_open", False),
                content=ft.Column(
                    tight=True,
                    spacing=16,
                    controls=[
                        name,
                        shift,
                        ft.Text(
                            "The name change is kept for every day; the shift change only for "
                            "this day. Both survive re-importing the roster.",
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                ),
                actions=[
                    ft.TextButton(
                        "Back to roster",
                        icon=ft.Icons.RESTORE,
                        disabled=not (row.name_edited or row.shift_edited),
                        on_click=reset,
                    ),
                    ft.TextButton("Cancel", on_click=lambda _: close()),
                    ft.FilledButton("Save", icon=ft.Icons.CHECK, on_click=save),
                ],
            )
        )

    # ---------------------------------------------------------------- overtime
    def confirm_overtime(self, row: GridRow, slot: datetime, save: Callable[[], None]) -> None:
        """Someone with a no-overtime marker (##) would get an overtime position: ask first."""
        end = row.shift_window[1] if row.shift_window else slot

        def answer(yes: bool) -> None:
            self._dialog_open = False
            self.page.pop_dialog()
            if yes:
                save()
            if any(pane.table.active is not None for pane in self.panes.values()):
                self.grab_keyboard()

        self._dialog_open = True
        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                icon=ft.Icon(ft.Icons.WARNING_AMBER, color=ft.Colors.ERROR, size=36),
                title=ft.Text("Overtime position?"),
                content=ft.Text(
                    f"{row.full_name} may no longer do overtime officially (## marker).\n\n"
                    f"The shift ended at {end:%H:%M}. Are you sure you want to give an "
                    f"overtime position at {slot:%H:%M}?"
                ),
                actions=[
                    ft.TextButton("No", autofocus=True, on_click=lambda _: answer(False)),
                    ft.FilledButton(
                        "Yes, give overtime",
                        icon=ft.Icons.MORE_TIME,
                        style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR),
                        on_click=lambda _: answer(True),
                    ),
                ],
            )
        )

    # ---------------------------------------------------------------- people added by hand
    def open_add_dialog(self, pane: ListPane | None = None) -> None:
        """ "+ Add person": name, shift (staff ID / Rocco code filled in when found)."""
        pane = pane or self.active_pane
        for each in self.panes.values():
            each.table.finish_edit()
        chosen: dict[str, str | None] = {"staff_no": None}
        name = ft.TextField(label="Name", width=420, autofocus=True)
        staff = ft.TextField(
            label="Staff ID (optional)",
            width=200,
            helper="Filled in when the person is found",
        )
        shift = ft.TextField(
            label=f"Shift on {format_day(self.day)}",
            width=200,
            helper="e.g. 7, 7.1, 14, TH19",
            capitalization=ft.TextCapitalization.CHARACTERS,
        )
        target = ft.Dropdown(
            label="List",
            width=200,
            value=pane.list_name,
            options=[ft.DropdownOption(key=n, text=list_title(n)) for n in self.visible_lists()],
        )
        found = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        suggestions = ft.Column(spacing=0, tight=True)

        def pick(suggestion) -> None:
            name.value = suggestion.name
            staff.value = suggestion.staff_no
            chosen["staff_no"] = suggestion.staff_no or None
            code = f" · Rocco code ( {' '.join(suggestion.rocco_code)} )"
            found.value = f"Found: {suggestion.name} {suggestion.staff_no}" + (
                code if suggestion.rocco_code else ""
            )
            suggestions.controls = []
            self.update()

        def on_name_change(_) -> None:
            chosen["staff_no"] = None
            matches = self.services.breaklist.person_suggestions(name.value or "")
            suggestions.controls = [
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                    border_radius=ft.BorderRadius.all(6),
                    ink=True,
                    on_click=lambda _, s=s: pick(s),
                    content=ft.Text(
                        f"{s.name} {s.staff_no}"
                        + (f"  ( {' '.join(s.rocco_code)} )" if s.rocco_code else "")
                        + ("" if s.employee_id else "  · roster code file"),
                        size=13,
                    ),
                )
                for s in matches
            ]
            found.value = "" if matches else "Not found yet – a new person will be added."
            self.update()

        def close() -> None:
            self._dialog_open = False
            self.page.pop_dialog()

        def save(_) -> None:
            try:
                added = self.services.breaklist.add_person(
                    self.day,
                    name.value or "",
                    shift.value or "",
                    staff_no=(staff.value or "").strip() or chosen["staff_no"],
                    list_name=target.value or pane.list_name,
                )
            except ValueError as exc:
                found.value = f"⚠ {exc}"
                self.update()
                return
            close()
            self._load_all(keep_position=True)
            extra = []
            if added.staff_no:
                extra.append(added.staff_no)
            if added.rocco_code:
                extra.append(f"( {' '.join(added.rocco_code)} )")
            how = {
                "employee": "known employee",
                "roster code file": "found in the roster code file",
                "new": "new person",
            }[added.matched]
            self.notify(f"Added {added.name} {' '.join(extra)} ({how}).")
            self.update()

        name.on_change = on_name_change
        name.on_submit = save
        shift.on_submit = save
        staff.on_submit = save
        self._dialog_open = True
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Add person – {format_day(self.day)}"),
                on_dismiss=lambda _: setattr(self, "_dialog_open", False),
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    width=440,
                    controls=[
                        name,
                        suggestions,
                        ft.Row(spacing=12, controls=[shift, staff]),
                        target,
                        found,
                        ft.Text(
                            "Only for this day. Kept when the roster is re-imported; remove it "
                            "with right-click → Remove added person.",
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                    ],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda _: close()),
                    ft.FilledButton("Add", icon=ft.Icons.PERSON_ADD, on_click=save),
                ],
            )
        )

    def remove_added_person(self, employee_id: int, pane: ListPane | None = None) -> None:
        pane = pane or self.active_pane
        rows = pane.grid.rows if pane.grid else []
        row = next((r for r in rows if r.employee_id == employee_id), None)
        if row is None or not row.is_added:
            return
        for each in self.panes.values():
            each.table.finish_edit()

        def remove() -> None:
            try:
                self.services.breaklist.remove_added_person(self.day, employee_id)
            except ValueError as exc:
                self.fail(str(exc))
                return
            self._load_all(keep_position=True)
            self.notify(f"{row.full_name} removed from {format_day(self.day)}.")
            self.update()

        confirm(
            self.page,
            "Remove added person",
            f"Remove {row.full_name} from the break list of {format_day(self.day)}? "
            "Their positions on this day are deleted too.",
            remove,
            confirm_text="Remove",
            danger=True,
        )

    # ---------------------------------------------------------------- monitor time
    def _init_monitor_time(self) -> None:
        """Last sent time of this day, otherwise the current slot (today), otherwise none."""
        sent = [
            t
            for name in self.visible_lists()
            if (t := self.services.breaklist.last_monitor_send(self.day, name)) is not None
        ]
        if sent:
            moment = datetime.combine(self.day, max(sent).time())
        elif self.day == date.today():
            now = datetime.now()
            moment = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
        else:
            moment = None
        self._apply_monitor_time(moment)

    def set_monitor_time(self, slot: datetime) -> None:
        """A time was clicked in a header: that slot is what Send to monitor sends."""
        self._apply_monitor_time(slot)
        self.update()

    def _apply_monitor_time(self, moment: datetime | None) -> None:
        self.monitor_time = moment
        for pane in self.panes.values():
            pane.table.set_monitor_slot(moment)
        self.monitor_text.value = (
            f"Monitor time: {moment:%H:%M}" if moment else "Monitor time: click a time ↓"
        )

    def _monitor_pits(self) -> list[tuple[str, int, list[datetime]]]:
        """(pit, people, slots) of every pit that has people this day, plus the pits shown."""
        shown = {p.list_name: p.grid for p in self._visible_panes() if p.grid}
        loaded = next((g for g in shown.values()), None)
        counts = loaded.list_counts if loaded else {}
        pits = []
        for name in self.visible_lists():
            if not counts.get(name) and name not in shown:
                continue
            grid = shown.get(name) or self.services.breaklist.build_day(self.day, name)
            pits.append((name, len(grid.visible_rows), list(grid.slots)))
        return pits

    def send_to_monitor(self) -> None:
        """Summary popup: which time each pit sends (the marked time by default; any pit can
        be set to another time), then send."""
        if self.monitor_time is None:
            self.notify("Click a time in the header first (which slot should be sent).")
            return
        for pane in self.panes.values():
            pane.table.finish_edit()
        pits = self._monitor_pits()
        if not pits:
            self.notify("Nobody on the lists of this day.")
            return
        rows: list[tuple[str, ft.Checkbox, ft.Dropdown]] = []
        # every pit can choose any time of the day (the times of all lists of the day)
        times = sorted({self.monitor_time, *(slot for _, _, slots in pits for slot in slots)})
        for name, people, _slots in pits:
            options = [
                ft.DropdownOption(
                    key=slot.isoformat(),
                    text=f"{slot:%H:%M}" + (" (+1 day)" if slot.date() > self.day else ""),
                )
                for slot in times
            ]
            check = ft.Checkbox(label=f"{list_title(name)} ({people})", value=True, width=260)
            time = ft.Dropdown(
                value=self.monitor_time.isoformat(), options=options, width=150, dense=True
            )
            rows.append((name, check, time))

        def close() -> None:
            self._dialog_open = False
            self.page.pop_dialog()

        def send(_) -> None:
            sent = []
            for name, check, time in rows:
                if not check.value or not time.value:
                    continue
                when = datetime.fromisoformat(time.value)
                self.services.breaklist.record_monitor_send(self.day, name, when)
                sent.append(f"{short_title(name)} {when:%H:%M}")
            close()
            for pane in self.panes.values():
                pane.update_summary()
            if sent:
                self.notify(
                    "Sent to the monitors: " + ", ".join(sent) + " (the monitor display itself "
                    "is not connected yet)."
                )
            self.update()

        def all_to(value: str) -> None:
            for _, _, time in rows:
                time.value = value
            self.update()

        self._dialog_open = True
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Send to monitor – {format_day(self.day)}"),
                on_dismiss=lambda _: setattr(self, "_dialog_open", False),
                content=ft.Column(
                    tight=True,
                    spacing=8,
                    width=460,
                    height=min(460, 52 * len(rows) + 90),
                    scroll=ft.ScrollMode.AUTO,
                    controls=[
                        ft.Text(
                            f"Every pit sends {self.monitor_time:%H:%M} (the marked time). "
                            "Change the time of a pit here if it should send another one.",
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        *(
                            ft.Row(
                                spacing=12,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[check, time],
                            )
                            for _, check, time in rows
                        ),
                        ft.TextButton(
                            f"All back to {self.monitor_time:%H:%M}",
                            icon=ft.Icons.RESTORE,
                            on_click=lambda _: all_to(self.monitor_time.isoformat()),
                        ),
                    ],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda _: close()),
                    ft.FilledButton("Send", icon=ft.Icons.CAST, on_click=send),
                ],
            )
        )

    # ================================================================ keyboard
    def on_page_key(self, e) -> None:
        """Keyboard events of the whole window (also while typing in a cell)."""
        if self._dialog_open:  # typing into a dialog must not reach the break list
            return
        key = e.key or ""
        ctrl = bool(e.ctrl or e.meta or getattr(e, "alt", False))
        if self.active_pane.table.handle_key(key, shift=bool(e.shift), ctrl=ctrl):
            return
        if key == "Escape":
            self.table.clear_selection()
        elif key.upper() == "A" and (e.ctrl or e.meta):
            self.table.select_all()

    def _on_key_down(self, e) -> None:
        if "shift" in (e.key or "").lower():
            for pane in self.panes.values():
                pane.table.shift_down = True

    def _on_key_up(self, e) -> None:
        if "shift" in (e.key or "").lower():
            for pane in self.panes.values():
                pane.table.shift_down = False

    # ================================================================ selection actions
    def on_selection_change(self, pane: ListPane, count: int) -> None:
        if count:
            self.activate(pane)
        if pane is not self.active_pane and not count:
            return
        self.selection_text.value = "1 selected" if count == 1 else f"{count} selected"
        if self.split:
            self.selection_text.value += f" on {pane.list_name}"
        self.selection_bar.visible = bool(count)

    def _targets(self, ids: list[int] | None, pane: ListPane) -> list[int]:
        return ids if ids else pane.table.selected_ids()

    def _after_list_change(self) -> None:
        for pane in self.panes.values():
            pane.table.selection.clear()
        self.selection_bar.visible = False
        self._load_all(keep_position=True)

    def hide_rows(self, ids: list[int] | None, pane: ListPane | None = None) -> None:
        pane = pane or self.active_pane
        ids = self._targets(ids, pane)
        if not ids:
            return
        self.services.breaklist.set_hidden(self.day, ids, True)
        self._after_list_change()
        self.notify(f"{len(ids)} hidden – use “Hidden” to bring them back.")
        self.update()

    def move_rows(
        self, ids: list[int] | None, pane: ListPane | None = None, target: str | None = None
    ) -> None:
        """Move people to another pit; without ``target`` a picker of the pits is shown."""
        pane = pane or self.active_pane
        ids = self._targets(ids, pane)
        if not ids:
            return
        others = [n for n in self.visible_lists() if n != pane.list_name]
        if target is None and len(others) == 1:
            target = others[0]
        if target is None:
            self._open_move_dialog(ids, pane, others)
            return
        self.services.breaklist.move_employees(self.day, ids, target)
        self._after_list_change()
        self.notify(f"{len(ids)} moved to {short_title(target)}.")
        self.update()

    def _open_move_dialog(self, ids: list[int], pane: ListPane, others: list[str]) -> None:
        for each in self.panes.values():
            each.table.finish_edit()
        counts = pane.grid.list_counts if pane.grid else {}
        who = "1 person" if len(ids) == 1 else f"{len(ids)} people"

        def choose(name: str) -> None:
            self._dialog_open = False
            self.page.pop_dialog()
            self.move_rows(ids, pane, target=name)

        def cancel() -> None:
            self._dialog_open = False
            self.page.pop_dialog()

        self._dialog_open = True
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Move {who} to …"),
                on_dismiss=lambda _: setattr(self, "_dialog_open", False),
                content=ft.Row(
                    wrap=True,
                    spacing=8,
                    run_spacing=8,
                    width=420,
                    controls=[
                        ft.OutlinedButton(
                            f"{list_title(name)} ({counts.get(name, 0)})",
                            on_click=lambda _, name=name: choose(name),
                        )
                        for name in others
                    ],
                ),
                actions=[ft.TextButton("Cancel", on_click=lambda _: cancel())],
            )
        )

    def auto_rows(self, ids: list[int] | None, pane: ListPane | None = None) -> None:
        pane = pane or self.active_pane
        ids = self._targets(ids, pane)
        if not ids:
            return
        self.services.breaklist.reset_to_automatic(self.day, ids)
        self._after_list_change()
        self.notify(f"{len(ids)} back on the automatic list.")
        self.update()

    def open_hidden_dialog(self, pane: ListPane | None = None) -> None:
        pane = pane or self.active_pane
        hidden = pane.grid.hidden_rows if pane.grid else []
        if not hidden:
            self.notify("Nobody is hidden on this list.")
            return

        def show(ids: list[int]) -> None:
            self.page.pop_dialog()
            self.services.breaklist.set_hidden(self.day, ids, False)
            self._load_all(keep_position=True)
            self.notify(f"{len(ids)} shown again.")
            self.update()

        rows = [
            ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(
                        expand=True,
                        content=ft.Text(row.display_name, no_wrap=True),
                    ),
                    ft.Text(row.shift_code, weight=ft.FontWeight.W_700, width=44),
                    ft.TextButton(
                        "Show",
                        icon=ft.Icons.VISIBILITY,
                        on_click=lambda _, i=row.employee_id: show([i]),
                    ),
                ],
            )
            for row in hidden
        ]
        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text(f"Hidden on {pane.list_name} – {format_day(self.day)}"),
                content=ft.Column(
                    width=460,
                    height=min(420, 48 * len(rows) + 8),
                    scroll=ft.ScrollMode.AUTO,
                    spacing=0,
                    controls=rows,
                ),
                actions=[
                    ft.TextButton("Close", on_click=lambda _: self.page.pop_dialog()),
                    ft.FilledButton(
                        "Show all",
                        icon=ft.Icons.VISIBILITY,
                        on_click=lambda _: show([r.employee_id for r in hidden]),
                    ),
                ],
            )
        )

    # ================================================================ navigation
    def shift_day(self, delta: int) -> None:
        self.go_to(self.day + timedelta(days=delta))

    def go_to(self, day: date) -> None:
        for pane in self.panes.values():
            pane.table.finish_edit()
            pane.table.selection.clear()
        self.day = day
        self.selection_bar.visible = False
        self._load_all()
        self.update()

    def _open_date_picker(self, _) -> None:
        self.active_pane.table.finish_edit()  # typed dates must not land in a cell

        def on_change(e) -> None:
            value = e.control.value
            if value is not None:
                self.go_to(value.date() if isinstance(value, datetime) else value)

        self.page.show_dialog(
            ft.DatePicker(
                value=datetime.combine(self.day, datetime.min.time()),
                first_date=datetime(2024, 1, 1),
                last_date=datetime(2035, 12, 31),
                help_text="Which day's break list?",
                cancel_text="Cancel",
                confirm_text="Open",
                on_change=on_change,
            )
        )
