"""PIT 1–9, which casino sees which pit, and the start-up logins."""

import pytest

from breaklist.domain.pits import (
    LISTS,
    default_pair,
    list_title,
    short_title,
    visible_lists,
)


def test_pit_titles_and_visibility():
    assert tuple(f"PIT{n}" for n in range(1, 10)) == LISTS
    assert list_title("PIT1") == "PIT 1 – Dealers"
    assert list_title("PIT4") == "PIT 4 – Supervisors"
    assert list_title("PIT7") == "PIT 7" and short_title("PIT4") == "PIT 4"
    assert visible_lists("NICOSIA") == ("PIT6",)
    assert "PIT6" not in visible_lists("LIMASSOL") and len(visible_lists("LIMASSOL")) == 8
    assert default_pair("LIMASSOL") == ("PIT1", "PIT4")
    assert default_pair("NICOSIA") == ("PIT6", "PIT6")


def test_logins(services):
    auth = services.auth
    assert auth.login("LIMASSOL", "tglim", "tglimassol").user == "tglim"
    assert auth.login("NICOSIA", " TGNIC ", "tgnicosia").site == "NICOSIA"
    assert auth.login("LIMASSOL", "tgnic", "tgnicosia") is None  # wrong casino
    assert auth.login("NICOSIA", "tglim", "tglimassol") is None
    assert auth.login("LIMASSOL", "tglim", "tgnicosia") is None
    admin = auth.login("NICOSIA", "admin", "melco")
    assert admin.is_admin and admin.site == "NICOSIA"
    assert not auth.login("LIMASSOL", "tglim", "tglimassol").is_admin
    assert auth.check("admin", "melco") and not auth.check("tglim", "tglimassol")


def test_nicosia_people_go_to_pit6_and_pits_are_checked(services, sample_roster, sample_month):
    services.roster.import_file(sample_roster)  # Limassol
    day = sample_month.replace(day=3)
    someone = services.breaklist.build_day(day, "PIT1").rows[0]
    services.breaklist.move_employees(day, [someone.employee_id], "PIT9")
    assert someone.employee_id in {
        r.employee_id for r in services.breaklist.build_day(day, "PIT9").rows
    }
    with pytest.raises(ValueError, match="Unknown list"):
        services.breaklist.move_employees(day, [someone.employee_id], "PIT6")
    with pytest.raises(ValueError, match="Unknown list"):
        services.breaklist.add_person(day, "NEW, One", "7", list_name="PIT6")

    services.switch_site("NICOSIA")
    services.roster.import_file(sample_roster, site="NICOSIA")
    grid = services.breaklist.build_day(day, "PIT6")
    assert grid.rows and grid.list_counts["PIT1"] == grid.list_counts["PIT4"] == 0
    added = services.breaklist.add_person(day, "NEW, Nicosia", "15")
    assert added.employee_id in {
        r.employee_id for r in services.breaklist.build_day(day, "PIT6").rows
    }
    with pytest.raises(ValueError, match="Unknown list"):
        services.breaklist.move_employees(day, [added.employee_id], "PIT1")


def test_old_nicosia_memberships_move_to_pit6(services, sample_roster, sample_month):
    """Data from before (Nicosia people on PIT1, even moved by hand) shows up on PIT 6."""
    from sqlalchemy import update

    from breaklist.db.models import ListMembership

    services.switch_site("NICOSIA")
    services.roster.import_file(sample_roster, site="NICOSIA")
    day = sample_month.replace(day=3)
    before = services.breaklist.build_day(day, "PIT6")
    with services.db.session() as session:  # as an older version would have stored it
        session.execute(
            update(ListMembership)
            .where(ListMembership.work_date == day)
            .values(list_name="PIT1", is_manual=True)
        )
    after = services.breaklist.build_day(day, "PIT6")
    assert {r.employee_id for r in after.rows} == {r.employee_id for r in before.rows}
    assert after.list_counts["PIT1"] == 0
