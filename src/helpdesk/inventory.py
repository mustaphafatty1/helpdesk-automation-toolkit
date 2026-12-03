"""Device compliance flags.

Thresholds come from the inventory policy file, and the report date is an
argument, so the same export produces the same flags in a test and in a demo.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from helpdesk.directory import DirectoryBackend
from helpdesk.errors import HelpdeskError
from helpdesk.load import load_json
from helpdesk.models import AuditRecord, InventoryPolicy, format_timestamp

FLAG_ORDER = ("low_disk", "outdated_os", "stale_checkin", "not_encrypted")
FLAG_LABELS = {
    "low_disk": "Low disk",
    "outdated_os": "Outdated OS",
    "stale_checkin": "Stale check-in",
    "not_encrypted": "Not encrypted",
}

_FEATURE = re.compile(r"^(\d+)H([12])$", re.IGNORECASE)
_DOTTED = re.compile(r"^\d+(?:\.\d+){0,3}$")


@dataclass(frozen=True)
class Device:
    hostname: str
    os_name: str
    os_version: str
    last_checkin: date
    disk_free_gb: float
    disk_total_gb: float
    assigned_user: str
    encryption_enabled: bool


@dataclass(frozen=True)
class DeviceFinding:
    device: Device
    flags: tuple[str, ...]
    disk_free_percent: float

    @property
    def needs_attention(self) -> bool:
        return bool(self.flags)


class DeviceSource(Protocol):
    """Something that can collect device rows.

    The JSON and CSV sources read an export. A live collector (Intune, an
    RMM, a local agent) would implement ``collect`` the same way. This
    repository only ships the file readers.
    """

    def collect(self) -> list[Device]:
        """Return the devices this source knows about."""


class JsonDeviceSource:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def collect(self) -> list[Device]:
        payload = load_json(self.path)
        if not isinstance(payload, list):
            raise HelpdeskError(f"{self.path} must be a JSON list of devices.")
        devices: list[Device] = []
        for index, item in enumerate(payload, start=1):
            devices.append(_device_from_mapping(item, label=f"{self.path}[{index}]"))
        return devices


class CsvDeviceSource:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def collect(self) -> list[Device]:
        try:
            text = self.path.read_text(encoding="utf-8-sig")
        except FileNotFoundError as exc:
            raise HelpdeskError(
                f"Could not find {self.path}. Run commands from the repository root."
            ) from exc
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames:
            raise HelpdeskError(f"{self.path} needs a header row.")
        devices: list[Device] = []
        for index, row in enumerate(reader, start=1):
            if row is None or all(not (value or "").strip() for value in row.values()):
                continue
            devices.append(
                _device_from_mapping(
                    {key: value for key, value in row.items() if key},
                    label=f"{self.path} row {index}",
                )
            )
        return devices


def source_for(path: Path) -> DeviceSource:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return JsonDeviceSource(path)
    if suffix == ".csv":
        return CsvDeviceSource(path)
    raise HelpdeskError(f"{path} must be a .json or .csv device export.")


def build_report(
    devices: list[Device], policy: InventoryPolicy, *, as_of: date
) -> list[DeviceFinding]:
    hostnames: set[str] = set()
    findings: list[DeviceFinding] = []
    for device in sorted(devices, key=lambda item: item.hostname.casefold()):
        folded = device.hostname.casefold()
        if folded in hostnames:
            raise HelpdeskError(f"Device export lists {device.hostname!r} more than once.")
        hostnames.add(folded)
        flags: list[str] = []
        percent = device.disk_free_gb / device.disk_total_gb * 100
        if (
            percent < policy.low_disk_free_percent
            or device.disk_free_gb < policy.low_disk_free_gb
        ):
            flags.append("low_disk")
        minimum = policy.minimum_for(device.os_name)
        if minimum is None or version_older(device.os_version, minimum):
            flags.append("outdated_os")
        age_days = (as_of - device.last_checkin).days
        if age_days > policy.stale_checkin_days:
            flags.append("stale_checkin")
        if not device.encryption_enabled:
            flags.append("not_encrypted")
        findings.append(
            DeviceFinding(
                device=device,
                flags=tuple(flags),
                disk_free_percent=percent,
            )
        )
    return findings


def version_older(current: str, minimum: str) -> bool:
    """True when ``current`` is below ``minimum``.

    Windows feature updates look like ``22H2``. Other systems use dotted
    numbers (``14.6``). A value we cannot read counts as outdated so it
    shows up in the report instead of passing quietly.
    """
    left = _parse_version(current)
    right = _parse_version(minimum)
    if left is None or right is None or left[0] != right[0]:
        return True
    current_parts, minimum_parts = left[1], right[1]
    width = max(len(current_parts), len(minimum_parts))
    current_full = current_parts + (0,) * (width - len(current_parts))
    minimum_full = minimum_parts + (0,) * (width - len(minimum_parts))
    return current_full < minimum_full


def export_inventory(
    directory: DirectoryBackend,
    source: DeviceSource,
    policy: InventoryPolicy,
    *,
    as_of: date,
    output_dir: Path,
    ticket: str,
    actor: str,
    now: datetime,
) -> tuple[list[DeviceFinding], Path, Path]:
    # Local import: report.py reads the flag names defined in this module.
    from helpdesk.report import write_reports

    findings = build_report(source.collect(), policy, as_of=as_of)
    csv_path, html_path = write_reports(
        findings, output_dir, policy=policy, as_of=as_of, generated_at=now
    )
    counts = {
        flag: sum(1 for item in findings if flag in item.flags) for flag in FLAG_ORDER
    }
    with directory.transaction():
        directory.write_audit(
            AuditRecord(
                timestamp=format_timestamp(now),
                actor=actor,
                action="inventory",
                target="device-inventory",
                ticket=ticket,
                success=True,
                details={
                    "as_of": as_of.isoformat(),
                    "csv": csv_path.as_posix(),
                    "devices": len(findings),
                    "flag_counts": counts,
                    "flagged": sum(1 for item in findings if item.needs_attention),
                    "html": html_path.as_posix(),
                },
            )
        )
    return findings, csv_path, html_path


def _parse_version(value: str) -> tuple[str, tuple[int, ...]] | None:
    text = value.strip()
    feature = _FEATURE.fullmatch(text)
    if feature:
        return "feature", (int(feature.group(1)), int(feature.group(2)))
    if _DOTTED.fullmatch(text):
        return "dotted", tuple(int(part) for part in text.split("."))
    return None


def _device_from_mapping(raw: object, *, label: str) -> Device:
    if not isinstance(raw, dict):
        raise HelpdeskError(f"{label} must be an object.")
    try:
        hostname = _text(raw, "hostname", label=label)
        os_name = _text(raw, "os_name", label=label)
        os_version = _text(raw, "os_version", label=label)
        checkin = date.fromisoformat(_text(raw, "last_checkin", label=label))
        free = float(raw["disk_free_gb"])
        total = float(raw["disk_total_gb"])
        assigned = _text(raw, "assigned_user", label=label)
        encrypted = _bool_field(raw.get("encryption_enabled"), label=label)
    except KeyError as exc:
        raise HelpdeskError(f"{label} is missing {exc.args[0]}.") from exc
    except (TypeError, ValueError) as exc:
        raise HelpdeskError(f"{label} has a disk size or date I cannot read.") from exc
    if total <= 0:
        raise HelpdeskError(f"{label} disk_total_gb must be greater than zero.")
    if free < 0 or free > total:
        raise HelpdeskError(f"{label} disk_free_gb must be between 0 and the total.")
    return Device(
        hostname=hostname,
        os_name=os_name,
        os_version=os_version,
        last_checkin=checkin,
        disk_free_gb=free,
        disk_total_gb=total,
        assigned_user=assigned,
        encryption_enabled=encrypted,
    )


def _text(raw: dict[str, object], key: str, *, label: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HelpdeskError(f"{label} needs a non-empty {key}.")
    return value.strip()


def _bool_field(value: object, *, label: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        folded = value.strip().casefold()
        if folded in {"true", "yes", "1"}:
            return True
        if folded in {"false", "no", "0"}:
            return False
    raise HelpdeskError(f"{label} encryption_enabled must be true or false.")
