"""Loading/saving settings from the ``settings`` table."""

from __future__ import annotations

from breaklist.db.models import Setting
from breaklist.db.session import Database
from breaklist.schemas import AppSettings

APP_SETTINGS_KEY = "app_settings"


class SettingsService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._cache: AppSettings | None = None

    def load(self) -> AppSettings:
        if self._cache is not None:
            return self._cache
        with self.db.session() as session:
            row = session.get(Setting, APP_SETTINGS_KEY)
            settings = (
                AppSettings.model_validate_json(row.value) if row is not None else AppSettings()
            )
        self._cache = settings
        return settings

    def save(self, settings: AppSettings) -> AppSettings:
        settings = AppSettings.model_validate(settings.model_dump())
        with self.db.session() as session:
            row = session.get(Setting, APP_SETTINGS_KEY)
            payload = settings.model_dump_json()
            if row is None:
                session.add(Setting(key=APP_SETTINGS_KEY, value=payload))
            else:
                row.value = payload
        self._cache = settings
        return settings

    def update(self, **changes) -> AppSettings:
        current = self.load()
        return self.save(current.model_copy(update=changes))
