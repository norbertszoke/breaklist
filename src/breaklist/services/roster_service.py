"""Importing a roster file into the database."""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import delete, func, select

from breaklist.db.models import SITE_LIMASSOL, Employee, RosterEntry, RosterImport
from breaklist.db.session import Database
from breaklist.domain.shifts import parse_shift
from breaklist.importers.roster_xlsm import (
    ParsedRoster,
    RosterLayout,
    SheetInfo,
    list_sheets,
    read_roster,
)


@dataclass(slots=True)
class ImportResult:
    month: date
    sheet_name: str
    employees_total: int
    employees_new: int
    working_entries: int
    all_entries: int
    unknown_codes: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def month_label(self) -> str:
        return self.month.strftime("%B %Y")


def month_bounds(month: date) -> tuple[date, date]:
    last_day = calendar.monthrange(month.year, month.month)[1]
    return month.replace(day=1), month.replace(day=last_day)


# Known non-working codes (not reported as "unknown").
KNOWN_OFF_CODES = {"R", "S", "H", "EX", "FEMG", "SK", "AL", "UL", "ML", "OFF"}


class RosterService:
    def __init__(
        self,
        db: Database,
        layout: RosterLayout | None = None,
        site: Callable[[], str] = lambda: SITE_LIMASSOL,
    ) -> None:
        self.db = db
        self.layout = layout or RosterLayout()
        self.site = site

    def import_file(
        self, path: str | Path, *, site: str | None = None, sheet: str | None = None
    ) -> ImportResult:
        """Import a roster file; ``sheet`` = the tab to read (``None``: found automatically)."""
        parsed = read_roster(path, self.layout, sheet_name=sheet)
        return self.import_parsed(parsed, site=site)

    def sheets(self, path: str | Path) -> list[SheetInfo]:
        """The tabs of a roster file (to ask which one to read)."""
        return list_sheets(path, self.layout)

    def import_access(
        self,
        path: str | Path,
        table: str = "ROSTER",
        month_hint: date | None = None,
        *,
        site: str | None = None,
    ) -> list[ImportResult]:
        """Nicosia: import the ROSTER table of the Access database (one result per month)."""
        from breaklist.importers.access_roster import read_access_roster

        return [
            self.import_parsed(parsed, site=site)
            for parsed in read_access_roster(path, table, month_hint=month_hint)
        ]

    def import_parsed(self, parsed: ParsedRoster, *, site: str | None = None) -> ImportResult:
        """Store a parsed roster for ``site`` (default: the site shown), replacing that month's
        roster data of that site."""
        site = site or self.site()
        first, last = month_bounds(parsed.month)
        result = ImportResult(
            month=parsed.month,
            sheet_name=parsed.sheet_name,
            employees_total=len(parsed.rows),
            employees_new=0,
            working_entries=0,
            all_entries=0,
            warnings=list(parsed.warnings),
        )

        with self.db.session() as session:
            existing = {
                e.staff_no: e
                for e in session.scalars(
                    select(Employee).where(
                        Employee.site == site,
                        Employee.staff_no.in_([r.name.staff_no for r in parsed.rows]),
                    )
                )
            }

            # Replace this site's roster data of the month (assignments are kept).
            site_employees = select(Employee.id).where(Employee.site == site)
            session.execute(
                delete(RosterEntry).where(
                    RosterEntry.work_date.between(first, last),
                    RosterEntry.employee_id.in_(site_employees),
                )
            )

            for row in parsed.rows:
                employee = existing.get(row.name.staff_no)
                if employee is None:
                    employee = Employee(
                        site=site, staff_no=row.name.staff_no, full_name=row.name.full_name
                    )
                    session.add(employee)
                    result.employees_new += 1
                employee.full_name = row.name.full_name
                employee.markers = row.name.markers
                employee.role = row.role
                employee.can_deal_texas = row.can_deal_texas
                employee.active = True
                session.flush()

                for day, code in row.shifts.items():
                    shift = parse_shift(code)
                    if shift is None and code not in KNOWN_OFF_CODES:
                        result.unknown_codes[code] = result.unknown_codes.get(code, 0) + 1
                    session.add(
                        RosterEntry(
                            employee_id=employee.id,
                            work_date=day,
                            shift_code=code,
                            start_at=shift.start_on(day) if shift else None,
                            end_at=shift.end_on(day) if shift else None,
                            is_working=shift is not None,
                        )
                    )
                    result.all_entries += 1
                    result.working_entries += shift is not None

            session.add(
                RosterImport(
                    site=site,
                    month=parsed.month,
                    source_path=str(parsed.source),
                    sheet_name=parsed.sheet_name,
                    employee_count=result.employees_total,
                    entry_count=result.all_entries,
                )
            )
        return result

    def imported_months(self, site: str | None = None) -> list[date]:
        with self.db.session() as session:
            return list(
                session.scalars(
                    select(RosterImport.month)
                    .where(RosterImport.site == (site or self.site()))
                    .distinct()
                    .order_by(RosterImport.month.desc())
                )
            )

    def last_import(self) -> RosterImport | None:
        with self.db.session() as session:
            return session.scalar(
                select(RosterImport)
                .where(RosterImport.site == self.site())
                .order_by(RosterImport.id.desc())
                .limit(1)
            )

    def working_days(self) -> list[date]:
        with self.db.session() as session:
            return list(
                session.scalars(
                    select(RosterEntry.work_date)
                    .join(Employee, Employee.id == RosterEntry.employee_id)
                    .where(RosterEntry.is_working.is_(True), Employee.site == self.site())
                    .group_by(RosterEntry.work_date)
                    .having(func.count() > 0)
                    .order_by(RosterEntry.work_date)
                )
            )
