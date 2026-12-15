"""Row selection logic of the break list (pure Python, no Flet – unit tested).

Behaviour (no modifier key needed):

* click on a name        → adds it to the selection; clicking a selected name removes it
* drag over names        → adds the dragged range to the selection, keeping what was
                           selected before; a drag that starts on a selected name removes
                           the range instead
* clear()                → nothing selected (Esc, "Clear", right-click menu)
"""

from __future__ import annotations

from collections.abc import Sequence


class RowSelection:
    def __init__(self) -> None:
        self.selected: set[int] = set()
        self._drag_base: set[int] | None = None
        self._drag_start: int | None = None
        self._drag_remove = False

    # ---------------------------------------------------------------- queries
    def __contains__(self, key: int) -> bool:
        return key in self.selected

    def __len__(self) -> int:
        return len(self.selected)

    def ordered(self, order: Sequence[int]) -> list[int]:
        return [key for key in order if key in self.selected]

    # ---------------------------------------------------------------- clicks
    def click(self, key: int) -> None:
        """Toggle one row, keeping all the others."""
        self.selected ^= {key}

    def select_only(self, key: int) -> None:
        self.selected = {key}

    def select_all(self, order: Sequence[int]) -> None:
        self.selected = set(order)

    def clear(self) -> None:
        self.selected = set()

    def prune(self, valid: Sequence[int]) -> None:
        """Forget keys that are no longer on the list (e.g. after hiding)."""
        self.selected &= set(valid)

    # ---------------------------------------------------------------- dragging
    @property
    def dragging(self) -> bool:
        return self._drag_start is not None

    def start_drag(self, index: int, order: Sequence[int]) -> None:
        if not order:
            return
        index = max(0, min(index, len(order) - 1))
        self._drag_start = index
        self._drag_base = set(self.selected)
        self._drag_remove = order[index] in self.selected
        self.drag_to(index, order)

    def drag_to(self, index: int, order: Sequence[int]) -> None:
        if self._drag_start is None or self._drag_base is None or not order:
            return
        index = max(0, min(index, len(order) - 1))
        low, high = sorted((self._drag_start, index))
        span = set(order[low : high + 1])
        self.selected = self._drag_base - span if self._drag_remove else self._drag_base | span

    def end_drag(self) -> None:
        self._drag_start = None
        self._drag_base = None
        self._drag_remove = False
