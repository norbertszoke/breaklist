"""The break list grid with frozen panes (like Excel's "Freeze Panes").

* The name + shift columns and the time header never scroll, so the names always stay
  next to their row while scrolling sideways, and the times stay on top.
* Scrolling is cell by cell (rows / 15-minute columns): mouse wheel (Shift + wheel =
  sideways), dragging the cell area with the left mouse button, or the scrollbars.
* Only the visible window is rendered (a fixed pool of cell controls whose content is
  re-painted on scroll), so the grid stays fast however long the day is.
* Excel-like cells: a click makes a cell the active cell, typing goes straight into it
  (no second click), matching stations are offered below the cell, arrows / Enter / Tab save
  and move to the neighbouring cell. Typing is read from the window's key events and shown
  in the cell – there is no text field, so no focus / cursor problems.
* Clicking a time in the header marks it as the monitor time (what "Send to monitor" sends).
* Rows can be selected on the name column: click, Ctrl + click, drag, Ctrl + drag.
  Right-click opens a menu (hide, move to the other list, …).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import flet as ft

from breaklist.domain.coloring import CellKind, CellStyle
from breaklist.domain.slots import is_full_hour, slot_label
from breaklist.services.breaklist_service import DayGrid, GridRow
from breaklist.ui.grid.editing import MOVE_KEYS, key_char, normalize_entry, step, suggest
from breaklist.ui.grid.scrollbar import THICKNESS, ScrollBar
from breaklist.ui.grid.selection import RowSelection
from breaklist.ui.grid.viewport import StepAccumulator, Viewport

log = logging.getLogger(__name__)

ROW_H = 26
CELL_W = 54
NAME_W = 370  # "SURNAME First Names 1234567 10hr ( 6 6 7 7 3 7 )"
SHIFT_W = 50
HEADER_H = 34
FROZEN_W = NAME_W + SHIFT_W
WHEEL_ROWS_PER_NOTCH = 3
WHEEL_NOTCH = 100.0
SUGGEST_ITEM_H = 26
SUGGEST_W = 150
SUGGEST_MAX = 8

GRID_LINE = ft.Colors.OUTLINE_VARIANT


@dataclass(slots=True)
class GridCallbacks:
    on_cell_edit: Callable[[GridRow, int, str | None], None]
    on_hide: Callable[[list[int]], None]
    on_move: Callable[[list[int]], None]
    on_auto: Callable[[list[int]], None]
    on_show_hidden: Callable[[], None]
    on_selection_change: Callable[[int], None]
    on_activate: Callable[[], None] = lambda: None  # the user started working in this grid
    on_header_click: Callable[[datetime], None] = lambda slot: None
    on_edit: Callable[[int], None] = lambda employee_id: None
    on_add: Callable[[], None] = lambda: None  # "+ Add person" row clicked
    on_remove: Callable[[int], None] = lambda employee_id: None  # remove a person added by hand
    # fill handle: copy a cell's code into other cells of the row (row, columns, code)
    on_fill: Callable[[GridRow, list[int], str], None] = lambda row, cols, code: None


HANDLE = 7  # size of the fill handle square (px)
HANDLE_ZONE = 12  # how close to the corner a drag must start to grab the handle (px)


@dataclass(slots=True)
class _Fill:
    """An Excel-like fill in progress: copy ``code`` from ``source`` to the cells up to
    ``target`` (either direction) in one row."""

    row: int
    source: int
    target: int
    code: str

    def columns(self) -> list[int]:
        if self.target > self.source:
            return list(range(self.source + 1, self.target + 1))
        return list(range(self.target, self.source))


class _PoolRow:
    """One rendered row: frozen name + shift cell and the visible slot cells."""

    def __init__(self, index: int) -> None:
        self.index = index
        self.name_text = ft.Text(size=12, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.name = ft.Container(
            width=NAME_W,
            height=ROW_H,
            padding=ft.Padding.only(left=8, right=4),
            alignment=ft.Alignment.CENTER_LEFT,
            border=ft.Border.only(bottom=ft.BorderSide(1, GRID_LINE)),
            content=self.name_text,
        )
        self.shift_text = ft.Text(size=12, weight=ft.FontWeight.W_700)
        self.shift = ft.Container(
            width=SHIFT_W,
            height=ROW_H,
            alignment=ft.Alignment.CENTER,
            border=ft.Border.only(
                bottom=ft.BorderSide(1, GRID_LINE), right=ft.BorderSide(2, ft.Colors.OUTLINE)
            ),
            content=self.shift_text,
        )
        self.frozen = ft.Row(spacing=0, controls=[self.name, self.shift])
        self.cells: list[ft.Container] = []
        self.texts: list[ft.Text] = []
        self.handles: list[ft.Container] = []  # the small "fill handle" square of a cell
        self.cells_row = ft.Row(spacing=0, controls=self.cells)

    def resize(self, cols: int, on_click) -> None:
        while len(self.cells) < cols:
            index = len(self.cells)
            text = ft.Text(size=11, weight=ft.FontWeight.W_600, no_wrap=True)
            handle = ft.Container(
                right=0,
                bottom=0,
                width=HANDLE,
                height=HANDLE,
                visible=False,
                bgcolor=ft.Colors.PRIMARY,
                border=ft.Border.all(1, ft.Colors.SURFACE),
                tooltip="Drag sideways to copy this position",
            )
            self.texts.append(text)
            self.handles.append(handle)
            self.cells.append(
                ft.Container(
                    width=CELL_W,
                    height=ROW_H,
                    data=(self.index, index),
                    on_click=on_click,
                    content=ft.Stack(
                        controls=[
                            ft.Container(
                                left=0, top=0, right=0, bottom=0,
                                alignment=ft.Alignment.CENTER,
                                content=text,
                            ),
                            handle,
                        ],
                    ),
                )
            )  # fmt: skip
        del self.cells[cols:]
        del self.texts[cols:]
        del self.handles[cols:]
        self.cells_row.controls = self.cells


class FrozenGrid:
    def __init__(self, page: ft.Page, callbacks: GridCallbacks) -> None:
        self.page = page
        self.cb = callbacks
        self.grid: DayGrid | None = None
        self.rows: list[GridRow] = []
        self.codes: list[str] = []
        self.code_colors: dict[str, str | None] = {}
        self.double_break_color = "#FFE45C"
        self.view = Viewport()
        self.selection = RowSelection()
        self.ctrl_down = False
        self.shift_down = False
        self.active: tuple[int, int] | None = None  # active cell (row index, slot index)
        self.buffer: str | None = None  # text being typed into the active cell (None = not typing)
        self.monitor_slot: datetime | None = None  # highlighted header time
        self._lock = threading.RLock()
        self._fill: _Fill | None = None
        self._drag_x = StepAccumulator(CELL_W)
        self._drag_y = StepAccumulator(ROW_H)
        # One wheel notch is ~100 px on Windows → 3 rows / 2 columns per notch.
        self._wheel_x = StepAccumulator(WHEEL_NOTCH / 2)
        self._wheel_y = StepAccumulator(WHEEL_NOTCH / WHEEL_ROWS_PER_NOTCH)
        self._size = (0.0, 0.0)
        self._matches: list[str] = []
        self.highlight: int | None = None  # chosen suggestion (only after pressing Arrow Down)
        self._build()

    # ================================================================ layout
    def _build(self) -> None:
        self.pool: list[_PoolRow] = []
        self.header_cells: list[ft.Container] = []
        self.header_row = ft.Row(spacing=0, controls=self.header_cells)
        self.frozen_col = ft.Column(spacing=0)
        self.cells_col = ft.Column(spacing=0)

        self.vbar = ScrollBar(vertical=True, on_change=self._on_vbar)
        self.hbar = ScrollBar(vertical=False, on_change=self._on_hbar)

        corner = ft.Container(
            width=FROZEN_W,
            height=HEADER_H,
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            border=ft.Border.only(
                bottom=ft.BorderSide(1, ft.Colors.OUTLINE),
                right=ft.BorderSide(2, ft.Colors.OUTLINE),
            ),
            content=ft.Row(
                spacing=0,
                controls=[
                    ft.Container(
                        width=NAME_W,
                        padding=ft.Padding.only(left=8),
                        content=ft.Text("Name", weight=ft.FontWeight.W_700, size=13),
                    ),
                    ft.Container(
                        width=SHIFT_W - 2,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text("Shift", weight=ft.FontWeight.W_700, size=13),
                    ),
                ],
            ),
        )
        self.menu = ft.ContextMenu(
            secondary_trigger=None,
            tertiary_trigger=None,
            content=ft.GestureDetector(
                content=self.frozen_col,
                mouse_cursor=ft.MouseCursor.CLICK,
                drag_interval=25,
                on_tap_up=self._on_name_tap,
                on_secondary_tap_down=self._on_name_secondary,
                on_pan_start=self._on_name_drag_start,
                on_pan_update=self._on_name_drag,
                on_pan_end=self._on_name_drag_end,
                on_scroll=self._on_wheel,
            ),
        )
        cells_area = ft.GestureDetector(
            expand=True,
            content=ft.Container(content=self.cells_col, clip_behavior=ft.ClipBehavior.HARD_EDGE),
            mouse_cursor=ft.MouseCursor.BASIC,
            drag_interval=25,
            on_pan_start=self._on_cells_drag_start,
            on_pan_update=self._on_cells_drag,
            on_pan_end=self._on_cells_drag_end,
            on_scroll=self._on_wheel,
        )
        header_area = ft.GestureDetector(
            expand=True,
            content=ft.Container(
                content=self.header_row,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
            ),
            drag_interval=25,
            on_pan_start=self._on_cells_drag_start,
            on_pan_update=self._on_cells_drag,
            on_scroll=self._on_wheel,
        )
        table = ft.Column(
            spacing=0,
            controls=[
                ft.Row(
                    spacing=0,
                    height=HEADER_H,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=[corner, header_area, ft.Container(width=THICKNESS)],
                ),
                ft.Row(
                    spacing=0,
                    expand=True,
                    vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    controls=[
                        ft.Container(
                            width=FROZEN_W,
                            content=self.menu,
                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        ),
                        cells_area,
                        self.vbar.control,
                    ],
                ),
                ft.Row(
                    spacing=0,
                    height=THICKNESS,
                    controls=[
                        ft.Container(width=FROZEN_W),
                        self.hbar.control,
                        ft.Container(width=THICKNESS),
                    ],
                ),
            ],
        )
        self.suggest_list = ft.Column(spacing=0)
        self.suggest_box = ft.Container(
            visible=False,
            left=0,
            top=0,
            width=SUGGEST_W,
            padding=ft.Padding.symmetric(vertical=4),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            border=ft.Border.all(1, ft.Colors.OUTLINE),
            border_radius=ft.BorderRadius.all(8),
            shadow=ft.BoxShadow(blur_radius=12, color=ft.Colors.with_opacity(0.35, "#000000")),
            content=self.suggest_list,
        )
        self.control = ft.Container(
            expand=True,
            border=ft.Border.all(1, GRID_LINE),
            border_radius=ft.BorderRadius.all(10),
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            on_size_change=self._on_resize,
            size_change_interval=120,
            content=ft.Stack(fit=ft.StackFit.EXPAND, controls=[table, self.suggest_box]),
        )
        self._resize_pool()

    def _resize_pool(self) -> None:
        rows, cols = self.view.visible_rows, self.view.visible_cols
        while len(self.pool) < rows:
            self.pool.append(_PoolRow(len(self.pool)))
        del self.pool[rows:]
        for pool_row in self.pool:
            pool_row.resize(cols, self._on_cell_click)
        self.frozen_col.controls = [p.frozen for p in self.pool]
        self.cells_col.controls = [p.cells_row for p in self.pool]
        while len(self.header_cells) < cols:
            self.header_cells.append(
                ft.Container(
                    width=CELL_W,
                    height=HEADER_H,
                    alignment=ft.Alignment.CENTER,
                    data=len(self.header_cells),
                    on_click=self._on_header_click,
                    tooltip="Click: send this time to the monitor",
                    content=ft.Text(size=11),
                )
            )
        del self.header_cells[cols:]
        self.header_row.controls = self.header_cells

    # ================================================================ data
    def set_codes(self, codes: list[str], colors: dict[str, str | None]) -> None:
        """The codes offered while typing (BR + active stations)."""
        self.codes = codes
        self.code_colors = colors

    def set_data(self, grid: DayGrid | None, *, keep_position: bool = False) -> None:
        with self._lock:
            if not keep_position:
                self.deactivate(commit=False)
            self.grid = grid
            self.rows = grid.visible_rows if grid else []
            self.selection.prune([r.employee_id for r in self.rows])
            # one extra row at the end: "+ Add person…"
            self.view.total_rows = len(self.rows) + 1 if grid else 0
            self.view.total_cols = len(grid.slots) if grid else 0
            if not keep_position:
                self.view.row_offset = 0
                self.view.col_offset = self._initial_col()
            self.view.clamp()
            if self.active and (
                self.active[0] >= len(self.rows) or self.active[1] >= self.view.total_cols
            ):
                self.deactivate(commit=False)
            self.paint()

    def replace_row(self, row: GridRow) -> None:
        with self._lock:
            if self.grid is None:
                return
            for rows in (self.grid.rows, self.rows):
                for i, existing in enumerate(rows):
                    if existing.employee_id == row.employee_id:
                        rows[i] = row
            self.paint()

    def _initial_col(self) -> int:
        """Start at the current time when looking at today, otherwise at the beginning."""
        if not self.grid or not self.grid.slots:
            return 0
        now = datetime.now()
        if self.grid.work_date != now.date():
            return 0
        for index, slot in enumerate(self.grid.slots):
            if slot >= now:
                return max(0, index - 2)
        return 0

    @property
    def order(self) -> list[int]:
        return [r.employee_id for r in self.rows]

    def selected_ids(self) -> list[int]:
        return self.selection.ordered(self.order)

    def clear_selection(self) -> None:
        with self._lock:
            self.selection.clear()
            self._selection_changed()

    def select_all(self) -> None:
        with self._lock:
            self.selection.select_all(self.order)
            self._selection_changed()

    def _selection_changed(self) -> None:
        self.paint()
        self.cb.on_selection_change(len(self.selection))

    # ================================================================ painting
    def paint(self, *, update: bool = True) -> None:
        with self._lock:
            slots = self.grid.slots if self.grid else []
            view = self.view
            for c, header in enumerate(self.header_cells):
                index = view.col_offset + c
                slot = slots[index] if index < len(slots) else None
                self._paint_header(header, slot, slot is not None and slot == self.monitor_slot)
            for r, pool_row in enumerate(self.pool):
                index = view.row_offset + r
                row = self.rows[index] if index < len(self.rows) else None
                self._paint_row(pool_row, row, index, slots)
            self._paint_suggestions()
            track_h = view.visible_rows * ROW_H
            track_w = view.visible_cols * CELL_W
            if self._size != (0.0, 0.0):
                track_h = max(1.0, self._size[1] - HEADER_H - THICKNESS)
                track_w = max(1.0, self._size[0] - FROZEN_W - 2 * THICKNESS)
            self.vbar.configure(
                total=view.total_rows, visible=view.visible_rows, offset=view.row_offset,
                track=track_h,
            )  # fmt: skip
            self.hbar.configure(
                total=view.total_cols, visible=view.visible_cols, offset=view.col_offset,
                track=track_w,
            )  # fmt: skip
        if update:
            self._push()

    def _push(self) -> None:
        try:
            self.control.update()
        except Exception:  # not mounted yet (e.g. in tests) → full page update
            self.page.update()

    @staticmethod
    def _paint_header(header: ft.Container, slot: datetime | None, marked: bool) -> None:
        text: ft.Text = header.content
        if slot is None:
            text.value = ""
            header.border = None
            header.bgcolor = None
            return
        full = is_full_hour(slot)
        text.value = slot_label(slot)
        text.size = 13 if full or marked else 11
        text.weight = ft.FontWeight.W_700 if full or marked else ft.FontWeight.W_500
        text.color = ft.Colors.ON_PRIMARY if marked else None
        header.bgcolor = ft.Colors.PRIMARY if marked else None
        header.border = ft.Border.only(
            left=ft.BorderSide(2 if full else 1, ft.Colors.OUTLINE if full else GRID_LINE),
            bottom=ft.BorderSide(1, ft.Colors.OUTLINE),
        )

    def _paint_row(
        self, pool_row: _PoolRow, row: GridRow | None, row_index: int, slots: list[datetime]
    ) -> None:
        if row is None:
            is_add_row = self.grid is not None and row_index == len(self.rows)
            pool_row.name_text.value = "＋  Add person…" if is_add_row else ""
            pool_row.name_text.color = ft.Colors.PRIMARY if is_add_row else None
            pool_row.name_text.weight = ft.FontWeight.W_600 if is_add_row else None
            pool_row.name_text.italic = False
            pool_row.name.bgcolor = None
            pool_row.name.border = ft.Border.only(bottom=ft.BorderSide(1, GRID_LINE))
            pool_row.shift.border = ft.Border.only(
                bottom=ft.BorderSide(1, GRID_LINE), right=ft.BorderSide(2, ft.Colors.OUTLINE)
            )
            pool_row.name.tooltip = (
                "Add someone to this day's list (kept when the roster is re-imported)"
                if is_add_row
                else None
            )
            pool_row.shift_text.value = ""
            pool_row.shift.bgcolor = None
            for cell, text, handle in zip(
                pool_row.cells, pool_row.texts, pool_row.handles, strict=True
            ):
                cell.bgcolor = None
                cell.border = None
                text.value = ""
                handle.visible = False
            return

        selected = row.employee_id in self.selection
        # Selection is shown with a frame + a thick bar on the left; the row keeps its own
        # colors (supervisor / HD / Texas name, double-break shift cell, cell colors).
        frame = ft.BorderSide(2, ft.Colors.PRIMARY)
        pool_row.name_text.value = f"✓ {row.display_name}" if selected else row.display_name
        pool_row.name_text.weight = (
            ft.FontWeight.W_700 if selected else ft.FontWeight.W_600 if row.is_supervisor else None
        )
        pool_row.name_text.color = row.name_color
        pool_row.name.bgcolor = row.name_bgcolor
        pool_row.name.border = (
            ft.Border.only(left=ft.BorderSide(6, ft.Colors.PRIMARY), top=frame, bottom=frame)
            if selected
            else ft.Border.only(bottom=ft.BorderSide(1, GRID_LINE))
        )
        pool_row.name_text.italic = row.name_edited
        edited = []
        if row.name_edited:
            edited.append(f"roster name: {row.roster_name}")
        if row.shift_edited:
            edited.append(f"roster shift: {row.roster_shift or '–'}")
        note = f" · edited ({', '.join(edited)})" if edited else ""
        if row.is_added:
            note += " · added by hand (right-click → Remove added person)"
        if row.no_overtime:
            note += " · no overtime (##)"
        pool_row.name.tooltip = f"{row.display_name} · {row.role or '-'} · {row.shift_code}{note}"
        pool_row.shift_text.value = f"{row.shift_code}*" if row.shift_edited else row.shift_code
        pool_row.shift_text.italic = row.shift_edited
        if row.double_break:
            pool_row.shift.bgcolor = self.double_break_color
            pool_row.shift_text.color = "#000000"
        else:
            pool_row.shift.bgcolor = None
            pool_row.shift_text.color = None
        pool_row.shift.border = ft.Border.only(
            top=frame if selected else None,
            bottom=frame if selected else ft.BorderSide(1, GRID_LINE),
            right=ft.BorderSide(2, ft.Colors.OUTLINE),
        )

        line = ft.BorderSide(2, ft.Colors.PRIMARY) if selected else ft.BorderSide(1, GRID_LINE)
        fill = self._fill
        for c, (cell, text, handle) in enumerate(
            zip(pool_row.cells, pool_row.texts, pool_row.handles, strict=True)
        ):
            index = self.view.col_offset + c
            handle.visible = False
            style = row.cells[index] if index < len(row.cells) else None
            slot = slots[index] if index < len(slots) else None
            self._paint_cell(cell, text, style, slot, selected, line)
            if slot is not None and slot == self.monitor_slot:
                cell.border = ft.Border.only(
                    left=ft.BorderSide(2, ft.Colors.PRIMARY),
                    right=ft.BorderSide(2, ft.Colors.PRIMARY),
                    bottom=line,
                )
            if self.active == (row_index, index):
                cell.border = ft.Border.all(3, ft.Colors.PRIMARY)
                if self.buffer is not None:  # typing: show the text with a caret
                    cell.bgcolor = ft.Colors.SURFACE
                    text.value = f"{self.buffer}▏"
                    text.color = ft.Colors.ON_SURFACE
                elif style is not None and style.code:
                    handle.visible = True  # Excel-like fill handle
            if fill is not None and fill.row == row_index and index in fill.columns():
                cell.border = ft.Border.all(2, ft.Colors.PRIMARY)
                cell.bgcolor = ft.Colors.with_opacity(0.25, ft.Colors.PRIMARY)
                text.value = fill.code
                text.color = None

    @staticmethod
    def _paint_cell(
        cell: ft.Container,
        text: ft.Text,
        style: CellStyle | None,
        slot: datetime | None,
        selected: bool,
        line: ft.BorderSide,
    ) -> None:
        if style is None or slot is None:
            cell.bgcolor = None
            cell.border = None
            text.value = ""
            return
        if style.kind is CellKind.OFF:
            bg = ft.Colors.with_opacity(0.10, ft.Colors.PRIMARY) if selected else None
        elif style.kind is CellKind.EMPTY:
            bg = ft.Colors.with_opacity(0.20 if selected else 0.06, ft.Colors.PRIMARY)
        else:
            bg = style.bgcolor
        cell.bgcolor = bg
        text.value = style.code or ""
        text.color = style.color
        full = is_full_hour(slot)
        cell.border = ft.Border.only(
            left=ft.BorderSide(2 if full else 1, GRID_LINE),
            top=line if selected else None,
            bottom=line,
        )

    # ================================================================ active cell / typing
    @property
    def editing(self) -> tuple[int, int] | None:
        """The active cell while something is being typed into it."""
        return self.active if self.buffer is not None else None

    def _cell_visible(self, cell: tuple[int, int] | None) -> bool:
        if cell is None:
            return False
        row, col = cell
        view = self.view
        return (
            view.row_offset <= row < view.row_offset + view.visible_rows
            and view.col_offset <= col < view.col_offset + view.visible_cols
        )

    def activate_cell(self, row: int, col: int, *, buffer: str | None = None) -> None:
        """Make a cell the active cell (saving what was typed into the previous one)."""
        with self._lock:
            if not self.rows or not self.grid:
                return
            self._commit()
            row = max(0, min(row, len(self.rows) - 1))
            col = max(0, min(col, len(self.grid.slots) - 1))
            self._scroll_into_view(row, col)
            self.active = (row, col)
            self.buffer = buffer
            self.highlight = None
            self._suggestions_for(buffer)
            self.cb.on_activate()
            self.paint()

    def deactivate(self, *, commit: bool = True) -> None:
        with self._lock:
            if commit:
                self._commit()
            self.active = None
            self.buffer = None
            self.highlight = None
            self._matches = []
            self.suggest_box.visible = False

    def finish_edit(self, *, commit: bool = True) -> None:
        """Leave the grid's keyboard mode (e.g. before switching day / list)."""
        with self._lock:
            if self.active is None:
                return
            self.deactivate(commit=commit)
            self.paint()

    def _scroll_into_view(self, row: int, col: int) -> None:
        view = self.view
        if row < view.row_offset:
            view.set_rows(row)
        elif row >= view.row_offset + view.visible_rows:
            view.set_rows(row - view.visible_rows + 1)
        view.ensure_col_visible(col)

    def _commit(self) -> None:
        """Save the typed text into the active cell (if it changed)."""
        if self.active is None or self.buffer is None or self.grid is None:
            return
        row_index, col = self.active
        text, self.buffer = self.buffer, None
        if row_index >= len(self.rows) or col >= len(self.grid.slots):
            return
        row = self.rows[row_index]
        new = normalize_entry(text)
        if new != (row.cells[col].code or None):
            self.cb.on_cell_edit(row, col, new)

    def _set_cell(self, code: str | None) -> None:
        """Write a value into the active cell right away (Delete key)."""
        if self.active is None or self.grid is None:
            return
        row_index, col = self.active
        row = self.rows[row_index]
        if code != (row.cells[col].code or None):
            self.cb.on_cell_edit(row, col, code)

    def move_active(self, d_row: int, d_col: int) -> None:
        """Save and jump to the neighbouring cell of the break list."""
        with self._lock:
            if self.active is None or not self.grid:
                return
            row, col = step(*self.active, d_row, d_col, len(self.rows), len(self.grid.slots))
            self.activate_cell(row, col)

    def handle_key(self, key: str, *, shift: bool = False, ctrl: bool = False) -> bool:
        """A key pressed anywhere in the window. Returns True if the grid used it."""
        with self._lock:
            if self.active is None:
                return False
            if ctrl:
                return False
            if key == "Escape":
                if self.buffer is not None:  # cancel typing, keep the cell active
                    self.buffer = None
                    self.highlight = None
                    self._suggestions_for(None)
                    self.paint()
                else:
                    self.finish_edit(commit=False)
                return True
            # The suggestion list is only entered on purpose, with Arrow Down.
            if self.buffer is not None and self._matches:
                if key == "Arrow Down":
                    last = len(self._matches) - 1
                    self.highlight = 0 if self.highlight is None else min(self.highlight + 1, last)
                    self._render_suggestions()
                    self.paint()
                    return True
                if key == "Arrow Up" and self.highlight is not None:
                    self.highlight = self.highlight - 1 if self.highlight > 0 else None
                    self._render_suggestions()
                    self.paint()
                    return True
                if key in ("Enter", "Numpad Enter", "Tab") and self.highlight is not None:
                    self.buffer = self._matches[self.highlight]  # take the chosen suggestion
            move = MOVE_KEYS.get(key)
            if move is not None:
                if key == "Tab" and shift:
                    move = (0, -1)
                self.move_active(*move)
                return True
            if key == "Backspace":
                self.buffer = (self.buffer or "")[:-1] if self.buffer is not None else ""
                self._typed_changed()
                return True
            if key == "Delete":
                if self.buffer is not None:
                    self.buffer = ""
                    self._typed_changed()
                else:
                    self._set_cell(None)
                return True
            if key == "F2":  # edit the current value
                row, col = self.active
                self.buffer = self.rows[row].cells[col].code or ""
                self._typed_changed()
                return True
            char = key_char(key)
            if char is None:
                return False
            self.buffer = (self.buffer or "") + char
            self._typed_changed()
            return True

    def _typed_changed(self) -> None:
        self.highlight = None  # typing on leaves the list
        self._suggestions_for(self.buffer)
        self.paint()

    def _suggestions_for(self, text: str | None) -> None:
        if not text:
            self._matches = []
            self.highlight = None
            self.suggest_list.controls = []
            return
        self._matches = suggest(text, self.codes, limit=40)
        if self.highlight is not None and self.highlight >= len(self._matches):
            self.highlight = None
        self._render_suggestions()

    def _render_suggestions(self) -> None:
        """Show (up to) SUGGEST_MAX suggestions – a window that follows the highlight."""
        matches = self._matches
        start = 0
        if self.highlight is not None and self.highlight >= SUGGEST_MAX:
            start = self.highlight - SUGGEST_MAX + 1
        window = list(enumerate(matches))[start : start + SUGGEST_MAX]
        self.suggest_list.controls = [
            ft.Container(
                height=SUGGEST_ITEM_H,
                padding=ft.Padding.symmetric(horizontal=10),
                bgcolor=ft.Colors.PRIMARY if index == self.highlight else None,
                on_click=lambda _, code=code: self._pick(code),
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=12,
                            height=12,
                            bgcolor=self.code_colors.get(code),
                            border=ft.Border.all(1, ft.Colors.OUTLINE),
                            border_radius=ft.BorderRadius.all(3),
                        ),
                        ft.Text(
                            code,
                            size=12,
                            weight=ft.FontWeight.W_600,
                            color=ft.Colors.ON_PRIMARY if index == self.highlight else None,
                        ),
                    ],
                ),
            )
            for index, code in window
        ]
        if len(matches) > SUGGEST_MAX:
            shown_to = start + len(window)
            self.suggest_list.controls.append(
                ft.Container(
                    height=SUGGEST_ITEM_H - 6,
                    padding=ft.Padding.symmetric(horizontal=10),
                    content=ft.Text(
                        f"{shown_to}/{len(matches)} – ↓ for more",
                        size=10,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                )
            )

    def _paint_suggestions(self) -> None:
        if self.buffer is None or not self._matches or not self._cell_visible(self.active):
            self.suggest_box.visible = False
            return
        row, col = self.active
        pool_row = row - self.view.row_offset
        pool_col = col - self.view.col_offset
        box_h = min(len(self._matches), SUGGEST_MAX) * SUGGEST_ITEM_H + 10
        if len(self._matches) > SUGGEST_MAX:
            box_h += SUGGEST_ITEM_H - 6
        top = HEADER_H + (pool_row + 1) * ROW_H
        grid_h = self._size[1] or (HEADER_H + self.view.visible_rows * ROW_H + THICKNESS)
        if top + box_h > grid_h - THICKNESS:
            top = max(0, HEADER_H + pool_row * ROW_H - box_h)
        left = FROZEN_W + pool_col * CELL_W
        grid_w = self._size[0] or (FROZEN_W + self.view.visible_cols * CELL_W)
        left = min(left, max(FROZEN_W, grid_w - SUGGEST_W - THICKNESS))
        self.suggest_box.top = top
        self.suggest_box.left = left
        self.suggest_box.visible = True

    def _pick(self, code: str) -> None:
        """A suggestion was clicked: put it into the cell and go to the next row."""
        with self._lock:
            if self.active is None:
                return
            self.buffer = code
            self.move_active(1, 0)

    # ================================================================ monitor time
    def set_monitor_slot(self, slot: datetime | None) -> None:
        with self._lock:
            self.monitor_slot = slot
            self.paint()

    def _on_header_click(self, e) -> None:
        with self._lock:
            index = self.view.col_offset + e.control.data
            if not self.grid or index >= len(self.grid.slots):
                return
            slot = self.grid.slots[index]
        self.cb.on_header_click(slot)

    # ================================================================ scrolling
    def scroll(self, rows: int = 0, cols: int = 0) -> None:
        with self._lock:
            if self.view.scroll(rows=rows, cols=cols):
                if self.buffer is not None and not self._cell_visible(self.active):
                    self._commit()
                self.paint()

    def _on_vbar(self, offset: int) -> None:
        self.scroll(rows=offset - self.view.row_offset)

    def _on_hbar(self, offset: int) -> None:
        self.scroll(cols=offset - self.view.col_offset)

    def _on_wheel(self, e) -> None:
        delta = e.scroll_delta
        dx, dy = (delta.x or 0.0), (delta.y or 0.0)
        if self.shift_down and not dx:
            dx, dy = dy, 0.0
        self.scroll(rows=self._wheel_y.feed(dy), cols=self._wheel_x.feed(dx))

    def _on_cells_drag_start(self, e) -> None:
        self._drag_x.reset()
        self._drag_y.reset()
        self._fill = self._fill_start_at(getattr(e, "local_position", None))
        if self._fill is not None:
            self.paint()

    def _fill_start_at(self, position) -> _Fill | None:
        """A drag that starts on the fill handle (bottom-right corner of the active, filled
        cell) copies that cell; anywhere else the drag scrolls."""
        if position is None or self.active is None or self.buffer is not None or not self.grid:
            return None
        x, y = float(position.x or 0), float(position.y or 0)
        row = self.view.row_offset + int(y // ROW_H)
        col = self.view.col_offset + int(x // CELL_W)
        if (row, col) != self.active or row >= len(self.rows):
            return None
        if x % CELL_W < CELL_W - HANDLE_ZONE or y % ROW_H < ROW_H - HANDLE_ZONE:
            return None
        code = self.rows[row].cells[col].code
        if not code:
            return None
        return _Fill(row=row, source=col, target=col, code=code)

    def _on_cells_drag(self, e) -> None:
        if self._fill is not None:
            self._fill_drag(e)
            return
        # "Grab and pull" like on a touch screen: dragging left reveals later times.
        delta = e.local_delta
        if delta is None:
            return
        self.scroll(
            rows=self._drag_y.feed(-(delta.y or 0.0)),
            cols=self._drag_x.feed(-(delta.x or 0.0)),
        )

    def _fill_drag(self, e) -> None:
        fill = self._fill
        position = getattr(e, "local_position", None)
        if fill is None or position is None or not self.grid:
            return
        x = float(position.x or 0)
        width = self.view.visible_cols * CELL_W
        if x < 0:  # past the edge: scroll along
            self.scroll(cols=-1)
        elif x > width:
            self.scroll(cols=1)
        x = max(0.0, min(x, width - 1))
        col = self.view.col_offset + int(x // CELL_W)
        fill.target = min(max(col, 0), len(self.grid.slots) - 1)
        self.paint()

    def _on_cells_drag_end(self, _) -> None:
        fill, self._fill = self._fill, None
        if fill is None:
            return
        columns = fill.columns()
        if columns and fill.row < len(self.rows):
            self.cb.on_fill(self.rows[fill.row], columns, fill.code)
        self.paint()

    def _on_resize(self, e) -> None:
        with self._lock:
            self._size = (float(e.width or 0), float(e.height or 0))
            width = self._size[0] - FROZEN_W - 2 * THICKNESS
            height = self._size[1] - HEADER_H - THICKNESS
            if self.view.resize(width, height, row_h=ROW_H, col_w=CELL_W):
                self._resize_pool()
            self.paint()

    # ================================================================ cells
    def _on_cell_click(self, e) -> None:
        with self._lock:
            pool_index, pool_col = e.control.data
            row_index = self.view.row_offset + pool_index
            col_index = self.view.col_offset + pool_col
            if row_index >= len(self.rows) or not self.grid or col_index >= len(self.grid.slots):
                return
            if self.active == (row_index, col_index):
                return
            self.activate_cell(row_index, col_index)

    # ================================================================ names: selection
    def _row_at(self, y: float | None) -> int:
        y = y or 0.0
        return self.view.row_offset + int(max(0.0, y) // ROW_H)

    def _on_name_tap(self, e) -> None:
        with self._lock:
            self.finish_edit()
            index = self._row_at(e.local_position.y if e.local_position else 0)
            if index == len(self.rows) and self.grid is not None:
                self.cb.on_activate()
                self.cb.on_add()
                return
            if index >= len(self.rows):
                return
            self.cb.on_activate()
            self.selection.click(self.rows[index].employee_id)
            self._selection_changed()

    def _on_name_drag_start(self, e) -> None:
        with self._lock:
            self.finish_edit()
            index = self._row_at(e.local_position.y if e.local_position else 0)
            self.cb.on_activate()
            self.selection.start_drag(index, self.order)
            self._selection_changed()

    def _on_name_drag(self, e) -> None:
        with self._lock:
            y = e.local_position.y if e.local_position else 0.0
            visible_h = self.view.visible_rows * ROW_H
            # Auto-scroll when dragging past the top / bottom edge.
            if y < 0:
                self.view.scroll(rows=-1)
            elif y > visible_h:
                self.view.scroll(rows=1)
            y = max(0.0, min(y, visible_h - 1))
            self.selection.drag_to(self._row_at(y), self.order)
            self._selection_changed()

    def _on_name_drag_end(self, _) -> None:
        self.selection.end_drag()

    # ================================================================ names: menu
    async def _on_name_secondary(self, e) -> None:
        with self._lock:
            self.finish_edit()
            index = self._row_at(e.local_position.y if e.local_position else 0)
            if index < len(self.rows):
                key = self.rows[index].employee_id
                if key not in self.selection:
                    self.selection.select_only(key)
                    self._selection_changed()
            self.menu.items = self._menu_items()
            self._push()
        if self.menu.items:
            await self.menu.open(local_position=e.local_position, global_position=e.global_position)

    def _menu_items(self) -> list[ft.PopupMenuItem]:
        ids = self.selected_ids()
        hidden = len(self.grid.hidden_rows) if self.grid else 0
        items: list[ft.PopupMenuItem] = []
        if ids:
            n = len(ids)
            who = "1 person" if n == 1 else f"{n} people"
            if n == 1:
                items.append(
                    ft.PopupMenuItem(
                        content="Edit name / shift…",
                        icon=ft.Icons.EDIT,
                        on_click=lambda _: self.cb.on_edit(self.selected_ids()[0]),
                    )
                )
                added = next((r for r in self.rows if r.employee_id == ids[0] and r.is_added), None)
                if added is not None:
                    items.append(
                        ft.PopupMenuItem(
                            content="Remove added person…",
                            icon=ft.Icons.PERSON_REMOVE,
                            on_click=lambda _: self.cb.on_remove(self.selected_ids()[0]),
                        )
                    )
            items += [
                ft.PopupMenuItem(
                    content=f"Hide {who}",
                    icon=ft.Icons.VISIBILITY_OFF,
                    on_click=lambda _: self.cb.on_hide(self.selected_ids()),
                ),
                ft.PopupMenuItem(
                    content=f"Move {who} to another pit…",
                    icon=ft.Icons.SWAP_HORIZ,
                    on_click=lambda _: self.cb.on_move(self.selected_ids()),
                ),
                ft.PopupMenuItem(
                    content="Use automatic list",
                    icon=ft.Icons.AUTO_MODE,
                    on_click=lambda _: self.cb.on_auto(self.selected_ids()),
                ),
                ft.PopupMenuItem(
                    content="Clear selection",
                    icon=ft.Icons.DESELECT,
                    on_click=lambda _: self.clear_selection(),
                ),
            ]
        items.append(
            ft.PopupMenuItem(
                content="Add person…",
                icon=ft.Icons.PERSON_ADD,
                on_click=lambda _: self.cb.on_add(),
            )
        )
        items.append(
            ft.PopupMenuItem(
                content="Select all",
                icon=ft.Icons.SELECT_ALL,
                on_click=lambda _: self.select_all(),
            )
        )
        if hidden:
            items.append(
                ft.PopupMenuItem(
                    content=f"Show hidden people ({hidden})…",
                    icon=ft.Icons.VISIBILITY,
                    on_click=lambda _: self.cb.on_show_hidden(),
                )
            )
        return items
