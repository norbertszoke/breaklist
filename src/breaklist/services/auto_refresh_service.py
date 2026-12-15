"""Automatic daily roster refresh: re-import the saved roster sources once a day.

While the app is open, the shell asks ``run_if_due`` every minute; right after midnight (or at
the first start of a day) it re-imports

* Limassol: the last imported roster file (``last_roster_path``),
* Nicosia: the Access database (``nicosia_db_path``, table ``nicosia_table``).

A re-import keeps everything entered by hand (assignments, edits, added people, hidden rows).
The manual import on the Roster page keeps working as before.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from breaklist.db.models import SITE_LIMASSOL, SITE_NICOSIA
from breaklist.domain.schedule import daily_refresh_due
from breaklist.services.roster_service import RosterService
from breaklist.services.settings_service import SettingsService

log = logging.getLogger(__name__)


@dataclass(slots=True)
class RefreshReport:
    day: date
    imported: list[str] = field(default_factory=list)  # e.g. "Limassol: August 2026"
    problems: list[str] = field(default_factory=list)

    @property
    def message(self) -> str:
        parts = []
        if self.imported:
            parts.append("Roster refreshed – " + ", ".join(self.imported))
        if self.problems:
            parts.append("Not refreshed – " + "; ".join(self.problems))
        return " · ".join(parts) or "Nothing to refresh (no roster file chosen yet)."


class AutoRefreshService:
    def __init__(self, settings: SettingsService, roster: RosterService) -> None:
        self.settings = settings
        self.roster = roster

    def is_due(self, now: datetime | None = None) -> bool:
        s = self.settings.load()
        return daily_refresh_due(
            now or datetime.now(), s.last_auto_refresh, enabled=s.auto_refresh_daily
        )

    def run_if_due(self, now: datetime | None = None) -> RefreshReport | None:
        now = now or datetime.now()
        if not self.is_due(now):
            return None
        return self.run(now)

    def _import_limassol(self, path: str, sheet: str | None):
        """The remembered tab; if it is gone (renamed in the new file), found automatically."""
        from breaklist.importers.roster_xlsm import RosterFormatError

        try:
            return self.roster.import_file(path, site=SITE_LIMASSOL, sheet=sheet)
        except RosterFormatError:
            if not sheet:
                raise
            return self.roster.import_file(path, site=SITE_LIMASSOL)

    def run(self, now: datetime | None = None) -> RefreshReport:
        """Re-import every saved source now (also marks today as done)."""
        now = now or datetime.now()
        s = self.settings.load()
        report = RefreshReport(day=now.date())

        if s.last_roster_path:
            if Path(s.last_roster_path).exists():
                try:
                    result = self._import_limassol(s.last_roster_path, s.roster_sheet)
                    report.imported.append(f"Limassol: {result.month_label}")
                except Exception as exc:
                    log.warning("Automatic Limassol refresh failed", exc_info=True)
                    report.problems.append(f"Limassol: {exc}")
            else:
                report.problems.append("Limassol: the roster file is not available")

        if s.nicosia_db_path:
            if Path(s.nicosia_db_path).exists():
                try:
                    results = self.roster.import_access(
                        s.nicosia_db_path,
                        s.nicosia_table,
                        month_hint=now.date().replace(day=1),
                        site=SITE_NICOSIA,
                    )
                    months = ", ".join(r.month_label for r in results) or "no rows"
                    report.imported.append(f"Nicosia: {months}")
                except Exception as exc:
                    log.warning("Automatic Nicosia refresh failed", exc_info=True)
                    report.problems.append(f"Nicosia: {exc}")
            else:
                report.problems.append("Nicosia: the database is not available")

        # Marked as done even after a problem, so a missing file does not retry every minute.
        self.settings.update(last_auto_refresh=now.date())
        log.info(report.message)
        return report
