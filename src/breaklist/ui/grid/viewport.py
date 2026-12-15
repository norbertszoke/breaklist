"""Scroll math of the frozen-pane grid (pure Python, no Flet – unit tested).

The grid scrolls cell by cell like Excel: the window shows ``visible_rows`` rows starting at
``row_offset`` and ``visible_cols`` time slots starting at ``col_offset``. The name / shift
columns and the time header are never scrolled, so they always line up.
"""

from __future__ import annotations

from dataclasses import dataclass

MIN_THUMB = 28.0


@dataclass(slots=True)
class Viewport:
    total_rows: int = 0
    total_cols: int = 0
    visible_rows: int = 20
    visible_cols: int = 20
    row_offset: int = 0
    col_offset: int = 0

    @property
    def max_row_offset(self) -> int:
        return max(0, self.total_rows - self.visible_rows)

    @property
    def max_col_offset(self) -> int:
        return max(0, self.total_cols - self.visible_cols)

    def clamp(self) -> None:
        self.row_offset = max(0, min(self.row_offset, self.max_row_offset))
        self.col_offset = max(0, min(self.col_offset, self.max_col_offset))

    def set_rows(self, offset: int) -> bool:
        before = self.row_offset
        self.row_offset = offset
        self.clamp()
        return self.row_offset != before

    def set_cols(self, offset: int) -> bool:
        before = self.col_offset
        self.col_offset = offset
        self.clamp()
        return self.col_offset != before

    def scroll(self, rows: int = 0, cols: int = 0) -> bool:
        changed_rows = self.set_rows(self.row_offset + rows) if rows else False
        changed_cols = self.set_cols(self.col_offset + cols) if cols else False
        return changed_rows or changed_cols

    def resize(self, width: float, height: float, *, row_h: float, col_w: float) -> bool:
        rows = max(1, int(height // row_h))
        cols = max(1, int(width // col_w))
        changed = (rows, cols) != (self.visible_rows, self.visible_cols)
        self.visible_rows, self.visible_cols = rows, cols
        self.clamp()
        return changed

    def ensure_col_visible(self, col: int) -> None:
        if col < self.col_offset:
            self.set_cols(col)
        elif col >= self.col_offset + self.visible_cols:
            self.set_cols(col - self.visible_cols + 1)


class StepAccumulator:
    """Turns pixel deltas (mouse drag, wheel) into whole-cell steps, keeping the remainder."""

    def __init__(self, step: float) -> None:
        self.step = step
        self._acc = 0.0

    def feed(self, pixels: float) -> int:
        self._acc += pixels
        steps = int(self._acc / self.step)  # truncates towards zero
        self._acc -= steps * self.step
        return steps

    def reset(self) -> None:
        self._acc = 0.0


def thumb_metrics(total: int, visible: int, offset: int, track: float) -> tuple[float, float]:
    """(thumb length, thumb position) in pixels for a scrollbar track."""
    if total <= visible or track <= 0:
        return track, 0.0
    length = max(MIN_THUMB, track * visible / total)
    length = min(length, track)
    free = track - length
    position = free * offset / (total - visible) if total > visible else 0.0
    return length, position


def offset_for_thumb(position: float, total: int, visible: int, track: float) -> int:
    """Inverse of :func:`thumb_metrics`: thumb position (px) → first visible index."""
    if total <= visible or track <= 0:
        return 0
    length, _ = thumb_metrics(total, visible, 0, track)
    free = track - length
    if free <= 0:
        return 0
    ratio = max(0.0, min(1.0, position / free))
    return round(ratio * (total - visible))
