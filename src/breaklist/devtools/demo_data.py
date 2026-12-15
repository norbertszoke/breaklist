"""Realistic demo data based on the photographed roster and break list.

* :func:`build_demo_roster` writes an August 2026 roster in the exact layout of
  "08. August Roster Limassol.xlsm": the roles, markers, hour categories and the
  shift codes of days 1–8 are transcribed from the photo, days 9–31 repeat the
  weekly pattern.
* :func:`load_demo` imports it and fills the break list of **Wed 5 Aug 2026**
  with the 12:30–14:45 assignments transcribed from the break list photo.

All names and staff IDs are FICTITIOUS (similar-looking replacements), so this
file can safely be committed. Run::

    python -m breaklist.devtools.demo_data          # only writes samples/demo_roster_aug26.xlsm
    python -m breaklist.devtools.demo_data --load   # also loads it into the app database
"""

from __future__ import annotations

import argparse
import calendar
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from breaklist.devtools.xlsm import save_as_xlsm

DEMO_MONTH = date(2026, 8, 1)
DEMO_DAY = date(2026, 8, 5)
DEMO_FILE_NAME = "demo_roster_aug26.xlsm"
DEMO_CODES_FILE_NAME = "demo_roster_codes.xlsx"

# Hour categories in columns B–F (header row 1 / row 2), as in the real roster.
HOUR_COLUMNS = (
    ("B", "Up to 32hr", "4 day", "F4B183"),
    ("C", "Up to 39hr", "5 Day", "FFD966"),
    ("D", "40hr", "5 Day", "9DC3E6"),
    ("E", "48hr", "6 Day", "C9C9C9"),
    ("F", "48hr", "5 Day", "A9D08E"),
)


@dataclass(frozen=True, slots=True)
class DemoEmployee:
    role: str
    name: str  # "SURNAME, First" – fictitious
    staff_no: str  # fictitious
    markers: str = ""
    hours_col: str = "D"  # which of B–F holds the "1"
    texas: bool = False
    vip: bool = False
    transport: bool = False
    couple: str = ""
    week: tuple[str, ...] = ()  # days 1–8 transcribed from the roster photo
    demo_shift: str | None = None  # shift on DEMO_DAY (from the break list photo)

    @property
    def cell_text(self) -> str:
        parts = [self.name, self.markers, self.staff_no]
        return " ".join(p for p in parts if p)


