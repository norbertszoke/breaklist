"""A clearly visible, smoothly draggable scrollbar for the cell-by-cell scrolling grid.

The whole track listens to the mouse (not only the thin thumb): press anywhere on the track
and drag. The position is taken from the pointer's absolute place on the track, so the thumb
follows the mouse exactly – no "lagging behind" and no need to grab it several times.
Arrow buttons at both ends step one row / column at a time.
"""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from breaklist.ui.grid.viewport import offset_for_thumb, thumb_metrics

THICKNESS = 16


class ScrollBar:
    def __init__(self, *, vertical: bool, on_change: Callable[[int], None]) -> None:
        self.vertical = vertical
        self.on_change = on_change
        self.total = 0
        self.visible = 0
        self.offset = 0
        self.track = 200.0
        self._grab = 0.0  # where inside the thumb the mouse grabbed it (px)

        self.thumb = ft.Container(
            bgcolor=ft.Colors.with_opacity(0.7, ft.Colors.PRIMARY),
            border_radius=ft.BorderRadius.all(7),
            left=3 if vertical else 0,
            top=0 if vertical else 3,
            width=THICKNESS - 6 if vertical else 60,
            height=60 if vertical else THICKNESS - 6,
        )
        self.stack = ft.Stack(controls=[self.thumb])
        detector = ft.GestureDetector(
            mouse_cursor=ft.MouseCursor.CLICK,
            drag_interval=10,
            on_tap_down=self._on_tap,
            content=ft.Container(
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                border_radius=ft.BorderRadius.all(8),
                content=self.stack,
            ),
        )
        detector.expand = True
        if vertical:
            detector.on_vertical_drag_start = self._on_drag_start
            detector.on_vertical_drag_update = self._on_drag
            self.back = self._arrow(ft.Icons.ARROW_DROP_UP, -1, "Scroll up")
            self.forward = self._arrow(ft.Icons.ARROW_DROP_DOWN, 1, "Scroll down")
            self.control = ft.Column(
                width=THICKNESS,
                spacing=0,
                controls=[self.back, detector, self.forward],
            )
        else:
            detector.on_horizontal_drag_start = self._on_drag_start
            detector.on_horizontal_drag_update = self._on_drag
            self.back = self._arrow(ft.Icons.ARROW_LEFT, -1, "Scroll left")
            self.forward = self._arrow(ft.Icons.ARROW_RIGHT, 1, "Scroll right")
            self.control = ft.Row(
                height=THICKNESS,
                expand=True,
                spacing=0,
                controls=[self.back, detector, self.forward],
            )

    def _arrow(self, icon: ft.IconData, direction: int, tooltip: str) -> ft.Container:
        return ft.Container(
            width=THICKNESS,
            height=THICKNESS,
            alignment=ft.Alignment.CENTER,
            border_radius=ft.BorderRadius.all(4),
            bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH,
            ink=True,
            tooltip=tooltip,
            on_click=lambda _: self.step(direction),
            content=ft.Icon(icon, size=THICKNESS, color=ft.Colors.PRIMARY),
        )

    def step(self, direction: int) -> None:
        """One row / column back (-1) or forward (+1)."""
        last = max(0, self.total - self.visible)
        offset = min(max(self.offset + direction, 0), last)
        if offset != self.offset:
            self.on_change(offset)

    # ---------------------------------------------------------------- state
    def configure(self, *, total: int, visible: int, offset: int, track: float) -> None:
        self.total, self.visible, self.offset = total, visible, offset
        self.track = max(track - 2 * THICKNESS, 1.0)  # minus the two arrow buttons
        length, position = thumb_metrics(total, visible, offset, self.track)
        self.thumb.visible = total > visible
        if self.vertical:
            self.thumb.height = length
            self.thumb.top = position
        else:
            self.thumb.width = length
            self.thumb.left = position

    def _pointer(self, e) -> float:
        position = e.local_position
        if position is None:
            return 0.0
        return float(position.y if self.vertical else position.x)

    def _thumb(self) -> tuple[float, float]:
        return thumb_metrics(self.total, self.visible, self.offset, self.track)

    def _jump_to(self, thumb_start: float) -> None:
        offset = offset_for_thumb(thumb_start, self.total, self.visible, self.track)
        if offset != self.offset:
            self.on_change(offset)

    # ---------------------------------------------------------------- events
    def _on_drag_start(self, e) -> None:
        if self.total <= self.visible:
            return
        pointer = self._pointer(e)
        length, position = self._thumb()
        if position <= pointer <= position + length:
            self._grab = pointer - position  # grabbed the thumb: keep that point under the mouse
        else:
            self._grab = length / 2  # pressed on the track: centre the thumb on the mouse
            self._jump_to(pointer - self._grab)

    def _on_drag(self, e) -> None:
        if self.total <= self.visible:
            return
        self._jump_to(self._pointer(e) - self._grab)

    def _on_tap(self, e) -> None:
        """A click on the track (not a drag) jumps there."""
        if self.total <= self.visible:
            return
        pointer = self._pointer(e)
        length, position = self._thumb()
        if not position <= pointer <= position + length:
            self._jump_to(pointer - length / 2)
