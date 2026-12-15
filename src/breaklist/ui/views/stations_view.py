"""Editing stations: add, edit, delete, activate."""

from __future__ import annotations

import flet as ft
from pydantic import ValidationError

from breaklist.schemas import StationInput
from breaklist.services.station_service import StationDTO, StationError
from breaklist.ui.views.base import View
from breaklist.ui.widgets import confirm, open_color_dialog, page_header, section, swatch


def _error_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(err["msg"].removeprefix("Value error, ") for err in exc.errors())
    return str(exc)


class StationsView(View):
    title = "Stations"

    def build(self) -> ft.Control:
        self.new_code = ft.TextField(
            label="New station code",
            hint_text="e.g. BD350",
            dense=True,
            width=180,
            capitalization=ft.TextCapitalization.CHARACTERS,
            on_submit=self._add,
        )
        self.new_category = ft.TextField(
            label="Category (optional)",
            hint_text="automatic: BD",
            dense=True,
            width=200,
            capitalization=ft.TextCapitalization.CHARACTERS,
            on_submit=self._add,
        )
        self.show_inactive = ft.Switch(
            label="Show inactive", value=True, on_change=lambda _: self._render()
        )
        self.table = ft.DataTable(
            heading_row_height=40,
            data_row_min_height=40,
            data_row_max_height=44,
            column_spacing=28,
            columns=[
                ft.DataColumn(label=ft.Text("Code")),
                ft.DataColumn(label=ft.Text("Category")),
                ft.DataColumn(label=ft.Text("Color")),
                ft.DataColumn(label=ft.Text("Used"), numeric=True),
                ft.DataColumn(label=ft.Text("Active")),
                ft.DataColumn(label=ft.Text("")),
            ],
            rows=[],
        )
        self.count = ft.Text(color=ft.Colors.ON_SURFACE_VARIANT)
        add_bar = ft.Row(
            wrap=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.new_code,
                self.new_category,
                ft.FilledButton("Add", icon=ft.Icons.ADD, on_click=self._add),
                ft.Container(width=20),
                self.show_inactive,
                self.count,
            ],
        )
        return ft.Container(
            expand=True,
            padding=ft.Padding.all(24),
            content=ft.Column(
                expand=True,
                spacing=16,
                controls=[
                    page_header(
                        "Stations",
                        "Positions that can be assigned on the break list. The category comes "
                        "from the leading letters of the code (BD346 → BD) but can be changed.",
                    ),
                    add_bar,
                    section(
                        "Station list",
                        ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, controls=[self.table]),
                        icon=ft.Icons.PLACE,
                        expand=True,
                    ),
                ],
            ),
        )

    def refresh(self) -> None:
        self._render(update=False)
        self.update()

    def _render(self, *, update: bool = True) -> None:
        stations = self.services.stations.list_stations()
        active = sum(1 for s in stations if s.active)
        self.count.value = f"{len(stations)} stations, {active} active"
        if not self.show_inactive.value:
            stations = [s for s in stations if s.active]
        self.table.rows = [self._row(s) for s in stations]
        if update:
            self.update()

    def _row(self, s: StationDTO) -> ft.DataRow:
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(s.code, weight=ft.FontWeight.W_600)),
                ft.DataCell(ft.Text(s.category or "–")),
                ft.DataCell(
                    ft.Row(
                        spacing=8,
                        controls=[
                            swatch(s.effective_color, 18),
                            ft.Text(s.color_source, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                        ],
                    )
                ),
                ft.DataCell(ft.Text(str(s.usage_count))),
                ft.DataCell(ft.Switch(value=s.active, data=s.id, on_change=self._on_active)),
                ft.DataCell(
                    ft.Row(
                        spacing=0,
                        controls=[
                            ft.IconButton(
                                ft.Icons.EDIT,
                                tooltip="Edit",
                                data=s,
                                on_click=self._on_edit,
                            ),
                            ft.IconButton(
                                ft.Icons.DELETE_OUTLINE,
                                tooltip="Delete",
                                data=s,
                                icon_color=ft.Colors.ERROR,
                                on_click=self._on_delete,
                            ),
                        ],
                    )
                ),
            ]
        )

    # ---------------------------------------------------------------- actions
    def _add(self, _) -> None:
        try:
            data = StationInput(code=self.new_code.value or "", category=self.new_category.value)
            added = self.services.stations.add_station(data)
        except (ValidationError, StationError) as exc:
            self.new_code.error = _error_text(exc)
            self.update()
            return
        self.new_code.value = ""
        self.new_code.error = None
        self.new_category.value = ""
        self.notify(f"{added.code} added ({added.category}).")
        self._render()

    def _on_active(self, e) -> None:
        self.services.stations.set_active(e.control.data, bool(e.control.value))
        self._render()

    def _on_delete(self, e) -> None:
        station: StationDTO = e.control.data
        extra = (
            f" Its {station.usage_count} past assignments stay in the history."
            if station.usage_count
            else ""
        )

        def do_delete() -> None:
            self.services.stations.delete_station(station.id)
            self.notify(f"{station.code} deleted.")
            self._render()

        confirm(
            self.page,
            "Delete station",
            f"Do you really want to delete {station.code}?{extra} "
            "If it is only temporarily unused, set it to inactive instead.",
            do_delete,
            confirm_text="Delete",
            danger=True,
        )

    def _on_edit(self, e) -> None:
        station: StationDTO = e.control.data
        state = {"color": station.own_color}
        code = ft.TextField(label="Code", value=station.code, dense=True)
        category = ft.TextField(label="Category", value=station.category or "", dense=True)
        active = ft.Switch(label="Active", value=station.active)
        color_preview = ft.Row(spacing=8)

        def render_color() -> None:
            color_preview.controls = [
                swatch(state["color"] or station.category_color, 24),
                ft.Text(
                    "own color" if state["color"] else "inherits the category color",
                    size=12,
                ),
            ]

        def pick_color(_) -> None:
            def on_pick(color):
                state["color"] = color
                render_color()
                show()

            self.page.pop_dialog()
            open_color_dialog(self.page, f"{station.code} color", state["color"], on_pick)

        def save(_) -> None:
            try:
                data = StationInput(
                    code=code.value or "",
                    category=category.value,
                    color=state["color"],
                    active=bool(active.value),
                )
                self.services.stations.update_station(station.id, data)
            except (ValidationError, StationError) as exc:
                code.error = _error_text(exc)
                self.update()
                return
            self.page.pop_dialog()
            self.notify("Saved.")
            self._render()

        def show() -> None:
            self.page.show_dialog(dialog)

        render_color()
        dialog = ft.AlertDialog(
            title=ft.Text(f"Edit {station.code}"),
            content=ft.Column(
                tight=True,
                width=360,
                spacing=14,
                controls=[
                    code,
                    category,
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            color_preview,
                            ft.TextButton("Color…", icon=ft.Icons.PALETTE, on_click=pick_color),
                        ],
                    ),
                    active,
                ],
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: self.page.pop_dialog()),
                ft.FilledButton("Save", icon=ft.Icons.CHECK, on_click=save),
            ],
        )
        show()
