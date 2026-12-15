"""Reusable UI building blocks."""

from __future__ import annotations

from collections.abc import Callable

import flet as ft

from breaklist.schemas import validate_hex
from breaklist.ui.theme import PRESET_COLORS


# ------------------------------------------------------------------ messages
def toast(page: ft.Page, message: str, *, error: bool = False) -> None:
    page.show_dialog(
        ft.SnackBar(
            content=ft.Text(message, color=ft.Colors.ON_ERROR if error else None),
            bgcolor=ft.Colors.ERROR if error else None,
            behavior=ft.SnackBarBehavior.FLOATING,
            show_close_icon=True,
            duration=4000 if error else 2500,
        )
    )


def confirm(
    page: ft.Page,
    title: str,
    message: str,
    on_confirm: Callable[[], None],
    *,
    confirm_text: str = "Yes",
    danger: bool = False,
) -> None:
    def _yes(_):
        page.pop_dialog()
        on_confirm()

    page.show_dialog(
        ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton(
                    confirm_text,
                    on_click=_yes,
                    style=ft.ButtonStyle(bgcolor=ft.Colors.ERROR) if danger else None,
                ),
            ],
        )
    )


# ------------------------------------------------------------------ layout
def page_header(title: str, subtitle: str = "", actions: list[ft.Control] | None = None) -> ft.Row:
    return ft.Row(
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=[
            ft.Column(
                spacing=2,
                controls=[
                    ft.Text(title, size=24, weight=ft.FontWeight.W_700),
                    *(
                        [ft.Text(subtitle, size=13, color=ft.Colors.ON_SURFACE_VARIANT)]
                        if subtitle
                        else []
                    ),
                ],
            ),
            ft.Row(controls=actions or [], spacing=8),
        ],
    )


def section(
    title: str,
    content: ft.Control,
    *,
    icon: ft.IconData | None = None,
    actions: list[ft.Control] | None = None,
    expand: bool | int | None = None,
) -> ft.Container:
    header_controls: list[ft.Control] = []
    if icon is not None:
        header_controls.append(ft.Icon(icon, size=20, color=ft.Colors.PRIMARY))
    header_controls.append(ft.Text(title, size=16, weight=ft.FontWeight.W_600, expand=True))
    header_controls.extend(actions or [])
    return ft.Container(
        expand=expand,
        padding=ft.Padding.all(16),
        border_radius=ft.BorderRadius.all(14),
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        content=ft.Column(
            spacing=12,
            expand=expand is not None and expand is not False,
            controls=[
                ft.Row(
                    controls=header_controls,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                content,
            ],
        ),
    )


def swatch(
    color: str | None, size: int = 22, *, on_click=None, selected: bool = False
) -> ft.Container:
    """A color chip; ``None`` shows a crossed-out "no color" icon."""
    return ft.Container(
        width=size,
        height=size,
        bgcolor=color,
        border_radius=ft.BorderRadius.all(size / 4),
        border=ft.Border.all(
            3 if selected else 1,
            ft.Colors.PRIMARY if selected else ft.Colors.OUTLINE,
        ),
        content=None
        if color
        else ft.Icon(ft.Icons.FORMAT_COLOR_RESET, size=size * 0.7, color=ft.Colors.OUTLINE),
        alignment=ft.Alignment.CENTER,
        on_click=on_click,
        tooltip=color or "no color",
    )


def empty_state(icon: ft.IconData, title: str, message: str) -> ft.Container:
    return ft.Container(
        expand=True,
        alignment=ft.Alignment.CENTER,
        content=ft.Column(
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            controls=[
                ft.Icon(icon, size=56, color=ft.Colors.OUTLINE),
                ft.Text(title, size=18, weight=ft.FontWeight.W_600),
                ft.Text(
                    message,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
        ),
    )


# ------------------------------------------------------------------ color picker
def open_color_dialog(
    page: ft.Page,
    title: str,
    initial: str | None,
    on_pick: Callable[[str | None], None],
    *,
    allow_none: bool = True,
    none_label: str = "No color (inherit)",
) -> None:
    """Palette + hex field. ``on_pick(None)`` means "remove the color"."""
    state = {"color": initial}
    preview = swatch(initial, 40)
    hex_field = ft.TextField(
        label="Hex code",
        value=initial or "",
        hint_text="#RRGGBB",
        width=160,
        dense=True,
    )
    grid = ft.Row(wrap=True, spacing=8, run_spacing=8, width=360)

    def render_grid() -> None:
        grid.controls = [
            swatch(c, 30, selected=c == state["color"], on_click=lambda _, c=c: choose(c))
            for c in PRESET_COLORS
        ]

    def choose(color: str | None) -> None:
        state["color"] = color
        hex_field.value = color or ""
        hex_field.error = None
        preview.bgcolor = color
        preview.content = (
            None
            if color
            else ft.Icon(ft.Icons.FORMAT_COLOR_RESET, size=28, color=ft.Colors.OUTLINE)
        )
        render_grid()
        page.update()

    def on_hex_change(e) -> None:
        try:
            color = validate_hex(e.control.value)
        except ValueError:
            hex_field.error = "Format: #RRGGBB"
            page.update()
            return
        choose(color)

    def save(_) -> None:
        try:
            color = validate_hex(hex_field.value)
        except ValueError:
            hex_field.error = "Format: #RRGGBB"
            page.update()
            return
        page.pop_dialog()
        on_pick(color)

    def clear(_) -> None:
        page.pop_dialog()
        on_pick(None)

    hex_field.on_submit = on_hex_change
    hex_field.on_blur = on_hex_change
    render_grid()

    actions: list[ft.Control] = []
    if allow_none:
        actions.append(ft.TextButton(none_label, icon=ft.Icons.FORMAT_COLOR_RESET, on_click=clear))
    actions += [
        ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
        ft.FilledButton("Save", icon=ft.Icons.CHECK, on_click=save),
    ]
    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column(
                tight=True,
                spacing=16,
                controls=[
                    grid,
                    ft.Row(
                        controls=[preview, hex_field],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ],
            ),
            actions=actions,
        )
    )
