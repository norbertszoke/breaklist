# Specification (part 1)

> English translation of the original brief. Further parts will be appended here.
> Implementation assumptions and open questions are at the end.

## Goal

A casino employee break list tool. The database must be SQLite and the program written in
Python, as a good-looking, modern desktop application. It goes into git (GitHub), is split into
modules and uses everything modern development needs.

## Available tools

Python 3.14.7, Flet 1.0.1, SQLite, SQLAlchemy 2.1.1, Alembic 1.20.0, Pydantic 2.13.5,
pytest 9.1.1, Ruff 0.16.9, qrcode 8.2, python-barcode 0.16.1, Pillow 12.3.0, pandas 3.0.6,
openpyxl 3.1.5, PyInstaller 6.22.3, Git 2.55.0, GitHub, Visual Studio Code, Pylance, GitLens,
SQLite Viewer, Claude Code 2.1.283.

## Requirements

### Stations

The app has its own SQLite database holding the available positions (stations) that can be
assigned. They must be editable somewhere in the options: add, delete, modify.

### History

Another table keeps the history: which position was assigned to whom on which day, so the
break list can be stepped back to another day graphically. The purpose is to produce workload
statistics later (details to follow).

### Roster import

The roster file (.xlsm) can be loaded by browsing. It tells who works in a given shift, when and
in which position; only the current month is ever needed.

- Column **A** holds the positions (roles), column **I** the names.
- From column **J** the days start: row 1 is the weekday, row 2 the date. Month and year are
  also in **I2**, so they do not have to be derived from the file name.
- Column **AS**: a `1` means the person can deal Texas Hold'em. Today such names are shown in
  light green (unless blue because they are a supervisor – only dealers get colored).
- Separately from the break list, the app must know who is a **VIP** staff member (their name
  is written in red). The database needs a table with the employees' names and IDs and whether
  they are on the VIP list.

### Roster code file

A roster code file can also be selected by browsing. Until another one is chosen, that file is
always used – it is always new and gets overwritten, so the path never has to be given again.

### Color manager

- Any color can be assigned to any position.
- Colors can also be set per group: for positions like BD37, BD39 … it must be possible to set
  "all BD" to a given color.
- In another dropdown a single position (e.g. BD347) can get its own color, which overrides the
  category color.
- A position with "no color" inherits its category's color, if there is one.
- **Highest priority: time spent in positions.** A work block usually lies between two BRs
  (except when someone finishes). Positions are 15-minute rotations. After 4 positions, the
  next 4 cells are **orange**; from the 9th position without a break the color is **dark
  brown**, until the next break.
- Everyone gets one **double break** per shift, marked as two consecutive BR cells; when given,
  the person's shift cell (column B) turns **yellow**.

### Lists and shifts

- So far the break list was made from a template file every day: dealers in the *pit1* folder,
  supervisors in *pit4*. From 07:00 to 15:00 supervisors and dealers are on one list (hence the
  blue and unmarked names on the photo). People must be movable freely between the two lists,
  because two separate lists are still needed.
- A shift is 8 or 10 hours. A 10-hour day is marked with `.1` after the shift: `7.1` is a
  10-hour shift, plain `7` is 8 hours.
- On the break list a **green** cell sits before the first position of the shift, and an
  **orange** cell where the person gets no new position because the shift ended. A person
  starting at 12:00 has a green cell at 11:45 and an orange cell at 20:00.

# Specification (part 2)

- **Automatic supervisor move** (Settings checkbox, can be switched on and off): supervisors
  whose shift starts before 15:00 are moved from the PIT4 list to PIT1 automatically.
- **Scrolling:** clearly visible scrolling, also by holding the left mouse button and dragging,
  both vertically and sideways.
- **Frozen names:** while scrolling sideways the names must stay in place, like Excel's frozen
  panes (shown on a video of the current break list file).
- **Selecting and hiding rows:** right-click a name to hide it – the whole row disappears.
  Several people can be selected with Ctrl + left click or by holding the left button and
  dragging; e.g. drag over 5 people, then hold Ctrl and add more one by one, keeping the first
  five. The selection can be removed the same way. Selected people can be hidden together, and
  hidden people can be brought back.

# Specification (part 3)

- No "brush" toolbar. Clicking a cell shows a text cursor in it and anything can be typed.
  While typing, the possible positions matching the text so far are offered from the full
  list, like a drop-down, and can be clicked – but picking is not mandatory.
- Pressing an arrow key moves to the next cell of the **break list** (not inside the offered
  list – this is important).
- The app must fill the screen, be resizable and responsive; the Exit button must always be
  reachable and work without errors.

# Specification (part 4)

