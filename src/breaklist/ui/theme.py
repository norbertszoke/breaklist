"""Look and feel: color scheme and the preset palette."""

from __future__ import annotations

import flet as ft

SEED_COLOR = "#0E6B5C"  # deep emerald – casino table feel
ACCENT_GOLD = "#C9A227"

# Preset shades offered by the color picker.
PRESET_COLORS = (
    "#EF5350", "#E53935", "#C62828", "#F48FB1", "#EC407A", "#AB47BC",
    "#7E57C2", "#5C6BC0", "#42A5F5", "#1E88E5", "#64B5F6", "#29B6F6",
    "#26C6DA", "#26A69A", "#00897B", "#66BB6A", "#43A047", "#A5D6A7",
    "#D4E157", "#FFEE58", "#FFE45C", "#FFCA28", "#FFA726", "#FB8C00",
    "#FF7043", "#F4511E", "#8D6E63", "#6D4C41", "#BDBDBD", "#78909C",
)  # fmt: skip


def build_theme(dark: bool = False) -> ft.Theme:
    return ft.Theme(
        color_scheme_seed=SEED_COLOR,
        use_material3=True,
        visual_density=ft.VisualDensity.COMPACT,
    )


def apply_theme(page: ft.Page, mode: str) -> None:
    page.theme = build_theme()
    page.dark_theme = build_theme(dark=True)
    page.theme_mode = {
        "light": ft.ThemeMode.LIGHT,
        "dark": ft.ThemeMode.DARK,
    }.get(mode, ft.ThemeMode.SYSTEM)
