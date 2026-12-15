"""The daily break list grid: building it, assigning, lists, hiding rows."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from breaklist.db.models import (
    MANUAL_STAFF_PREFIX,
    Assignment,
    Employee,
    ListMembership,
    RosterEntry,
    ShiftOverride,
    Station,
)
from breaklist.db.session import Database
from breaklist.domain.coloring import (
    CellStyle,
    ColorRules,
    compute_row_styles,
    has_double_break,
    text_color_for,
)
from breaklist.domain.names import hours_label
from breaklist.domain.pits import LIST_PIT6, visible_lists
from breaklist.domain.shifts import SLOT, normalize_code, parse_shift
from breaklist.domain.slots import floor_to_slot, slot_range, slots_for_shifts
from breaklist.domain.stations import BREAK_CODE, normalize_station_code
from breaklist.schemas import LIST_PIT1, LIST_PIT4, LISTS, AppSettings
from breaklist.services.settings_service import SettingsService
from breaklist.services.station_service import StationService

if TYPE_CHECKING:
    from breaklist.importers.roster_codes import RoccoCodes
    from breaklist.services.roster_code_service import RosterCodeService


@dataclass(slots=True)
class GridRow:
    employee_id: int
    full_name: str
    staff_no: str
    role: str | None
    shift_code: str
    list_name: str
    is_supervisor: bool
    can_deal_texas: bool
    shift_window: tuple[datetime, datetime] | None
    cells: list[CellStyle]
    double_break: bool
    name_bgcolor: str | None = None
    name_color: str | None = None
    hidden: bool = False
    is_manual: bool = False
    roster_name: str = ""  # the name as in the roster (full_name may be edited by hand)
    roster_shift: str | None = None  # the shift as in the roster (shift_code may be edited)
    rocco_code: str | None = None  # from the roster code file, shown after the name
    is_added: bool = False  # added by hand to this day's list (removable)
    hours_label: str = ""  # "10hr" / "8hr" / "32hr" … from the roster markers
    no_overtime: bool = False  # may no longer do overtime officially (## marker)

    @property
    def shown_staff_no(self) -> str:
        """Empty for someone added by hand whose staff ID is not known."""
        return "" if self.staff_no.startswith(MANUAL_STAFF_PREFIX) else self.staff_no

    @property
    def name_edited(self) -> bool:
        return bool(self.roster_name) and self.roster_name != self.full_name

    @property
    def shift_edited(self) -> bool:
        return not self.is_added and self.roster_shift != self.shift_code

    @property
    def display_name(self) -> str:
        """``NAME 1234567 10hr ( 6 6 7 7 3 7 )`` – the Rocco code spaced as in its file."""
        text = " ".join(p for p in (self.full_name, self.shown_staff_no, self.hours_label) if p)
        if not self.rocco_code:
            return text
        return f"{text} ( {' '.join(self.rocco_code)} )"

    def is_active_at(self, moment: datetime) -> bool:
        """Between shift start (inclusive) and shift end (exclusive) at ``moment``."""
        return self.shift_window is not None and (
            self.shift_window[0] <= moment < self.shift_window[1]
        )

    def lacks_double_break_at(self, moment: datetime) -> bool:
        """Already started the shift by ``moment`` and had no double break (two BRs in a row).
        People whose shift starts later are not counted – they cannot have had it yet."""
        if self.double_break or self.shift_window is None:
            return False
        return self.shift_window[0] <= moment

    def needs_double_break_attention(self, moment: datetime) -> bool:
        """No double break yet and already in the last hour of the shift."""
        if self.double_break or self.shift_window is None:
            return False
        start, end = self.shift_window
        return max(start, end - timedelta(hours=1)) <= moment < end

    @property
    def assigned_count(self) -> int:
        return sum(1 for c in self.cells if c.code and c.code != BREAK_CODE)

    @property
    def break_count(self) -> int:
        return sum(1 for c in self.cells if c.code == BREAK_CODE)


@dataclass(slots=True)
class DayGrid:
    work_date: date
    list_name: str
    slots: list[datetime]
    rows: list[GridRow]  # hidden rows included, flagged with ``hidden``
    list_counts: dict[str, int] = field(default_factory=dict)

    @property
    def visible_rows(self) -> list[GridRow]:
        return [r for r in self.rows if not r.hidden]

    @property
    def hidden_rows(self) -> list[GridRow]:
        return [r for r in self.rows if r.hidden]

    @property
    def is_empty(self) -> bool:
        return not self.rows


@dataclass(slots=True)
class DayShift:
    """The shift someone works on a day: the roster's, or the one edited by hand."""

    employee: Employee
    code: str
    start: datetime
    end: datetime
    roster_code: str | None
    added: bool = False


