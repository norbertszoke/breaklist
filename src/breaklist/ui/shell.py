"""The application frame: side navigation + content."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace

import flet as ft

from breaklist.db.models import SITE_LIMASSOL, SITES
from breaklist.services.auth_service import LoggedIn
from breaklist.services.container import Services
from breaklist.ui.theme import ACCENT_GOLD
from breaklist.ui.views.base import View
from breaklist.ui.views.breaklist_view import BreakListView
from breaklist.ui.views.colors_view import ColorsView
from breaklist.ui.views.employees_view import EmployeesView
from breaklist.ui.views.roster_view import RosterView
from breaklist.ui.views.settings_view import SettingsView
from breaklist.ui.views.stations_view import StationsView
from breaklist.ui.widgets import confirm, toast

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NavItem:
    label: str
    icon: ft.IconData
    selected_icon: ft.IconData
    view: type[View]
    locked: bool = True  # needs the admin login (everything except the break list)


NAV_ITEMS = (
    NavItem(
        "Break list", ft.Icons.GRID_VIEW_OUTLINED, ft.Icons.GRID_VIEW, BreakListView, locked=False
    ),
    NavItem("Roster", ft.Icons.UPLOAD_FILE_OUTLINED, ft.Icons.UPLOAD_FILE, RosterView),
    NavItem("Employees", ft.Icons.PEOPLE_OUTLINE, ft.Icons.PEOPLE, EmployeesView),
    NavItem("Stations", ft.Icons.PLACE_OUTLINED, ft.Icons.PLACE, StationsView),
    NavItem("Colors", ft.Icons.PALETTE_OUTLINED, ft.Icons.PALETTE, ColorsView),
    NavItem("Settings", ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS, SettingsView),
)


class AppShell:
    def __init__(self, page: ft.Page, services: Services) -> None:
        self.page = page
        self.services = services
        self._views: dict[int, View] = {}
        self._current: View | None = None
        self.unlocked = False  # admin login of this session (until "Lock" or exit)
        self._refresh_task_started = False
        page.on_keyboard_event = self._on_page_key
        self.content = ft.Container(expand=True)
        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=92,
            group_alignment=-0.9,
            leading=ft.Container(
                padding=ft.Padding.only(top=12, bottom=16),
                content=ft.Column(
                    tight=True,
                    spacing=2,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Icon(ft.Icons.CASINO, size=30, color=ACCENT_GOLD),
                        ft.Text("BREAK", size=11, weight=ft.FontWeight.W_800),
                        ft.Text("LIST", size=11, weight=ft.FontWeight.W_800, color=ACCENT_GOLD),
                        ft.Container(height=8),
                        self._session_badge(),
                    ],
                ),
            ),
            destinations=[
                ft.NavigationRailDestination(
                    icon=item.icon, selected_icon=item.selected_icon, label=item.label
                )
                for item in NAV_ITEMS
            ],
            trailing=ft.Container(
                padding=ft.Padding.only(bottom=16),
                content=ft.Column(
                    tight=True,
                    spacing=2,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        self._lock_button(),
                        ft.Container(height=8),
                        ft.IconButton(
                            ft.Icons.POWER_SETTINGS_NEW,
                            tooltip="Exit Break List",
                            on_click=self._on_exit,
                        ),
                        ft.Text("Exit", size=12),
                    ],
                ),
            ),
            # Scrolls instead of cutting off the Exit button on small screens.
            scrollable=True,
            on_change=self._on_nav,
        )
        self.main = ft.Row(
            expand=True,
            spacing=0,
            controls=[self.rail, ft.VerticalDivider(width=1), self.content],
        )
        self.session: LoggedIn | None = None
        # The login screen first (start()); the app itself once logged in.
        self.root = ft.Container(expand=True, content=self.main)

    # ---------------------------------------------------------------- site (casino)
    def _session_badge(self) -> ft.Control:
        """Which casino this window works for (no user name shown); Log out → the login."""
        self.site_text = ft.Text(
            self.services.settings.load().site.title(),
            size=12,
            weight=ft.FontWeight.W_700,
            color=ft.Colors.ON_PRIMARY_CONTAINER,
        )
        return ft.Column(
            tight=True,
            spacing=2,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                    border_radius=ft.BorderRadius.all(12),
                    bgcolor=ft.Colors.PRIMARY_CONTAINER,
                    tooltip="The casino chosen at login",
                    content=self.site_text,
                ),
                ft.TextButton(
                    "Log out",
                    icon=ft.Icons.LOGOUT,
                    tooltip="Log out (e.g. to work for the other casino)",
                    on_click=lambda _: self.logout(),
                ),
            ],
        )

    def switch_site(self, site: str) -> None:
        if site == self.services.settings.load().site:
            return
        if self._current is not None:
            self._current.on_hide()
        self.services.switch_site(site)
        self.site_text.value = site.title()
        self.show(self.rail.selected_index or 0)

    # ---------------------------------------------------------------- start-up login
    def start(self) -> None:
        """Show the login screen (casino + user)."""
        self.root.content = self._login_screen()
        self.page.title = "Break List – log in"
        self.page.update()

    def _login_screen(self) -> ft.Control:
        site = ft.Dropdown(
            label="Casino",
            width=320,
            value=SITE_LIMASSOL,  # always Limassol by default
            options=[ft.DropdownOption(key=s, text=s.title()) for s in SITES],
        )
        user = ft.TextField(label="Username", width=320, autofocus=True)
        password = ft.TextField(
            label="Password", width=320, password=True, can_reveal_password=True
        )
        error = ft.Text("", color=ft.Colors.ERROR, size=13)

        def submit(_) -> None:
            chosen = site.value or SITE_LIMASSOL
            session = self.services.auth.login(chosen, user.value or "", password.value or "")
            if session is None:
                error.value = f"Wrong username or password for {chosen.title()}."
                password.value = ""
                self.page.update()
                return
            self.login_as(session)

        user.on_submit = submit
        password.on_submit = submit
        self.login_fields = SimpleNamespace(
            site=site, user=user, password=password, error=error, submit=submit
        )
        return ft.Container(
            expand=True,
            alignment=ft.Alignment.CENTER,
            content=ft.Card(
                content=ft.Container(
                    padding=ft.Padding.all(32),
                    content=ft.Column(
                        tight=True,
                        spacing=16,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(ft.Icons.CASINO, size=44, color=ACCENT_GOLD),
                            ft.Text("Break List", size=24, weight=ft.FontWeight.W_800),
                            ft.Text("Where are you working?", size=13),
                            site,
                            user,
                            password,
                            error,
                            ft.Row(
                                tight=True,
                                spacing=12,
                                controls=[
                                    ft.TextButton(
                                        "Exit",
                                        icon=ft.Icons.POWER_SETTINGS_NEW,
                                        on_click=self._on_exit,
                                    ),
                                    ft.FilledButton("Log in", icon=ft.Icons.LOGIN, on_click=submit),
                                ],
                            ),
                        ],
                    ),
                ),
            ),
        )

    def login_as(self, session: LoggedIn) -> None:
        self.session = session
        self.services.switch_site(session.site)
        self.unlocked = session.is_admin
        self.site_text.value = session.site.title()
        self._paint_lock()
        self.root.content = self.main
        self.show(0)
        self.start_background_tasks()

    def logout(self) -> None:
        if self._current is not None:
            self._current.on_hide()
        self.session = None
        self.unlocked = False
        self._paint_lock()
        self.start()

    def show(self, index: int) -> None:
        self.root.content = self.main
        if self._current is not None:
            self._current.on_hide()
        view = self._views.get(index)
        if view is None:
            view = NAV_ITEMS[index].view(self.page, self.services)
            view.switch_site = self.switch_site
            self._views[index] = view
        self.rail.selected_index = index
        self._current = view
        self.content.content = view.control
        site = self.services.settings.load().site.title()
        self.page.title = f"Break List – {site} – {NAV_ITEMS[index].label}"
        self.page.update()
        view.refresh()

    def _on_nav(self, e) -> None:
        index = e.control.selected_index
        if NAV_ITEMS[index].locked and not self.unlocked:
            # stay where we are until the login succeeds
            self.rail.selected_index = self._index_of_current()
            self.page.update()
            self.require_admin(lambda: self.show(index))
            return
        self.show(index)

    def _index_of_current(self) -> int:
        for index, view in self._views.items():
            if view is self._current:
                return index
        return 0

    # ---------------------------------------------------------------- admin lock
    def _lock_button(self) -> ft.Control:
        self.lock_icon = ft.IconButton(
            ft.Icons.LOCK,
            tooltip="Pages other than the break list need the admin login",
            on_click=self._on_lock_click,
        )
        self.lock_text = ft.Text("Locked", size=12)
        return ft.Column(
            tight=True,
            spacing=2,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[self.lock_icon, self.lock_text],
        )

    def _paint_lock(self) -> None:
        self.lock_icon.icon = ft.Icons.LOCK_OPEN if self.unlocked else ft.Icons.LOCK
        self.lock_icon.icon_color = ft.Colors.PRIMARY if self.unlocked else None
        self.lock_icon.tooltip = (
            "Unlocked – click to lock the admin pages again"
            if self.unlocked
            else "Pages other than the break list need the admin login"
        )
        self.lock_text.value = "Unlocked" if self.unlocked else "Locked"

    def _on_lock_click(self, _) -> None:
        if self.unlocked:
            self.lock()
        else:
            self.require_admin(lambda: None)

    def lock(self) -> None:
        self.unlocked = False
        self._paint_lock()
        if NAV_ITEMS[self._index_of_current()].locked:
            self.show(0)  # back to the break list
        else:
            self.page.update()

    def require_admin(self, then: Callable[[], None]) -> None:
        """Run ``then`` right away when unlocked, otherwise after a successful login."""
        if self.unlocked:
            then()
            return
        if self._current is not None:
            self._current.on_hide()  # the break list releases the keyboard
        user = ft.TextField(label="Username", width=300, autofocus=True)
        password = ft.TextField(
            label="Password", width=300, password=True, can_reveal_password=True
        )
        error = ft.Text("", color=ft.Colors.ERROR, size=12)

        def close() -> None:
            self.page.pop_dialog()

        def submit(_) -> None:
            if not self.services.auth.check(user.value or "", password.value or ""):
                error.value = "Wrong username or password."
                password.value = ""
                self.page.update()
                return
            close()
            self.unlocked = True
            self._paint_lock()
            self.page.update()
            then()

        user.on_submit = submit
        password.on_submit = submit
        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                icon=ft.Icon(ft.Icons.LOCK, size=32),
                title=ft.Text("Admin login"),
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    controls=[
                        ft.Text("Everything except the break list needs the admin login.", size=13),
                        user,
                        password,
                        error,
                    ],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=lambda _: close()),
                    ft.FilledButton("Log in", icon=ft.Icons.LOGIN, on_click=submit),
                ],
            )
        )

    # ---------------------------------------------------------------- daily roster refresh
    def start_background_tasks(self) -> None:
        if self._refresh_task_started or not hasattr(self.page, "run_task"):
            return
        self._refresh_task_started = True
        self.page.run_task(self._refresh_loop)

    async def _refresh_loop(self) -> None:
        """Once a minute: re-import the roster after midnight (once a day)."""
        while True:
            try:
                self.daily_refresh_tick()
            except Exception:
                log.exception("Automatic roster refresh failed")
            await asyncio.sleep(60)

    def daily_refresh_tick(self) -> None:
        report = self.services.auto_refresh.run_if_due()
        if report is None:
            return
        if self._current is not None and not self._current.is_busy():
            self._current.refresh()
        if report.imported or report.problems:
            toast(self.page, report.message)

    def _on_exit(self, _) -> None:
        confirm(
            self.page,
            "Exit Break List",
            "Close the application? Everything is already saved.",
            self.exit,
            confirm_text="Exit",
        )

    def exit(self) -> None:
        self.page.run_task(self._close_window)

    async def _close_window(self) -> None:
        # destroy() closes the desktop window for good (close() can be vetoed / left the
        # Python process waiting); the database needs no explicit closing (SQLite + commit
        # after every change).
        try:
            await self.page.window.destroy()
        except Exception:  # the window may already be gone while we wait for the answer
            log.debug("window destroy raised", exc_info=True)

    def _on_page_key(self, e) -> None:
        if self.root.content is not self.main:  # the login screen
            return
        if self._current is not None:
            self._current.on_page_key(e)
