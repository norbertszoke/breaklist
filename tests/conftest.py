from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from breaklist.devtools.sample_roster import build_sample_roster
from breaklist.services.container import Services, build_services


@pytest.fixture
def services(tmp_path: Path) -> Services:
    """A fresh, migrated database for every test (in a temporary folder)."""
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    svc = build_services(url)
    yield svc
    svc.db.dispose()


@pytest.fixture
def sample_month() -> date:
    return date(2026, 8, 1)


@pytest.fixture
def sample_roster(tmp_path: Path, sample_month: date) -> Path:
    return build_sample_roster(tmp_path / "roster.xlsm", month=sample_month, employees=30)
