"""Stations and categories (CRUD + colors)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from breaklist.db.models import SITE_LIMASSOL, Assignment, Station, StationCategory
from breaklist.db.session import Database
from breaklist.domain.stations import category_prefix, resolve_station_color
from breaklist.schemas import StationInput, validate_hex

# Stations seen in the existing break list files – seeded on first start.
DEFAULT_STATIONS = (
    "AR11", "AR12", "AR19",
    "BD32", "BD37", "BD39", "BD339", "BD346", "BD347",
    "BJ32", "BJ213",
    "HD10",
    "IN1", "IN5", "IN9", "IN10", "IN20", "IN33",
    "MP35",
    "PIT",
    "RP33",
    "SRX140", "SRX290",
    "UT6", "UT34", "UT110",
)  # fmt: skip

COLOR_SOURCE_OWN = "own"
COLOR_SOURCE_CATEGORY = "category"
COLOR_SOURCE_NONE = "none"


class StationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class StationDTO:
    id: int
    code: str
    category: str | None
    own_color: str | None
    category_color: str | None
    active: bool
    usage_count: int = 0

    @property
    def effective_color(self) -> str | None:
        return resolve_station_color(self.own_color, self.category_color)

    @property
    def color_source(self) -> str:
        if self.own_color:
            return COLOR_SOURCE_OWN
        if self.category_color:
            return COLOR_SOURCE_CATEGORY
        return COLOR_SOURCE_NONE


@dataclass(frozen=True, slots=True)
class CategoryDTO:
    id: int
    prefix: str
    color: str | None
    station_count: int


def _natural_key(code: str) -> tuple[str, int, str]:
    prefix = category_prefix(code)
    rest = code[len(prefix) :]
    number = int(rest) if rest.isdigit() else -1
    return (prefix, number, rest)


class StationService:
    def __init__(self, db: Database, site: Callable[[], str] = lambda: SITE_LIMASSOL) -> None:
        self.db = db
        self.site = site  # the casino currently shown

    # ------------------------------------------------------------ queries
    def list_stations(self, *, only_active: bool = False) -> list[StationDTO]:
        with self.db.session() as session:
            usage = dict(
                session.execute(
                    select(Assignment.station_id, func.count()).group_by(Assignment.station_id)
                ).all()
            )
            stmt = (
                select(Station)
                .options(selectinload(Station.category))
                .where(Station.site == self.site())
            )
            if only_active:
                stmt = stmt.where(Station.active.is_(True))
            stations = session.scalars(stmt).all()
            result = [
                StationDTO(
                    id=s.id,
                    code=s.code,
                    category=s.category.prefix if s.category else None,
                    own_color=s.color,
                    category_color=s.category.color if s.category else None,
                    active=s.active,
                    usage_count=usage.get(s.id, 0),
                )
                for s in stations
            ]
        return sorted(result, key=lambda s: _natural_key(s.code))

    def list_categories(self) -> list[CategoryDTO]:
        with self.db.session() as session:
            rows = session.execute(
                select(StationCategory, func.count(Station.id))
                .outerjoin(Station, Station.category_id == StationCategory.id)
                .where(StationCategory.site == self.site())
                .group_by(StationCategory.id)
                .order_by(StationCategory.prefix)
            ).all()
            return [
                CategoryDTO(id=c.id, prefix=c.prefix, color=c.color, station_count=n)
                for c, n in rows
            ]

    def color_map(self) -> dict[str, str | None]:
        """Station code → effective color (own > category > none)."""
        return {s.code: s.effective_color for s in self.list_stations()}

    # ------------------------------------------------------------ stations
    def add_station(self, data: StationInput) -> StationDTO:
        with self.db.session() as session:
            if session.scalar(
                select(Station).where(Station.code == data.code, Station.site == self.site())
            ):
                raise StationError(f"Station {data.code} already exists.")
            category = self._ensure_category(session, data.category or category_prefix(data.code))
            station = Station(
                site=self.site(),
                code=data.code,
                category=category,
                color=data.color,
                active=data.active,
            )
            session.add(station)
            session.flush()
            station_id = station.id
        return self._get(station_id)

    def update_station(self, station_id: int, data: StationInput) -> StationDTO:
        with self.db.session() as session:
            station = session.get(Station, station_id)
            if station is None:
                raise StationError("Station not found.")
            clash = session.scalar(
                select(Station).where(
                    Station.code == data.code,
                    Station.id != station_id,
                    Station.site == station.site,
                )
            )
            if clash:
                raise StationError(f"Code {data.code} is already in use.")
            station.code = data.code
            station.category = self._ensure_category(
                session, data.category or category_prefix(data.code)
            )
            station.color = data.color
            station.active = data.active
        return self._get(station_id)

    def set_active(self, station_id: int, active: bool) -> None:
        with self.db.session() as session:
            station = session.get(Station, station_id)
            if station is not None:
                station.active = active

    def delete_station(self, station_id: int) -> None:
        """Delete a station. The history is kept (the code is stored as a snapshot)."""
        with self.db.session() as session:
            station = session.get(Station, station_id)
            if station is not None:
                session.delete(station)

    def set_station_color(self, station_id: int, color: str | None) -> None:
        color = validate_hex(color)
        with self.db.session() as session:
            station = session.get(Station, station_id)
            if station is None:
                raise StationError("Station not found.")
            station.color = color

    # ------------------------------------------------------------ categories
    def set_category_color(self, prefix: str, color: str | None) -> None:
        color = validate_hex(color)
        with self.db.session() as session:
            category = self._ensure_category(session, prefix)
            category.color = color

    def delete_unused_categories(self) -> int:
        with self.db.session() as session:
            unused = session.scalars(
                select(StationCategory).where(
                    ~StationCategory.stations.any(), StationCategory.site == self.site()
                )
            ).all()
            for category in unused:
                session.delete(category)
            return len(unused)

    # ------------------------------------------------------------ seed
    def seed_defaults_if_empty(self) -> int:
        with self.db.session() as session:
            site = self.site()
            if session.scalar(select(func.count(Station.id)).where(Station.site == site)):
                return 0
            for code in DEFAULT_STATIONS:
                category = self._ensure_category(session, category_prefix(code))
                session.add(Station(site=site, code=code, category=category))
            return len(DEFAULT_STATIONS)

    # ------------------------------------------------------------ internal
    def _ensure_category(self, session: Session, prefix: str) -> StationCategory:
        prefix = "".join(prefix.split()).upper()
        site = self.site()
        category = session.scalar(
            select(StationCategory).where(
                StationCategory.prefix == prefix, StationCategory.site == site
            )
        )
        if category is None:
            category = StationCategory(site=site, prefix=prefix)
            session.add(category)
            session.flush()
        return category

    def _get(self, station_id: int) -> StationDTO:
        for station in self.list_stations():
            if station.id == station_id:
                return station
        raise StationError("Station not found.")