- "Missing double break: N" should be clickable and list who has not had a double break yet.
- Instead of "employees / assigned slots": the number of employees with an active shift at the
  hour of the last "Send to monitor" – on the break list, between shift start and end, and not
  hidden. Add a "Send to monitor" button (its behaviour will be specified later). Drop the
  assigned-slots counter.
- Typing into a cell must be reliable (no jumping cursor, no changed letters).
- Role `HD` in roster column A: light grey name background instead of blue.
- Moving people between the pits must not make their background colors disappear.

# Specification (part 5)

- Selecting several people: keep selecting by holding the left mouse button and dragging;
  clicking names one by one (without Ctrl) adds them and does NOT drop the earlier selection;
  clicking a selected name removes it.
- Dragging the scrollbars must be smooth (no need to grab them several times).
- If someone is already in the last hour of the shift without a double break, "Missing double
  break" blinks; this attention can be switched on / off.
- Split view: a button to see PIT1 and PIT4 at the same time, divided in the middle, adapting
  to the size of the monitor.

# Specification (part 6)

- Split view: the two lists side by side (not above each other).
- A time (e.g. 07:15, 08:00) can be marked with the left mouse button; "Send to monitor" sends
  the assignments of the marked time.
- There is no "head dealer": show it as **HD**.
- A single click on a cell is enough to start typing into it; Enter, Tab and the arrow keys
  work the same way then.
- A sample roster code file to see how it works.

# Specification (part 7)

- While typing, the offered list can be walked with the arrow keys and Enter puts the
  highlighted position in and jumps to the cell below. The list must never be entered by
  force: "ar19" + Enter simply saves and moves one cell down. Only Arrow Down enters the
  narrowed list (e.g. "ar1" → AR17, AR18 …).

# Specification (part 8)

- Right-click on a selected person: an edit option to change the name and the shift.
- The arrow keys / Enter must only work inside the break list – never move around the rest of
  the program (e.g. Enter after picking a position opened the Colors page instead of going to
  the next row).
- Choose between **Nicosia** and **Limassol**. Limassol data comes from the roster .xlsm (as
  now); Nicosia data comes from the **ROSTER** table of **EVALUATION_TOOL_NICOSIA.accdb**.
- Explain how the data is stored so the program remembers it later (see README → "How the
  data is stored").

---

## Implementation assumptions

- **Role ≠ station.** Roster column A (EXP, SUP, HD, TH) is the role; BD346, UT110 etc. on the
  break list are stations. BR is a separate code (break).
- **Supervisor** = `SUP` in column A (extendable in Settings, e.g. `SUP, HD`).
- **Shared list:** with the automatic move switched on (default), supervisors starting before
  the cutoff (15:00) are on PIT1, the others on PIT4. Switching it off/on re-sorts every day.
  Moving someone by hand is stored per day and wins over the automatic rule until
  "Use automatic list" is chosen.
- **Hidden rows** are stored per day and list, so they stay hidden after a restart.
- **Typing:** Enter behaves like Arrow Down, Tab like Arrow Right (Shift+Tab left), Esc
  cancels the edit. Typed text is stored in upper case without spaces; unknown codes are
  allowed (they simply have no color). Emptying a cell clears it.
- Typing replaces the cell like in Excel and is read from the window's key events (no text
  field, so no focus problems). Only letters, digits, "-", "_" and "." can be typed. Delete
  clears the active cell, F2 edits the current value.
- The marked monitor time is a time of day shared by both lists; reopening a day restores the
  last sent time. "Active at" and the double-break attention use the last sent slot.
- The day-off meanings of R, S, H, EX, FEMG are still guesses.
- "Active at" uses the time of day of the last send for the viewed day and list (stored in the
  settings); before any send it uses the current time, but only for today.
