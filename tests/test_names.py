import pytest

from breaklist.domain.names import parse_roster_name


@pytest.mark.parametrize(
    ("raw", "name", "staff_no", "markers"),
    [
        ("ABANGAN, Mary Roxan ## 1013079", "ABANGAN, Mary Roxan", "1013079", "##"),
        ("ALEKSIEVA, Zoya 0091749", "ALEKSIEVA, Zoya", "0091749", ""),
        ("BANDZALADZE, Ana #@ ** 1007011", "BANDZALADZE, Ana", "1007011", "#@ **"),
        ("ARAPI, Maria * 0091179", "ARAPI, Maria", "0091179", "*"),
        ("AGATHOKLEOUS, Stefanos #% 1010574", "AGATHOKLEOUS, Stefanos", "1010574", "#%"),
    ],
)
def test_parse_roster_name(raw, name, staff_no, markers):
    parsed = parse_roster_name(raw)
    assert parsed is not None
    assert (parsed.full_name, parsed.staff_no, parsed.markers) == (name, staff_no, markers)


@pytest.mark.parametrize("raw", [None, "", "Aug-26", "SEND TO DATABASE"])
def test_rejects_non_names(raw):
    assert parse_roster_name(raw) is None


def test_name_search_by_the_beginning_of_any_name():
    from breaklist.domain.names import name_match_rank

    name = "ABELLO, Janine Fleur P."
    assert name_match_rank("a", name) == 0
    assert name_match_rank("Abe", name) == 0
    assert name_match_rank("abello", name) == 0
    assert name_match_rank("j", name) == 1  # a first name
    assert name_match_rank("JAN", name) == 1
    assert name_match_rank("fle", name) == 1
    assert name_match_rank("ab ja", name) == 0  # several fragments, any order
    assert name_match_rank("jan ab", name) == 1
    assert name_match_rank("bel", name) is None  # only the beginning of a word
    assert name_match_rank("abx", name) is None
    assert name_match_rank("ab ab", name) is None  # one word cannot match twice
    assert name_match_rank("é", "ÉVA, Kiss") == 0  # accents ignored
    assert name_match_rank("109", name, "1090102") == 2  # staff ID
    assert name_match_rank("", name) is None


def test_hours_label_from_the_markers():
    from breaklist.domain.names import hours_label

    labels = {"##": "10hr", "#%": "32hr"}
    assert hours_label("##", labels, "8hr") == "10hr"
    assert hours_label("#%", labels, "8hr") == "32hr"
    assert hours_label("", labels, "8hr") == "8hr"
    assert hours_label(None, labels, "8hr") == "8hr"
    assert hours_label("**", labels, "8hr") == "8hr"  # not in the table
    assert hours_label("## *", labels) == "10hr"
    assert hours_label("#", {"#": "x", "##": "10hr"}) == "x"
    assert hours_label("##", {"#": "x", "##": "10hr"}) == "10hr"  # the longer marker first
