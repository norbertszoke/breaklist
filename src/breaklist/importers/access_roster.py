"""Reading the Nicosia roster from the Access database (``EVALUATION_TOOL_NICOSIA.accdb``).

The roster lives in a table (default ``ROSTER``). Its exact column layout has not been seen
yet, so the reader recognises the two layouts that are most likely and reports clearly what
it found (the Roster page also has a *Show table* preview to check it):

* **wide** – like the Limassol .xlsm: one row per person, one column per day of the month
  (columns named ``1`` … ``31``, ``D1`` …, ``Day 1`` …); the month comes from a month/date
  column if there is one, otherwise from the month chosen on the Roster page.
* **long** – one row per person *and day*: a date column + a shift/code column.

The person is identified by a "name + staff ID" column like ``ABANGAN, Mary Roxan ## 1013079``
or by separate name and ID columns. Role (EXP / SUP / HD …) and Texas columns are optional.

Access is read through ODBC (``pyodbc`` + the *Microsoft Access Driver (*.mdb, *.accdb)*,
which comes with Microsoft Office / the free "Access Database Engine" on Windows).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from breaklist.domain.names import ParsedName, parse_roster_name
from breaklist.domain.shifts import normalize_code
from breaklist.importers.roster_xlsm import ParsedRoster, RosterFormatError, RosterRow, parse_month

ACCESS_DRIVER = "Microsoft Access Driver (*.mdb, *.accdb)"
DEFAULT_TABLE = "ROSTER"

_DAY_COLUMN = re.compile(r"^(?:d|day|nap)?\s*_?(?P<day>\d{1,2})$", re.IGNORECASE)
_STAFF_NO_RE = re.compile(r"^\d{5,8}$")


class AccessUnavailableError(RuntimeError):
    """pyodbc or the Microsoft Access ODBC driver is missing on this computer."""


@dataclass(slots=True)
class TablePreview:
    table: str
    columns: list[str]
    rows: list[list[object]]
    tables: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ connection
def connect(path: str | Path):
    """Open the Access file read-only. Raises :class:`AccessUnavailableError` with a hint."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    try:
        import pyodbc
    except ImportError as exc:  # pragma: no cover - depends on the computer
        raise AccessUnavailableError(
            "pyodbc is not installed. Run setup.bat again (or: pip install pyodbc)."
        ) from exc
    if ACCESS_DRIVER not in pyodbc.drivers():  # pragma: no cover - depends on the computer
        raise AccessUnavailableError(
            f"The ODBC driver “{ACCESS_DRIVER}” is not installed. Install the free "
            "“Microsoft Access Database Engine 2016 Redistributable” (64-bit, matching "
            "Python), or Microsoft Office with Access."
        )
    return pyodbc.connect(
        f"DRIVER={{{ACCESS_DRIVER}}};DBQ={path};ReadOnly=1;", autocommit=True
    )  # pragma: no cover


def list_tables(connection) -> list[str]:
    cursor = connection.cursor()
    return sorted(row.table_name for row in cursor.tables(tableType="TABLE"))


def read_table(connection, table: str, limit: int | None = None) -> tuple[list[str], list[list]]:
    if not re.fullmatch(r"[\w ]+", table):
        raise ValueError(f"Invalid table name: {table!r}")
    cursor = connection.cursor()
    top = f"TOP {int(limit)} " if limit else ""
    cursor.execute(f"SELECT {top}* FROM [{table}]")
    columns = [d[0] for d in cursor.description]
    return columns, [list(row) for row in cursor.fetchall()]


def preview(path: str | Path, table: str = DEFAULT_TABLE, limit: int = 20) -> TablePreview:
    connection = connect(path)
    try:
        tables = list_tables(connection)
        columns, rows = read_table(connection, table, limit) if table in tables else ([], [])
        return TablePreview(table=table, columns=columns, rows=rows, tables=tables)
    finally:
        connection.close()


def read_access_roster(
    path: str | Path, table: str = DEFAULT_TABLE, month_hint: date | None = None
) -> list[ParsedRoster]:
    connection = connect(path)
    try:
        columns, rows = read_table(connection, table)
    finally:
        connection.close()
    return parse_access_roster(columns, rows, source=Path(path), table=table, month_hint=month_hint)


# ------------------------------------------------------------------ parsing (pure, tested)
def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _find(columns: Sequence[str], *patterns: str) -> int | None:
    for pattern in patterns:
        regex = re.compile(pattern)
        for index, column in enumerate(columns):
            if regex.search(_norm(column)):
                return index
    return None


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%m/%d/%Y", "%Y.%m.%d"):
            try:
                return datetime.strptime(value.strip()[:10], fmt).date()
            except ValueError:
                continue
    return None


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    return str(value or "").strip().lower() in {"1", "yes", "y", "true", "x", "-1"}


