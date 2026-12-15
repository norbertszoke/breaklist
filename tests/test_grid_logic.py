from breaklist.ui.grid.selection import RowSelection
from breaklist.ui.grid.viewport import StepAccumulator, Viewport, offset_for_thumb, thumb_metrics

ORDER = [10, 11, 12, 13, 14, 15]


def test_click_toggles_without_dropping_others():
    s = RowSelection()
    s.click(11)
    s.click(13)  # no Ctrl needed: clicking adds
    assert s.selected == {11, 13}
    s.click(11)  # clicking a selected name removes only that one
    assert s.selected == {13}
    s.click(13)
    assert s.selected == set()


def test_drag_adds_then_clicks_add_and_drag_on_selected_removes():
    s = RowSelection()
    s.start_drag(0, ORDER)
    s.drag_to(4, ORDER)  # drag over 5 people
    s.end_drag()
    assert s.ordered(ORDER) == [10, 11, 12, 13, 14]

    s.click(15)  # keep them and add one more by clicking
    assert len(s) == 6

    s.start_drag(1, ORDER)  # a drag starting on a selected name removes the range
    s.drag_to(2, ORDER)
    s.end_drag()
    assert s.ordered(ORDER) == [10, 13, 14, 15]

    s.start_drag(2, ORDER)  # starting on an unselected name adds (and keeps the rest)
    s.drag_to(1, ORDER)  # dragging upwards works too
    assert s.ordered(ORDER) == [10, 11, 12, 13, 14, 15]


def test_prune_and_clamped_drag():
    s = RowSelection()
    s.start_drag(-5, ORDER)
    s.drag_to(99, ORDER)
    assert len(s) == len(ORDER)
    s.prune([10, 11])
    assert s.selected == {10, 11}


def test_viewport_clamps_and_resizes():
    v = Viewport(total_rows=30, total_cols=60, visible_rows=10, visible_cols=20)
    assert v.scroll(rows=5, cols=50)
    assert (v.row_offset, v.col_offset) == (5, 40)  # 60 - 20
    assert not v.scroll(cols=1)  # already at the end
    assert v.resize(width=54 * 30, height=26 * 25, row_h=26, col_w=54)
    assert (v.visible_rows, v.visible_cols) == (25, 30)
    assert (v.row_offset, v.col_offset) == (5, 30)
    v.ensure_col_visible(2)
    assert v.col_offset == 2


def test_step_accumulator_keeps_remainder():
    acc = StepAccumulator(54)
    assert acc.feed(30) == 0
    assert acc.feed(30) == 1  # 60 px → 1 step, 6 px kept
    assert acc.feed(-60) == -1


def test_scrollbar_math_roundtrip():
    length, pos = thumb_metrics(total=100, visible=20, offset=40, track=400)
    assert length == 80 and pos == 160
    assert offset_for_thumb(pos, 100, 20, 400) == 40
    assert thumb_metrics(total=10, visible=20, offset=0, track=400) == (400, 0.0)


def test_suggest_and_normalize():
    from breaklist.ui.grid.editing import normalize_entry, step, suggest

    codes = ["BR", "IN1", "IN10", "BD346", "SRX290", "PIT"]
    assert suggest("in", codes) == ["IN1", "IN10"]
    assert suggest("34", codes) == ["BD346"]  # "contains" matches come after prefix ones
    assert suggest("", codes, limit=2) == ["BR", "IN1"]
    assert normalize_entry(" bd 346 ") == "BD346"
    assert normalize_entry("  ") is None
    assert step(0, 0, -1, -1, rows=5, cols=5) == (0, 0)
    assert step(4, 4, 1, 1, rows=5, cols=5) == (4, 4)


def test_attention_in_last_hour_without_double_break():
    from datetime import datetime

    from breaklist.domain.coloring import CellKind, CellStyle
    from breaklist.services.breaklist_service import GridRow

    row = GridRow(
        employee_id=1, full_name="X", staff_no="1", role="EXP", shift_code="7",
        list_name="PIT1", is_supervisor=False, can_deal_texas=False,
        shift_window=(datetime(2026, 8, 5, 7), datetime(2026, 8, 5, 15)),
        cells=[CellStyle(kind=CellKind.EMPTY)], double_break=False,
    )  # fmt: skip
    assert not row.needs_double_break_attention(datetime(2026, 8, 5, 13, 59))
    assert row.needs_double_break_attention(datetime(2026, 8, 5, 14, 0))
    assert not row.needs_double_break_attention(datetime(2026, 8, 5, 15, 0))  # shift over
    row.double_break = True
    assert not row.needs_double_break_attention(datetime(2026, 8, 5, 14, 30))


def test_scrollbar_follows_the_pointer_absolutely():
    from types import SimpleNamespace

    from breaklist.ui.grid.scrollbar import THICKNESS, ScrollBar

    moves = []
    bar = ScrollBar(vertical=True, on_change=moves.append)
    bar.configure(total=100, visible=20, offset=0, track=400 + 2 * THICKNESS)  # thumb 0..80 px

    def ev(y):
        return SimpleNamespace(local_position=SimpleNamespace(x=0, y=y))

    bar._on_drag_start(ev(40))  # grab the middle of the thumb
    bar._on_drag(ev(200))  # thumb start at 160 px → offset 40, in one move
    assert moves[-1] == 40
    bar.configure(total=100, visible=20, offset=40, track=400 + 2 * THICKNESS)
    bar._on_drag(ev(1000))  # past the end → last page
    assert moves[-1] == 80

    moves.clear()
    bar.configure(total=100, visible=20, offset=0, track=400 + 2 * THICKNESS)
    bar._on_drag_start(ev(360))  # press on the empty track: jump there right away
    assert moves and moves[-1] > 60


def test_key_char():
    from breaklist.ui.grid.editing import key_char

    assert [key_char(k) for k in ("a", "B", "7", "Numpad 3", "-", ".")] == [
        "A", "B", "7", "3", "-", ".",
    ]  # fmt: skip
    for key in ("Arrow Down", "Enter", "Tab", "Shift Left", " ", "ö", "Numpad Enter", None):
        assert key_char(key) is None


def test_scrollbar_arrows_step_one_and_stop_at_the_ends():
    import pytest

    pytest.importorskip("flet")
    from breaklist.ui.grid.scrollbar import THICKNESS, ScrollBar

    moves = []
    bar = ScrollBar(vertical=True, on_change=moves.append)
    assert bar.control.controls[0] is bar.back and bar.control.controls[-1] is bar.forward
    bar.configure(total=50, visible=10, offset=0, track=300)
    assert bar.track == 300 - 2 * THICKNESS  # the arrows take room from the track
    bar.back.on_click(None)  # already at the top
    bar.forward.on_click(None)
    assert moves == [1]
    bar.configure(total=50, visible=10, offset=40, track=300)
    bar.step(1)  # already at the end
    assert moves == [1]

    side = ScrollBar(vertical=False, on_change=moves.append)
    side.configure(total=20, visible=5, offset=3, track=200)
    side.back.on_click(None)
    assert moves == [1, 2]
