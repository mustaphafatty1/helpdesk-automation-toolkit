"""Run the same commands the README tells a person to run."""

import os
import re
import subprocess
import sys

from helpdesk.passwords import verify_password
from helpdesk.sqlite_directory import open_database
from tests.conftest import DATA_DIR, ROOT


def _run(args: list[str], cwd):
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run(
        [sys.executable, "-m", "helpdesk", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_readme_commands_from_a_fresh_directory(tmp_path):
    data = tmp_path / "data"
    data.symlink_to(DATA_DIR, target_is_directory=True)

    def run(args: list[str]):
        completed = _run(args, tmp_path)
        return completed.returncode, completed.stdout, completed.stderr

    code, stdout, stderr = run(["init"])
    assert code == 0, stderr
    assert "sokonkwo" in stdout
    assert "lromero" in stdout

    code, stdout, stderr = run(
        ["onboard", "--csv", "data/new_hires_invalid.csv", "--ticket", "ONB-1002", "--actor", "a.tech"]
    )
    assert code == 2
    assert "No accounts were created." in stderr
    assert "Marketing" in stderr
    assert "akim" not in stdout

    code, stdout, stderr = run(
        [
            "onboard",
            "--csv",
            "data/new_hires.csv",
            "--ticket",
            "ONB-1001",
            "--actor",
            "a.tech",
            "--demo",
        ]
    )
    assert code == 0, stderr
    assert "Created 3 accounts from data/new_hires.csv for ticket ONB-1001." in stdout
    assert "cdalton2" in stdout
    assert "Demo mode is on" in stdout
    passwords = re.findall(r"Temporary password: (\S+)", stdout)
    assert len(passwords) == 3

    code, stdout, stderr = run(["show-user", "--username", "cdalton2"])
    assert code == 0, stderr
    assert "Casey Dalton (cdalton2)" in stdout
    assert "E10029" in stdout
    assert "Must change password: yes" in stdout

    code, stdout, stderr = run(
        ["offboard", "--username", "cdalton", "--ticket", "OFF-2044", "--actor", "a.tech"]
    )
    assert code == 0, stderr
    assert "Offboarded Chris Dalton (cdalton)." in stdout
    assert "Groups removed: All-Staff, Engineering, VPN-Users" in stdout
    assert "Licenses reclaimed: Microsoft 365 E3 (M365-E3), Visio Plan 2 (VISIO)" in stdout

    code, stdout, stderr = run(["show-user", "--username", "cdalton"])
    assert code == 0, stderr
    assert "Enabled: no" in stdout
    assert "Groups: (none)" in stdout
    assert "Licenses: (none)" in stdout

    code, stdout, stderr = run(
        ["offboard", "--username", "cdalton", "--ticket", "OFF-2045", "--actor", "a.tech"]
    )
    assert code == 0, stderr
    assert "already disabled" in stdout

    code, stdout, stderr = run(
        [
            "reset-password",
            "--username",
            "lromero",
            "--employee-id",
            "E10023",
            "--manager-last-name",
            "Wrong",
            "--ticket",
            "INC-3390",
            "--actor",
            "a.tech",
        ]
    )
    assert code == 2
    assert "Identity check failed for lromero. The account was not changed." in stderr

    code, stdout, stderr = run(
        [
            "reset-password",
            "--username",
            "lromero",
            "--employee-id",
            "E10023",
            "--manager-last-name",
            "Okonkwo",
            "--ticket",
            "INC-3391",
            "--actor",
            "a.tech",
            "--demo",
        ]
    )
    assert code == 0, stderr
    assert "Unlocked Luis Romero (lromero)" in stdout
    reset_passwords = re.findall(r"Temporary password: (\S+)", stdout)
    assert len(reset_passwords) == 1

    code, stdout, stderr = run(["show-user", "--username", "lromero"])
    assert code == 0, stderr
    assert "Locked: no" in stdout
    assert "Must change password: yes" in stdout

    code, stdout, stderr = run(
        [
            "inventory",
            "--as-of",
            "2026-12-01",
            "--output-dir",
            "reports",
            "--ticket",
            "RPT-1201",
            "--actor",
            "a.tech",
        ]
    )
    assert code == 0, stderr
    assert "Device inventory as of 2026-12-01" in stdout
    assert "7 devices: 6 need attention, 1 healthy." in stdout
    assert "Low disk: 3" in stdout
    assert "Outdated OS: 3" in stdout
    assert "Stale check-in: 2" in stdout
    assert "Not encrypted: 1" in stdout
    assert (tmp_path / "reports" / "device-inventory.csv").is_file()
    assert (tmp_path / "reports" / "device-inventory.html").is_file()

    code, stdout, stderr = run(["audit"])
    assert code == 0, stderr
    assert "password reset" in stdout
    assert "identity_check" in stdout
    for password in passwords + reset_passwords:
        assert password not in stdout
        assert password.encode() not in (tmp_path / "helpdesk.db").read_bytes()

    with open_database(tmp_path / "helpdesk.db") as directory:
        assert verify_password(passwords[0], directory.password_hash_for("akim"))
        assert verify_password(reset_passwords[0], directory.password_hash_for("lromero"))
        assert directory.get_user("cdalton").enabled is False
