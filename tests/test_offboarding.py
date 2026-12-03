import pytest

from helpdesk.errors import UserNotFound
from helpdesk.offboarding import offboard_user
from tests.conftest import NOW


def test_offboard_disables_and_reclaims_access(directory):
    result = offboard_user(
        directory, "cdalton", ticket="OFF-2044", actor="a.tech", now=NOW
    )
    assert result.status == "offboarded"
    assert result.groups_removed == ("All-Staff", "Engineering", "VPN-Users")
    assert result.licenses_reclaimed == ("M365-E3", "VISIO")

    user = directory.get_user("CDALTON")
    assert user is not None
    assert not user.enabled
    assert user.groups == ()
    assert user.licenses == ()
    assert user.disabled_at == "2026-12-03T15:00:00+00:00"

    audit = directory.list_audit()[-1]
    assert audit.action == "offboard"
    assert audit.details["groups_removed"] == ["All-Staff", "Engineering", "VPN-Users"]
    assert audit.details["licenses_reclaimed"] == ["M365-E3", "VISIO"]
    assert audit.success

    again = offboard_user(
        directory, "cdalton", ticket="OFF-2045", actor="a.tech", now=NOW
    )
    assert again.status == "already_disabled"
    assert again.groups_removed == ()
    assert directory.get_user("cdalton").disabled_at == "2026-12-03T15:00:00+00:00"
    second_audit = directory.list_audit()[-1]
    assert second_audit.details["status"] == "already_disabled"
    assert second_audit.details["licenses_reclaimed"] == []


def test_offboard_clears_leftover_access_on_a_disabled_account(directory):
    user = directory.get_user("pnair")
    user.enabled = False
    user.disabled_at = "2026-01-01T00:00:00+00:00"
    with directory.transaction():
        directory.update_user(user)

    result = offboard_user(
        directory, "pnair", ticket="OFF-9", actor="a.tech", now=NOW
    )
    assert result.status == "offboarded"
    assert result.licenses_reclaimed == ("M365-E3",)
    cleaned = directory.get_user("pnair")
    assert cleaned.disabled_at == "2026-01-01T00:00:00+00:00"
    assert cleaned.groups == ()
    assert cleaned.licenses == ()


def test_offboard_unknown_user(directory):
    with pytest.raises(UserNotFound, match="ghost"):
        offboard_user(directory, "ghost", ticket="OFF-1", actor="a.tech", now=NOW)
    assert directory.list_audit() == []
