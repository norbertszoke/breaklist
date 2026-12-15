"""Common base class for the views."""

from __future__ import annotations

import logging
from collections.abc import Callable

import flet as ft

from breaklist.services.container import Services
from breaklist.ui.widgets import toast

log = logging.getLogger(__name__)


class View:
    """A screen behind one navigation item.

    ``control`` is the root control to display, ``refresh()`` reloads the data
    (called whenever the navigation item is opened).
    """

    title: str = ""

    def __init__(self, page: ft.Page, services: Services) -> None:
        self.page = page
        self.services = services
        # Set by the app shell: show another casino (LIMASSOL / NICOSIA).
        self.switch_site: Callable[[str], None] | None = None
        self.control: ft.Control = self.build()

    def build(self) -> ft.Control:
        raise NotImplementedError

    def refresh(self) -> None:
        """Reload data – nothing to do by default."""

    def on_page_key(self, e) -> None:
        """Window-wide key presses while this view is shown – ignored by default."""

    def on_hide(self) -> None:
        """Called before another page (or another site) is shown."""

    # ---------------------------------------------------------------- helpers
    def is_busy(self) -> bool:
        """True while the user is in the middle of something a refresh would disturb."""
        return False

    def notify(self, message: str) -> None:
        toast(self.page, message)

    def fail(self, message: str, exc: Exception | None = None) -> None:
        if exc is not None:
            log.exception(message)
            message = f"{message}: {exc}"
        toast(self.page, message, error=True)

    def update(self) -> None:
        self.page.update()
