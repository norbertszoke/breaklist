# CLAUDE.md – Break List project guide

Casino employee break list desktop app. Specification: `docs/spec.md` (assumptions and open
questions at the end). For a new requirement, update that file first.

## Environment

- Windows, Python 3.14, virtual environment: `.venv` (set up with `setup.bat`)
- Versions pinned in `pyproject.toml`: Flet 1.0.1, SQLAlchemy 2.1.1, Alembic 1.20.0,
  Pydantic 2.13.5, openpyxl 3.1.5, pytest 9.1.1, Ruff 0.16.9, PyInstaller 6.22.3

## Commands

```bat
.venv\Scripts\python.exe -m breaklist                          :: start the app
.venv\Scripts\python.exe -m breaklist.devtools.demo_data --load :: demo roster + break list
.venv\Scripts\python.exe -m pytest                             :: tests
.venv\Scripts\ruff.exe check . --fix                           :: lint
.venv\Scripts\ruff.exe format .                                :: format
scripts\new_migration.bat "description"                        :: new Alembic migration
scripts\build_exe.bat                                          :: dist\BreakList.exe
```

## Architecture – dependency direction: ui → services → (domain, db, importers)

- `domain/` pure functions and dataclasses. Must not import `db`, `services` or `ui`.
  Every new business rule goes here, with unit tests.
- `db/models.py` typed SQLAlchemy 2.x models. Schema changes **only** through an Alembic
  migration (`--autogenerate`, then review). `tests/test_migrations.py` checks they match.
- `services/` is the only layer that opens sessions (`with db.session() as s:`). It returns
  DTOs to the UI, never ORM objects.
- `ui/` Flet 1.0 views. Calls services only. Every view derives from `View` in
  `ui/views/base.py` (`build()`, `refresh()`) and is registered in `NAV_ITEMS` in
  `ui/shell.py`. `tests/test_ui_smoke.py` builds every view and runs Flet's validation.
- `ui/grid/` the break list grid. It does NOT use Flet's native scrolling: it renders a fixed
  pool of cells and re-paints them per scroll step, so the frozen name column / time header
  can never drift. The scroll math (`viewport.py`) and the row selection (`selection.py`)
  are plain Python with unit tests in `tests/test_grid_logic.py`. Cells are edited in place:
  `editing.py` (suggestions, key → move mapping) is pure; the window-wide key events come in
  through `page.on_keyboard_event` (routed by `ui/shell.py` to `View.on_page_key`), because
  they arrive even while the cell's text field has the focus.
- **Sites:** LIMASSOL / NICOSIA. `employees`, `stations`, `station_categories`,
  `roster_imports` have a `site` column; services filter by `settings.site` (passed in as a
  `site()` callable). Anything hanging off an employee is site-specific automatically.
  Nicosia's roster comes from an Access DB (`importers/access_roster.py`, pyodbc).
- **Login / pits:** `AppShell.start()` shows the login (casino + user, `services/auth_service.py`);
  `login_as` switches the site. Pits PIT1–PIT9 and who sees which: `domain/pits.py`
  (`visible_lists(site)`: Nicosia → PIT6, Limassol → the rest). The break list has two panes
  (`"left"`, `"right"`), each with its own pit picker.
- **Admin lock:** `NavItem.locked` (all but Break list); `AppShell.require_admin(then)` asks for
  the login (`services/auth_service.py`, salted PBKDF2 hash) once per session.
- **Daily roster refresh:** `AppShell._refresh_loop` (started by `start_background_tasks`) calls
  `services.auto_refresh.run_if_due()` every minute; the rule is `domain/schedule.py`.
- **Overtime / added people:** overtime rules in `domain/coloring.py`
  (`is_overtime_slot`, `needs_overtime_warning`); added people are `ShiftOverride.added` rows
  (`BreakListService.add_person` / `remove_added_person`).
- `schemas.py` Pydantic models (settings, validation of user input).
- `devtools/demo_data.py` realistic demo roster (layout and shifts from the real file,
  fictitious names). Keep it in sync if the roster layout changes.

## Flet 1.0 notes (differs from the old 0.2x API)

- Start: `ft.run(main)`; buttons: `ft.Button("text")` / `content=`; no `ElevatedButton`
- Dialogs/SnackBar: `page.show_dialog(dlg)`, close with `page.pop_dialog()`
- File picker: `files = await ft.FilePicker().pick_files(...)` (in an async handler)
- Dropdown: `ft.DropdownOption(key=, text=)`, event `on_select`
- Helpers: `ft.Padding.all()`, `ft.Border.all()`, `ft.BorderRadius.all()`, `ft.Alignment.CENTER`
- **Never** put an `expand` child into a `Row(wrap=True)` / `Column(wrap=True)`: Flutter renders
  a huge grey error box in release mode. `tests/test_ui_smoke.py` checks this rule.
- Keyboard: the grid reads keys from `page.on_keyboard_event`; while a cell is active an invisible
  TextField (`key_sink`) holds the focus so Enter / arrows never reach buttons or the rail.
- Exit: `await page.window.destroy()`; client-side errors are logged via `page.on_error`.
- A scrolling `Column` needs a bounded height (expand / height); the smoke test checks it.

## Conventions

- Everything in English: UI text, identifiers, comments, docs.
- Line length 100, Ruff rules in `pyproject.toml`.
- Real roster / break list files and the database must **never** be committed (personal
  data). Use the fictitious data from `breaklist.devtools` for tests.
- Every new feature gets tests; the whole suite must be green before committing.
