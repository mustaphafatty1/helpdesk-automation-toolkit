from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


def format_timestamp(value: datetime) -> str:
    """UTC timestamp stored on accounts and audit rows."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


@dataclass
class User:
    username: str
    employee_id: str
    first_name: str
    last_name: str
    email: str
    department: str
    title: str
    manager_username: str | None
    enabled: bool
    locked: bool
    must_change_password: bool
    start_date: str
    created_at: str
    disabled_at: str | None = None
    groups: tuple[str, ...] = field(default_factory=tuple)
    licenses: tuple[str, ...] = field(default_factory=tuple)

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass(frozen=True)
class AuditRecord:
    timestamp: str
    actor: str
    action: str
    target: str
    ticket: str
    success: bool
    details: dict[str, object]
    id: int | None = None


@dataclass(frozen=True)
class DepartmentPolicy:
    groups: tuple[str, ...]
    licenses: tuple[str, ...]


@dataclass(frozen=True)
class InventoryPolicy:
    low_disk_free_percent: float
    low_disk_free_gb: float
    stale_checkin_days: int
    minimum_os: tuple[tuple[str, str], ...]

    def minimum_for(self, os_name: str) -> str | None:
        folded = os_name.casefold()
        for name, version in self.minimum_os:
            if name.casefold() == folded:
                return version
        return None
