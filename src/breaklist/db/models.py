"""SQLAlchemy ORM models.

Tables:

* ``station_categories`` – station categories (BD, UT, IN …) and their color
* ``stations``           – assignable stations with an optional own color
* ``employees``          – staff: ID, name, role, Texas, VIP
* ``roster_imports``     – which roster file was imported and when
* ``roster_entries``     – who works on which day in which shift
* ``list_memberships``   – who is on which list (PIT1 / PIT4) on a given day
* ``assignments``        – HISTORY: who was where, on which day, in which 15-minute slot
* ``shift_overrides``    – shifts edited by hand on the break list (win over the roster)
* ``settings``           – key/value settings (JSON)

Every casino (site: ``LIMASSOL`` / ``NICOSIA``) has its own employees, stations and roster
imports; everything else hangs off an employee, so it is separated by site automatically.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SITE_LIMASSOL = "LIMASSOL"
SITE_NICOSIA = "NICOSIA"
SITES = (SITE_LIMASSOL, SITE_NICOSIA)


def _site_column() -> Mapped[str]:
    return mapped_column(String(20), default=SITE_LIMASSOL, server_default=SITE_LIMASSOL)


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class StationCategory(TimestampMixin, Base):
    __tablename__ = "station_categories"
    __table_args__ = (UniqueConstraint("site", "prefix"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site: Mapped[str] = _site_column()
    prefix: Mapped[str] = mapped_column(String(20))
    color: Mapped[str | None] = mapped_column(String(9))

    stations: Mapped[list[Station]] = relationship(back_populates="category")

    def __repr__(self) -> str:
        return f"<StationCategory {self.prefix} {self.color}>"


class Station(TimestampMixin, Base):
    __tablename__ = "stations"
    __table_args__ = (UniqueConstraint("site", "code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site: Mapped[str] = _site_column()
    code: Mapped[str] = mapped_column(String(20))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("station_categories.id", ondelete="SET NULL")
    )
    color: Mapped[str | None] = mapped_column(String(9))  # None → inherit from the category
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    category: Mapped[StationCategory | None] = relationship(back_populates="stations")

    def __repr__(self) -> str:
        return f"<Station {self.code}>"


# Staff number given to a person added by hand whose ID is not known (not shown in the UI).
MANUAL_STAFF_PREFIX = "ADD-"


class Employee(TimestampMixin, Base):
    __tablename__ = "employees"
    __table_args__ = (UniqueConstraint("site", "staff_no"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site: Mapped[str] = _site_column()
    staff_no: Mapped[str] = mapped_column(String(20))
    full_name: Mapped[str] = mapped_column(String(200))  # as in the roster
    # Name edited by hand on the break list; survives roster re-imports.
    name_override: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str | None] = mapped_column(String(20))  # EXP / SUP / HD / TH …
    markers: Mapped[str] = mapped_column(String(50), default="", server_default="")
    can_deal_texas: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    is_vip: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")

    @property
    def shown_name(self) -> str:
        return self.name_override or self.full_name

    @property
    def display_name(self) -> str:
        return f"{self.shown_name} {self.staff_no}"

    def __repr__(self) -> str:
        return f"<Employee {self.staff_no} {self.full_name}>"


class RosterImport(Base):
    __tablename__ = "roster_imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    site: Mapped[str] = _site_column()
    month: Mapped[date] = mapped_column(Date, index=True)  # first day of the month
    source_path: Mapped[str] = mapped_column(Text)
    sheet_name: Mapped[str] = mapped_column(String(100))
    employee_count: Mapped[int] = mapped_column(Integer)
    entry_count: Mapped[int] = mapped_column(Integer)
    imported_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RosterEntry(Base):
    __tablename__ = "roster_entries"
    __table_args__ = (UniqueConstraint("employee_id", "work_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    work_date: Mapped[date] = mapped_column(Date, index=True)
    shift_code: Mapped[str] = mapped_column(String(20))
    start_at: Mapped[datetime | None] = mapped_column(DateTime)
    end_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_working: Mapped[bool] = mapped_column(Boolean, default=False)

    employee: Mapped[Employee] = relationship()


class ListMembership(Base):
    __tablename__ = "list_memberships"
    __table_args__ = (UniqueConstraint("work_date", "employee_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    list_name: Mapped[str] = mapped_column(String(10))  # PIT1 / PIT4
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # True once someone moved the person by hand: the automatic rule leaves it alone.
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Hidden rows are not shown on the break list (can be restored any time).
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class Assignment(TimestampMixin, Base):
    """Historical assignment: used for stepping between days and for statistics."""

    __tablename__ = "assignments"
    __table_args__ = (
        UniqueConstraint("employee_id", "slot_start"),
        Index("ix_assignments_work_date_employee", "work_date", "employee_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    work_date: Mapped[date] = mapped_column(Date)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    slot_start: Mapped[datetime] = mapped_column(DateTime)
    # The code is also stored as a snapshot, so the history survives renaming or
    # deleting the station.
    station_code: Mapped[str] = mapped_column(String(20))
    station_id: Mapped[int | None] = mapped_column(ForeignKey("stations.id", ondelete="SET NULL"))
    is_break: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    list_name: Mapped[str | None] = mapped_column(String(10))


class ShiftOverride(TimestampMixin, Base):
    """A shift edited by hand on the break list for one day (wins over the roster)."""

    __tablename__ = "shift_overrides"
    __table_args__ = (UniqueConstraint("employee_id", "work_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    work_date: Mapped[date] = mapped_column(Date, index=True)
    shift_code: Mapped[str] = mapped_column(String(20))
    # Person added by hand to that day's break list (not on the roster that day).
    # Survives roster re-imports; removed only by hand.
    added: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
