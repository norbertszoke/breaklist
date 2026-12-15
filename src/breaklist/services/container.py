"""Application wiring: database + migrations + services in one place."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from breaklist.config import database_url
from breaklist.db.migrate import upgrade_to_head
from breaklist.db.session import Database
from breaklist.services.auth_service import AuthService
from breaklist.services.auto_refresh_service import AutoRefreshService
from breaklist.services.breaklist_service import BreakListService
from breaklist.services.employee_service import EmployeeService
from breaklist.services.report_service import ReportService
from breaklist.services.roster_code_service import RosterCodeService
from breaklist.services.roster_service import RosterService
from breaklist.services.settings_service import SettingsService
from breaklist.services.station_service import StationService

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Services:
    db: Database
    settings: SettingsService
    stations: StationService
    employees: EmployeeService
    roster: RosterService
    breaklist: BreakListService
    roster_codes: RosterCodeService
    auto_refresh: AutoRefreshService
    auth: AuthService
    reports: ReportService

    def switch_site(self, site: str) -> None:
        """Show another casino; its default stations are created on first use."""
        self.settings.update(site=site)
        self.stations.seed_defaults_if_empty()


def build_services(url: str | None = None, *, migrate: bool = True, seed: bool = True) -> Services:
    url = url or database_url()
    if migrate:
        upgrade_to_head(url)
    db = Database(url)
    settings = SettingsService(db)

    def site() -> str:  # the casino currently shown (switchable in the app)
        return settings.load().site

    stations = StationService(db, site)
    roster_codes = RosterCodeService(settings)
    roster = RosterService(db, site=site)
    breaklist = BreakListService(db, settings, stations, roster_codes)
    services = Services(
        db=db,
        settings=settings,
        stations=stations,
        employees=EmployeeService(db, site),
        roster=roster,
        breaklist=breaklist,
        roster_codes=roster_codes,
        auto_refresh=AutoRefreshService(settings, roster),
        auth=AuthService(),
        reports=ReportService(breaklist, settings),
    )
    if seed:
        added = stations.seed_defaults_if_empty()
        if added:
            log.info("Default stations added: %s", added)
    return services
