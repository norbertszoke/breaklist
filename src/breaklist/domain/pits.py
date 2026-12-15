"""Break list pits (lists) and which casino sees which – pure data and rules.

PIT 1 … PIT 9 can hold people. PIT 1 (dealers) and PIT 4 (supervisors) keep their titles; the
others are just "PIT n". Limassol works with every pit except PIT 6; Nicosia only with PIT 6.
"""

from __future__ import annotations

SITE_LIMASSOL = "LIMASSOL"  # same values as breaklist.db.models (domain must not import db)
SITE_NICOSIA = "NICOSIA"

LIST_PIT1 = "PIT1"
LIST_PIT4 = "PIT4"
LIST_PIT6 = "PIT6"
LISTS: tuple[str, ...] = tuple(f"PIT{n}" for n in range(1, 10))

_TITLES = {LIST_PIT1: "PIT 1 – Dealers", LIST_PIT4: "PIT 4 – Supervisors"}


def list_title(list_name: str) -> str:
    """ "PIT 1 – Dealers", "PIT 4 – Supervisors", otherwise "PIT n"."""
    if list_name in _TITLES:
        return _TITLES[list_name]
    return f"PIT {list_name.removeprefix('PIT')}"


def short_title(list_name: str) -> str:
    """ "PIT 1", "PIT 4", "PIT 6" …"""
    return f"PIT {list_name.removeprefix('PIT')}"


def visible_lists(site: str) -> tuple[str, ...]:
    """The pits of a casino: Nicosia = PIT 6 only, Limassol = all the others."""
    if site == SITE_NICOSIA:
        return (LIST_PIT6,)
    return tuple(name for name in LISTS if name != LIST_PIT6)


def default_pair(site: str) -> tuple[str, str]:
    """The two lists shown first (single view: the first one; split view: both)."""
    lists = visible_lists(site)
    if LIST_PIT1 in lists and LIST_PIT4 in lists:
        return LIST_PIT1, LIST_PIT4
    return lists[0], lists[-1]