- Selected rows keep their own colors and are marked with a frame instead.
- The window starts maximized (min. 800×520) and can be resized freely.
- A drag that starts on an already selected row removes the range from the selection.
- "Last hour" is measured at the same reference moment as "Active at" (last send to the
  monitor; before that, the current time on today's list).
- In split view the toolbar actions and the keyboard work on the list last clicked.
- **TH19, TH15** style codes: Texas shift starting 19:00 / 15:00 (8 hours, 10 with `.1`).
- **Days off:** R, S, H, EX, FEMG and every code that cannot be parsed. Unknown codes are
  listed after the import.
- **Block length:** only a BR resets the counter; an empty (unassigned) slot neither counts nor
  resets.
- **Roster code file:** for now only the path is stored and a preview is shown; interpreting its
  content waits for the next part of the specification.
- The Texas flag (column AS) is overwritten by every roster import; the VIP flag is not.
- The markers next to names (`##`, `**`, `#@`) are stored separately (`employees.markers`).

- **Edits:** a hand-edited name is kept for every day; a hand-edited shift only for that day.
  Both survive roster re-imports.
- **Keyboard:** while a cell is active, an invisible text field holds the keyboard focus so
  Enter / arrows cannot reach buttons or the menu.
- **Sites:** employees, stations, station categories and roster imports carry a site; lists,
  assignments, overrides follow the employee. Existing data became Limassol.
- **Nicosia ROSTER table:** its layout has not been seen yet. The importer recognises a "wide"
  table (one column per day, like the .xlsm) and a "long" table (date + shift code per row), with
  a "NAME, First 1234567" column or separate name and staff-ID columns. Access is read through
  ODBC (pyodbc + Microsoft Access driver).

# Specification (part 9)

- The Nicosia roster database must be browsable at any time (it was only visible after
  switching to Nicosia). Both import cards are now always on the Roster page; each imports into
  its own casino.

# Specification (part 10)

- The real roster code file (seen on a screenshot), Sheet1: **A** FULL NAME ("SURNAME First",
  no comma), **B** IDE (staff ID as a number), **C** ROCCO CODE (six digits written as
  `( 6 6 7 7 3 7 )`), **D** LAST UPDATE (month name), **E** CONCATENATED
  (`FULL NAME IDE ROCCO CODE`). The bracketed codes after the names on the break list are
  these Rocco codes. The demo file `demo_roster_codes.xlsx` follows this layout for the demo
  people (fictitious names, IDs and codes).

# Specification (part 11)

- The break list shows each name with the Rocco code after it, spaced like in the roster code
  file: `SMITH Anna 1234567 ( 6 6 7 7 3 7 )`. The code comes from the roster code file.

**Assumptions:** a person is matched by IDE (= staff ID, leading zeros ignored) when the surname
agrees too, otherwise by the full name (case, commas, dots and accents ignored). The file is
re-read when it changes (path, time or size). One roster code file serves both casinos. Can be
switched off in Settings → *Names on the break list*.

# Specification (part 12)

- **Overtime:** the orange end-of-shift cell stays orange, and the first overtime quarter is
  typed into it (same cell). Further overtime quarters follow in the next cells.
- People with the `##` marker may no longer do overtime officially: when an overtime position is
  typed for them after their shift, a popup asks whether that is really intended.
- **Admin lock:** every menu item except *Break list* and *Exit* needs a login (user `admin`).
- **Adding people:** a "+" row at the end of the break list asks for name and shift; staff ID and
  Rocco code are filled in when the person is found. Added rows survive re-importing the roster
  and can be removed by hand.
- **Daily refresh:** while the program is open, the roster is re-imported automatically once a
  day after midnight; the manual import stays.

**Assumptions (part 12):**

- Every slot from the shift end on counts as overtime. The first one (the end marker) keeps the
  orange end color even when it is written into; later ones get the normal colors, and the block
  length keeps counting (only a BR resets it).
- The overtime question comes for a new working position (not BR, not clearing) at / after the
  shift end; changing a position already confirmed does not ask again. The markers are set in
  Settings → Overtime (default `##`).
- The login is valid until *Lock* is clicked or the program is closed. The casino picker is locked
  too. Only a salted hash of the password is stored (`services/auth_service.py`).
- An added person is stored as a hand-edited shift flagged `added` (`shift_overrides.added`), plus
  a manual list membership (the list where "+" was clicked, changeable in the dialog). The person
  is looked up by staff ID, then by name among the employees, then in the roster code file (gives
  IDE + Rocco code); otherwise a new employee is created (without a known staff ID it gets an
  internal `ADD-0001` style number that is not shown). Someone already on that day's list cannot
  be added twice. *Remove added person* deletes that day's row and positions; an employee created
  only for it is deleted too.
- Daily refresh: Limassol = the last imported roster file, Nicosia = the saved Access database.
  It runs once per calendar day (right after midnight, or at the first start of the day), keeps
  everything entered by hand, and can be switched off in Settings.

# Specification (part 13)

- **Login at start-up:** the program first asks where it is used: a drop-down with **Limassol**
  (default) or Nicosia, a username and a password. Limassol: user `tglim`; Nicosia: user `tgnic`.
- `tglim` sees every pit except PIT 6; `tgnic` sees only PIT 6.
- **PIT 1 … PIT 9:** where "PIT 1 – Dealers" / "PIT 4 – Supervisors" stood, any pit can be chosen.
  PIT 1 and PIT 4 keep their titles; the others are just "PIT 2", "PIT 3" … People can be moved
  into any of them.

**Assumptions (part 13):**

- The pits belong to the casino: Limassol uses PIT 1–5 and 7–9, Nicosia PIT 6. Nicosia people
  land on PIT 6 automatically; memberships of a pit the casino does not use (older data) are put
  back on the automatic pit.
- `admin` can also log in at start-up (for either casino) and then has the admin pages unlocked.
  The casino can only be changed by logging out and in again (*Log out* in the menu); the Roster
  page can still import both casinos.
- Each pane title is a pit picker (with the number of people per pit). Split view shows two pits
  side by side (default PIT 1 and PIT 4); with a single pit (Nicosia) there is no split view.
- *Move to…* (selection bar / right-click) offers every other pit of the casino; with only one
  other pit it moves straight away.

# Specification (part 14)

- Arrow buttons on the scrollbars (one row / column per click), above all on the vertical one.
- After login only the casino name is shown in the menu, not the user name.
- *Add person* search: matches the beginning of the surname or of any first name, upper or lower
  case, from the first character on; every typed fragment narrows the list ("ab ja" → ABELLO
  Janine). Digits match the beginning of the staff ID. Up to 12 hits, surname matches first.

# Specification (part 15)

- "Missing double break" must only list the people who have not had their double break that day –
  not the whole list.

**Assumption:** counted are the people (not hidden) whose shift has **already started** and who
have no two BRs in a row: on today's list up to now, on a past day the whole day, on a future day
nobody. The list shows the shift and the name, **earliest shift start first** (they should get the
double break first); red = in the last hour of the shift.

# Specification (part 16)

- **Split view divider** can be dragged left / right (like Total Commander).
- **Send to monitor** opens a popup that sums up, for every pit, which time will be sent. By
  default every pit sends the marked time (marking 08:15 on PIT 1 marks it on PIT 4 too); in the
  popup any pit can be set to another (e.g. an earlier) time, and then that is sent.
- **Fill handle:** like Excel, a filled cell can be dragged sideways by its corner to copy the
  position into the cells passed (e.g. giving the same position several times).

**Assumptions (part 16):** the divider is limited to 15–85 % and remembered; double-click = half
and half. The popup lists the pits that have people that day plus the pits shown; each can be
ticked off; every pit can choose any time of that day's lists. The fill works within one row in
both directions, overwrites the cells passed, and asks once if it gives overtime to someone with
the no-overtime marker.

# Specification (part 17)

- After the name (before the Rocco code) the working time is shown: `##` = 10hr, otherwise 8hr;
  e.g. `#%` = 32hr can be shown as well. Overtime is not allowed for `##` (they work 10 hours).

**Assumption:** the labels come from the roster markers and are set in Settings → *Names on the
break list* (`## = 10hr, #% = 32hr`, "without one of these markers" = `8hr`). Other markers
(`**`, `#@`, `*`) show 8hr until they get a label there.

# Specification (part 18)

- HD hours must be followed **day by day** (in Excel this was a separate tab next to the break
  list with the day's sums), and **any day's break list** must be exportable.

**Assumptions (part 18):** HD hours = time on HD positions (codes starting with HD, e.g. HD10 –
set in Settings → Day summary), 15 minutes per cell. *Day summary* on the break list shows the
day's HD hours per person (most first) and per pit; *Export* writes an .xlsx for the viewed day:
a **Summary** sheet (every person: pit, shift, double break, HD / position / break hours, pit
totals as formulas; every time shown as **h:mm**, e.g. 3:45, never as decimal hours) and **one
sheet per pit** with the break list as on screen (colors, names /
times frozen). The last export folder is remembered.

# Specification (part 19)

- Which tab of the chosen roster file holds the shifts / positions? If it is not known, the program
  should ask which tab to read.

**Assumption:** when the file has several tabs, the program lists them (with the month found in
I2, and which one was open when the file was saved) and offers the roster tab first. The chosen
tab is remembered for *Re-import last file* and the nightly refresh; if the overwritten file no
longer has that tab, *Re-import* asks again and the nightly refresh finds the roster tab by
itself. *Choose tab…* asks again any time. A file with one tab is read straight away.

## Open questions

1. ~~Bracketed code after the names~~ – the ROCCO CODE, shown after the names (part 11). What do
   its digits mean (e.g. should they affect colors or assignments)?
2. ~~Name markers~~ – `##` = 10hr (no overtime), `#%` = 32hr. Still open: `**`, `#@`, `*`?
3. ~~What is in the roster code file~~ – see part 10. Is the Limassol file the same layout?
4. Does the break list still have to be exported to Excel (pit1 / pit4 folders)?
5. Which further workload statistics are needed (beyond the daily HD hours)? Monthly totals?
6. What exactly are the columns of the ROSTER table in EVALUATION_TOOL_NICOSIA.accdb? (A screenshot
   of *Show table* on the Roster page is enough.)