def _shown_staff(employee: Employee) -> str:
    return "" if employee.staff_no.startswith(MANUAL_STAFF_PREFIX) else employee.staff_no


@dataclass(slots=True)
class PersonSuggestion:
    """A known person offered while adding someone by hand."""

    name: str
    staff_no: str
    rocco_code: str | None
    employee_id: int | None  # None: only in the roster code file so far


@dataclass(slots=True)
class AddedPerson:
    employee_id: int
    name: str
    staff_no: str  # "" when not known
    rocco_code: str | None
    matched: str  # how the person was found: "employee", "roster code file" or "new"


@dataclass(slots=True)
class _Context:
    settings: AppSettings
    rules: ColorRules
    colors: dict[str, str | None]
    rocco: RoccoCodes | None = None

    def station_color(self, code: str) -> str | None:
        return self.colors.get(code)


class BreakListService:
    def __init__(
        self,
        db: Database,
        settings: SettingsService,
        stations: StationService,
        roster_codes: RosterCodeService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.stations = stations
        self.roster_codes = roster_codes

    # ------------------------------------------------------------ grid
    def build_day(self, day: date, list_name: str = LIST_PIT1) -> DayGrid:
        ctx = self._context()
        with self.db.session() as session:
            shifts = self._day_shifts(session, day)
            memberships = self._ensure_memberships(session, day, shifts, ctx.settings)

            counts = {name: 0 for name in LISTS}
            for shift in shifts:  # only this casino's people (memberships hold both)
                name = memberships[shift.employee.id].list_name
                counts[name] = counts.get(name, 0) + 1

            selected = [
                shift for shift in shifts if memberships[shift.employee.id].list_name == list_name
            ]
            assignments = self._assignments(session, day, [s.employee.id for s in selected])
            slots = self._slots(day, selected, assignments)

            selected.sort(
                key=lambda shift: (
                    shift.start,
                    memberships[shift.employee.id].sort_order,
                    shift.employee.shown_name,
                )
            )
            rows = [
                self._make_row(
                    shift,
                    memberships[shift.employee.id],
                    slots,
                    assignments.get(shift.employee.id, {}),
                    ctx,
                )
                for shift in selected
            ]
        return DayGrid(
            work_date=day, list_name=list_name, slots=slots, rows=rows, list_counts=counts
        )

    def build_row(self, day: date, employee_id: int, slots: list[datetime]) -> GridRow | None:
        """Recompute a single row (the UI refreshes this after an assignment)."""
        ctx = self._context()
        with self.db.session() as session:
            shifts = self._day_shifts(session, day, employee_id=employee_id)
            if not shifts:
                return None
            membership = self._membership(session, day, employee_id) or ListMembership(
                work_date=day, employee_id=employee_id, list_name=LIST_PIT1
            )
            assignments = self._assignments(session, day, [employee_id])
            return self._make_row(
                shifts[0], membership, slots, assignments.get(employee_id, {}), ctx
            )

    # ------------------------------------------------------------ editing a row
    def set_shift_override(self, day: date, employee_id: int, code: str | None) -> None:
        """Change someone's shift for one day by hand (``None`` → back to the roster)."""
        code = normalize_code(code)
        with self.db.session() as session:
            roster = session.scalar(
                select(RosterEntry.shift_code).where(
                    RosterEntry.employee_id == employee_id, RosterEntry.work_date == day
                )
            )
            override = session.scalar(
                select(ShiftOverride).where(
                    ShiftOverride.employee_id == employee_id, ShiftOverride.work_date == day
                )
            )
            if override is not None and override.added:
                if code is not None:  # an added person keeps the row; removed only by hand
                    override.shift_code = code
                return
            if code is None or code == roster:
                if override is not None:
                    session.delete(override)
                return
            if override is None:
                session.add(ShiftOverride(employee_id=employee_id, work_date=day, shift_code=code))
            else:
                override.shift_code = code

    # ------------------------------------------------------------ people added by hand
    def person_suggestions(self, text: str, limit: int = 12) -> list[PersonSuggestion]:
        """Known people matching what was typed so far (see ``name_match_rank``): the site's
        employees and the people of the roster code file, best matches first."""
        from breaklist.domain.names import name_match_rank, normalize_name

        if not text.strip():
            return []
        rocco = self.roster_codes.codes() if self.roster_codes is not None else None
        found: list[tuple[int, str, PersonSuggestion]] = []
        seen: set[str] = set()
        with self.db.session() as session:
            for employee in session.scalars(select(Employee).where(Employee.site == self._site())):
                staff = _shown_staff(employee)
                rank = name_match_rank(text, employee.shown_name, staff)
                if rank is None and employee.name_override:
                    rank = name_match_rank(text, employee.full_name, staff)
                seen.add(normalize_name(employee.full_name))
                if rank is None:
                    continue
                code = rocco.lookup(employee.staff_no, employee.full_name) if rocco else None
                suggestion = PersonSuggestion(employee.shown_name, staff, code, employee.id)
                found.append((rank, normalize_name(employee.shown_name), suggestion))
        if rocco is not None:
            for key, (name, staff_no, code) in rocco.people.items():
                if key in seen:
                    continue
                rank = name_match_rank(text, name, staff_no)
                if rank is not None:
                    found.append((rank, key, PersonSuggestion(name, staff_no, code, None)))
        found.sort(key=lambda item: (item[0], item[1]))
        return [suggestion for _, _, suggestion in found[:limit]]

    def add_person(
        self,
        day: date,
        name: str,
        shift_code: str,
        *,
        staff_no: str | None = None,
        list_name: str | None = None,
    ) -> AddedPerson:
        """Put someone on ``day``'s break list by hand (kept across roster re-imports).

        The person is looked up by staff ID, then by name among the site's employees, then in
        the roster code file (which gives the staff ID and the Rocco code); otherwise a new
        employee is created. Raises ``ValueError`` for a bad shift or someone already working.
        """
        from breaklist.importers.roster_codes import normalize_name, normalize_staff_no

        name = " ".join(name.split())
        code = normalize_code(shift_code)
        if not name:
            raise ValueError("Please give a name.")
        if not code or parse_shift(code) is None:
            raise ValueError(f"“{shift_code}” is not a shift (e.g. 7, 7.1, 15, TH19).")
        staff_no = normalize_staff_no(staff_no) if staff_no and staff_no.strip() else None
        site = self._site()
        rocco = self.roster_codes.codes() if self.roster_codes is not None else None
        settings = self.settings.load()

        with self.db.session() as session:
            employees = list(session.scalars(select(Employee).where(Employee.site == site)))
            employee: Employee | None = None
            matched = "employee"
            if staff_no:
                employee = next(
                    (e for e in employees if normalize_staff_no(e.staff_no) == staff_no), None
                )
            if employee is None:
                wanted = normalize_name(name)
                employee = next(
                    (
                        e
                        for e in employees
                        if wanted in (normalize_name(e.full_name), normalize_name(e.shown_name))
                    ),
                    None,
                )
            if employee is None and rocco is not None:
                found = rocco.find(name)
                if found is not None:
                    matched = "roster code file"
                    staff_no = staff_no or found[1] or None
                    if staff_no:
                        employee = next(
                            (e for e in employees if normalize_staff_no(e.staff_no) == staff_no),
                            None,
                        )
            if employee is None:
                matched = "new" if matched == "employee" else matched
                if not staff_no:
                    used = {e.staff_no for e in employees}
                    number = 1
                    while f"{MANUAL_STAFF_PREFIX}{number:04d}" in used:
                        number += 1
                    staff_no = f"{MANUAL_STAFF_PREFIX}{number:04d}"
                employee = Employee(site=site, staff_no=staff_no, full_name=name, markers="")
                session.add(employee)
                session.flush()

            current = self._day_shifts(session, day, employee_id=employee.id)
            if current:
                raise ValueError(
                    f"{employee.shown_name} is already on the break list of this day "
                    f"(shift {current[0].code}) – check “Hidden” or edit the shift instead."
                )
            override = session.scalar(
                select(ShiftOverride).where(
                    ShiftOverride.employee_id == employee.id, ShiftOverride.work_date == day
                )
            )
            if override is None:
                session.add(
                    ShiftOverride(
                        employee_id=employee.id, work_date=day, shift_code=code, added=True
                    )
                )
            else:  # e.g. a day off edited before
                override.shift_code, override.added = code, True
            target = list_name or self.default_list_for(employee.role, code, settings)
            if target not in visible_lists(settings.site):
                raise ValueError(f"Unknown list for this casino: {target}")
            membership = self._membership(session, day, employee.id)
            if membership is None:
                session.add(
                    ListMembership(
                        work_date=day, employee_id=employee.id, list_name=target, is_manual=True
                    )
                )
            else:
                membership.list_name, membership.is_manual, membership.hidden = target, True, False
            session.flush()
            shown_staff = _shown_staff(employee)
            return AddedPerson(
                employee_id=employee.id,
                name=employee.shown_name,
                staff_no=shown_staff,
                rocco_code=rocco.lookup(employee.staff_no, employee.full_name) if rocco else None,
                matched=matched,
            )

    def remove_added_person(self, day: date, employee_id: int) -> None:
        """Take a person added by hand off ``day``'s list, with that day's assignments.
        An employee created only for this (no roster data, no other day) is deleted too."""
        with self.db.session() as session:
            override = session.scalar(
                select(ShiftOverride).where(
                    ShiftOverride.employee_id == employee_id,
                    ShiftOverride.work_date == day,
                    ShiftOverride.added.is_(True),
                )
            )
            if override is None:
                raise ValueError("Only people added by hand can be removed from the list.")
            session.delete(override)
            session.execute(
                delete(Assignment).where(
                    Assignment.employee_id == employee_id, Assignment.work_date == day
                )
            )
            session.execute(
                delete(ListMembership).where(
                    ListMembership.employee_id == employee_id, ListMembership.work_date == day
                )
            )
            session.flush()
            employee = session.get(Employee, employee_id)
            used_elsewhere = any(
                session.scalar(select(model.id).where(model.employee_id == employee_id).limit(1))
                for model in (RosterEntry, ShiftOverride, Assignment, ListMembership)
            )
            if employee is not None and not used_elsewhere and not employee.is_vip:
                session.delete(employee)

    # ------------------------------------------------------------ assignments
    def set_assignment(self, day: date, employee_id: int, slot: datetime, code: str | None) -> None:
        """Write / clear an assignment (``code=None`` clears)."""
        slot = floor_to_slot(slot)
        with self.db.session() as session:
            existing = session.scalar(
                select(Assignment).where(
                    Assignment.employee_id == employee_id, Assignment.slot_start == slot
                )
            )
            if not code:
                if existing is not None:
                    session.delete(existing)
                return

            code = normalize_station_code(code)
            station = (
                None
                if code == BREAK_CODE
                else session.scalar(
                    select(Station).where(Station.code == code, Station.site == self._site())
                )
            )
            membership = self._membership(session, day, employee_id)
            if existing is None:
                existing = Assignment(work_date=day, employee_id=employee_id, slot_start=slot)
                session.add(existing)
            existing.station_code = code
            existing.station_id = station.id if station else None
            existing.is_break = code == BREAK_CODE
            existing.list_name = membership.list_name if membership else None

    def fill_range(
        self, day: date, employee_id: int, start: datetime, count: int, code: str | None
    ) -> None:
        """Fill several consecutive slots with the same code."""
        for i in range(count):
            self.set_assignment(day, employee_id, start + SLOT * i, code)

    def clear_day(self, day: date, employee_id: int) -> None:
        with self.db.session() as session:
            session.execute(
                delete(Assignment).where(
                    Assignment.work_date == day, Assignment.employee_id == employee_id
                )
            )

    # ------------------------------------------------------------ lists / hiding
    def move_employee(self, day: date, employee_id: int, list_name: str) -> None:
        self.move_employees(day, [employee_id], list_name)

    def move_employees(self, day: date, employee_ids: Iterable[int], list_name: str) -> None:
        """Move people to a list by hand (the automatic rule will not move them back)."""
        if list_name not in visible_lists(self.settings.load().site):
            raise ValueError(f"Unknown list for this casino: {list_name}")
        with self.db.session() as session:
            for employee_id in employee_ids:
                membership = self._membership(session, day, employee_id)
                if membership is None:
                    membership = ListMembership(work_date=day, employee_id=employee_id)
                    session.add(membership)
                membership.list_name = list_name
                membership.is_manual = True

    def reset_to_automatic(self, day: date, employee_ids: Iterable[int]) -> None:
        """Drop the manual list choice: the automatic rule decides again."""
        with self.db.session() as session:
            for employee_id in employee_ids:
                membership = self._membership(session, day, employee_id)
                if membership is not None:
                    membership.is_manual = False

    def set_hidden(self, day: date, employee_ids: Iterable[int], hidden: bool) -> None:
        with self.db.session() as session:
            for employee_id in employee_ids:
                membership = self._membership(session, day, employee_id)
                if membership is not None:
                    membership.hidden = hidden

    # ------------------------------------------------------------ monitor
    def _monitor_key(self, day: date, list_name: str) -> str:
        return f"{self._site()}|{day.isoformat()}|{list_name}"

    def record_monitor_send(self, day: date, list_name: str, when: datetime) -> datetime:
        """Remember when this day's list was last sent to the monitor."""
        sent = dict(self.settings.load().monitor_sent)
        sent[self._monitor_key(day, list_name)] = when.replace(microsecond=0).isoformat()
        self.settings.update(monitor_sent=sent)
        return when

    def last_monitor_send(self, day: date, list_name: str) -> datetime | None:
        value = self.settings.load().monitor_sent.get(self._monitor_key(day, list_name))
        return datetime.fromisoformat(value) if value else None

    def active_reference(self, day: date, list_name: str, now: datetime) -> datetime | None:
        """The moment "active" is counted at: the time of day of the last send to the
        monitor (on the viewed day); before any send, now – if the viewed day is today."""
        sent = self.last_monitor_send(day, list_name)
        if sent is not None:
            return datetime.combine(day, sent.time())
        return now if now.date() == day else None

    # ------------------------------------------------------------ navigation
    def days_with_data(self) -> list[date]:
        with self.db.session() as session:
            roster_days = set(
                session.scalars(
                    select(RosterEntry.work_date)
                    .join(Employee, Employee.id == RosterEntry.employee_id)
                    .where(RosterEntry.is_working.is_(True), Employee.site == self._site())
                    .distinct()
                )
            )
        return sorted(roster_days | set(self.days_with_assignments()))

    def days_with_assignments(self) -> list[date]:
        with self.db.session() as session:
            return sorted(
                set(
                    session.scalars(
                        select(Assignment.work_date)
                        .join(Employee, Employee.id == Assignment.employee_id)
                        .where(Employee.site == self._site())
                        .distinct()
                    )
                )
            )

    # ------------------------------------------------------------ internal
    def _site(self) -> str:
        return self.settings.load().site

    def _context(self) -> _Context:
        settings = self.settings.load()
        rocco = (
            self.roster_codes.codes()
            if self.roster_codes is not None and settings.show_rocco_codes
            else None
        )
        return _Context(
            settings=settings,
            rules=settings.color_rules(),
            colors=self.stations.color_map(),
            rocco=rocco,
        )

    @staticmethod
    def _membership(session: Session, day: date, employee_id: int) -> ListMembership | None:
        return session.scalar(
            select(ListMembership).where(
                ListMembership.work_date == day, ListMembership.employee_id == employee_id
            )
        )

    def _day_shifts(
        self, session: Session, day: date, *, employee_id: int | None = None
    ) -> list[DayShift]:
        """Everyone working on ``day`` at the current site (hand-edited shifts win)."""
        site = self._site()
        roster = (
            select(Employee, RosterEntry.shift_code)
            .join(RosterEntry, RosterEntry.employee_id == Employee.id)
            .where(RosterEntry.work_date == day, Employee.site == site)
        )
        overrides = (
            select(Employee, ShiftOverride.shift_code, ShiftOverride.added)
            .join(ShiftOverride, ShiftOverride.employee_id == Employee.id)
            .where(ShiftOverride.work_date == day, Employee.site == site)
        )
        if employee_id is not None:
            roster = roster.where(Employee.id == employee_id)
            overrides = overrides.where(Employee.id == employee_id)

        people: dict[int, Employee] = {}
        roster_codes: dict[int, str] = {}
        for employee, code in session.execute(roster).all():
            people[employee.id] = employee
            roster_codes[employee.id] = code
        edited: dict[int, str] = {}
        added: set[int] = set()
        for employee, code, is_added in session.execute(overrides).all():
            people[employee.id] = employee
            edited[employee.id] = code
            if is_added:
                added.add(employee.id)

        shifts: list[DayShift] = []
        for key, employee in people.items():
            code = edited.get(key, roster_codes.get(key))
            shift = parse_shift(code)
            if shift is None:
                continue  # not working that day
            shifts.append(
                DayShift(
                    employee=employee,
                    code=code,
                    start=shift.start_on(day),
                    end=shift.end_on(day),
                    roster_code=roster_codes.get(key),
                    added=key in added,
                )
            )
        return shifts

    @staticmethod
    def default_list_for(role: str | None, shift_code: str, settings: AppSettings) -> str:
        """Nicosia → PIT6. Limassol: dealers → PIT1; supervisors → PIT4, or PIT1 when the
        automatic move is on and their shift starts before the cutoff (default 15:00)."""
        if LIST_PIT1 not in visible_lists(settings.site):
            return LIST_PIT6
        if not settings.is_supervisor_role(role):
            return LIST_PIT1
        shift = parse_shift(shift_code)
        if (
            settings.auto_move_early_supervisors
            and shift is not None
            and shift.start_hour < settings.early_supervisor_cutoff_hour
        ):
            return LIST_PIT1
        return LIST_PIT4

    def _ensure_memberships(
        self,
        session: Session,
        day: date,
        shifts: list[DayShift],
        settings: AppSettings,
    ) -> dict[int, ListMembership]:
        """Create missing memberships and re-apply the automatic rule to non-manual ones."""
        allowed = visible_lists(settings.site)
        memberships = {
            m.employee_id: m
            for m in session.scalars(select(ListMembership).where(ListMembership.work_date == day))
        }
        for day_shift in shifts:
            employee = day_shift.employee
            automatic = self.default_list_for(employee.role, day_shift.code, settings)
            membership = memberships.get(employee.id)
            if membership is None:
                membership = ListMembership(
                    work_date=day, employee_id=employee.id, list_name=automatic
                )
                session.add(membership)
                memberships[employee.id] = membership
            elif membership.list_name not in allowed:
                # a pit this casino does not use (e.g. data from before PIT 6 / Nicosia)
                membership.list_name, membership.is_manual = automatic, False
            elif not membership.is_manual and membership.list_name != automatic:
                membership.list_name = automatic
        session.flush()
        return memberships

    @staticmethod
    def _assignments(
        session: Session, day: date, employee_ids: list[int]
    ) -> dict[int, dict[datetime, str]]:
        result: dict[int, dict[datetime, str]] = defaultdict(dict)
        if not employee_ids:
            return result
        for a in session.scalars(
            select(Assignment).where(
                Assignment.work_date == day, Assignment.employee_id.in_(employee_ids)
            )
        ):
            result[a.employee_id][a.slot_start] = a.station_code
        return result

    @staticmethod
    def _slots(
        day: date,
        selected: list[DayShift],
        assignments: dict[int, dict[datetime, str]],
    ) -> list[datetime]:
        shifts = [s for d in selected if (s := parse_shift(d.code)) is not None]
        slots = slots_for_shifts(day, shifts)
        assigned = [slot for per_employee in assignments.values() for slot in per_employee]
        if assigned:
            start = min(slots[0], min(assigned))
            end = max(slots[-1], max(assigned))
            if start != slots[0] or end != slots[-1]:
                slots = slot_range(start, end)
        return slots

    @staticmethod
    def _make_row(
        day_shift: DayShift,
        membership: ListMembership,
        slots: list[datetime],
        assignments: dict[datetime, str],
        ctx: _Context,
    ) -> GridRow:
        employee = day_shift.employee
        window = (day_shift.start, day_shift.end)
        is_supervisor = ctx.settings.is_supervisor_role(employee.role)
        if is_supervisor:
            name_bg = ctx.settings.color_supervisor
        elif ctx.settings.is_head_dealer_role(employee.role):
            name_bg = ctx.settings.color_head_dealer
        elif employee.can_deal_texas:
            name_bg = ctx.settings.color_texas
        else:
            name_bg = None
        return GridRow(
            employee_id=employee.id,
            full_name=employee.shown_name,
            staff_no=employee.staff_no,
            role=employee.role,
            shift_code=day_shift.code,
            list_name=membership.list_name,
            is_supervisor=is_supervisor,
            can_deal_texas=employee.can_deal_texas,
            shift_window=window,
            cells=compute_row_styles(slots, assignments, window, ctx.station_color, ctx.rules),
            double_break=has_double_break(slots, assignments),
            name_bgcolor=name_bg,
            name_color=text_color_for(name_bg),
            hidden=bool(membership.hidden),
            is_manual=bool(membership.is_manual),
            roster_name=employee.full_name,
            roster_shift=day_shift.roster_code,
            rocco_code=(
                ctx.rocco.lookup(employee.staff_no, employee.full_name) if ctx.rocco else None
            ),
            is_added=day_shift.added,
            hours_label=hours_label(
                employee.markers,
                ctx.settings.marker_labels,
                ctx.settings.default_hours_label,
            ),
            no_overtime=ctx.settings.is_no_overtime(employee.markers),
        )
