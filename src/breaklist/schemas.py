"""Pydantic models: application settings and validated inputs."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator

from breaklist.domain.coloring import ColorRules
from breaklist.domain.pits import LIST_PIT1, LIST_PIT4, LIST_PIT6, LISTS  # noqa: F401

HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def validate_hex(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    value = value.strip()
    if not value.startswith("#"):
        value = "#" + value
    if not HEX_COLOR.match(value):
        raise ValueError(f"Invalid color: {value!r} (expected format: #RRGGBB)")
    return value.upper()


class AppSettings(BaseModel):
    """Settings stored as JSON in the ``settings`` table."""

    # Which casino the app is showing: LIMASSOL (roster .xlsm) or NICOSIA (Access database).
    site: str = "LIMASSOL"
    roster_code_path: str | None = None
    last_roster_path: str | None = None  # Limassol roster (.xlsm)
    nicosia_db_path: str | None = None  # Nicosia: EVALUATION_TOOL_NICOSIA.accdb
    nicosia_table: str = "ROSTER"

    orange_after: int = Field(default=4, ge=1, le=40)
    brown_after: int = Field(default=8, ge=1, le=60)

    color_orange: str = "#FB8C00"
    color_brown: str = "#6D4C41"
    color_break: str = "#FFE45C"
    color_start_marker: str = "#43A047"
    color_end_marker: str = "#F4511E"
    color_double_break: str = "#FFE45C"
    color_supervisor: str = "#64B5F6"
    color_texas: str = "#A5D6A7"
    color_head_dealer: str = "#D9D9D9"
    color_vip_text: str = "#E53935"

    supervisor_roles: list[str] = Field(default_factory=lambda: ["SUP"])
    head_dealer_roles: list[str] = Field(default_factory=lambda: ["HD"])
    # Supervisors whose shift starts before the cutoff are moved from PIT4 to PIT1.
    auto_move_early_supervisors: bool = True
    early_supervisor_cutoff_hour: int = Field(default=15, ge=1, le=24)
    theme_mode: str = "system"  # system | light | dark
    # Blink "Missing double break" when someone is in the last hour of the shift without one.
    double_break_attention: bool = True
    # Break list: Rocco code from the roster code file after the names, e.g. "( 6 6 7 7 3 7 )".
    show_rocco_codes: bool = True
    # Working-time label after the names (before the Rocco code), from the roster markers.
    marker_labels: dict[str, str] = Field(default_factory=lambda: {"##": "10hr", "#%": "32hr"})
    default_hours_label: str = "8hr"  # people without one of those markers
    # Station categories counted as HD time in the daily summary (HD10 → HD).
    hd_categories: list[str] = Field(default_factory=lambda: ["HD"])
    last_export_dir: str | None = None  # where the last Excel export was saved
    roster_sheet: str | None = None  # the tab of the Limassol roster file to read
    # Name markers of people who may no longer do overtime officially (asked before overtime).
    no_overtime_markers: list[str] = Field(default_factory=lambda: ["##"])
    # Re-import the roster files once a day after midnight while the app is open.
    auto_refresh_daily: bool = True
    last_auto_refresh: date | None = None

    def is_no_overtime(self, markers: str | None) -> bool:
        return bool(markers) and any(m and m in markers for m in self.no_overtime_markers)

    # Break list: show PIT1 and PIT4 at the same time.
    split_view: bool = False
    # Split view: share of the width the left list gets (the divider can be dragged).
    split_ratio: float = Field(default=0.5, ge=0.15, le=0.85)

    @field_validator(
        "color_orange",
        "color_brown",
        "color_break",
        "color_start_marker",
        "color_end_marker",
        "color_double_break",
        "color_supervisor",
        "color_texas",
        "color_head_dealer",
        "color_vip_text",
    )
    @classmethod
    def _hex(cls, value: str) -> str:
        result = validate_hex(value)
        if result is None:
            raise ValueError("The color cannot be empty")
        return result

    # "YYYY-MM-DD|PIT1" → ISO time of the last "Send to monitor" for that day and list.
    monitor_sent: dict[str, str] = Field(default_factory=dict)

    @field_validator("site")
    @classmethod
    def _site(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in ("LIMASSOL", "NICOSIA"):
            raise ValueError("Site must be LIMASSOL or NICOSIA")
        return value

    @field_validator("supervisor_roles", "head_dealer_roles")
    @classmethod
    def _roles(cls, value: list[str]) -> list[str]:
        return [v.strip().upper() for v in value if v.strip()]

    @field_validator("brown_after")
    @classmethod
    def _brown_after_orange(cls, value: int, info) -> int:
        orange = info.data.get("orange_after", 4)
        if value < orange:
            raise ValueError("The brown threshold cannot be lower than the orange threshold")
        return value

    def color_rules(self) -> ColorRules:
        return ColorRules(
            orange_after=self.orange_after,
            brown_after=self.brown_after,
            color_orange=self.color_orange,
            color_brown=self.color_brown,
            color_break=self.color_break,
            color_start_marker=self.color_start_marker,
            color_end_marker=self.color_end_marker,
            color_double_break=self.color_double_break,
        )

    def is_supervisor_role(self, role: str | None) -> bool:
        return bool(role) and role.strip().upper() in self.supervisor_roles

    def is_head_dealer_role(self, role: str | None) -> bool:
        return bool(role) and role.strip().upper() in self.head_dealer_roles


class StationInput(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    category: str | None = Field(default=None, max_length=20)
    color: str | None = None
    active: bool = True

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = "".join(value.split()).upper()
        if not value:
            raise ValueError("The station code cannot be empty")
        if value == "BR":
            raise ValueError("BR is reserved (break)")
        if not re.fullmatch(r"[A-Z0-9_\-]+", value):
            raise ValueError("Only letters, digits, - and _ are allowed")
        return value

    @field_validator("category")
    @classmethod
    def _category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = "".join(value.split()).upper()
        return value or None

    @field_validator("color")
    @classmethod
    def _color(cls, value: str | None) -> str | None:
        return validate_hex(value)