# --- Rows of the roster photo (alphabetical A–C block), names replaced -------------
R = "R"
ROSTER_PHOTO = (
    DemoEmployee("EXP", "ABARCA, Maria Luz", "1090101", "##", "F", couple="Couple #39",
                 week=(R, R, "7.1", "7", "EX", "EX", "EX", R)),
    DemoEmployee("EXP", "ABELLO, Janine Fleur P.", "1090102", "##", "F",
                 week=("15", R, R, "13.1", "13.1", "13.1", "13.1", "15"), demo_shift="13"),
    DemoEmployee("EXP", "ABRERA, Rosalyn B.", "1090103", "##", "F", couple="Couple #17",
                 week=("7.1", "7.1", R, "18.1", "20.1", "20.1", R, "18.1")),
    DemoEmployee("TH", "AGAPIOU, Stelios", "1090104", "#%", "B", texas=True, transport=True,
                 week=("TH19", R, R, R, "TH19", "TH19", "TH19", "TH19")),
    DemoEmployee("EXP", "ALBANO, Emilia C.", "1090105", "##", "F",
                 week=("18.1", "S", R, "21.1", "21.1", "21.1", "21.1", "23")),
    DemoEmployee("SUP", "ALEKSANDROVA, Zlata", "0099106", "", "D", couple="Couple #23",
                 week=("7", "7", R, R, "S", "S", "7", "FEMG")),
    DemoEmployee("HD", "ALIMANI, Sokol", "1090107", "**", "D",
                 week=("H", "H", R, R, "H", "H", "H", "H")),
    DemoEmployee("SUP", "ANDREADES, Rafael", "0099108", "", "D",
                 week=("7", R, R, "7", "7", "7", "7", "7")),
    DemoEmployee("EXP", "ANDRIJEVIC, Predrag", "1090109", "##", "F",
                 week=("18.1", "18.1", "S", R, R, "21.1", "21.1", "21.1"), demo_shift="15"),
    DemoEmployee("EXP", "AQUILA, Rowena", "1090110", "##", "F",
                 week=("21.1", "S", "21", R, R, "21.1", "21.1", "21.1")),
    DemoEmployee("SUP", "ARAPAKI, Marina", "0099111", "*", "D",
                 week=("23", R, R, "23", "23", "23", "23", "23")),
    DemoEmployee("EXP", "AVANZO, Gabriel", "1090112", "", "D", texas=True,
                 week=("7", "7", R, R, "23", "23", "23", "23")),
    DemoEmployee("EXP", "AZZARO, Mario", "1090113", "##", "F",
                 week=("20", R, R, "S", "18.1", "18.1", "21.1", "21")),
    DemoEmployee("EXP", "BALINO, Jenny Kae", "1090114", "##", "F", couple="Couple #38",
                 week=("21.1", "23", "23", R, R, "7.1", "7.1", "7.1")),
    DemoEmployee("HD", "BANDELADZE, Nino", "1090115", "#@ **", "E",
                 week=("7", R, R, "7", "7", "7", "7", "7"), demo_shift="12"),
    DemoEmployee("EXP", "BARCHI, Hajar", "1090116", "", "D", couple="Couple #31",
                 week=()),  # empty row in the photo (probably not working this month)
    DemoEmployee("HD", "BARIC, Luka", "1090117", "**", "D",
                 week=("11", R, "22", "22", "22", "S", "S", R)),
    DemoEmployee("SUP", "BAROVA, Teodora", "0099118", "", "D",
                 week=("23", "19", "19", R, R, "15", "15", "11")),
    DemoEmployee("SUP", "BATIROS, Georgios", "0099119", "", "D", texas=True,
                 week=(R, R, R, R, "TH15", "TH15", "TH15", "TH15")),
    DemoEmployee("EXP", "BAUTIERRA, Dianne", "1090120", "##", "F", transport=True,
                 couple="Couple #38", week=("21.1", "23", "23", R, R, "7.1", "7.1", "7.1")),
    DemoEmployee("HD", "BEKIRIS, Anastasios", "1090121", "**", "D",
                 week=("15", R, R, "19", "23", "23", "23", "23")),
    DemoEmployee("HD", "BIANCHERI, Samuele", "1090122", "**", "D",
                 week=("23", "23", "20", R, R, "23", "23", "23")),
    DemoEmployee("HD", "BOBOCEA, Ioana", "1090123", "**", "D",
                 week=("7", "7", "7", "7", R, "H", "H", R)),
    DemoEmployee("SUP", "BONEVSKA, Gabriela", "0099124", "", "D",
                 week=("13", R, R, "S", "18", "18", "18", "18")),
    DemoEmployee("EXP", "BONEVSKA, Martina", "1090125", "", "D",
                 week=("20", "20", "23", R, R, "S", "23", "20")),
    DemoEmployee("SUP", "BONOMI, Ignazio", "0099126", "##", "F", couple="Couple #10",
                 week=("15.1", "15.1", "15.1", "15.1", "15", "H", "H", R)),
    DemoEmployee("EXP", "BOROVAC, Patrik", "1090127", "", "D",
                 week=("20", "20", "18", R, R, "18", "18", "18"), demo_shift="15"),
    DemoEmployee("SUP", "BRANCOVEANU, Simona", "0099128", "", "D",
                 week=("20", "15", R, R, "7", "7", "7", "7")),
    DemoEmployee("SUP", "BRETEANU, Andreea", "0099129", "", "D",
                 week=("15", "18", "18", R, R, "15", "15", "15")),
    DemoEmployee("SUP", "BULGARU, Inga", "0099130", "", "D",
                 week=(R, R, R, R, "H", "H", "H", "H")),
    DemoEmployee("EXP", "BUNZARI, Fred Peter", "1090131", "##", "F", couple="Couple #09",
                 transport=True, week=(R, R, "23", "23", "23", "23", "23", "23"),
                 demo_shift="12"),
    DemoEmployee("EXP", "CAMPOS, Kher F.", "1090132", "##", "F",
                 week=("21.1", "21.1", R, R, "20", "20.1", "20.1", "20.1")),
)  # fmt: skip