def _staff_no(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text if _STAFF_NO_RE.match(text) else None


@dataclass(slots=True)
class _Columns:
    combined: int | None  # "NAME, First ## 1234567"
    name: int | None
    staff_no: int | None
    role: int | None
    texas: int | None
    date: int | None
    shift: int | None
    month: int | None
    days: dict[int, int]  # column index → day number


def detect_columns(columns: Sequence[str], rows: Sequence[Sequence[object]]) -> _Columns:
    sample = list(rows[:50])

    def parse_rate(index: int) -> float:
        values = [r[index] for r in sample if index < len(r) and r[index] not in (None, "")]
        if not values:
            return 0.0
        return sum(parse_roster_name(v) is not None for v in values) / len(values)

    rates = {i: parse_rate(i) for i in range(len(columns))}
    combined = max(rates, key=rates.get) if rates and max(rates.values()) >= 0.6 else None

    days = {}
    for index, column in enumerate(columns):
        match = _DAY_COLUMN.match(str(column).strip())
        if match and 1 <= int(match["day"]) <= 31:
            days[index] = int(match["day"])

    return _Columns(
        combined=combined,
        name=None if combined is not None else _find(columns, r"fullname", r"^name", r"name"),
        staff_no=_find(
            columns, r"staffno", r"staffid", r"employeeno", r"empno", r"payroll", r"^id$", r"number"
        ),
        role=_find(columns, r"^position", r"^role", r"^pos$", r"jobtitle", r"title"),
        texas=_find(columns, r"texas", r"^th$", r"holdem"),
        date=_find(columns, r"^date$", r"workdate", r"shiftdate", r"^day$", r"date"),
        shift=_find(columns, r"^shift", r"^code$", r"shiftcode", r"rostercode", r"^roster$"),
        month=_find(columns, r"^month", r"period"),
        days=days,
    )


def _person(row: Sequence[object], cols: _Columns) -> ParsedName | None:
    if cols.combined is not None:
        return parse_roster_name(row[cols.combined])
    staff_no = _staff_no(row[cols.staff_no]) if cols.staff_no is not None else None
    name = str(row[cols.name]).strip() if cols.name is not None and row[cols.name] else ""
    if staff_no and name:
        return ParsedName(full_name=name, staff_no=staff_no)
    return None


def parse_access_roster(
    columns: Sequence[str],
    rows: Sequence[Sequence[object]],
    *,
    source: Path,
    table: str = DEFAULT_TABLE,
    month_hint: date | None = None,
) -> list[ParsedRoster]:
    """Rows of the ROSTER table → one :class:`ParsedRoster` per month found."""
    cols = detect_columns(columns, rows)
    if cols.combined is None and (cols.name is None or cols.staff_no is None):
        raise RosterFormatError(
            f"Could not find who is who in table {table}: expected a 'NAME, First 1234567' "
            f"column or separate name and staff-ID columns. Columns: {', '.join(columns)}"
        )
    long_layout = cols.date is not None and cols.shift is not None
    if not long_layout and not cols.days:
        raise RosterFormatError(
            f"Could not find the shifts in table {table}: expected day columns (1 … 31) or "
            f"a date + shift column. Columns: {', '.join(columns)}"
        )

    people: dict[str, tuple[ParsedName, str | None, bool]] = {}
    shifts: dict[date, dict[str, dict[date, str]]] = defaultdict(lambda: defaultdict(dict))
    warnings: list[str] = []

    for number, row in enumerate(rows, start=1):
        person = _person(row, cols)
        if person is None:
            continue
        role = row[cols.role] if cols.role is not None else None
        role = str(role).strip().upper() if role not in (None, "") else None
        texas = _truthy(row[cols.texas]) if cols.texas is not None else False
        known = people.get(person.staff_no)
        people[person.staff_no] = (person, role or (known[1] if known else None),
                                   texas or (known[2] if known else False))  # fmt: skip

        if long_layout:
            day = _as_date(row[cols.date])
            code = normalize_code(row[cols.shift])
            if day is None:
                warnings.append(f"Row {number}: no valid date ({row[cols.date]!r}) – skipped.")
                continue
            if code:
                shifts[day.replace(day=1)][person.staff_no][day] = code
            continue

        month = None
        if cols.month is not None:
            month = parse_month(row[cols.month]) or (
                d.replace(day=1) if (d := _as_date(row[cols.month])) else None
            )
        elif cols.date is not None and (d := _as_date(row[cols.date])):
            month = d.replace(day=1)
        month = month or (month_hint or date.today()).replace(day=1)
        for index, day_number in cols.days.items():
            code = normalize_code(row[index]) if index < len(row) else None
            if not code:
                continue
            try:
                day = month.replace(day=day_number)
            except ValueError:
                continue  # e.g. 31 in a 30-day month
            shifts[month][person.staff_no][day] = code

    if not shifts:
        raise RosterFormatError(f"No shifts found in table {table}.")

    result: list[ParsedRoster] = []
    for month in sorted(shifts):
        per_person = shifts[month]
        roster_rows = [
            RosterRow(
                excel_row=0,
                role=people[staff_no][1],
                name=people[staff_no][0],
                can_deal_texas=people[staff_no][2],
                shifts=dict(sorted(days.items())),
            )
            for staff_no, days in per_person.items()
        ]
        all_days = sorted({d for days in per_person.values() for d in days})
        result.append(
            ParsedRoster(
                source=source,
                sheet_name=table,
                month=month,
                days=all_days,
                rows=sorted(roster_rows, key=lambda r: r.name.full_name),
                warnings=list(warnings),
            )
        )
        warnings = []  # report them once
    return result
