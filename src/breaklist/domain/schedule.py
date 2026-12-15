"""When the automatic daily roster refresh is due – pure logic."""

from __future__ import annotations

from datetime import date, datetime


def daily_refresh_due(now: datetime, last_done: date | None, *, enabled: bool = True) -> bool:
    """Once per calendar day: due as soon as the date changed since the last refresh
    (i.e. right after midnight while the app is open, or at the first start of the day)."""
    if not enabled:
        return False
    return last_done is None or now.date() > last_done
