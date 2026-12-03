"""Create accounts from an HR-style CSV.

The file is planned in full before anything is written. One bad row rejects
the batch so a Friday new-hire run cannot leave half of the list half-done.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from helpdesk.directory import DirectoryBackend
from helpdesk.errors import BatchRejected, HelpdeskError
from helpdesk.identity import (
    DEFAULT_DOMAIN,
    allocate_username,
    canonical_employee_id,
    email_for,
    next_employee_id,
)
from helpdesk.models import AuditRecord, DepartmentPolicy, User, format_timestamp
from helpdesk.passwords import generate_temporary_password, hash_password
from helpdesk.policy import policy_for

REQUIRED_COLUMNS = (
    "first_name",
    "last_name",
    "department",
    "title",
    "manager_username",
    "start_date",
)


@dataclass(frozen=True)
class HireRow:
    line: int
    first_name: str
    last_name: str
    department: str
    title: str
    manager_username: str
    start_date: str
    employee_id: str | None


@dataclass
class PlannedHire:
    line: int
    username: str
    employee_id: str
    first_name: str
    last_name: str
    email: str
    department: str
    title: str
    manager_username: str
    start_date: str
    groups: tuple[str, ...]
    licenses: tuple[str, ...]


@dataclass
class OnboardResult:
    username: str
    employee_id: str
    first_name: str
    last_name: str
    email: str
    department: str
    title: str
    manager_username: str
    groups: tuple[str, ...]
    licenses: tuple[str, ...]
    temporary_password: str

    @property
    def display_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def __repr__(self) -> str:
        return (
            "OnboardResult("
            f"username={self.username!r}, employee_id={self.employee_id!r}, "
            "temporary_password='***')"
        )


def read_hire_csv(path: Path) -> list[HireRow]:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise HelpdeskError(
            f"Could not find {path}. Run commands from the repository root."
        ) from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HelpdeskError(f"{path} needs a header row.")
    fieldnames = [name.strip() for name in reader.fieldnames if name]
    missing = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
    if missing:
        raise HelpdeskError(
            f"{path} is missing column(s): {', '.join(missing)}."
        )
    rows: list[HireRow] = []
    for raw in reader:
        if raw is None or all(not (value or "").strip() for value in raw.values()):
            continue
        line = reader.line_num

        def cell(column: str) -> str:
            value = raw.get(column) if raw else None
            return "" if value is None else value.strip()

        employee_id = cell("employee_id") if "employee_id" in fieldnames else ""
        rows.append(
            HireRow(
                line=line,
                first_name=cell("first_name"),
                last_name=cell("last_name"),
                department=cell("department"),
                title=cell("title"),
                manager_username=cell("manager_username"),
                start_date=cell("start_date"),
                employee_id=employee_id or None,
            )
        )
    if not rows:
        raise HelpdeskError(f"{path} has no new hires.")
    return rows


def plan_hires(
    rows: list[HireRow],
    directory: DirectoryBackend,
    policies: dict[str, DepartmentPolicy],
    *,
    source: Path,
    domain: str = DEFAULT_DOMAIN,
) -> list[PlannedHire]:
    if not _domain_ok(domain):
        raise HelpdeskError(f"Email domain {domain!r} is not usable.")
    known_groups = set(directory.group_catalog())
    known_licenses = set(directory.license_catalog())
    taken = {user.username.casefold() for user in directory.list_users()}
    used_ids = {user.employee_id for user in directory.list_users()}
    errors: list[str] = []
    planned: list[PlannedHire] = []
    for row in rows:
        try:
            item = _plan_row(
                row,
                directory,
                policies,
                known_groups=known_groups,
                known_licenses=known_licenses,
                taken=taken,
                used_ids=used_ids,
                domain=domain,
            )
        except HelpdeskError as exc:
            errors.append(f"{source} line {row.line}: {exc}")
            continue
        planned.append(item)
        taken.add(item.username)
        used_ids.add(item.employee_id)
    if errors:
        raise BatchRejected("No accounts were created.\n" + "\n".join(errors))
    return planned


def onboard_file(
    directory: DirectoryBackend,
    csv_path: Path,
    policies: dict[str, DepartmentPolicy],
    *,
    ticket: str,
    actor: str,
    now: datetime,
    domain: str = DEFAULT_DOMAIN,
) -> list[OnboardResult]:
    rows = read_hire_csv(csv_path)
    planned = plan_hires(rows, directory, policies, source=csv_path, domain=domain)
    results: list[OnboardResult] = []
    timestamp = format_timestamp(now)
    with directory.transaction():
        for hire in planned:
            password = generate_temporary_password(exclude=hire.username)
            user = User(
                username=hire.username,
                employee_id=hire.employee_id,
                first_name=hire.first_name,
                last_name=hire.last_name,
                email=hire.email,
                department=hire.department,
                title=hire.title,
                manager_username=hire.manager_username,
                enabled=True,
                locked=False,
                must_change_password=True,
                start_date=hire.start_date,
                created_at=timestamp,
                groups=hire.groups,
                licenses=hire.licenses,
            )
            directory.add_user(user, hash_password(password))
            directory.write_audit(
                AuditRecord(
                    timestamp=timestamp,
                    actor=actor,
                    action="onboard",
                    target=hire.username,
                    ticket=ticket,
                    success=True,
                    details={
                        "department": hire.department,
                        "display_name": f"{hire.first_name} {hire.last_name}",
                        "employee_id": hire.employee_id,
                        "groups": list(hire.groups),
                        "licenses": list(hire.licenses),
                        "must_change_password": True,
                    },
                )
            )
            results.append(
                OnboardResult(
                    username=hire.username,
                    employee_id=hire.employee_id,
                    first_name=hire.first_name,
                    last_name=hire.last_name,
                    email=hire.email,
                    department=hire.department,
                    title=hire.title,
                    manager_username=hire.manager_username,
                    groups=hire.groups,
                    licenses=hire.licenses,
                    temporary_password=password,
                )
            )
    return results


def _plan_row(
    row: HireRow,
    directory: DirectoryBackend,
    policies: dict[str, DepartmentPolicy],
    *,
    known_groups: set[str],
    known_licenses: set[str],
    taken: set[str],
    used_ids: set[str],
    domain: str,
) -> PlannedHire:
    if not row.title:
        raise HelpdeskError("Title is required.")
    try:
        date.fromisoformat(row.start_date)
    except ValueError as exc:
        raise HelpdeskError("Start date must be YYYY-MM-DD.") from exc
    department, policy = policy_for(policies, row.department)
    missing_groups = [name for name in policy.groups if name not in known_groups]
    missing_licenses = [sku for sku in policy.licenses if sku not in known_licenses]
    if missing_groups or missing_licenses:
        raise HelpdeskError(
            f"Policy for {department} references unknown groups or licenses."
        )
    if not row.manager_username:
        raise HelpdeskError("Manager username is required.")
    manager = directory.get_user(row.manager_username)
    if manager is None:
        raise HelpdeskError(f"No manager named {row.manager_username!r}.")
    if not manager.enabled:
        raise HelpdeskError(f"Manager {manager.username} is disabled.")
    if row.employee_id:
        employee_id = canonical_employee_id(row.employee_id)
        if employee_id in used_ids:
            raise HelpdeskError(f"Employee ID {employee_id} is already in use.")
    else:
        employee_id = next_employee_id(used_ids)
    username = allocate_username(row.first_name, row.last_name, taken)
    return PlannedHire(
        line=row.line,
        username=username,
        employee_id=employee_id,
        first_name=row.first_name,
        last_name=row.last_name,
        email=email_for(username, domain),
        department=department,
        title=row.title,
        manager_username=manager.username,
        start_date=row.start_date,
        groups=policy.groups,
        licenses=policy.licenses,
    )


def _domain_ok(domain: str) -> bool:
    if " " in domain or domain.startswith(".") or domain.endswith("."):
        return False
    return "." in domain and all(part for part in domain.split("."))
