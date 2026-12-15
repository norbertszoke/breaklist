"""Daily summary (HD hours …) and the Excel export of any day's break list."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from breaklist.domain.pits import list_title, visible_lists
from breaklist.domain.slots import is_full_hour, slot_label
from breaklist.domain.summary import (
    EXCEL_HOURS_FORMAT,
    break_minutes,
    category_minutes,
    excel_time,
    position_minutes,
)
from breaklist.services.breaklist_service import BreakListService, DayGrid, GridRow
from breaklist.services.settings_service import SettingsService


@dataclass(slots=True)
class PersonSummary:
    name: str  # as shown on the break list (with staff ID, hours label, Rocco code)
    shift: str
    hd_minutes: int
    position_minutes: int
    break_minutes: int
    double_break: bool


@dataclass(slots=True)
class PitSummary:
    pit: str
    title: str
    people: list[PersonSummary] = field(default_factory=list)

    @property
    def hd_minutes(self) -> int:
        return sum(p.hd_minutes for p in self.people)

    @property
    def position_minutes(self) -> int:
        return sum(p.position_minutes for p in self.people)


@dataclass(slots=True)
class DaySummary:
    day: date
    site: str
    pits: list[PitSummary]

    @property
    def hd_minutes(self) -> int:
        return sum(p.hd_minutes for p in self.pits)

    @property
    def hd_people(self) -> list[tuple[str, PersonSummary]]:
        """(pit title, person) of everybody with HD time, most HD time first."""
        found = [(pit.title, p) for pit in self.pits for p in pit.people if p.hd_minutes]
        return sorted(found, key=lambda item: (-item[1].hd_minutes, item[1].name))


def _summarize(row: GridRow, hd: list[str]) -> PersonSummary:
    codes = [c.code for c in row.cells]
    return PersonSummary(
        name=row.display_name,
        shift=row.shift_code,
        hd_minutes=category_minutes(codes, hd),
        position_minutes=position_minutes(codes),
        break_minutes=break_minutes(codes),
        double_break=row.double_break,
    )


# --------------------------------------------------------------------------- Excel styling
THIN = Side(style="thin", color="BFBFBF")
HOUR = Side(style="medium", color="808080")
HEADER_FILL = PatternFill("solid", fgColor="0E6B5C")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def _fill(color: str | None) -> PatternFill | None:
    if not color or not color.startswith("#") or len(color) not in (7, 9):
        return None
    return PatternFill("solid", fgColor=color[-6:].upper())


def _font(color: str | None, bold: bool = False) -> Font:
    if color and color.startswith("#") and len(color) in (7, 9):
        return Font(color=color[-6:].upper(), bold=bold)
    return Font(bold=bold)


class ReportService:
    def __init__(self, breaklist: BreakListService, settings: SettingsService) -> None:
        self.breaklist = breaklist
        self.settings = settings

    def _grids(self, day: date) -> list[DayGrid]:
        """The day's grid of every pit of the casino that has people (visible rows)."""
        site = self.settings.load().site
        grids = []
        counts: dict[str, int] | None = None
        for name in visible_lists(site):
            if counts is not None and not counts.get(name):
                continue
            grid = self.breaklist.build_day(day, name)
            counts = grid.list_counts
            if grid.visible_rows:
                grids.append(grid)
        return grids

    # ------------------------------------------------------------------ summary
    def day_summary(self, day: date) -> DaySummary:
        settings = self.settings.load()
        hd = settings.hd_categories
        pits = [
            PitSummary(
                pit=grid.list_name,
                title=list_title(grid.list_name),
                people=[_summarize(row, hd) for row in grid.visible_rows],
            )
            for grid in self._grids(day)
        ]
        return DaySummary(day=day, site=settings.site, pits=pits)

    def default_file_name(self, day: date) -> str:
        site = self.settings.load().site.title()
        return f"Break list {site} {day:%Y-%m-%d}.xlsx"

    # ------------------------------------------------------------------ export
    def export_day(self, day: date, path: str | Path) -> Path:
        """One sheet per pit (the break list with its colors) + a Summary sheet."""
        path = Path(path)
        if path.suffix.lower() != ".xlsx":
            path = path.with_name(path.name + ".xlsx")
        path.parent.mkdir(parents=True, exist_ok=True)
        settings = self.settings.load()
        grids = self._grids(day)
        summary = self.day_summary(day)

        wb = Workbook()
        ws = wb.active
        ws.title = "Summary"
        self._write_summary(ws, summary)
        for grid in grids:
            sheet = wb.create_sheet(list_title(grid.list_name).replace(" – ", " ")[:31])
            self._write_grid(sheet, grid, settings.color_double_break)
        if not grids:
            ws.cell(row=4, column=1, value="Nobody on the break list of this day.")
        for sheet in wb.worksheets:  # printing: landscape
            sheet.page_setup.orientation = "landscape"
            if sheet is ws:  # the summary fits the page width
                sheet.page_setup.fitToWidth = 1
                sheet.page_setup.fitToHeight = 0
                sheet.sheet_properties.pageSetUpPr.fitToPage = True
                sheet.print_title_rows = "4:4"
            else:  # the long day goes on several pages, names and times on every page
                sheet.print_title_rows = "1:1"
                sheet.print_title_cols = "A:B"
        wb.save(path)
        self.settings.update(last_export_dir=str(path.parent))
        return path

    @staticmethod
    def _write_grid(ws, grid: DayGrid, double_break_color: str) -> None:
        ws.cell(row=1, column=1, value="Name")
        ws.cell(row=1, column=2, value="Shift")
        for col, slot in enumerate(grid.slots, start=3):
            cell = ws.cell(row=1, column=col, value=slot_label(slot))
            cell.alignment = Alignment(horizontal="center")
            if is_full_hour(slot):
                cell.border = Border(left=HOUR)
        for col in range(1, len(grid.slots) + 3):
            cell = ws.cell(row=1, column=col)
            cell.fill, cell.font = HEADER_FILL, HEADER_FONT

        for r, row in enumerate(grid.visible_rows, start=2):
            name = ws.cell(row=r, column=1, value=row.display_name)
            fill = _fill(row.name_bgcolor)
            if fill:
                name.fill = fill
            name.font = _font(row.name_color, bold=row.is_supervisor)
            shift = ws.cell(row=r, column=2, value=row.shift_code)
            shift.alignment = Alignment(horizontal="center")
            shift.font = Font(bold=True)
            if row.double_break:
                shift.fill = _fill(double_break_color) or PatternFill()
            for col, (style, slot) in enumerate(zip(row.cells, grid.slots, strict=False), 3):
                cell = ws.cell(row=r, column=col, value=style.code or None)
                cell.alignment = Alignment(horizontal="center")
                fill = _fill(style.bgcolor)
                if fill:
                    cell.fill = fill
                cell.font = _font(style.color, bold=True)
                cell.border = Border(
                    left=HOUR if is_full_hour(slot) else THIN, top=THIN, bottom=THIN, right=THIN
                )
        ws.column_dimensions["A"].width = 46
        ws.column_dimensions["B"].width = 7
        for col in range(3, len(grid.slots) + 3):
            ws.column_dimensions[get_column_letter(col)].width = 8
        ws.freeze_panes = "C2"  # names and times stay in place, like on screen

    @staticmethod
    def _write_summary(ws, summary: DaySummary) -> None:
        ws.cell(row=1, column=1, value=f"Break list summary – {summary.site.title()}")
        ws.cell(row=1, column=1).font = Font(bold=True, size=14)
        ws.cell(row=2, column=1, value=f"{summary.day:%A, %d %B %Y}")
        ws.cell(row=2, column=4, value="HD hours total")
        ws.cell(row=2, column=5, value=excel_time(summary.hd_minutes))
        ws.cell(row=2, column=5).number_format = EXCEL_HOURS_FORMAT
        ws.cell(row=2, column=4).font = ws.cell(row=2, column=5).font = Font(bold=True)

        headers = ("Pit", "Name", "Shift", "Double break", "HD hours", "Position hours",
                   "Break hours")  # fmt: skip
        row = 4
        for col, title in enumerate(headers, start=1):
            cell = ws.cell(row=row, column=col, value=title)
            cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        for pit in summary.pits:
            first = row + 1
            for person in pit.people:
                row += 1
                values = (pit.title, person.name, person.shift,
                          "yes" if person.double_break else "no",
                          excel_time(person.hd_minutes),
                          excel_time(person.position_minutes),
                          excel_time(person.break_minutes))  # fmt: skip
                for col, value in enumerate(values, start=1):
                    cell = ws.cell(row=row, column=col, value=value)
                    if col >= 5:
                        cell.number_format = EXCEL_HOURS_FORMAT  # 3:45, not 3.75
            row += 1
            ws.cell(row=row, column=2, value=f"{pit.title} total").font = Font(bold=True)
            for col in (5, 6, 7):
                letter = get_column_letter(col)
                cell = ws.cell(
                    row=row, column=col, value=f"=SUM({letter}{first}:{letter}{row - 1})"
                )
                cell.font = Font(bold=True)
                cell.number_format = EXCEL_HOURS_FORMAT
            row += 1
        for letter, width in zip("ABCDEFG", (22, 46, 7, 13, 10, 15, 12), strict=True):
            ws.column_dimensions[letter].width = width
        ws.freeze_panes = "A5"
