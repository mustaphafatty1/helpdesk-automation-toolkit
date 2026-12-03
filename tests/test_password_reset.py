import pytest

from helpdesk.errors import AccountDisabled, IdentityCheckFailed
from helpdesk.offboarding import offboard_user
from helpdesk.password_reset import reset_password
from helpdesk.passwords import verify_password
from tests.conftest import NOW


def test_failed_check_does_not_change_the_account_or_say_which_fact_was_wrong(directory):
    before = directory.password_hash_for("lromero")
    with pytest.raises(IdentityCheckFailed) as caught:
        reset_password(
            directory,
            "lromero",
            employee_id="E99999",
            manager_last_name="Okonkwo",
            ticket="INC-3390",
            actor="a.tech",
            now=NOW,
        )
    message = str(caught.value)
    assert "lromero" in message
    assert "employee" not in message.casefold()
    assert "manager" not in message.casefold()
    assert directory.password_hash_for("lromero") == before
    user = directory.get_user("lromero")
    assert user.locked
    assert not user.must_change_password
    audit = directory.list_audit()[-1]
    assert audit.success is False
    assert audit.details == {"identity_check": "failed"}

    with pytest.raises(IdentityCheckFailed):
        reset_password(
            directory,
            "lromero",
            employee_id="E10023",
            manager_last_name="Wrong",
            ticket="INC-3390",
            actor="a.tech",
            now=NOW,
        )
    assert directory.password_hash_for("lromero") == before


def test_successful_reset_unlocks_and_forces_a_change(directory):
    before = directory.password_hash_for("lromero")
    result = reset_password(
        directory,
        "LROMERO",
        employee_id="e10023",
        manager_last_name="okonkwo",
        ticket="INC-3391",
        actor="a.tech",
        now=NOW,
    )
    assert result.unlocked
    assert result.must_change_password
    assert result.temporary_password not in repr(result)
    assert "temporary_password='***'" in repr(result)
    stored = directory.password_hash_for("lromero")
    assert stored != before
    assert verify_password(result.temporary_password, stored)
    assert result.temporary_password.encode() not in directory.path.read_bytes()
    user = directory.get_user("lromero")
    assert not user.locked
    assert user.must_change_password
    audit = directory.list_audit()[-1]
    assert audit.success
    assert audit.details["identity_check"] == "passed"
    assert audit.details["unlocked"] is True
    assert result.temporary_password not in str(audit.details)


def test_disabled_account_is_not_reset(directory):
    offboard_user(directory, "cdalton", ticket="OFF-2044", actor="a.tech", now=NOW)
    before = directory.password_hash_for("cdalton")
    with pytest.raises(AccountDisabled, match="disabled"):
        reset_password(
            directory,
            "cdalton",
            employee_id="E10025",
            manager_last_name="Okonkwo",
            ticket="INC-9",
            actor="a.tech",
            now=NOW,
        )
    assert directory.password_hash_for("cdalton") == before
    assert directory.get_user("cdalton").must_change_password is False
    assert directory.list_audit()[-1].details["result"] == "rejected_disabled"


def test_account_with_no_manager_cannot_pass_the_check(directory):
    with pytest.raises(IdentityCheckFailed):
        reset_password(
            directory,
            "sokonkwo",
            employee_id="E10021",
            manager_last_name="Okonkwo",
            ticket="INC-1",
            actor="a.tech",
            now=NOW,
        )
