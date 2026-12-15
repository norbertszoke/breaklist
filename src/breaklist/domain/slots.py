"""15-minute time slots."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from breaklist.domain.shifts import SLOT, Shift

DEFAULT_DAY_START = time(7, 0)
DEFAULT_DAY_END = time(23, 0)


def floor_to_slot(moment: datetime) -> datetime:
    minute = moment.minute - moment.minute % 15
    return moment.replace(minute=minute, second=0, microsecond=0)


def slot_range(start: datetime, end: datetime) -> list[datetime]:
    """Slots from ``start`` to ``end``, both ends included."""
    start = floor_to_slot(start)
    end = floor_to_slot(end)
    slots: list[datetime] = []
    current = start
    while current <= end:
        slots.append(current)
        current += SLOT
    return slots


def slots_for_shifts(day: date, shifts: Iterable[Shift]) -> list[datetime]:
    """The day's grid: from the first green marker to the last orange marker."""
    shifts = list(shifts)
    if not shifts:
        return slot_range(
            datetime.combine(day, DEFAULT_DAY_START), datetime.combine(day, DEFAULT_DAY_END)
        )
    start = min(s.start_marker(day) for s in shifts)
    end = max(s.end_marker(day) for s in shifts)
    return slot_range(start, end)


def slot_label(slot: datetime) -> str:
    return slot.strftime("%H:%M")


def is_full_hour(slot: datetime) -> bool:
    return slot.minute == 0


def slot_index(slots: list[datetime], moment: datetime) -> int | None:
    try:
        return slots.index(moment)
    except ValueError:
        return None


def add_slots(moment: datetime, count: int) -> datetime:
    return moment + timedelta(minutes=15 * count)
