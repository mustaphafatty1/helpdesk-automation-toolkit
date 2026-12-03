from pathlib import Path

import pytest

from helpdesk.errors import BatchRejected
from helpdesk.onboarding import onboard_file
from helpdesk.passwords import verify_password
from helpdesk.policy import load_department_policies
from tests.conftest import DATA_DIR, NOW


def _policies():
    return load_department_policies(DATA_DIR / "department_policy.json")


def test_sample_company_and_new_hire_batch(directory):
    users = {user.username: user for user in directory.list_users()}
    assert list(users) == [
        "sokonkwo",
        "mpatel",
        "lromero",
        "pnair",
        "cdalton",
        "nshah",
    ]
    assert users["lromero"].locked
    assert users["mpatel"].licenses == ("M365-E5",)
    assert users["mpatel"].groups == (
        "All-Staff",
        "IT",
        "VPN-Users",
        "Helpdesk-Operators",
    )
    assert users["cdalton"].licenses == ("M365-E3", "VISIO")
    assert directory.password_hash_for("mpatel").startswith("pbkdf2_sha256$")

    results = onboard_file(
        directory,
        DATA_DIR / "new_hires.csv",
        _policies(),
        ticket="ONB-1001",
        actor="a.tech",
        now=NOW,
    )
    by_username = {result.username: result for result in results}
    assert list(by_username) == ["akim", "nalvarez", "cdalton2"]
    casey = by_username["cdalton2"]
    assert casey.employee_id == "E10029"
    assert casey.email == "cdalton2@northwind.example"
    assert casey.groups == ("All-Staff", "Engineering", "VPN-Users")
    assert casey.licenses == ("M365-E3", "VISIO")
    assert casey.temporary_password not in repr(casey)
    assert "temporary_password='***'" in repr(casey)
    assert verify_password(casey.temporary_password, directory.password_hash_for("cdalton2"))

    stored = directory.get_user("cdalton2")
    assert stored is not None
    assert stored.must_change_password
    assert stored.enabled
    assert not stored.locked
    audit = directory.list_audit()
    assert [record.target for record in audit] == ["akim", "nalvarez", "cdalton2"]
    for record, result in zip(audit, results, strict=True):
        assert record.success
        assert result.temporary_password not in str(record.details)
        assert "temporary_password" not in record.details


def test_invalid_sample_csv_writes_nobody(directory):
    before = [user.username for user in directory.list_users()]
    with pytest.raises(BatchRejected) as caught:
        onboard_file(
            directory,
            DATA_DIR / "new_hires_invalid.csv",
            _policies(),
            ticket="ONB-1002",
            actor="a.tech",
            now=NOW,
        )
    message = str(caught.value)
    assert "No accounts were created." in message
    assert "Marketing" in message
    assert "nobody" in message
    assert [user.username for user in directory.list_users()] == before
    assert directory.list_audit() == []


def test_department_match_is_case_insensitive(directory, tmp_path):
    csv_path = tmp_path / "hires.csv"
    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date\n"
        "Riley,Kim,engineering,Junior Admin,sokonkwo,2026-12-08\n",
        encoding="utf-8",
    )
    results = onboard_file(
        directory,
        csv_path,
        _policies(),
        ticket="ONB-1003",
        actor="a.tech",
        now=NOW,
    )
    assert results[0].department == "Engineering"
    assert results[0].username == "rkim"


def test_explicit_employee_id_and_collision(directory, tmp_path):
    csv_path = tmp_path / "ids.csv"
    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date,employee_id\n"
        "Riley,Kim,IT,Analyst,sokonkwo,2026-12-08,E10027\n"
        "Quinn,Kim,IT,Analyst,sokonkwo,2026-12-08,\n"
        "Alex,Kim,Sales,Representative,sokonkwo,2026-12-08,E10021\n",
        encoding="utf-8",
    )
    with pytest.raises(BatchRejected, match="E10021 is already in use"):
        onboard_file(
            directory,
            csv_path,
            _policies(),
            ticket="ONB-1004",
            actor="a.tech",
            now=NOW,
        )
    assert directory.get_user("rkim") is None

    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date,employee_id\n"
        "Riley,Kim,IT,Analyst,sokonkwo,2026-12-08,E10027\n"
        "Quinn,Kim,IT,Analyst,sokonkwo,2026-12-08,\n",
        encoding="utf-8",
    )
    results = onboard_file(
        directory,
        csv_path,
        _policies(),
        ticket="ONB-1004",
        actor="a.tech",
        now=NOW,
    )
    assert [(item.username, item.employee_id) for item in results] == [
        ("rkim", "E10027"),
        ("qkim", "E10028"),
    ]


def test_disabled_manager_is_rejected(directory, tmp_path):
    from helpdesk.offboarding import offboard_user

    offboard_user(directory, "sokonkwo", ticket="OFF-1", actor="a.tech", now=NOW)
    csv_path = tmp_path / "hires.csv"
    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date\n"
        "Riley,Kim,IT,Analyst,sokonkwo,2026-12-08\n",
        encoding="utf-8",
    )
    with pytest.raises(BatchRejected, match="disabled"):
        onboard_file(
            directory,
            csv_path,
            _policies(),
            ticket="ONB-1005",
            actor="a.tech",
            now=NOW,
        )


def test_two_new_daltons_get_the_next_suffixes(directory, tmp_path):
    csv_path = tmp_path / "daltons.csv"
    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date\n"
        "Casey,Dalton,Engineering,Support,sokonkwo,2026-12-08\n"
        "Cora,Dalton,Engineering,Support,sokonkwo,2026-12-08\n",
        encoding="utf-8",
    )
    results = onboard_file(
        directory,
        csv_path,
        _policies(),
        ticket="ONB-1006",
        actor="a.tech",
        now=NOW,
    )
    assert [item.username for item in results] == ["cdalton2", "cdalton3"]


def test_batch_rolls_back_when_a_write_fails(directory, monkeypatch):
    calls = {"count": 0}
    original = directory.write_audit

    def flaky(record):
        calls["count"] += 1
        if calls["count"] == 2:
            raise RuntimeError("disk full")
        original(record)

    monkeypatch.setattr(directory, "write_audit", flaky)
    before = [user.username for user in directory.list_users()]
    with pytest.raises(RuntimeError, match="disk full"):
        onboard_file(
            directory,
            DATA_DIR / "new_hires.csv",
            _policies(),
            ticket="ONB-1001",
            actor="a.tech",
            now=NOW,
        )
    assert [user.username for user in directory.list_users()] == before


def test_accented_name_from_csv(directory, tmp_path: Path):
    csv_path = tmp_path / "hires.csv"
    csv_path.write_text(
        "first_name,last_name,department,title,manager_username,start_date\n"
        "José,Nuñez,HR,Coordinator,sokonkwo,2026-12-08\n",
        encoding="utf-8",
    )
    results = onboard_file(
        directory,
        csv_path,
        _policies(),
        ticket="ONB-1007",
        actor="a.tech",
        now=NOW,
    )
    assert results[0].username == "jnunez"
    assert results[0].email == "jnunez@northwind.example"
