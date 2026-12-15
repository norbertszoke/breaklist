# Break List

Casino employee break list – a modern desktop app in Python (Flet + SQLite).

- Import the monthly roster (.xlsm) → employees and daily shifts
- Break list grid in 15-minute slots, day stepping, PIT 1 – PIT 9 lists
- Type straight into the cells (station suggestions while typing, arrow keys move like in Excel)
- Automatic coloring: shift start/end, BR, double break, long blocks (orange → brown)
- Station editor, category and per-station colors
- Employee list with VIP and Texas flags
- Two casinos: Limassol (roster .xlsm) and Nicosia (Access database), kept apart
- Every assignment is kept as history; **Day summary** (HD hours) and **Excel export** of any day
- Overtime in the orange end-of-shift cell, with a warning for people who may not do overtime (`##`)
- Add people to a day's list by hand (kept across re-imports), remove them again
- Login at start-up: choose Limassol / Nicosia; each casino sees its own pits (PIT 1–9)
- Admin login for everything except the break list
- Automatic roster refresh once a day after midnight

## Quick start (Windows + VS Code)

1. Unzip, then in VS Code **File → Open Folder…** → the `breaklist` folder.
2. Accept the recommended extensions when asked.
3. **Terminal → Run Task… → "Set up environment (.venv)"** (or double-click `setup.bat`).
   It creates `.venv` with Python 3.14, installs everything and writes a demo roster to
   `samples/demo_roster_aug26.xlsm`.
4. Check that the `.venv` interpreter is selected (bottom right in VS Code; otherwise
   `Ctrl+Shift+P` → *Python: Select Interpreter* → `.venv`).
5. **F5** → "Start Break List".
6. In the app: **Roster** → *Create & load demo data* → **Break list** → *Go to Wed, 05 Aug 2026*.
   (Or *Browse roster…* to import a real roster.)

From a terminal:

```bat
.venv\Scripts\activate
python -m breaklist
```

## Demo data

`src/breaklist/devtools/demo_data.py` builds an August 2026 roster in exactly the same layout
as the real "08. August Roster Limassol.xlsm" (role in A, hour categories in B–F, transport,
couple, name + staff ID in I, month in I2, days from J, Texas flag in AS). The roles, markers
and the shift codes of days 1–8 are transcribed from the roster photo; days 9–31 repeat the
weekly pattern. The people of the break list photo are added too, and the break list of
**Wed 5 Aug 2026** is filled with the 12:30–14:45 assignments from that photo.

`demo_roster_codes.xlsx` is a roster code file in the layout of the real one (Sheet1: FULL NAME,
IDE, ROCCO CODE `( 6 6 7 7 3 7 )`, LAST UPDATE, CONCATENATED) for every demo person.

All names, staff IDs and codes are **fictitious** look-alikes, so the generator can be committed.

```bat
python -m breaklist.devtools.demo_data          :: writes samples\demo_roster_aug26.xlsm + demo_roster_codes.xlsx
python -m breaklist.devtools.demo_data --load   :: also loads it into data\breaklist.db
```

## Using the app

