"""Roster sources: Limassol .xlsm, Nicosia Access database; roster code file; demo data."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import flet as ft

from breaklist.config import data_dir
from breaklist.db.models import SITE_LIMASSOL, SITE_NICOSIA, SITES
from breaklist.devtools.demo_data import DEMO_DAY, DEMO_FILE_NAME, build_demo_roster, load_demo
from breaklist.importers.access_roster import DEFAULT_TABLE, AccessUnavailableError, preview
from breaklist.importers.roster_codes import preview_roster_codes
from breaklist.importers.roster_xlsm import RosterFormatError, guess_sheet
from breaklist.services.roster_service import ImportResult
from breaklist.ui.views.base import View
from breaklist.ui.widgets import page_header, section


class RosterView(View):
    title = "Roster"

    def build(self) -> ft.Control:
        self.roster_path = ft.Text(selectable=True, color=ft.Colors.ON_SURFACE_VARIANT)
        self.roster_result = ft.Column(spacing=6)
        self.history = ft.Column(spacing=4)
        self.import_progress = ft.ProgressRing(width=18, height=18, visible=False)

        self.code_path = ft.Text(selectable=True, color=ft.Colors.ON_SURFACE_VARIANT)
        self.code_info = ft.Text(size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.code_preview = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO)

        self.access_path = ft.Text(selectable=True, color=ft.Colors.ON_SURFACE_VARIANT)
        self.access_table = ft.TextField(label="Table", value=DEFAULT_TABLE, width=160, dense=True)
        self.access_month = ft.Dropdown(
            label="Month (if the table has none)",
            width=230,
            dense=True,
            options=[
                ft.DropdownOption(key=m.isoformat(), text=m.strftime("%B %Y"))
                for m in _months_around(date.today())
            ],
            value=date.today().replace(day=1).isoformat(),
        )
        self.access_result = ft.Column(spacing=6)
        self.access_preview = ft.Column(spacing=0, scroll=ft.ScrollMode.AUTO)
        self.access_card = section(
            "Nicosia – roster database (EVALUATION_TOOL_NICOSIA.accdb)",
            ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        "Reads the ROSTER table of the Nicosia Access database into the "
                        "Nicosia break list (whichever casino is shown right now). The file "
                        "is only read, never changed. Use “Show table” to check what the "
                        "program sees before importing.",
                        size=13,
                    ),
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.FilledButton(
                                "Browse database…",
                                icon=ft.Icons.STORAGE,
                                on_click=self._pick_access,
                            ),
                            self.access_table,
                            self.access_month,
                        ],
                    ),
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        controls=[
                            ft.FilledTonalButton(
                                "Import", icon=ft.Icons.DOWNLOAD, on_click=self._import_access
                            ),
                            ft.OutlinedButton(
                                "Show table",
                                icon=ft.Icons.TABLE_VIEW,
                                on_click=self._show_access_table,
                            ),
                        ],
                    ),
                    self.access_path,
                    self.access_result,
                    ft.Row(
                        height=260,
                        scroll=ft.ScrollMode.AUTO,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[self.access_preview],
                    ),
                ],
            ),
            icon=ft.Icons.STORAGE,
        )
        roster_card = section(
            "Limassol – monthly roster (.xlsm)",
            ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        "Imported into the Limassol break list. "
                        "Reads the role from column A, the name and staff ID from column I, "
                        "the daily shifts from column J onwards and the Texas flag from "
                        "column AS. Re-importing refreshes the month's roster data; "
                        "assignments and VIP flags are kept.",
                        size=13,
                    ),
                    ft.Row(
                        spacing=10,
                        wrap=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.FilledButton(
                                "Browse roster…",
                                icon=ft.Icons.UPLOAD_FILE,
                                on_click=self._pick_roster,
                            ),
                            ft.OutlinedButton(
                                "Re-import last file",
                                icon=ft.Icons.REFRESH,
                                on_click=self._reimport_last,
                            ),
                            ft.TextButton(
                                "Choose tab…",
                                icon=ft.Icons.TAB,
                                tooltip="Which tab (worksheet) of the last file to read",
                                on_click=lambda _: self._choose_tab_of_last(),
                            ),
                            self.import_progress,
                        ],
                    ),
                    self.roster_path,
                    self.roster_result,
                ],
            ),
            icon=ft.Icons.TABLE_CHART,
        )
        self.roster_card = roster_card
        history_card = section(
            "Imported months",
            self.history,
            icon=ft.Icons.CHECK_CIRCLE,
        )
        self.site_info = ft.Text(size=13, weight=ft.FontWeight.W_600)
        demo_card = section(
            "Demo data",
            ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        "Creates an August 2026 roster in the real file layout (shift data "
                        "transcribed from the photos, fictitious names) and a sample roster "
                        "code file, imports them and fills the break list of "
                        f"{DEMO_DAY:%a %d %b %Y} with the 12:30–14:45 assignments from the "
                        "break list photo.",
                        size=13,
                    ),
                    ft.FilledTonalButton(
                        "Create & load demo data",
                        icon=ft.Icons.SCIENCE,
                        on_click=self._load_demo,
                    ),
                ],
            ),
            icon=ft.Icons.SCIENCE,
        )
        code_card = section(
            "Roster code file",
            ft.Column(
                spacing=12,
                controls=[
                    ft.Text(
                        "Only needs to be set once: the path is remembered and the file's "
                        "current (overwritten) content is always read. The ROCCO CODE of each "
                        "person is shown after the name on the break list, e.g. ( 6 6 7 7 3 7 ); "
                        "people are matched by IDE (staff ID) or by full name.",
                        size=13,
                    ),
                    ft.Row(
                        spacing=10,
                        controls=[
                            ft.FilledButton(
                                "Browse…", icon=ft.Icons.FOLDER_OPEN, on_click=self._pick_codes
                            ),
                            ft.OutlinedButton(
                                "Refresh",
                                icon=ft.Icons.REFRESH,
                                on_click=lambda _: self._show_codes(),
                            ),
                        ],
                    ),
                    self.code_path,
                    self.code_info,
                    ft.Row(
                        height=320,
                        scroll=ft.ScrollMode.AUTO,
                        vertical_alignment=ft.CrossAxisAlignment.START,
                        controls=[self.code_preview],
                    ),
                ],
            ),
            icon=ft.Icons.DESCRIPTION,
        )
        return ft.Container(
            expand=True,
            padding=ft.Padding.all(24),
            content=ft.Column(
                expand=True,
                spacing=20,
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    page_header(
                        "Roster",
                        "Limassol: roster .xlsm · Nicosia: Access database · roster code file",
                        actions=[self.site_info],
                    ),
                    ft.ResponsiveRow(
                        spacing=20,
                        run_spacing=20,
                        controls=[
                            ft.Column(
                                col={"xs": 12, "lg": 6},
                                spacing=20,
                                controls=[
                                    roster_card,
                                    self.access_card,
                                    history_card,
                                    demo_card,
                                ],
                            ),
                            ft.Container(col={"xs": 12, "lg": 6}, content=code_card),
                        ],
                    ),
                ],
            ),
        )

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        settings = self.services.settings.load()
        self.site_info.value = (
            f"Logged in for {settings.site.title()} – both casinos can be imported here"
        )
        self.access_path.value = (
            f"Database: {settings.nicosia_db_path}"
            if settings.nicosia_db_path
            else "No database chosen yet."
        )
        self.access_table.value = settings.nicosia_table
        self.roster_path.value = self._path_text(settings.last_roster_path, settings.roster_sheet)
        self._render_history()
        self._show_codes(update=False)
        self.update()

    def _render_history(self) -> None:
        columns = []
        for site in SITES:
            months = self.services.roster.imported_months(site)
            columns.append(
                ft.Column(
                    spacing=4,
                    width=200,
                    controls=[
                        ft.Text(site.title(), weight=ft.FontWeight.W_700),
                        *(
                            ft.Row(
                                spacing=8,
                                controls=[
                                    ft.Icon(
                                        ft.Icons.CHECK_CIRCLE, size=16, color=ft.Colors.PRIMARY
                                    ),
                                    ft.Text(m.strftime("%B %Y")),
                                ],
                            )
                            for m in months
                        ),
                        *([] if months else [ft.Text("—", color=ft.Colors.ON_SURFACE_VARIANT)]),
                    ],
                )
            )
        self.history.controls = [ft.Row(spacing=24, wrap=True, controls=columns)]

    # ---------------------------------------------------------------- roster
    async def _pick_roster(self, _) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Select the roster file",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["xlsm", "xlsx"],
        )
        if files and files[0].path:
            self._ask_tab_then_import(files[0].path)

    @staticmethod
    def _path_text(path: str | None, sheet: str | None) -> str:
        if not path:
            return "No roster imported yet."
        return f"Last file: {path}" + (f" · tab: {sheet}" if sheet else "")

    def _reimport_last(self, _) -> None:
        settings = self.services.settings.load()
        if not settings.last_roster_path:
            self.notify("No roster has been imported yet.")
            return
        sheets = self._sheets(settings.last_roster_path)
        if sheets is None:
            return
        if settings.roster_sheet and settings.roster_sheet not in {s.name for s in sheets}:
            # the file was overwritten and the tab renamed: ask again
            self._ask_tab_then_import(settings.last_roster_path, sheets)
            return
        self._import(settings.last_roster_path, settings.roster_sheet)

    def _choose_tab_of_last(self) -> None:
        path = self.services.settings.load().last_roster_path
        if not path:
            self.notify("No roster has been imported yet.")
            return
        self._ask_tab_then_import(path, force=True)

    def _sheets(self, path: str):
        try:
            return self.services.roster.sheets(path)
        except FileNotFoundError:
            self.fail(f"File not found: {path}")
        except Exception as exc:
            self.fail("Cannot open the file", exc)
        return None

    def _ask_tab_then_import(self, path: str, sheets=None, *, force: bool = False) -> None:
        """Several tabs → ask which one holds the roster (the choice is remembered)."""
        sheets = sheets if sheets is not None else self._sheets(path)
        if sheets is None:
            return
        if len(sheets) <= 1 and not force:
            self._import(path, sheets[0].name if sheets else None)
            return
        remembered = self.services.settings.load().roster_sheet
        choice = ft.RadioGroup(
            value=guess_sheet(sheets, remembered),
            content=ft.Column(
                spacing=2,
                controls=[
                    ft.Radio(
                        value=s.name,
                        label=s.name
                        + (f"   · roster of {s.month:%B %Y}" if s.month else "   · no month in I2")
                        + ("   · open when saved" if s.is_active else ""),
                    )
                    for s in sheets
                ],
            ),
        )

        def close() -> None:
            self.page.pop_dialog()

        def ok(_) -> None:
            close()
            self._import(path, choice.value)

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("Which tab should be read?"),
                content=ft.Column(
                    tight=True,
                    width=460,
                    height=min(420, 34 * len(sheets) + 70),
                    scroll=ft.ScrollMode.AUTO,
                    controls=[
                        ft.Text(
                            f"{Path(path).name} has {len(sheets)} tabs. The one you choose is "
                            "remembered for “Re-import last file” and the nightly refresh.",
                            size=12,
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        choice,
                    ],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda _: close()),
                    ft.FilledButton("Import", icon=ft.Icons.UPLOAD_FILE, on_click=ok),
                ],
            )
        )

    def _import(self, path: str, sheet: str | None = None) -> None:
        self.import_progress.visible = True
        self.update()
        try:
            result = self.services.roster.import_file(path, site=SITE_LIMASSOL, sheet=sheet)
        except FileNotFoundError:
            self.fail(f"File not found: {path}")
            return
        except RosterFormatError as exc:
            self.fail("Not a roster file", exc)
            return
        except Exception as exc:
            self.fail("Error while importing", exc)
            return
        finally:
            self.import_progress.visible = False
            self.update()

        self.services.settings.update(last_roster_path=path, roster_sheet=result.sheet_name)
        self.roster_path.value = self._path_text(path, result.sheet_name)
        self._render_result(result)
        self._render_history()
        self.notify(f"Roster imported: {result.month_label}")
        self.update()

    def _load_demo(self, _) -> None:
        self.import_progress.visible = True
        self.update()
        try:
            path = build_demo_roster(data_dir() / DEMO_FILE_NAME)
            result = load_demo(self.services, path)
        except Exception as exc:
            self.fail("Could not load the demo data", exc)
            return
        finally:
            self.import_progress.visible = False
            self.update()
        self.roster_path.value = f"Last file: {path}"
        self._render_history()
        self._show_codes(update=False)
        self.notify(
            f"Demo loaded: {result.employees} employees, {result.assignments} assignments. "
            f"Open the Break list on {result.day:%a %d %b %Y}."
        )
        self.update()

    def _render_result(self, r: ImportResult) -> None:
        def stat(label: str, value) -> ft.Control:
            return ft.Container(
                padding=ft.Padding.symmetric(vertical=8, horizontal=12),
                border_radius=ft.BorderRadius.all(10),
                bgcolor=ft.Colors.SECONDARY_CONTAINER,
                content=ft.Column(
                    spacing=0,
                    tight=True,
                    controls=[
                        ft.Text(str(value), size=20, weight=ft.FontWeight.W_700),
                        ft.Text(label, size=12),
                    ],
                ),
            )

        controls: list[ft.Control] = [
            ft.Row(
                wrap=True,
                spacing=10,
                controls=[
                    stat("month", r.month_label),
                    stat("employees", r.employees_total),
                    stat("new employees", r.employees_new),
                    stat("working days", r.working_entries),
                ],
            ),
            ft.Text(f"Read from tab: {r.sheet_name}", size=12, weight=ft.FontWeight.W_600),
        ]
        if r.unknown_codes:
            codes = ", ".join(f"{c} ({n})" for c, n in sorted(r.unknown_codes.items()))
            controls.append(ft.Text(f"Unknown codes, treated as days off: {codes}", size=12))
        for warning in r.warnings[:10]:
            controls.append(ft.Text(f"⚠ {warning}", size=12, color=ft.Colors.ERROR))
        if len(r.warnings) > 10:
            controls.append(ft.Text(f"… and {len(r.warnings) - 10} more warnings", size=12))
        self.roster_result.controls = controls

    # ---------------------------------------------------------------- Nicosia (Access)
    async def _pick_access(self, _) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Select EVALUATION_TOOL_NICOSIA.accdb",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["accdb", "mdb"],
        )
        if files and files[0].path:
            self.services.settings.update(nicosia_db_path=files[0].path)
            self.access_path.value = f"Database: {files[0].path}"
            self.update()

    def _access_source(self) -> tuple[str, str] | None:
        settings = self.services.settings.load()
        table = (self.access_table.value or DEFAULT_TABLE).strip()
        if table != settings.nicosia_table:
            self.services.settings.update(nicosia_table=table)
        if not settings.nicosia_db_path:
            self.notify("Choose the Access database first (Browse database…).")
            return None
        return settings.nicosia_db_path, table

    def _show_access_table(self, _) -> None:
        source = self._access_source()
        if source is None:
            return
        path, table = source
        try:
            result = preview(path, table)
        except (AccessUnavailableError, FileNotFoundError) as exc:
            self.fail("Cannot open the database", exc)
            return
        except Exception as exc:
            self.fail("Could not read the database", exc)
            return
        if not result.columns:
            self.access_result.controls = [
                ft.Text(
                    f"Table {table} not found. Tables in the file: {', '.join(result.tables)}",
                    color=ft.Colors.ERROR,
                )
            ]
            self.access_preview.controls = []
        else:
            self.access_result.controls = [
                ft.Text(f"{table}: {len(result.columns)} columns, first {len(result.rows)} rows")
            ]
            self.access_preview.controls = [
                _table_row([str(c) for c in result.columns], header=True),
                *(_table_row(["" if v is None else str(v) for v in row]) for row in result.rows),
            ]
        self.update()

    def _import_access(self, _) -> None:
        source = self._access_source()
        if source is None:
            return
        path, table = source
        hint = date.fromisoformat(self.access_month.value) if self.access_month.value else None
        self.import_progress.visible = True
        self.update()
        try:
            results = self.services.roster.import_access(
                path, table, month_hint=hint, site=SITE_NICOSIA
            )
        except (AccessUnavailableError, FileNotFoundError) as exc:
            self.fail("Cannot open the database", exc)
            return
        except RosterFormatError as exc:
            self.fail("The table does not look like a roster", exc)
            return
        except Exception as exc:
            self.fail("Error while importing", exc)
            return
        finally:
            self.import_progress.visible = False
            self.update()
        self.access_result.controls = []
        for result in results:
            self._render_result(result)
            self.access_result.controls += self.roster_result.controls
        self.roster_result.controls = []
        self._render_history()
        months = ", ".join(r.month_label for r in results)
        self.notify(f"Nicosia roster imported: {months}")
        self.update()

    # ---------------------------------------------------------------- roster code
    async def _pick_codes(self, _) -> None:
        files = await ft.FilePicker().pick_files(
            dialog_title="Select the roster code file",
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["xlsx", "xlsm", "csv", "txt"],
        )
        if files and files[0].path:
            self.services.settings.update(roster_code_path=files[0].path)
            self.notify("Roster code file saved – it will be used from now on.")
            self._show_codes()

    def _show_codes(self, *, update: bool = True) -> None:
        path = self.services.settings.load().roster_code_path
        self.code_preview.controls = []
        if not path:
            self.code_path.value = "No roster code file set."
            self.code_info.value = ""
        else:
            self.code_path.value = path
            try:
                preview = preview_roster_codes(path)
            except FileNotFoundError:
                self.code_info.value = "⚠ The file is currently not available at this path."
            except Exception as exc:
                self.code_info.value = f"⚠ Cannot be read: {exc}"
            else:
                sheet = f" · sheet: {preview.sheet_name}" if preview.sheet_name else ""
                status = self.services.roster_codes.status()
                found = (
                    f"⚠ {status.error}"
                    if status.error
                    else f"Rocco codes found for {status.people} people"
                    if status.people
                    else "⚠ No Rocco codes found (needs a ROCCO CODE or CONCATENATED column)"
                )
                self.code_info.value = (
                    f"Last modified: {preview.modified:%Y-%m-%d %H:%M}{sheet} · "
                    f"{Path(path).name}\n{found}"
                )
                self.code_preview.controls = [
                    ft.Row(
                        spacing=0,
                        controls=[
                            ft.Container(
                                width=110,
                                padding=ft.Padding.symmetric(horizontal=6, vertical=3),
                                border=ft.Border.all(0.5, ft.Colors.OUTLINE_VARIANT),
                                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST if i == 0 else None,
                                content=ft.Text(
                                    cell, size=11, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS
                                ),
                            )
                            for cell in row
                        ],
                    )
                    for i, row in enumerate(preview.rows)
                ]
        if update:
            self.update()


def _months_around(today: date) -> list[date]:
    """Previous month, this month and the next two (for the Access month hint)."""
    first = today.replace(day=1)
    months = []
    for delta in (-1, 0, 1, 2):
        month = first.month + delta
        year = first.year + (month - 1) // 12
        months.append(date(year, (month - 1) % 12 + 1, 1))
    return months


def _table_row(cells: list[str], *, header: bool = False) -> ft.Row:
    return ft.Row(
        spacing=0,
        controls=[
            ft.Container(
                width=110,
                padding=ft.Padding.symmetric(horizontal=6, vertical=3),
                border=ft.Border.all(0.5, ft.Colors.OUTLINE_VARIANT),
                bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST if header else None,
                content=ft.Text(
                    cell,
                    size=11,
                    no_wrap=True,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    weight=ft.FontWeight.W_700 if header else None,
                ),
            )
            for cell in cells
        ],
    )
