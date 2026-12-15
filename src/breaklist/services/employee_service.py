"""Employees (VIP list, Texas flag, search)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import or_, select

from breaklist.db.models import SITE_LIMASSOL, Employee
from breaklist.db.session import Database


@dataclass(frozen=True, slots=True)
class EmployeeDTO:
    id: int
    staff_no: str
    full_name: str  # shown name (a hand-edited name wins over the roster)
    role: str | None
    markers: str
    can_deal_texas: bool
    is_vip: bool
    active: bool

    @property
    def display_name(self) -> str:
        return f"{self.full_name} {self.staff_no}"


def to_dto(e: Employee) -> EmployeeDTO:
    return EmployeeDTO(
        id=e.id,
        staff_no=e.staff_no,
        full_name=e.shown_name,
        role=e.role,
        markers=e.markers,
        can_deal_texas=e.can_deal_texas,
        is_vip=e.is_vip,
        active=e.active,
    )


class EmployeeService:
    def __init__(self, db: Database, site: Callable[[], str] = lambda: SITE_LIMASSOL) -> None:
        self.db = db
        self.site = site

    def list_employees(
        self, search: str = "", *, only_vip: bool = False, only_texas: bool = False
    ) -> list[EmployeeDTO]:
        stmt = select(Employee).where(Employee.site == self.site()).order_by(Employee.full_name)
        if search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Employee.full_name.ilike(pattern),
                    Employee.name_override.ilike(pattern),
                    Employee.staff_no.like(pattern),
                )
            )
        if only_vip:
            stmt = stmt.where(Employee.is_vip.is_(True))
        if only_texas:
            stmt = stmt.where(Employee.can_deal_texas.is_(True))
        with self.db.session() as session:
            return [to_dto(e) for e in session.scalars(stmt).all()]

    def find_by_staff_no(self, staff_no: str) -> EmployeeDTO | None:
        with self.db.session() as session:
            employee = session.scalar(
                select(Employee).where(Employee.staff_no == staff_no, Employee.site == self.site())
            )
            return to_dto(employee) if employee else None

    def set_vip(self, employee_id: int, value: bool) -> None:
        with self.db.session() as session:
            employee = session.get(Employee, employee_id)
            if employee is not None:
                employee.is_vip = value

    def set_texas(self, employee_id: int, value: bool) -> None:
        with self.db.session() as session:
            employee = session.get(Employee, employee_id)
            if employee is not None:
                employee.can_deal_texas = value

    def set_name_override(self, employee_id: int, name: str | None) -> None:
        """A hand-edited name (``None`` / empty / same as the roster → back to the roster)."""
        with self.db.session() as session:
            employee = session.get(Employee, employee_id)
            if employee is None:
                return
            name = " ".join((name or "").split())
            employee.name_override = name if name and name != employee.full_name else None

    def set_role(self, employee_id: int, role: str | None) -> None:
        with self.db.session() as session:
            employee = session.get(Employee, employee_id)
            if employee is not None:
                employee.role = role.strip().upper() if role and role.strip() else None
