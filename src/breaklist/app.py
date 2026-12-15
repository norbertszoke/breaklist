"""Entry point: ``python -m breaklist`` or the ``breaklist`` command."""

from __future__ import annotations

import logging

import flet as ft

from breaklist.config import APP_NAME, data_dir
from breaklist.services.container import build_services
from breaklist.ui.shell import AppShell
from breaklist.ui.theme import apply_theme

log = logging.getLogger("breaklist")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(data_dir() / "breaklist.log", encoding="utf-8"),
        ],
    )


async def main(page: ft.Page) -> None:
    page.title = APP_NAME
    page.padding = 0
    # Start maximized so the app always fits the screen; the window stays resizable.
    page.window.min_width = 800
    page.window.min_height = 520
    page.window.resizable = True
    page.window.maximized = True

    services = build_services()
    apply_theme(page, services.settings.load().theme_mode)

    def on_error(e) -> None:
        # Errors raised inside the Flutter client (e.g. layout problems) end up here.
        log.error("UI error: %s", getattr(e, "data", e))

    page.on_error = on_error

    shell = AppShell(page, services)
    page.add(shell.root)
    shell.start()  # login: casino + user; the break list opens after it


def run() -> None:
    setup_logging()
    log.info("%s starting, data folder: %s", APP_NAME, data_dir())
    ft.run(main)


if __name__ == "__main__":
    run()
