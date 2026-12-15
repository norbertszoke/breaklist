"""Reading the roster (.xlsm).

Layout (based on the "08. August Roster Limassol" file):

* column ``A``  – role (EXP, SUP, HD, TH …)
* column ``I``  – name + staff ID (e.g. ``ABANGAN, Mary Roxan ## 1013079``)
* ``I2``        – the month (e.g. ``Aug-26`` – as a date or as text)
* from column ``J`` to the right: the days; row 1 = weekday, row 2 = day number / date
* column ``AS`` – 1 if the employee can deal Texas Hold'em
* data rows start at row 3

The layout is configurable in :class:`RosterLayout` in case the file changes.
Macros are never executed, only the cell values are read (``data_only=True``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from breaklist.domain.names import ParsedName, parse_roster_name
from breaklist.domain.shifts import normalize_code

_MONTH_FORMATS = ("%b-%y", "%B-%y", "%b-%Y", "%B-%Y", "%b %Y", "%B %Y", "%Y-%m", "%m/%Y")


class RosterFormatError(ValueError):
    """The file does not have the expected roster layout."""


@dataclass(frozen=True, slots=True)
class RosterLayout:
    role_col: str = "A"
    name_col: str = "I"
    first_day_col: str = "J"
    texas_col: str = "AS"
    day_name_row: int = 1
    day_number_row: int = 2
    month_row: int = 2
    first_data_row: int = 3
    max_blank_rows: int = 30

    def idx(self, col: str) -> int:
        """Column letter → 0-based index (for values_only rows)."""
        return column_index_from_string(col) - 1


@dataclass(slots=True)
class RosterRow:
    excel_row: int
    role: str | None
    name: ParsedName
    can_deal_texas: bool
    shifts: dict[date, str] = field(default_factory=dict)


@dataclass(slots=True)
class ParsedRoster:
    source: Path
    sheet_name: str
    month: date  # first day of the month
    days: list[date]
    rows: list[RosterRow]
    warnings: list[str] = field(default_factory=list)

    @property
    def entry_count(self) -> int:
        return sum(len(r.shifts) for r in self.rows)


def parse_month(value: object) -> date | None:
    """``I2`` cell → first day of the month."""
    if isinstance(value, datetime):
        return date(value.year, value.month, 1)
    if isinstance(value, date):
        return date(value.year, value.month, 1)
    if isinstance(value, str):
        text = value.strip()
        for fmt in _MONTH_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
            except ValueError:
                continue
            return date(parsed.year, parsed.month, 1)
    return None


def _day_from_header(value: object, month: date) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and re.fullmatch(r"\d{1,2}", value.strip()):
        value = int(value.strip())
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 31:
        try:
            return month.replace(day=value)
        except ValueError:
            return None
    return None


def _is_texas(value: object) -> bool:
    if value is None or isinstance(value, bool):
        return bool(value)
    if isinstance(value, int | float):
        return value == 1
    return str(value).strip() == "1"


def _cell(row: tuple, index: int) -> object:
    return row[index] if index < len(row) else None


@dataclass(frozen=True, slots=True)
class SheetInfo:
    """A worksheet (tab) of a roster file, as offered when choosing which one to read."""

    name: str
    month: date | None  # the month in I2, None = not a roster tab
    is_active: bool  # the tab that was open when the file was saved

    @property
    def looks_like_roster(self) -> bool:
        return self.month is not None


def list_sheets(path: str | Path, layout: RosterLayout | None = None) -> list[SheetInfo]:
    """Every tab of the file, with the month found in its I2 cell (if any)."""
    layout = layout or RosterLayout()
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    month_cell = f"{layout.name_col}{layout.month_row}"
    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        active = workbook.active
        result = []
        for sheet in workbook.worksheets:
            month = parse_month(sheet[month_cell].value) if hasattr(sheet, "iter_rows") else None
            result.append(SheetInfo(sheet.title, month, sheet is active))
        return result
    finally:
        workbook.close()


def guess_sheet(sheets: list[SheetInfo], remembered: str | None = None) -> str | None:
    """The tab to offer first: the remembered one, else the active roster tab, else the first
    roster tab, else the first tab."""
    names = [s.name for s in sheets]
    if remembered in names:
        return remembered
    for candidates in (
        [s for s in sheets if s.is_active and s.looks_like_roster],
        [s for s in sheets if s.looks_like_roster],
        sheets,
    ):
        if candidates:
            return candidates[0].name
    return None


def read_roster(
    path: str | Path, layout: RosterLayout | None = None, sheet_name: str | None = None
) -> ParsedRoster:
    """Read a roster file – from the tab ``sheet_name``, or else the tab found automatically
    (the active one, or the first with a month in I2). Raises :class:`RosterFormatError` for a
    wrong layout or a missing tab."""
    layout = layout or RosterLayout()
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)

    workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        if sheet_name:
            if sheet_name not in workbook.sheetnames:
                raise RosterFormatError(f"There is no tab named “{sheet_name}” in the file.")
            sheet = workbook[sheet_name]
            month_cell = f"{layout.name_col}{layout.month_row}"
            month = parse_month(sheet[month_cell].value)
            if month is None:
                raise RosterFormatError(
                    f"Tab “{sheet_name}” has no month in cell {month_cell} (e.g. 'Aug-26') – "
                    "is it the roster tab?"
                )
        else:
            sheet, month = _find_roster_sheet(workbook, layout)
        return _read_sheet(path, sheet, month, layout)
    finally:
        workbook.close()


def _find_roster_sheet(workbook, layout: RosterLayout):
    """The worksheet whose ``I2`` holds a month (the active sheet is preferred)."""
    candidates = [workbook.active, *workbook.worksheets]
    month_cell = f"{layout.name_col}{layout.month_row}"
    for sheet in candidates:
        if sheet is None or not hasattr(sheet, "iter_rows"):
            continue
        month = parse_month(sheet[month_cell].value)
        if month is not None:
            return sheet, month
    raise RosterFormatError(
        f"No worksheet found with a month in cell {month_cell} (e.g. 'Aug-26')."
    )


def _read_sheet(path: Path, sheet, month: date, layout: RosterLayout) -> ParsedRoster:
    texas_idx = layout.idx(layout.texas_col)
    first_day_idx = layout.idx(layout.first_day_col)
    max_col = texas_idx + 1

    header = list(
        sheet.iter_rows(
            min_row=layout.day_number_row,
            max_row=layout.day_number_row,
            max_col=max_col,
            values_only=True,
        )
    )
    header_row = header[0] if header else ()

    day_columns: list[tuple[int, date]] = []
    for col_idx in range(first_day_idx, texas_idx):
        day = _day_from_header(_cell(header_row, col_idx), month)
        if day is None:
            if day_columns:
                break
            continue
        if day.month != month.month:
            break
        day_columns.append((col_idx, day))

    if not day_columns:
        raise RosterFormatError(
            f"No days found in row {layout.day_number_row} from column {layout.first_day_col}."
        )

    roster = ParsedRoster(
        source=path,
        sheet_name=sheet.title,
        month=month,
        days=[d for _, d in day_columns],
        rows=[],
    )

    seen: dict[str, int] = {}
    blank_streak = 0
    for offset, row in enumerate(
        sheet.iter_rows(min_row=layout.first_data_row, max_col=max_col, values_only=True)
    ):
        excel_row = layout.first_data_row + offset
        raw_name = _cell(row, layout.idx(layout.name_col))
        name = parse_roster_name(raw_name)
        if name is None:
            if raw_name not in (None, ""):
                roster.warnings.append(f"Row {excel_row}: unrecognised name: {raw_name!r}")
                blank_streak = 0
            else:
                blank_streak += 1
                if blank_streak >= layout.max_blank_rows:
                    break
            continue
        blank_streak = 0

        if name.staff_no in seen:
            roster.warnings.append(
                f"Row {excel_row}: {name.staff_no} already appeared in row "
                f"{seen[name.staff_no]} – skipped."
            )
            continue
        seen[name.staff_no] = excel_row

        role_value = _cell(row, layout.idx(layout.role_col))
        role = str(role_value).strip().upper() if role_value not in (None, "") else None
        shifts: dict[date, str] = {}
        for col_idx, day in day_columns:
            code = normalize_code(_cell(row, col_idx))
            if code:
                shifts[day] = code

        roster.rows.append(
            RosterRow(
                excel_row=excel_row,
                role=role,
                name=name,
                can_deal_texas=_is_texas(_cell(row, texas_idx)),
                shifts=shifts,
            )
        )

    if not roster.rows:
        raise RosterFormatError(
            f"No employees (name + staff ID) found in column {layout.name_col}."
        )
    return roster
