"""Rocco codes from the roster code file, re-read whenever the file changes."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from breaklist.importers.roster_codes import RoccoCodes, read_rocco_codes
from breaklist.services.settings_service import SettingsService

log = logging.getLogger(__name__)


@dataclass(slots=True)
class RoccoStatus:
    path: str | None
    people: int
    error: str | None = None


class RosterCodeService:
    def __init__(self, settings: SettingsService) -> None:
        self.settings = settings
        self._key: tuple[str, float, int] | None = None
        self._codes = RoccoCodes()
        self._error: str | None = None

    def codes(self) -> RoccoCodes:
        """The codes of the current file; empty when no file is set or it cannot be read.

        Only a ``stat`` per call: the file is parsed again only when its path, modification
        time or size changed (it gets overwritten from time to time).
        """
        path = self.settings.load().roster_code_path
        if not path:
            self._key, self._codes, self._error = None, RoccoCodes(), None
            return self._codes
        try:
            stat = Path(path).stat()
        except OSError:
            self._key, self._codes = None, RoccoCodes()
            self._error = "The roster code file is not available at this path."
            return self._codes
        key = (path, stat.st_mtime, stat.st_size)
        if key != self._key:
            try:
                self._codes = read_rocco_codes(path)
                self._error = None
            except Exception as exc:  # a half-written file, a locked file, a wrong format …
                log.warning("Cannot read the roster code file %s: %s", path, exc)
                self._codes = RoccoCodes()
                self._error = f"Cannot be read: {exc}"
            self._key = key
        return self._codes

    def status(self) -> RoccoStatus:
        codes = self.codes()
        return RoccoStatus(
            path=self.settings.load().roster_code_path, people=len(codes), error=self._error
        )
