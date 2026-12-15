"""In-cell editing helpers of the break list (pure Python, no Flet – unit tested).

Typing into a cell works like Excel: click a cell once and type; while typing, the stations
matching the text so far are offered. Nothing forces you into that list: "AR19" + Enter saves
and moves one cell down. Only Arrow Down (while typing) walks into the list; Enter then takes
the highlighted station and moves one cell down. Arrow Up above the first suggestion leaves
the list again. Left / Right / Tab always save and move to the neighbouring cell.

The keys come from the window's key events (Flutter ``LogicalKeyboardKey.keyLabel``):
``"A"``, ``"7"``, ``"Numpad 7"``, ``"Arrow Down"``, ``"Enter"`` …
"""

from __future__ import annotations

from collections.abc import Sequence

# key label (Flet / Flutter LogicalKeyboardKey.keyLabel) → (row step, column step)
MOVE_KEYS: dict[str, tuple[int, int]] = {
    "Arrow Down": (1, 0),
    "Arrow Up": (-1, 0),
    "Arrow Right": (0, 1),
    "Arrow Left": (0, -1),
    "Enter": (1, 0),
    "Numpad Enter": (1, 0),
    "Tab": (0, 1),
}


def normalize_entry(text: str | None) -> str | None:
    """What gets stored for the typed text: upper case, no spaces; empty → clear the cell."""
    if text is None:
        return None
    value = "".join(text.split()).upper()
    return value or None


def suggest(text: str | None, codes: Sequence[str], limit: int = 8) -> list[str]:
    """Codes starting with the typed text first, then codes containing it.

    An empty text offers the first ``limit`` codes (in their original order).
    """
    needle = "".join((text or "").split()).upper()
    if not needle:
        return list(codes[:limit])
    starts = [c for c in codes if c.upper().startswith(needle)]
    contains = [c for c in codes if needle in c.upper() and c not in starts]
    return (starts + contains)[:limit]


def step(row: int, col: int, d_row: int, d_col: int, rows: int, cols: int) -> tuple[int, int]:
    """The neighbouring cell, clamped to the grid."""
    return (
        max(0, min(rows - 1, row + d_row)),
        max(0, min(cols - 1, col + d_col)),
    )


def key_char(key: str | None) -> str | None:
    """The character a key types into a cell, or ``None`` for non-typing keys."""
    if not key:
        return None
    if key.startswith("Numpad ") and len(key) == len("Numpad ") + 1:
        key = key[-1]
    if len(key) != 1:
        return None
    if key.isascii() and (key.isalnum() or key in "-_."):
        return key.upper()
    return None
