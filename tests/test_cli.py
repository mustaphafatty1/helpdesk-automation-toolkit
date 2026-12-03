import json
import re

from helpdesk.cli import main
from helpdesk.passwords import verify_password
from helpdesk.sqlite_directory import open_database
from tests.conftest import DATA_DIR


def test_init_show_onboard_and_masked_password(tmp_path, capsys):
    db = tmp_path / "helpdesk.db"
    assert main(["init", "--db", str(db), "--data-dir", str(DATA_DIR)]) == 0
    assert main(["init", "--db", str(db), "--data-dir", str(DATA_DIR)]) == 2
    assert "already exists" in capsys.readouterr().err

    assert main(["init", "--db", str(db), "--data-dir", str(DATA_DIR), "--force"]) == 0
    capsys.readouterr()

    assert main(["show-user", "--db", str(db), "--username", "missing"]) == 2
    assert "No account named missing" in capsys.readouterr().err

    csv_path = DATA_DIR / "new_hires.csv"
    assert (
        main(
            [
                "onboard",
                "--db",
                str(db),
                "--csv",
                str(csv_path),
                "--policy",
                str(DATA_DIR / "department_policy.json"),
                "--ticket",
                "ONB-1001",
                "--actor",
                "a.tech",
            ]
        )
        == 0
    )
    hidden = capsys.readouterr().out
    assert "(hidden, pass --demo to print it)" in hidden
    assert "cdalton2" in hidden

    # A second database, so the demo run can reveal a password we can check.
    demo_db = tmp_path / "demo.db"
    assert main(["init", "--db", str(demo_db), "--data-dir", str(DATA_DIR)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "onboard",
                "--db",
                str(demo_db),
                "--csv",
                str(csv_path),
                "--policy",
                str(DATA_DIR / "department_policy.json"),
                "--ticket",
                "ONB-1001",
                "--actor",
                "a.tech",
                "--demo",
            ]
        )
        == 0
    )
    revealed = capsys.readouterr().out
    assert "Demo mode is on" in revealed
    passwords = re.findall(r"Temporary password: (\S+)", revealed)
    assert len(passwords) == 3
    with open_database(demo_db) as directory:
        hashes = [
            directory.password_hash_for(name) for name in ("akim", "nalvarez", "cdalton2")
        ]
        blob = demo_db.read_bytes()
        dumped = json.dumps([record.details for record in directory.list_audit()])
        for password, stored in zip(passwords, hashes, strict=True):
            assert verify_password(password, stored)
            assert password.encode() not in blob
            assert password not in dumped


def test_inventory_command_and_missing_database(tmp_path, capsys):
    missing = tmp_path / "missing.db"
    assert main(["list-users", "--db", str(missing)]) == 2
    assert "helpdesk init" in capsys.readouterr().err

    db = tmp_path / "helpdesk.db"
    assert main(["init", "--db", str(db), "--data-dir", str(DATA_DIR)]) == 0
    capsys.readouterr()
    output_dir = tmp_path / "reports"
    assert (
        main(
            [
                "inventory",
                "--db",
                str(db),
                "--input",
                str(DATA_DIR / "devices.json"),
                "--policy",
                str(DATA_DIR / "inventory_policy.json"),
                "--output-dir",
                str(output_dir),
                "--as-of",
                "2026-12-01",
                "--ticket",
                "RPT-1201",
                "--actor",
                "a.tech",
            ]
        )
        == 0
    )
    output = capsys.readouterr().out
    assert "7 devices: 6 need attention, 1 healthy." in output
    assert "Low disk: 3" in output
    assert (output_dir / "device-inventory.html").is_file()

    assert (
        main(
            [
                "inventory",
                "--db",
                str(db),
                "--input",
                str(DATA_DIR / "devices.json"),
                "--policy",
                str(DATA_DIR / "inventory_policy.json"),
                "--as-of",
                "March",
            ]
        )
        == 2
    )
    assert "--as-of" in capsys.readouterr().err
