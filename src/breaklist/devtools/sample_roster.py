"""Random sample roster with fictitious names (real files must NOT go into git).

Same layout as the real one: A = role, I = name + staff ID, I2 = month,
from J the days (row 1 weekday, row 2 day number), AS = Texas.
Used by the tests; for a realistic file see :mod:`breaklist.devtools.demo_data`.
"""

from __future__ import annotations

import calendar
import random
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from breaklist.devtools.xlsm import save_as_xlsm

FIRST_NAMES = (
    "Anna", "Bence", "Chloe", "Dimitri", "Elena", "Fotis", "Georgia", "Hristo", "Ioana",
    "Jonas", "Katerina", "Luka", "Maria", "Nikos", "Olga", "Petar", "Rosa", "Stefan",
    "Teodora", "Vasil", "Yana", "Zoltan",
)  # fmt: skip
LAST_NAMES = (
    "ANTONIOU", "BOGDANOVA", "CRISTEA", "DIMOU", "EVANS", "FARKAS", "GEORGIOU", "HADJI",
    "IVANOVA", "JOVANOVIC", "KOVACS", "LAZAROU", "MARKOVIC", "NEOPHYTOU", "ORBAN",
    "PAPADOPOULOS", "RADU", "SAVVA", "TOTH", "VLAHOS", "WEBER", "ZAHARIEV",
)  # fmt: skip
MARKERS = ("", "", "", "##", "**", "#@ **", "*")
SHIFT_STARTS = (7, 11, 12, 13, 14, 15, 18, 19, 20, 21, 23)
OFF_CODES = ("R", "R", "R", "S", "H", "EX")
ROLE_WEIGHTS = (("EXP", 10), ("SUP", 3), ("HD", 2), ("TH", 1))

GREEN = PatternFill("solid", fgColor="A9D08E")
RED = PatternFill("solid", fgColor="FF5B5B")


def _role(rng: random.Random) -> str:
    roles, weights = zip(*ROLE_WEIGHTS, strict=True)
    return rng.choices(roles, weights=weights)[0]


def build_sample_roster(
    path: str | Path, month: date | None = None, employees: int = 60, seed: int = 42
) -> Path:
    rng = random.Random(seed)
    month = (month or date.today()).replace(day=1)
    days = calendar.monthrange(month.year, month.month)[1]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = f"{month.strftime('%b')}_roster"

    ws["A2"] = "Position"
    ws["H1"] = "SEND TO DATABASE"
    ws["I2"] = datetime(month.year, month.month, 1)
    ws["I2"].number_format = "mmm-yy"
    ws["AS2"] = "Texas"
    for col in range(10, 10 + days):
        day = month.replace(day=col - 9)
        letter = get_column_letter(col)
        ws[f"{letter}1"] = day.strftime("%a")
        ws[f"{letter}2"] = day.day
        ws.column_dimensions[letter].width = 6

    used: set[str] = set()
    for i in range(employees):
        row = 3 + i
        while True:
            staff_no = f"{rng.choice(('00', '10'))}{rng.randint(10000, 99999)}"
            if staff_no not in used:
                used.add(staff_no)
                break
        name = f"{rng.choice(LAST_NAMES)}, {rng.choice(FIRST_NAMES)}"
        marker = rng.choice(MARKERS)
        ws[f"A{row}"] = _role(rng)
        ws[f"I{row}"] = f"{name} {marker} {staff_no}".replace("  ", " ")
        if rng.random() < 0.25:
            ws[f"AS{row}"] = 1
        base_start = rng.choice(SHIFT_STARTS)
        long_days = rng.random() < 0.5
        for col in range(10, 10 + days):
            cell = ws.cell(row=row, column=col)
            if rng.random() < 0.3:
                cell.value = rng.choice(OFF_CODES)
                cell.fill = GREEN if cell.value == "R" else RED
            else:
                start = base_start if rng.random() < 0.8 else rng.choice(SHIFT_STARTS)
                cell.value = float(f"{start}.1") if long_days else start

    ws.column_dimensions["I"].width = 36
    ws["I2"].font = Font(bold=True)
    save_as_xlsm(wb, path)
    return path


def main() -> None:
    target = Path(__file__).resolve().parents[3] / "samples" / "random_roster.xlsm"
    build_sample_roster(target)
    print(f"Random sample roster created: {target}")


if __name__ == "__main__":
    main()
