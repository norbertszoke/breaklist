"""General settings."""

from __future__ import annotations

import flet as ft
from pydantic import ValidationError

from breaklist.config import database_path
from breaklist.ui.theme import apply_theme
from breaklist.ui.views.base import View
from breaklist.ui.widgets import page_header, section


class SettingsView(View):
    title = "Settings"

    def build(self) -> ft.Control:
        number = ft.InputFilter(regex_string=r"^\d{0,2}$")
        self.orange_after = ft.TextField(
            label="Orange after this many positions",
            width=300,
            dense=True,
            input_filter=number,
            suffix="pos.",
        )
        self.brown_after = ft.TextField(
            label="Brown after this many positions",
            width=300,
            dense=True,
            input_filter=number,
            suffix="pos.",
        )
        self.supervisor_roles = ft.TextField(
            label="Supervisor roles (roster column A)",
            helper="comma separated, e.g. SUP",
            width=300,
            dense=True,
        )
        self.head_dealer_roles = ft.TextField(
            label="HD roles (light grey name)",
            helper="comma separated, e.g. HD",
            width=300,
            dense=True,
        )
        self.auto_move = ft.Checkbox(
            label="Automatically move supervisors from PIT4 to PIT1 if their shift starts "
            "before the cutoff hour",
        )
        self.cutoff_hour = ft.TextField(
            label="Cutoff hour",
            width=140,
            dense=True,
            input_filter=number,
            suffix=":00",
        )
        self.attention = ft.Checkbox(
            label="Missing double break attention: blink when someone is in the last hour of "
            "the shift without a double break",
        )
        self.no_overtime_markers = ft.TextField(
            label="No-overtime name markers",
            helper="comma separated, e.g. ## – asked before giving them overtime",
            width=340,
            dense=True,
        )
        self.auto_refresh = ft.Checkbox(
            label="Re-import the roster automatically once a day after midnight while the "
            "program is open (Limassol: last roster file, Nicosia: the database)",
        )
        self.last_refresh = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.show_rocco = ft.Checkbox(
            label="Show the Rocco code from the roster code file after the names, "
            "e.g. SMITH Anna 1234567 ( 6 6 7 7 3 7 )",
        )
        self.marker_labels = ft.TextField(
            label="Working-time labels of the name markers",
            helper="shown after the name, e.g. ## = 10hr, #% = 32hr",
            width=340,
            dense=True,
        )
        self.default_hours = ft.TextField(
            label="Without one of these markers",
            helper="e.g. 8hr (empty: nothing shown)",
            width=200,
            dense=True,
        )
        self.hd_categories = ft.TextField(
            label="HD positions (code prefixes)",
            helper="counted as HD hours in the day summary, e.g. HD (HD10, HD3 …)",
            width=340,
            dense=True,
        )
        self.theme_mode = ft.Dropdown(
            label="Appearance",
            width=300,
            dense=True,
            options=[
                ft.DropdownOption(key="system", text="Follow system"),
                ft.DropdownOption(key="light", text="Light"),
                ft.DropdownOption(key="dark", text="Dark"),
            ],
        )
        self.db_info = ft.Text(selectable=True, size=12, color=ft.Colors.ON_SURFACE_VARIANT)

        return ft.Container(
            expand=True,
            padding=ft.Padding.all(24),
            content=ft.Column(
                expand=True,
                spacing=20,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    page_header(
                        "Settings",
                        actions=[ft.FilledButton("Save", icon=ft.Icons.SAVE, on_click=self._save)],
                    ),
                    section(
                        "Block length coloring",
                        ft.Column(
                            spacing=12,
                            controls=[
                                ft.Text(
                                    "One position is 15 minutes. Default: orange after 4 "
                                    "(positions 5–8), brown after 8 (from the 9th), until "
                                    "the next BR.",
                                    size=13,
                                ),
                                ft.Row(
                                    wrap=True,
                                    spacing=16,
                                    controls=[self.orange_after, self.brown_after],
                                ),
                            ],
                        ),
                        icon=ft.Icons.TIMER,
                    ),
                    section(
                        "Lists (PIT1 / PIT4)",
                        ft.Column(
                            spacing=12,
                            controls=[
                                ft.Row(
                                    wrap=True,
                                    spacing=16,
                                    controls=[self.supervisor_roles, self.head_dealer_roles],
                                ),
                                ft.Row(
                                    wrap=True,
                                    spacing=16,
                                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                    controls=[self.auto_move, self.cutoff_hour],
                                ),
                                ft.Text(
                                    "Turning it on or off re-sorts every day's lists at once. "
                                    "People you moved by hand stay where you put them "
                                    "(right-click → Use automatic list to undo that).",
                                    size=12,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                        ),
                        icon=ft.Icons.SWAP_HORIZ,
                    ),
                    section(
                        "Double break",
                        self.attention,
                        icon=ft.Icons.FREE_BREAKFAST,
                    ),
                    section(
                        "Names on the break list",
                        ft.Column(
                            spacing=12,
                            controls=[
                                ft.Row(
                                    wrap=True,
                                    spacing=16,
                                    controls=[self.marker_labels, self.default_hours],
                                ),
                                self.show_rocco,
                            ],
                        ),
                        icon=ft.Icons.BADGE,
                    ),
                    section(
                        "Overtime",
                        ft.Column(
                            spacing=8,
                            controls=[
                                self.no_overtime_markers,
                                ft.Text(
                                    "The first overtime quarter is typed into the orange "
                                    "end-of-shift cell (it keeps its color).",
                                    size=12,
                                    color=ft.Colors.ON_SURFACE_VARIANT,
                                ),
                            ],
                        ),
                        icon=ft.Icons.MORE_TIME,
                    ),
                    section("Day summary", self.hd_categories, icon=ft.Icons.SUMMARIZE),
                    section(
                        "Daily roster refresh",
                        ft.Column(spacing=8, controls=[self.auto_refresh, self.last_refresh]),
                        icon=ft.Icons.UPDATE,
                    ),
                    section("Appearance", self.theme_mode, icon=ft.Icons.DARK_MODE),
                    section("Database", self.db_info, icon=ft.Icons.STORAGE),
                ],
            ),
        )

    def refresh(self) -> None:
        s = self.services.settings.load()
        self.orange_after.value = str(s.orange_after)
        self.brown_after.value = str(s.brown_after)
        self.supervisor_roles.value = ", ".join(s.supervisor_roles)
        self.head_dealer_roles.value = ", ".join(s.head_dealer_roles)
        self.auto_move.value = s.auto_move_early_supervisors
        self.cutoff_hour.value = str(s.early_supervisor_cutoff_hour)
        self.theme_mode.value = s.theme_mode
        self.attention.value = s.double_break_attention
        self.show_rocco.value = s.show_rocco_codes
        self.marker_labels.value = ", ".join(f"{m} = {v}" for m, v in s.marker_labels.items())
        self.default_hours.value = s.default_hours_label
        self.hd_categories.value = ", ".join(s.hd_categories)
        self.no_overtime_markers.value = ", ".join(s.no_overtime_markers)
        self.auto_refresh.value = s.auto_refresh_daily
        self.last_refresh.value = (
            f"Last automatic refresh: {s.last_auto_refresh:%d %b %Y}"
            if s.last_auto_refresh
            else "No automatic refresh yet."
        )
        self.db_info.value = f"SQLite file: {database_path()}"
        for field in (self.orange_after, self.brown_after, self.cutoff_hour):
            field.error = None
        self.update()

    def _save(self, _) -> None:
        try:
            settings = self.services.settings.update(
                orange_after=int(self.orange_after.value or 0),
                brown_after=int(self.brown_after.value or 0),
                supervisor_roles=[
                    r for r in (self.supervisor_roles.value or "").split(",") if r.strip()
                ],
                head_dealer_roles=[
                    r for r in (self.head_dealer_roles.value or "").split(",") if r.strip()
                ],
                auto_move_early_supervisors=bool(self.auto_move.value),
                early_supervisor_cutoff_hour=int(self.cutoff_hour.value or 15),
                theme_mode=self.theme_mode.value or "system",
                double_break_attention=bool(self.attention.value),
                show_rocco_codes=bool(self.show_rocco.value),
                marker_labels=parse_marker_labels(self.marker_labels.value),
                default_hours_label=(self.default_hours.value or "").strip(),
                hd_categories=[c.upper() for c in _split(self.hd_categories.value)] or ["HD"],
                no_overtime_markers=[
                    m.strip()
                    for m in (self.no_overtime_markers.value or "").split(",")
                    if m.strip()
                ],
                auto_refresh_daily=bool(self.auto_refresh.value),
            )
        except (ValidationError, ValueError) as exc:
            msg = (
                "; ".join(e["msg"].removeprefix("Value error, ") for e in exc.errors())
                if isinstance(exc, ValidationError)
                else str(exc)
            )
            self.fail(f"Cannot save: {msg}")
            return
        apply_theme(self.page, settings.theme_mode)
        self.notify("Settings saved.")
        self.refresh()


def parse_marker_labels(text: str | None) -> dict[str, str]:
    """``"## = 10hr, #% = 32hr"`` → ``{"##": "10hr", "#%": "32hr"}``."""
    result: dict[str, str] = {}
    for part in _split(text):
        marker, _, label = part.partition("=")
        if marker.strip() and label.strip():
            result[marker.strip()] = label.strip()
    return result


def _split(text: str | None) -> list[str]:
    return [part.strip() for part in (text or "").split(",") if part.strip()]
