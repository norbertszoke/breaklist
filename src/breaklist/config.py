"""Paths and basic settings.

Database location:

* the ``BREAKLIST_DATA_DIR`` environment variable, if set
* during development the project's ``data/`` folder (open it with VS Code SQLite Viewer)
* for the built .exe ``%LOCALAPPDATA%\\BreakList``
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Break List"
DB_FILENAME = "breaklist.db"

PACKAGE_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = PACKAGE_DIR / "db" / "migrations"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    # src/breaklist/config.py → project root
    return PACKAGE_DIR.parent.parent


def data_dir() -> Path:
    override = os.environ.get("BREAKLIST_DATA_DIR")
    if override:
        path = Path(override)
    elif is_frozen():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        path = Path(base) / "BreakList"
    else:
        path = project_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / DB_FILENAME


def database_url(path: Path | None = None) -> str:
    return f"sqlite:///{(path or database_path()).as_posix()}"