# --- People who only appear on the break list photo (names replaced) ---------------
BREAKLIST_PHOTO = (
    DemoEmployee("EXP", "JEVTIC, Ivan", "1090201", demo_shift="7"),
    DemoEmployee("SUP", "KARIDI, Marina", "0099202", demo_shift="7"),
    DemoEmployee("SUP", "MAILIS, Georgios", "0099203", demo_shift="7"),
    DemoEmployee("EXP", "MEDVEDEVA, Darya", "1090204", demo_shift="7"),
    DemoEmployee("SUP", "NIKOLOVSKI, Aleksandar", "0099205", demo_shift="7"),
    DemoEmployee("EXP", "PADURARU, Roman", "1090206", demo_shift="7"),
    DemoEmployee("SUP", "PASPALIS, Nikolaos", "0099207", demo_shift="7"),
    DemoEmployee("EXP", "SAPIENZA, Maria Gina", "1090208", "##", "F", demo_shift="7"),
    DemoEmployee("EXP", "SIMONOVSKA, Natasa", "1090209", vip=True, demo_shift="7"),
    DemoEmployee("SUP", "SOLOVYOVA, Valeria", "0099210", "##", "F", demo_shift="7"),
    DemoEmployee("EXP", "KUZMINA, Alina", "1090211", "##", "F", demo_shift="12"),
    DemoEmployee("SUP", "EVRIPIDES, Marios", "0099212", demo_shift="13"),
    DemoEmployee("EXP", "KOURTIDIS, Theofilos", "1090213", demo_shift="13"),
    DemoEmployee("SUP", "STOYKOVA, Sofia", "0099214", demo_shift="13"),
    DemoEmployee("EXP", "DINEVA, Kristina", "1090215", demo_shift="14"),
    DemoEmployee("EXP", "KOMAROMI, Adam", "1090216", "##", "F", demo_shift="14"),
    DemoEmployee("SUP", "PETKOVA, Liliana", "0099217", demo_shift="14"),
    DemoEmployee("EXP", "VELKOV, Georgi", "1090218", demo_shift="14"),
    DemoEmployee("EXP", "GATTO, Dimitri", "1090219", demo_shift="15"),
    DemoEmployee("EXP", "GONZAGA DA SILVA, Antonio", "1090220", demo_shift="15"),
    DemoEmployee("EXP", "IVANCHEV, Galin", "1090221", demo_shift="15"),
    DemoEmployee("EXP", "KOSTOV, Bojan", "1090222", demo_shift="15"),
    DemoEmployee("EXP", "MAGRINI, Vincenzo", "1090223", "##", "F", vip=True, demo_shift="15"),
    DemoEmployee("EXP", "SIRIANNI, Daniele", "1090224", demo_shift="15"),
    DemoEmployee("EXP", "SKITINI, Spyros", "1090225", texas=True, demo_shift="15"),
)  # fmt: skip

# Break list photo, PIT 1, columns 12:30 … 14:45 ("" = empty cell).
PHOTO_SLOTS = ("12:30", "12:45", "13:00", "13:15", "13:30", "13:45",
               "14:00", "14:15", "14:30", "14:45")  # fmt: skip
PHOTO_ASSIGNMENTS = {
    "1090201": "UT110 UT110 BR BR BD346 BD346 BD346 BD346 BR UT6",
    "0099202": "IN33 IN33 BR BR IN5 IN5 IN5 BR IN1 -",
    "0099203": "IN20 IN20 IN20 IN20 BR IN1 IN1 IN1 BR IN9",
    "1090204": "UT6 UT6 UT6 UT6 BR SRX290 SRX290 SRX290 SRX290 BR",
    "0099205": "BR BR AR19 AR19 BJ32 BJ32 BR IN20 IN20 -",
    "1090206": "BJ32 BJ32 BJ32 BJ32 BR UT6 UT6 UT6 UT6 BR",
    "0099207": "IN5 IN5 BR BR IN20 IN20 IN20 BR IN33 -",
    "1090208": "BD346 BD346 BD346 BD346 PIT BR MP35 MP35 MP35 -",
    "1090209": "MP35 MP35 MP35 MP35 MP35 MP35 BR UT34 UT34 -",
    "0099210": "BR BR IN10 IN10 IN10 IN10 BR AR19 AR19 BR",
    "1090115": "HD10 HD10 BR AR12 AR12 AR12 AR12 BR UT110 -",
    "1090131": "AR12 AR12 AR12 BR AR19 AR19 AR19 UT110 BR BD339",
    "1090211": "RP33 RP33 RP33 RP33 BR BD339 BD339 BD339 BD339 BR",
    "0099212": "- - IN33 IN33 IN33 IN33 BR AR12 AR12 -",
    "1090213": "- - UT34 UT34 UT34 UT34 UT34 BR BD346 -",
    "0099214": "- - IN5 IN5 BJ213 BJ213 BR IN10 IN10 -",
    "1090102": "- - UT110 UT110 UT110 UT110 UT110 BR AR11 -",
    "1090215": "- - - - - - SRX140 SRX140 SRX140 -",
    "1090216": "- - - - - - RP33 RP33 RP33 -",
    "0099217": "- - - - - - IN33 IN33 BR SRX290",
    "1090218": "- - - - - - BJ213 BJ213 BJ213 -",
}