| Page | What it does |
|---|---|
| **Login** | At start: **Casino** (Limassol by default / Nicosia), username, password – Limassol `tglim`, Nicosia `tgnic`. Limassol sees every pit except PIT 6, Nicosia only PIT 6. *Log out* (under the casino name in the menu) brings the login back, e.g. to work for the other casino. |
| **Break list** | Day picker (◀ ▶, calendar, *Today*); the **pit picker above the list** (where *PIT 1 – Dealers* is) shows any pit of the casino: PIT 1 – Dealers, PIT 2, PIT 3, PIT 4 – Supervisors … PIT 9, with the number of people. **Click a cell once and type** – like Excel, no second click needed. While typing, the matching stations appear under the cell – you don't have to use them: `AR19` + **Enter** saves and jumps one cell down. To pick from the list, press **Arrow Down** (↑/↓ move in the list, Arrow Up above the first item leaves it), then **Enter** puts the highlighted station in and jumps one cell down; a click on a suggestion works too. Left / Right / Tab / Shift+Tab save and move sideways; arrows without typing just move the active cell. Backspace corrects, Delete clears the cell, F2 edits the current value, Esc cancels (a second Esc leaves the grid). The name / shift columns and the time header are frozen like Excel's *Freeze Panes*. Scroll with the wheel (Shift + wheel = sideways), by dragging the cells, or with the scrollbars (their arrow buttons step one row / column). |
| ↳ overtime | The orange end-of-shift cell stays orange; type the **first overtime quarter into it**, the next quarters into the following cells. For people with the `##` marker (no more overtime officially) a popup asks first. |
| ↳ adding people | Click **＋ Add person…** below the last name (or right-click → *Add person…*): name (type the beginning of the surname or a first name, any case – the list narrows with every character, e.g. `ab ja`; known people come from the employees and the roster code file, and staff ID and Rocco code are filled in), shift, list. Only for that day, kept when the roster is re-imported. Right-click → **Remove added person…** takes it off again. |
| ↳ names | Shown as `NAME STAFFID 10hr ( 6 6 7 7 3 7 )`: the working time from the name markers (`##` = 10hr, `#%` = 32hr, otherwise 8hr – set in Settings), then the Rocco code spaced, like in the roster code file. The Rocco code comes from the roster code file (matched by IDE or by name; re-read when the file is overwritten). Switch it off in Settings → *Names on the break list*. |
| ↳ editing a person | Right-click a name → **Edit name / shift…**: the name change is kept for every day, the shift change only for that day; both survive re-imports (*Back to roster* undoes them). Edited values are shown in italics (shift with `*`), the tooltip shows the roster's values. |
| ↳ selecting rows | On the names: click = add to the selection, click a selected name = remove it (no Ctrl needed), drag = add a range (a drag starting on a selected name removes the range), Ctrl + A = all, Esc = clear. Selected rows get a ✓ and a frame but keep their colors. Right-click a name for the menu: hide, **move to another pit** (any PIT of the casino), back to the automatic list. *Hidden (N)* brings hidden people back. |
| ↳ split view | *Split view* shows two pits side by side (PIT 1 and PIT 4 first; each has its own pit picker). **Drag the middle line** left / right to make one list wider (double-click: half and half). Remembered. |
| ↳ day summary / export | **Day summary** shows the day's HD hours (time on HD… positions, per person and per pit). **Export** saves the viewed day as an Excel file: a *Summary* sheet (HD / position / break time per person as h:mm, e.g. 3:45, pit totals) and one sheet per pit with the break list in its colors. Step to any earlier day first to export that one. |
| ↳ fill handle | The active, filled cell has a small square in its bottom-right corner: **drag it sideways** to copy that position into the cells passed (like Excel). |
| ↳ monitor | **Click a time in the header** (e.g. 07:15) to choose the slot *Send to monitor* sends; it is highlighted in both lists. **Send to monitor** shows a summary: every pit with the time it will send (the marked time by default) – change any pit's time there if needed, then *Send*. The monitor display itself is not connected yet; the sent times are recorded. |
| ↳ status line | Per list: **Active at HH:MM: N** – people not hidden and on shift at the last sent slot (before the first send: now, if it is today). **Missing double break: N** – people whose shift has already started (today: until now; a past day: the whole day) and who have had no two BRs in a row; click for the list; it **blinks** when someone is in the last hour of the shift without a double break (can be switched off in Settings). |
| 🔒 **Admin login** | Every page except *Break list* (and *Exit*) asks for the admin login (user `admin`) once; *Locked / Unlocked* in the menu shows the state, clicking it locks again. `admin` can also log in at start-up. The password is stored only as a hash in `src/breaklist/services/auth_service.py`. |
| **Roster** | Both import cards are always shown and each imports into its own casino, whichever one is shown. **Limassol – monthly roster (.xlsm):** *Browse roster…* – if the file has several tabs, it asks which one to read (the tab with a month in I2 is offered first) and remembers it; *Re-import last file* for quick refreshes; *Choose tab…* to pick another tab. **Nicosia – roster database (.accdb):** *Browse database…* → `EVALUATION_TOOL_NICOSIA.accdb`, *Show table* to check what the program sees in the `ROSTER` table, then *Import*. *Showing: Limassol / Nicosia* (top right) switches the casino shown in the whole app. Imported months per casino. Roster code file (set once, path remembered; shows how many people got a Rocco code). Demo data. |
| **Employees** | Search, VIP list (shown only here, not on the break list), Texas flag. |
| **Stations** | Add, edit, delete, active/inactive. The category comes from the code's leading letters (BD346 → BD). |
| **Colors** | Category color (e.g. every BD…), per-station color (overrides it), system colors. |
| **Settings** | Overtime markers (default `##`), daily automatic roster refresh (on by default: once a day after midnight Limassol re-imports the last roster file, Nicosia the saved database), orange/brown thresholds, supervisor roles, automatic move of supervisors starting before 15:00 from PIT4 to PIT1 (checkbox + cutoff hour), theme. |

### Coloring rules

Priority, strongest first:

1. **Block length** since the last BR: positions 1–4 normal, 5–8 **orange**, 9+ **brown** until the next BR.
2. The station's **own color**.
3. The station **category's color**.
4. No color.

