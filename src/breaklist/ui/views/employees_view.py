"""Employees: search, VIP list (kept separate from the break list), Texas flag."""

from __future__ import annotations

import flet as ft

from breaklist.services.employee_service import EmployeeDTO
from breaklist.ui.views.base import View
from breaklist.ui.widgets import empty_state, page_header, section

FILTER_ALL = "all"
FILTER_VIP = "vip"
FILTER_TEXAS = "texas"


class EmployeesView(View):
    title = "Employees"

    def build(self) -> ft.Control:
        self.filter = FILTER_ALL
        self.search = ft.TextField(
            hint_text="Search by name or staff ID…",
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            width=340,
            on_change=lambda _: self._render(),
        )
        self.filter_switch = ft.SegmentedButton(
            selected=[FILTER_ALL],
            segments=[
                ft.Segment(value=FILTER_ALL, label="Everyone"),
                ft.Segment(value=FILTER_VIP, label="VIP list", icon=ft.Icons.STAR),
                ft.Segment(value=FILTER_TEXAS, label="Texas dealers", icon=ft.Icons.CASINO),
            ],
            on_change=self._on_filter,
        )
        self.count = ft.Text(color=ft.Colors.ON_SURFACE_VARIANT)
        self.table = ft.DataTable(
            heading_row_height=40,
            data_row_min_height=36,
            data_row_max_height=40,
            column_spacing=24,
            columns=[
                ft.DataColumn(label=ft.Text("Name")),
                ft.DataColumn(label=ft.Text("Staff ID")),
                ft.DataColumn(label=ft.Text("Role")),
                ft.DataColumn(label=ft.Text("Markers")),
                ft.DataColumn(label=ft.Text("Texas")),
                ft.DataColumn(label=ft.Text("VIP")),
            ],
            rows=[],
        )
        self.body = ft.Container(expand=True)
        return ft.Container(
            expand=True,
            padding=ft.Padding.all(24),
            content=ft.Column(
                expand=True,
                spacing=16,
                controls=[
                    page_header(
                        "Employees",
                        "Updated on every roster import. The VIP flag is managed only here "
                        "and is not shown on the break list.",
                    ),
                    ft.Row(
                        wrap=True,
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[self.search, self.filter_switch, self.count],
                    ),
                    section("List", self.body, icon=ft.Icons.PEOPLE, expand=True),
                ],
            ),
        )

    def refresh(self) -> None:
        self._render(update=False)
        self.update()

    def _on_filter(self, e) -> None:
        self.filter = e.control.selected[0] if e.control.selected else FILTER_ALL
        self._render()

    def _render(self, *, update: bool = True) -> None:
        employees = self.services.employees.list_employees(
            self.search.value or "",
            only_vip=self.filter == FILTER_VIP,
            only_texas=self.filter == FILTER_TEXAS,
        )
        self.count.value = f"{len(employees)} people"
        if not employees:
            self.body.content = empty_state(
                ft.Icons.PERSON_SEARCH,
                "No results",
                "Import a roster, or change the search / filter.",
            )
        else:
            self.table.rows = [self._row(e) for e in employees]
            self.body.content = ft.Column(
                expand=True, scroll=ft.ScrollMode.AUTO, controls=[self.table]
            )
        if update:
            self.update()

    def _row(self, e: EmployeeDTO) -> ft.DataRow:
        vip_color = self.services.settings.load().color_vip_text
        return ft.DataRow(
            cells=[
                ft.DataCell(
                    ft.Text(
                        e.full_name,
                        color=vip_color if e.is_vip else None,
                        weight=ft.FontWeight.W_600 if e.is_vip else None,
                    )
                ),
                ft.DataCell(ft.Text(e.staff_no, selectable=True)),
                ft.DataCell(ft.Text(e.role or "–")),
                ft.DataCell(ft.Text(e.markers or "")),
                ft.DataCell(
                    ft.Switch(
                        value=e.can_deal_texas,
                        data=e.id,
                        on_change=self._on_texas,
                        tooltip="Comes from roster column AS; overwritten on re-import",
                    )
                ),
                ft.DataCell(ft.Switch(value=e.is_vip, data=e.id, on_change=self._on_vip)),
            ]
        )

    def _on_vip(self, e) -> None:
        self.services.employees.set_vip(e.control.data, bool(e.control.value))
        self._render()

    def _on_texas(self, e) -> None:
        self.services.employees.set_texas(e.control.data, bool(e.control.value))
        self._render()
