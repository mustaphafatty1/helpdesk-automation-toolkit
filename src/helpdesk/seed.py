"""Load the fictional Northwind directory into SQLite.

Seeding is part of the mock. A production tenant would already hold this
data, and this function would not run against it.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from helpdesk.errors import DatabaseExists, HelpdeskError
from helpdesk.identity import allocate_username, canonical_employee_id, email_for
from helpdesk.load import load_json
from helpdesk.models import User, format_timestamp
from helpdesk.passwords import generate_temporary_password, hash_password
from helpdesk.policy import load_department_policies, policy_for
from helpdesk.sqlite_directory import SqliteDirectory


def initialize_database(
    db_path: Path, data_dir: Path, *, force: bool = False
) -> SqliteDirectory:
    db_path = Path(db_path)
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        raise HelpdeskError(
            f"Could not find {data_dir}. Run commands from the repository root."
        )
    if db_path.exists():
        if not force:
            raise DatabaseExists(
                f"{db_path} already exists. Run with --force to replace it, "
                "or pick another --db path."
            )
        if db_path.is_dir():
            raise HelpdeskError(f"{db_path} is a directory, not a database file.")
        db_path.unlink()
    directory = SqliteDirectory(db_path)
    try:
        directory.create_schema()
        with directory.transaction():
            seed_directory(directory, data_dir)
    except Exception:
        directory.close()
        db_path.unlink(missing_ok=True)
        raise
    return directory


def seed_directory(directory: SqliteDirectory, data_dir: Path) -> None:
    groups = _records(load_json(data_dir / "groups.json"), data_dir / "groups.json")
    licenses = _records(
        load_json(data_dir / "licenses.json"), data_dir / "licenses.json"
    )
    people = _records(load_json(data_dir / "users.json"), data_dir / "users.json")
    policies = load_department_policies(data_dir / "department_policy.json")

    group_names: list[str] = []
    for index, group in enumerate(groups, start=1):
        name = _text(group, "name", label=f"groups.json[{index}]")
        description = _text(group, "description", label=f"groups.json[{index}]")
        if name in group_names:
            raise HelpdeskError(f"groups.json lists {name!r} more than once.")
        group_names.append(name)
        directory.insert_group(name, description)

    license_skus: list[str] = []
    for index, item in enumerate(licenses, start=1):
        sku = _text(item, "sku", label=f"licenses.json[{index}]")
        name = _text(item, "name", label=f"licenses.json[{index}]")
        if sku in license_skus:
            raise HelpdeskError(f"licenses.json lists {sku!r} more than once.")
        license_skus.append(sku)
        directory.insert_license(sku, name)

    known_groups = set(group_names)
    known_licenses = set(license_skus)
    for department, policy in policies.items():
        unknown_groups = [name for name in policy.groups if name not in known_groups]
        unknown_licenses = [
            sku for sku in policy.licenses if sku not in known_licenses
        ]
        if unknown_groups or unknown_licenses:
            raise HelpdeskError(
                f"Department {department!r} points at unknown "
                f"groups {unknown_groups} or licenses {unknown_licenses}."
            )

    taken: set[str] = set()
    planned: list[tuple[str, dict[str, object]]] = []
    seen_ids: set[str] = set()
    for index, person in enumerate(people, start=1):
        label = f"users.json[{index}]"
        first = _text(person, "first_name", label=label)
        last = _text(person, "last_name", label=label)
        username = allocate_username(first, last, taken)
        taken.add(username)
        employee_id = canonical_employee_id(
            _text(person, "employee_id", label=label)
        )
        if employee_id in seen_ids:
            raise HelpdeskError(f"{label} repeats employee ID {employee_id}.")
        seen_ids.add(employee_id)
        planned.append((username, person))

    usernames = {username for username, _ in planned}
    for username, person in planned:
        label = username
        manager = person.get("manager_username")
        if manager is not None and not isinstance(manager, str):
            raise HelpdeskError(f"{label} manager_username must be a string or null.")
        if isinstance(manager, str) and manager not in usernames:
            raise HelpdeskError(
                f"{label} lists manager {manager!r}, and that account is not in users.json."
            )
        department_name, policy = policy_for(
            policies, _text(person, "department", label=label)
        )
        start_date = _text(person, "start_date", label=label)
        created_raw = _text(person, "created_at", label=label)
        try:
            date.fromisoformat(start_date)
            created_at = format_timestamp(datetime.fromisoformat(created_raw))
        except ValueError as exc:
            raise HelpdeskError(
                f"{label} has a start_date or created_at I cannot read."
            ) from exc
        enabled = _bool(person, "enabled", label=label)
        locked = _bool(person, "locked", label=label)
        title = _text(person, "title", label=label)
        user = User(
            username=username,
            employee_id=canonical_employee_id(_text(person, "employee_id", label=label)),
            first_name=_text(person, "first_name", label=label),
            last_name=_text(person, "last_name", label=label),
            email=email_for(username),
            department=department_name,
            title=title,
            manager_username=manager if isinstance(manager, str) else None,
            enabled=enabled,
            locked=locked,
            must_change_password=False,
            start_date=start_date,
            created_at=created_at,
            groups=policy.groups,
            licenses=policy.licenses,
        )
        # The plaintext is thrown away. Seeded staff are reached through a reset.
        password = generate_temporary_password(exclude=username)
        directory.add_user(user, hash_password(password))


def _records(payload: object, path: Path) -> list[dict[str, object]]:
    if not isinstance(payload, list) or not payload:
        raise HelpdeskError(f"{path} must be a non-empty JSON list.")
    records: list[dict[str, object]] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise HelpdeskError(f"{path} entry {index} must be an object.")
        records.append(item)
    return records


def _text(record: dict[str, object], key: str, *, label: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise HelpdeskError(f"{label} needs a non-empty {key}.")
    return value.strip()


def _bool(record: dict[str, object], key: str, *, label: str) -> bool:
    value = record.get(key)
    if not isinstance(value, bool):
        raise HelpdeskError(f"{label} field {key} must be true or false.")
    return value