Other markers:

- The 15 minutes before the shift are **green**, the end of the shift is **orange**
  (shift 12: 11:45 green, 20:00 orange).
- Two BRs in a row = double break → the *Shift* cell turns **yellow**.
- `7` = 8 hours from 07:00, `7.1` = 10 hours from 07:00.

## Project layout

```
breaklist/
├─ src/breaklist/
│  ├─ domain/           pure business logic (no DB / UI) – the most heavily tested part
│  │  ├─ shifts.py        shift codes: "7", "7.1", "TH19" → start, length, markers
│  │  ├─ coloring.py      coloring rules
│  │  ├─ names.py         "ABANGAN, Mary Roxan ## 1013079" → name, staff ID, markers
│  │  ├─ slots.py         15-minute slots
│  │  └─ stations.py      categories (BD346 → BD), color inheritance
│  ├─ db/
│  │  ├─ models.py        SQLAlchemy tables
│  │  ├─ session.py       connection, transactions
│  │  ├─ migrate.py       automatic migration at startup
│  │  └─ migrations/      Alembic migrations
│  ├─ importers/        roster .xlsm / Access readers, roster code file (Rocco codes)
│  ├─ services/         connects domain + DB (this is what the UI calls)
│  ├─ ui/               Flet UI (shell + views + shared widgets)
│  │  └─ grid/            frozen-pane break list grid, scrollbars, selection logic
│  ├─ devtools/         demo roster (from the photos) and random sample roster
│  ├─ schemas.py        Pydantic: settings, validated inputs
│  ├─ config.py         paths
│  └─ app.py            entry point
├─ tests/               pytest (domain, import, services, migrations, demo data, UI smoke)
├─ docs/spec.md         the specification + assumptions + open questions
├─ scripts/             exe build, new migration, first git commit
├─ CLAUDE.md            project guide for Claude Code
└─ setup.bat / run.bat
```

### How the data is stored (what the program remembers)

Everything is in **one SQLite file**: `data\breaklist.db` in the project folder (for the built
exe: `%LOCALAPPDATA%\BreakList\breaklist.db`). It is written immediately after every change –
there is no "Save" button and nothing is lost when the program is closed. Open it in VS Code with
the SQLite Viewer to look inside. **Back it up by copying this one file** (with the program
closed).

| Table | What it remembers |
|---|---|
| `employees` | site (LIMASSOL / NICOSIA), staff ID, name from the roster, **hand-edited name**, role, markers, Texas, **VIP** |
| `roster_entries` | each person's shift code for each day (from the last import of that month) |
| `roster_imports` | which roster / database was imported, for which site and month, and when |
| `shift_overrides` | shifts **edited by hand** on the break list (per person and day; win over the roster); `added` = person **added by hand** to that day |
| `list_memberships` | per day: PIT1 or PIT4, moved by hand?, **hidden**? |
| `assignments` | **the break list itself / history**: day, person, 15-minute slot, station or BR (the code is kept even if the station is renamed or deleted later) |
| `stations`, `station_categories` | the stations of each site and their colors |
| `settings` | all settings as JSON: current site, file paths (Limassol roster, Nicosia database, roster code file), colors, thresholds, split view, monitor times sent … |

**Re-importing a roster** replaces only that site's roster data of that month. Assignments,
hidden rows, list moves, VIP flags, hand edits (names and shifts) and added people are kept. The
same happens at the automatic refresh after midnight.

**Limassol and Nicosia** are kept apart: each has its own employees, stations, imports and break
lists in the same file. Which one is shown is chosen at login (Log out → log in for the other one).

The schema is created / upgraded automatically at start-up (Alembic migrations), so updating the
program never loses data.

## Development

| Task | How |
|---|---|
| Tests | *Run Task → Run tests*, or the VS Code Testing panel |
| Lint / format | automatic on save (Ruff), or *Run Task → Ruff* |
| Start with an empty database | F5 → "Start Break List – empty sandbox database" (`data/sandbox`) |
| EXE | *Run Task → Build EXE* → `dist\BreakList.exe` |

### Git and GitHub

`.gitignore` excludes the database, the log and **every .xlsm / .xlsx / .csv file** – real
rosters contain real names and staff IDs and must not end up on GitHub. Keep the repo **private**.

```bat
scripts\git_first_commit.bat
gh repo create casino-breaklist --private --source . --push
```

`.github/workflows/ci.yml` runs Ruff and the tests on every push.

### With Claude Code

`CLAUDE.md` describes the project rules (layers, commands, conventions), `docs/spec.md` the
specification. Append the next part of the specification to `docs/spec.md` and ask Claude Code
to work from it.
