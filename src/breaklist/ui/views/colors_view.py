"""Color manager: category colors, per-station colors, system colors."""

from __future__ import annotations

import flet as ft

from breaklist.services.station_service import StationDTO
from breaklist.ui.views.base import View
from breaklist.ui.widgets import open_color_dialog, page_header, section, swatch

SYSTEM_COLORS = (
    ("color_orange", "Long block (orange)"),
    ("color_brown", "Very long block (brown)"),
    ("color_break", "BR – break"),
    ("color_double_break", "Double break (shift cell)"),
    ("color_start_marker", "Shift start marker"),
    ("color_end_marker", "Shift end marker"),
    ("color_supervisor", "Supervisor name background"),
    ("color_texas", "Texas dealer name background"),
    ("color_head_dealer", "HD name background"),
    ("color_vip_text", "VIP text color (employee list)"),
)


class ColorsView(View):
    title = "Colors"

    def build(self) -> ft.Control:
        self.categories = ft.Column(spacing=4, scroll=ft.ScrollMode.AUTO, expand=True)
        self.station_dropdown = ft.Dropdown(
            label="Station",
            width=220,
            enable_filter=True,
            editable=True,
            on_select=self._on_station_select,
        )
        self.station_info = ft.Column(spacing=10)
        self.overrides = ft.Column(spacing=4)
        self.system = ft.Column(spacing=4)
        self.stations: dict[str, StationDTO] = {}

        category_card = section(
            "Category colors",
            ft.Column(
                expand=True,
                spacing=8,
                controls=[
                    ft.Text(
                        "A category color applies to every station without its own color "
                        "(e.g. every BD…).",
                        size=13,
                    ),
                    self.categories,
                ],
            ),
            icon=ft.Icons.PALETTE,
            expand=True,
        )
        station_card = section(
            "Station color",
            ft.Column(
                spacing=12,
                scroll=ft.ScrollMode.AUTO,
                expand=True,
                controls=[
                    ft.Text(
                        'Overrides the category color. "No color" makes it inherit the '
                        "category color again.",
                        size=13,
                    ),
                    self.station_dropdown,
                    self.station_info,
                    ft.Divider(),
                    ft.Text("Stations with their own color", weight=ft.FontWeight.W_600),
                    self.overrides,
                ],
            ),
            icon=ft.Icons.PLACE,
            expand=True,
        )
        system_card = section(
            "System colors",
            ft.Column(
                spacing=8,
                scroll=ft.ScrollMode.AUTO,
                expand=True,
                controls=[
                    ft.Text(
                        "The long-block color is the strongest: it overrides both the station "
                        "and the category color.",
                        size=13,
                    ),
                    self.system,
                ],
            ),
            icon=ft.Icons.TUNE,
            expand=True,
        )
        return ft.Container(
            expand=True,
            padding=ft.Padding.all(24),
            content=ft.Column(
                expand=True,
                spacing=16,
                controls=[
                    page_header("Colors", "Priority: block length > station color > category"),
                    ft.Row(
                        expand=True,
                        spacing=16,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                        controls=[category_card, station_card, system_card],
                    ),
                ],
            ),
        )

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        self._render_categories()
        self._render_stations()
        self._render_system()
        self.update()

    def _color_row(self, label: str, color: str | None, on_click, subtitle: str = "") -> ft.Control:
        return ft.ListTile(
            dense=True,
            leading=swatch(color, 26),
            title=ft.Text(label, weight=ft.FontWeight.W_600),
            subtitle=ft.Text(subtitle or (color or "no color"), size=12),
            trailing=ft.Icon(ft.Icons.EDIT, size=18),
            on_click=on_click,
        )

    def _render_categories(self) -> None:
        self.categories.controls = [
            self._color_row(
                f"{c.prefix}…",
                c.color,
                lambda _, c=c: self._edit_category(c.prefix, c.color),
                subtitle=f"{c.color or 'no color'} · {c.station_count} stations",
            )
            for c in self.services.stations.list_categories()
        ]

    def _render_stations(self) -> None:
        stations = self.services.stations.list_stations()
        self.stations = {s.code: s for s in stations}
        self.station_dropdown.options = [
            ft.DropdownOption(
                key=s.code,
                text=s.code,
                content=ft.Row(
                    spacing=8, controls=[swatch(s.effective_color, 14), ft.Text(s.code)]
                ),
            )
            for s in stations
        ]
        if self.station_dropdown.value not in self.stations:
            self.station_dropdown.value = None
        self._render_station_info()
        self.overrides.controls = [
            self._color_row(
                s.code,
                s.own_color,
                lambda _, s=s: self._edit_station(s),
                subtitle=f"{s.own_color} (category: {s.category_color or 'none'})",
            )
            for s in stations
            if s.own_color
        ] or [ft.Text("None yet.", color=ft.Colors.ON_SURFACE_VARIANT)]

    def _render_station_info(self) -> None:
        station = self.stations.get(self.station_dropdown.value or "")
        if station is None:
            self.station_info.controls = []
            return
        self.station_info.controls = [
            ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    swatch(station.effective_color, 36),
                    ft.Column(
                        spacing=0,
                        tight=True,
                        controls=[
                            ft.Text(station.code, size=16, weight=ft.FontWeight.W_700),
                            ft.Text(
                                f"Source: {station.color_source} · category: "
                                f"{station.category or '–'}",
                                size=12,
                            ),
                        ],
                    ),
                ],
            ),
            ft.Row(
                spacing=8,
                wrap=True,
                controls=[
                    ft.FilledButton(
                        "Own color…",
                        icon=ft.Icons.PALETTE,
                        on_click=lambda _: self._edit_station(station),
                    ),
                    ft.OutlinedButton(
                        "Inherit again",
                        icon=ft.Icons.FORMAT_COLOR_RESET,
                        disabled=station.own_color is None,
                        on_click=lambda _: self._save_station(station, None),
                    ),
                ],
            ),
        ]

    def _render_system(self) -> None:
        settings = self.services.settings.load()
        self.system.controls = [
            self._color_row(
                label,
                getattr(settings, key),
                lambda _, key=key, label=label: self._edit_system(key, label),
            )
            for key, label in SYSTEM_COLORS
        ]

    # ---------------------------------------------------------------- editing
    def _on_station_select(self, _) -> None:
        self._render_station_info()
        self.update()

    def _edit_category(self, prefix: str, color: str | None) -> None:
        def on_pick(new_color: str | None) -> None:
            self.services.stations.set_category_color(prefix, new_color)
            self.notify(f"Color of the {prefix}… category saved.")
            self.refresh()

        open_color_dialog(
            self.page, f"Color of every {prefix}… station", color, on_pick, none_label="No color"
        )

    def _edit_station(self, station: StationDTO) -> None:
        open_color_dialog(
            self.page,
            f"Own color of {station.code}",
            station.own_color,
            lambda c: self._save_station(station, c),
        )

    def _save_station(self, station: StationDTO, color: str | None) -> None:
        self.services.stations.set_station_color(station.id, color)
        self.notify(f"{station.code}: {'own color saved' if color else 'inherits again'}.")
        self.refresh()

    def _edit_system(self, key: str, label: str) -> None:
        current = getattr(self.services.settings.load(), key)

        def on_pick(color: str | None) -> None:
            if color is None:
                return
            try:
                self.services.settings.update(**{key: color})
            except ValueError as exc:
                self.fail("Invalid color", exc)
                return
            self.notify(f"{label}: saved.")
            self.refresh()

        open_color_dialog(self.page, label, current, on_pick, allow_none=False)