FILLS = {
    "R": "8FCB8F",
    "S": "FF3B3B",
    "H": "F4B6B6",
    "EX": "F4B084",
    "FEMG": "FF3B3B",
}


def _all_employees() -> list[DemoEmployee]:
    return sorted((*ROSTER_PHOTO, *BREAKLIST_PHOTO), key=lambda e: e.name)


def _month_codes(employee: DemoEmployee, index: int) -> dict[int, str]:
    """Day number → code for the whole month."""
    days = calendar.monthrange(DEMO_MONTH.year, DEMO_MONTH.month)[1]
    codes: dict[int, str] = {}
    if employee.week:
        for day in range(1, days + 1):
            source = day
            while source > len(employee.week):
                source -= 7
            codes[day] = employee.week[source - 1]
    elif employee.demo_shift:
        # Not on the roster photo: 5 working days + 2 rest days, staggered.
        for day in range(1, days + 1):
            off = (day + index) % 7 in (0, 1)
            codes[day] = R if off else employee.demo_shift
    if employee.demo_shift:
        codes[DEMO_DAY.day] = employee.demo_shift
    return codes


def build_demo_roster(path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    days = calendar.monthrange(DEMO_MONTH.year, DEMO_MONTH.month)[1]

    wb = Workbook()
    ws = wb.active
    ws.title = "Aug_roster"
    bold = Font(bold=True)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")

    ws["A2"] = "Position"
    for col, top, bottom, color in HOUR_COLUMNS:
        ws[f"{col}1"] = top
        ws[f"{col}2"] = bottom
        ws[f"{col}1"].fill = PatternFill("solid", fgColor=color)
        ws[f"{col}1"].alignment = center
    ws["G1"] = "SEND TO DATABASE"
    ws["G1"].font = Font(bold=True, size=14)
    ws.merge_cells("G1:H1")
    ws["G2"] = "Transport"
    ws["H2"] = "Couple"
    ws["I2"] = datetime(DEMO_MONTH.year, DEMO_MONTH.month, 1)
    ws["I2"].number_format = "mmm-yy"
    ws["I2"].font = bold
    ws["AS2"] = "Texas"
    for cell in ("A2", "G2", "H2", "AS2"):
        ws[cell].font = bold

    for day in range(1, days + 1):
        col = 9 + day
        letter = get_column_letter(col)
        current = DEMO_MONTH.replace(day=day)
        ws[f"{letter}1"] = current.strftime("%a")
        ws[f"{letter}2"] = day
        for row in (1, 2):
            ws[f"{letter}{row}"].font = bold
            ws[f"{letter}{row}"].alignment = center
        ws.column_dimensions[letter].width = 6

    for index, employee in enumerate(_all_employees()):
        row = 3 + index
        ws[f"A{row}"] = employee.role
        ws[f"{employee.hours_col}{row}"] = 1
        if employee.transport:
            ws[f"G{row}"] = 1
        ws[f"H{row}"] = employee.couple or None
        ws[f"I{row}"] = employee.cell_text
        if employee.texas:
            ws[f"AS{row}"] = 1
        for day, code in _month_codes(employee, index).items():
            cell = ws.cell(row=row, column=9 + day)
            cell.value = float(code) if code.replace(".", "").isdigit() else code
            cell.alignment = center
            cell.border = border
            fill = FILLS.get(code)
            if fill:
                cell.fill = PatternFill("solid", fgColor=fill)
        for letter in ("A", "B", "C", "D", "E", "F", "G", "H"):
            ws[f"{letter}{row}"].alignment = center

    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["G"].width = 11
    ws.column_dimensions["H"].width = 13
    ws.column_dimensions["I"].width = 38
    ws.freeze_panes = "J3"
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    save_as_xlsm(wb, path)
    return path


@dataclass(slots=True)
class DemoLoadResult:
    roster_path: Path
    employees: int
    assignments: int
    day: date


def load_demo(services, roster_path: str | Path) -> DemoLoadResult:
    """Import the demo roster and fill the break list of :data:`DEMO_DAY`."""
    from breaklist.schemas import LIST_PIT1

    services.roster.import_file(roster_path)
    codes_path = build_demo_roster_codes(Path(roster_path).with_name(DEMO_CODES_FILE_NAME))
    services.settings.update(
        last_roster_path=str(roster_path), roster_code_path=str(codes_path), roster_sheet=None
    )

    by_staff_no = {e.staff_no: e for e in services.employees.list_employees()}
    for demo in _all_employees():
        employee = by_staff_no.get(demo.staff_no)
        if employee is not None and demo.vip:
            services.employees.set_vip(employee.id, True)

    # Build the day once, so the list memberships exist. Everyone on the break list photo
    # lands on PIT1 by the automatic rule (supervisors on the photo start before 15:00).
    services.breaklist.build_day(DEMO_DAY, LIST_PIT1)

    count = 0
    for staff_no, line in PHOTO_ASSIGNMENTS.items():
        employee_id = by_staff_no[staff_no].id
        services.breaklist.clear_day(DEMO_DAY, employee_id)
        for label, code in zip(PHOTO_SLOTS, line.split(), strict=True):
            if code == "-":
                continue
            hour, minute = (int(p) for p in label.split(":"))
            slot = datetime.combine(DEMO_DAY, time(hour, minute))
            services.breaklist.set_assignment(DEMO_DAY, employee_id, slot, code)
            count += 1
    return DemoLoadResult(
        roster_path=Path(roster_path),
        employees=len(by_staff_no),
        assignments=count,
        day=DEMO_DAY,
    )


# Rocco codes seen in the real roster code file (six digits, shown spaced in brackets).
ROCCO_CODES = (
    "777737", "888837", "666637", "666636", "777736", "667737",
    "776737", "676736", "776736", "787837", "777738", "888857",
)  # fmt: skip


def rocco_code_for(staff_no: str) -> str:
    """A fixed (fictitious) Rocco code for a demo person – the same every time."""
    return ROCCO_CODES[sum(int(ch) for ch in staff_no if ch.isdigit()) % len(ROCCO_CODES)]


def format_rocco_code(code: str) -> str:
    """``"667737"`` → ``"( 6 6 7 7 3 7 )"``, as written in the real file."""
    return f"( {' '.join(code)} )"


def roster_code_name(name: str) -> str:
    """``"ABELLO, Janine Fleur P."`` → ``"ABELLO Janine Fleur P"`` (the file has no punctuation)."""
    return " ".join(name.replace(",", " ").replace(".", " ").split())


def build_demo_roster_codes(path: str | Path) -> Path:
    """A sample *roster code file* in the layout of the real one, for the demo people.

    Sheet1: A FULL NAME, B IDE, C ROCCO CODE, D LAST UPDATE (month name), E CONCATENATED
    (name + IDE + Rocco code – the text shown after the names on the break list).
    Names, IDs and codes are fictitious.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for col, title in enumerate(
        ("FULL NAME", "IDE", "ROCCO CODE", "LAST UPDATE", "CONCATENATED"), start=1
    ):
        ws.cell(row=1, column=col, value=title)
    month = DEMO_MONTH.strftime("%B")
    people = sorted(_all_employees(), key=lambda e: int(e.staff_no))
    for row, employee in enumerate(people, start=2):
        name = roster_code_name(employee.name)
        code = format_rocco_code(rocco_code_for(employee.staff_no))
        ide = int(employee.staff_no)  # a number in the real file (no leading zeros)
        values = (name, ide, code, month, f"{name} {ide} {code}")
        for col, value in enumerate(values, start=1):
            ws.cell(row=row, column=col, value=value)
    for letter, width in zip("ABCDE", (34, 10, 16, 13, 52), strict=True):
        ws.column_dimensions[letter].width = width
    wb.save(path)
    return path


def default_demo_path() -> Path:
    return Path(__file__).resolve().parents[3] / "samples" / DEMO_FILE_NAME


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create (and optionally load) the demo roster.")
    parser.add_argument("--load", action="store_true", help="also load it into the app database")
    parser.add_argument("--out", type=Path, default=default_demo_path(), help="output .xlsm path")
    args = parser.parse_args(argv)

    path = build_demo_roster(args.out)
    print(f"Demo roster created: {path}")
    codes = build_demo_roster_codes(path.with_name(DEMO_CODES_FILE_NAME))
    print(f"Demo roster code file created: {codes}")
    if args.load:
        from breaklist.config import database_path
        from breaklist.services.container import build_services

        services = build_services()
        result = load_demo(services, path)
        services.db.dispose()
        print(
            f"Loaded into {database_path()}: {result.employees} employees, "
            f"{result.assignments} assignments on {result.day:%a %d %b %Y}."
        )


if __name__ == "__main__":  # pragma: no cover
    main()
