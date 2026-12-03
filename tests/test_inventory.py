from datetime import date, datetime, timezone

import pytest

from helpdesk.errors import HelpdeskError
from helpdesk.inventory import (
    CsvDeviceSource,
    Device,
    JsonDeviceSource,
    build_report,
    export_inventory,
    version_older,
)
from helpdesk.policy import load_inventory_policy
from tests.conftest import DATA_DIR, NOW

AS_OF = date(2026, 12, 1)
EXPECTED_FLAGS = {
    "LAP-1042": set(),
    "LAP-1108": {"low_disk"},
    "LAP-0988": {"outdated_os"},
    "DSK-2210": {"stale_checkin"},
    "LAP-1302": {"low_disk", "outdated_os", "stale_checkin", "not_encrypted"},
    "MAC-0144": {"outdated_os"},
    "LAP-1510": {"low_disk"},
}


def _policy():
    return load_inventory_policy(DATA_DIR / "inventory_policy.json")


def _device(**overrides) -> Device:
    payload = {
        "hostname": "LAP-1",
        "os_name": "Windows 11",
        "os_version": "24H2",
        "last_checkin": date(2026, 11, 28),
        "disk_free_gb": 180,
        "disk_total_gb": 512,
        "assigned_user": "mpatel",
        "encryption_enabled": True,
    }
    payload.update(overrides)
    return Device(**payload)


def test_sample_export_flags_match_the_published_rules():
    findings = build_report(
        JsonDeviceSource(DATA_DIR / "devices.json").collect(),
        _policy(),
        as_of=AS_OF,
    )
    assert {item.device.hostname: set(item.flags) for item in findings} == EXPECTED_FLAGS


def test_version_comparison():
    assert version_older("21H2", "22H2")
    assert not version_older("22H2", "22H2")
    assert not version_older("24H2", "23H2")
    assert version_older("22H2", "23H2")
    assert version_older("13.6", "14.0")
    assert not version_older("14", "14.0")
    assert not version_older("14.6.1", "14.0")
    assert version_older("latest", "23H2")
    assert version_older("10.0.19045", "22H2")


def test_disk_and_checkin_boundaries():
    policy = _policy()
    as_of = AS_OF

    def flags(**overrides):
        return set(build_report([_device(**overrides)], policy, as_of=as_of)[0].flags)

    assert "low_disk" not in flags(disk_free_gb=30, disk_total_gb=200)
    assert "low_disk" in flags(disk_free_gb=29, disk_total_gb=200)
    assert "low_disk" not in flags(disk_free_gb=20, disk_total_gb=100)
    assert "low_disk" in flags(disk_free_gb=19, disk_total_gb=100)
    assert "stale_checkin" not in flags(last_checkin=date(2026, 11, 17))
    assert "stale_checkin" in flags(last_checkin=date(2026, 11, 16))
    assert "outdated_os" in flags(os_name="Ubuntu", os_version="24.04")
    assert "not_encrypted" in flags(encryption_enabled=False)


def test_csv_export_and_html_are_safe(tmp_path):
    from helpdesk.report import render_csv, render_html

    finding = build_report(
        [
            _device(
                hostname='=WEBSERVICE()',
                assigned_user="<script>",
                os_name="Windows 11",
                os_version="24H2",
            ),
            _device(hostname="{brace}", disk_free_gb=8, disk_total_gb=128),
        ],
        _policy(),
        as_of=AS_OF,
    )
    # The formula-looking name and the brace name are different devices.
    csv_text = render_csv(finding)
    assert "'=WEBSERVICE()" in csv_text
    assert "\n=WEBSERVICE()" not in csv_text
    html = render_html(finding, policy=_policy(), as_of=AS_OF, generated_at=NOW)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "{brace}" not in html
    assert "&#123;brace&#125;" in html
    assert "Low disk" in html
    assert "does not connect to Intune" in html


def test_bad_device_rows_are_rejected(tmp_path):
    path = tmp_path / "devices.csv"
    path.write_text(
        "hostname,os_name,os_version,last_checkin,disk_free_gb,disk_total_gb,"
        "assigned_user,encryption_enabled\n"
        "LAP-9,Windows 11,24H2,2026-11-01,20,10,mpatel,yes\n",
        encoding="utf-8",
    )
    with pytest.raises(HelpdeskError, match="disk_free_gb"):
        CsvDeviceSource(path).collect()


def test_export_writes_files_and_an_audit_row(directory, tmp_path):
    findings, csv_path, html_path = export_inventory(
        directory,
        JsonDeviceSource(DATA_DIR / "devices.json"),
        _policy(),
        as_of=AS_OF,
        output_dir=tmp_path / "reports",
        ticket="RPT-1201",
        actor="a.tech",
        now=datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc),
    )
    assert len(findings) == 7
    assert csv_path.read_text(encoding="utf-8").splitlines()[0].startswith("hostname,")
    assert "<title>Device inventory 2026-12-01</title>" in html_path.read_text(encoding="utf-8")
    audit = directory.list_audit()[-1]
    assert audit.action == "inventory"
    assert audit.details["flagged"] == 6
    assert audit.details["flag_counts"]["low_disk"] == 3
    healthy = html_path.read_text(encoding="utf-8").split("LAP-1042", 1)[1].split("</tr>", 1)[0]
    assert "Healthy" in healthy
    assert "Low disk" not in healthy
