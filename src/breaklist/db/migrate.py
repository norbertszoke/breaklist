"""Running Alembic migrations from code (automatically at startup)."""

from __future__ import annotations

from alembic import command
from alembic.config import Config

from breaklist.config import MIGRATIONS_DIR


def alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", url)
    # When called from code, do not override the application's logging setup.
    cfg.attributes["configure_logger"] = False
    return cfg


def upgrade_to_head(url: str) -> None:
    command.upgrade(alembic_config(url), "head")
