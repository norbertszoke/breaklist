"""Roster code file handling.

The file's path is stored once (in the settings); its content is re-read whenever it changes,
so the overwritten file is always the one in use.

Layout of the real file (Sheet1, header in row 1)::

    A FULL NAME     B IDE  C ROCCO CODE     D LAST UPDATE  E CONCATENATED
    SMITH Anna      7742   ( 6 6 7 7 3 7 )  September      SMITH Anna 7742 ( 6 6 7 7 3 7 )

``read_rocco_codes`` finds the columns by their headers (any order), and falls back to the
CONCATENATED text when a column is missing.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from breaklist.domain.names import normalize_name

SUPPORTED_SUFFIXES = (".xlsx", ".xlsm", ".csv", ".txt")


@dataclass(slots=True)
class RosterCodePreview:
    path: Path
    modified: datetime
    sheet_name: str | None
    rows: list[list[str]]


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _read_rows(path: Path, max_rows: int | None = None, max_cols: int | None = None):
    """All rows of the first sheet (or of a CSV / TXT file) as lists of text."""
    suffix = path.suffix.lower()
    if suffix in (".csv", ".txt"):
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
            sample = handle.read(4096)
            handle.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            rows = []
            for row in csv.reader(handle, dialect):
                if max_rows is not None and len(rows) >= max_rows:
                    break
                rows.append(row[:max_cols] if max_cols else row)
        return None, rows
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        rows = [
            [_text(v) for v in row]
            for row in sheet.iter_rows(max_row=max_rows, max_col=max_cols, values_only=True)
        ]
        return sheet.title, rows
    finally:
        workbook.close()


def preview_roster_codes(
    path: str | Path, max_rows: int = 25, max_cols: int = 12
) -> RosterCodePreview:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    modified = datetime.fromtimestamp(path.stat().st_mtime)
    sheet_name, rows = _read_rows(path, max_rows, max_cols)
    return RosterCodePreview(path=path, modified=modified, sheet_name=sheet_name, rows=rows)


# --------------------------------------------------------------------------- Rocco codes
_CONCATENATED = re.compile(r"^\s*(?P<name>.*?)\s+(?P<id>\d+)\s*\((?P<code>[\d\s]+)\)\s*$")


def normalize_staff_no(value: str) -> str:
    """``"0091057"`` / ``"91057.0"`` → ``"91057"``."""
    text = value.strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text.lstrip("0") or text


def normalize_rocco_code(value: str) -> str:
    """``"( 6 6 7 7 3 7 )"`` → ``"667737"``."""
    return "".join(ch for ch in value if ch.isdigit())


@dataclass(slots=True)
class RoccoCodes:
    """Rocco code per person, looked up by staff ID (IDE) and by name."""

    by_staff_no: dict[str, tuple[str, str]] = field(default_factory=dict)  # id → (name, code)
    by_name: dict[str, str] = field(default_factory=dict)  # normalized name → code
    people: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    # normalized name → (name as written, IDE, code) – for adding people by hand

    def __len__(self) -> int:
        return max(len(self.by_staff_no), len(self.by_name))

    def lookup(self, staff_no: str | None, name: str | None) -> str | None:
        """The ID wins when the surname agrees too (IDs of another system may collide);
        otherwise the full name is matched."""
        wanted = normalize_name(name or "")
        if staff_no:
            hit = self.by_staff_no.get(normalize_staff_no(staff_no))
            if hit is not None:
                file_name, code = hit
                if not file_name or not wanted or file_name.split()[0] == wanted.split()[0]:
                    return code
        return self.by_name.get(wanted) if wanted else None

    def find(self, name: str) -> tuple[str, str, str] | None:
        """(name as written, IDE, Rocco code) of a person, by full name."""
        return self.people.get(normalize_name(name))


def _find_column(header: list[str], *patterns: str) -> int | None:
    names = [normalize_name(h) for h in header]
    for pattern in patterns:
        for index, name in enumerate(names):
            if re.search(pattern, name):
                return index
    return None


def parse_rocco_rows(rows: list[list[str]]) -> RoccoCodes:
    result = RoccoCodes()
    header_index = next(
        (i for i, row in enumerate(rows[:10]) if any("ROCCO" in c.upper() for c in row)), None
    )
    cols: dict[str, int | None] = {"name": None, "id": None, "code": None, "joined": None}
    if header_index is not None:
        header = rows[header_index]
        cols = {
            "name": _find_column(header, r"^FULL NAME$", r"^NAME$", r"NAME"),
            "id": _find_column(header, r"^IDE?$", r"STAFF", r"EMPLOYEE", r"\bID\b"),
            "code": _find_column(header, r"ROCCO"),
            "joined": _find_column(header, r"CONCAT"),
        }
        body = rows[header_index + 1 :]
    else:
        body = rows

    def cell(row: list[str], key: str) -> str:
        index = cols[key]
        return row[index].strip() if index is not None and index < len(row) else ""

    for row in body:
        name, staff_no, code = cell(row, "name"), cell(row, "id"), cell(row, "code")
        joined = cell(row, "joined")
        if not joined and header_index is None:
            joined = next((c for c in row if _CONCATENATED.match(c or "")), "")
        match = _CONCATENATED.match(joined) if joined else None
        if match:
            name = name or match["name"]
            staff_no = staff_no or match["id"]
            code = code or match["code"]
        code = normalize_rocco_code(code)
        if not code:
            continue
        name_key = normalize_name(name)
        if staff_no:
            result.by_staff_no[normalize_staff_no(staff_no)] = (name_key, code)
        if name_key:
            result.by_name[name_key] = code
            result.people[name_key] = (name.strip(), normalize_staff_no(staff_no), code)
    return result


def read_rocco_codes(path: str | Path) -> RoccoCodes:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    _, rows = _read_rows(path)
    return parse_rocco_rows(rows)
