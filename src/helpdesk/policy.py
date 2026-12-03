from __future__ import annotations

from pathlib import Path

from helpdesk.errors import HelpdeskError, UnknownDepartment
from helpdesk.load import load_json
from helpdesk.models import DepartmentPolicy, InventoryPolicy


def load_department_policies(path: Path) -> dict[str, DepartmentPolicy]:
    payload = load_json(path)
    if not isinstance(payload, dict) or not payload:
        raise HelpdeskError(f"{path} must be a JSON object of departments.")
    policies: dict[str, DepartmentPolicy] = {}
    seen: set[str] = set()
    for name, body in payload.items():
        if not isinstance(name, str) or not name.strip():
            raise HelpdeskError(f"{path} has a department name that is empty.")
        folded = name.casefold()
        if folded in seen:
            raise HelpdeskError(f"{path} lists {name!r} more than once.")
        seen.add(folded)
        if not isinstance(body, dict):
            raise HelpdeskError(f"{path} department {name!r} must be an object.")
        groups = _string_list(body.get("groups"), path=path, label=f"{name} groups")
        licenses = _string_list(
            body.get("licenses"), path=path, label=f"{name} licenses"
        )
        if not groups:
            raise HelpdeskError(f"{path} department {name!r} needs at least one group.")
        if not licenses:
            raise HelpdeskError(
                f"{path} department {name!r} needs at least one license."
            )
        policies[name.strip()] = DepartmentPolicy(
            groups=tuple(groups), licenses=tuple(licenses)
        )
    return policies


def policy_for(
    policies: dict[str, DepartmentPolicy], department: str
) -> tuple[str, DepartmentPolicy]:
    folded = department.strip().casefold()
    for name, policy in policies.items():
        if name.casefold() == folded:
            return name, policy
    known = ", ".join(sorted(policies))
    raise UnknownDepartment(
        f"No onboarding policy for department {department.strip()!r}. "
        f"Known departments: {known}."
    )


def load_inventory_policy(path: Path) -> InventoryPolicy:
    payload = load_json(path)
    if not isinstance(payload, dict):
        raise HelpdeskError(f"{path} must be a JSON object.")
    try:
        percent = float(payload["low_disk_free_percent"])
        free_gb = float(payload["low_disk_free_gb"])
        stale_days = int(payload["stale_checkin_days"])
        minimums = payload["minimum_os"]
    except (KeyError, TypeError, ValueError) as exc:
        raise HelpdeskError(
            f"{path} needs low_disk_free_percent, low_disk_free_gb, "
            "stale_checkin_days, and minimum_os."
        ) from exc
    if not 0 <= percent <= 100:
        raise HelpdeskError(f"{path} low_disk_free_percent must be from 0 to 100.")
    if free_gb < 0:
        raise HelpdeskError(f"{path} low_disk_free_gb cannot be negative.")
    if stale_days < 0:
        raise HelpdeskError(f"{path} stale_checkin_days cannot be negative.")
    if not isinstance(minimums, dict) or not minimums:
        raise HelpdeskError(f"{path} minimum_os must list at least one operating system.")
    pairs: list[tuple[str, str]] = []
    for os_name, version in minimums.items():
        if not isinstance(os_name, str) or not isinstance(version, str):
            raise HelpdeskError(f"{path} minimum_os entries must be strings.")
        if not os_name.strip() or not version.strip():
            raise HelpdeskError(f"{path} minimum_os has an empty name or version.")
        pairs.append((os_name.strip(), version.strip()))
    return InventoryPolicy(
        low_disk_free_percent=percent,
        low_disk_free_gb=free_gb,
        stale_checkin_days=stale_days,
        minimum_os=tuple(pairs),
    )


def _string_list(value: object, *, path: Path, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise HelpdeskError(f"{path} field {label} must be a list of strings.")
    cleaned = [item.strip() for item in value]
    if any(not item for item in cleaned):
        raise HelpdeskError(f"{path} field {label} has an empty value.")
    if len(set(cleaned)) != len(cleaned):
        raise HelpdeskError(f"{path} field {label} has a duplicate.")
    return cleaned
