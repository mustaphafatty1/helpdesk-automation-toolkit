"""Disable an account, pull its groups, and reclaim its licenses.

The account row stays so the audit history still has someone to point at.
A second run does not invent a second reclaim.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from helpdesk.directory import DirectoryBackend
from helpdesk.errors import UserNotFound
from helpdesk.models import AuditRecord, format_timestamp


@dataclass(frozen=True)
class OffboardResult:
    username: str
    display_name: str
    status: str
    groups_removed: tuple[str, ...]
    licenses_reclaimed: tuple[str, ...]


def offboard_user(
    directory: DirectoryBackend,
    username: str,
    *,
    ticket: str,
    actor: str,
    now: datetime,
) -> OffboardResult:
    user = directory.get_user(username)
    if user is None:
        raise UserNotFound(f"No account named {username}.")
    groups = tuple(user.groups)
    licenses = tuple(user.licenses)
    already_clean = not user.enabled and not groups and not licenses
    timestamp = format_timestamp(now)
    if already_clean:
        status = "already_disabled"
    else:
        status = "offboarded"
        if user.enabled or user.disabled_at is None:
            user.disabled_at = timestamp
        user.enabled = False
        user.groups = ()
        user.licenses = ()
    with directory.transaction():
        if status == "offboarded":
            directory.update_user(user)
        directory.write_audit(
            AuditRecord(
                timestamp=timestamp,
                actor=actor,
                action="offboard",
                target=user.username,
                ticket=ticket,
                success=True,
                details={
                    "display_name": user.display_name,
                    "groups_removed": list(groups) if status == "offboarded" else [],
                    "licenses_reclaimed": list(licenses) if status == "offboarded" else [],
                    "status": status,
                },
            )
        )
    return OffboardResult(
        username=user.username,
        display_name=user.display_name,
        status=status,
        groups_removed=groups if status == "offboarded" else (),
        licenses_reclaimed=licenses if status == "offboarded" else (),
    )
