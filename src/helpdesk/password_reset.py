"""Reset a password after an identity check.

The check is two facts a technician collects from the requester: employee ID,
and the last name of the manager on the account. A miss does not say which
fact was wrong. The account is not changed, and the miss is still audited.

A passing check unlocks the account, stores a new temporary password, and
requires a change at first login. Disabled accounts are not reset.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from helpdesk.directory import DirectoryBackend
from helpdesk.errors import AccountDisabled, IdentityCheckFailed, UserNotFound
from helpdesk.models import AuditRecord, User, format_timestamp
from helpdesk.passwords import generate_temporary_password, hash_password


@dataclass
class ResetResult:
    username: str
    display_name: str
    unlocked: bool
    must_change_password: bool
    temporary_password: str

    def __repr__(self) -> str:
        return (
            "ResetResult("
            f"username={self.username!r}, unlocked={self.unlocked!r}, "
            "temporary_password='***')"
        )


def reset_password(
    directory: DirectoryBackend,
    username: str,
    *,
    employee_id: str,
    manager_last_name: str,
    ticket: str,
    actor: str,
    now: datetime,
) -> ResetResult:
    user = directory.get_user(username)
    if user is None:
        raise UserNotFound(f"No account named {username}.")
    timestamp = format_timestamp(now)
    if not _identity_matches(
        directory,
        user,
        employee_id=employee_id,
        manager_last_name=manager_last_name,
    ):
        with directory.transaction():
            directory.write_audit(
                AuditRecord(
                    timestamp=timestamp,
                    actor=actor,
                    action="password_reset",
                    target=user.username,
                    ticket=ticket,
                    success=False,
                    details={"identity_check": "failed"},
                )
            )
        raise IdentityCheckFailed(
            f"Identity check failed for {user.username}. The account was not changed."
        )
    if not user.enabled:
        with directory.transaction():
            directory.write_audit(
                AuditRecord(
                    timestamp=timestamp,
                    actor=actor,
                    action="password_reset",
                    target=user.username,
                    ticket=ticket,
                    success=False,
                    details={
                        "identity_check": "passed",
                        "result": "rejected_disabled",
                    },
                )
            )
        raise AccountDisabled(
            f"Identity checked out, but {user.username} is disabled. "
            "The account was not changed."
        )
    password = generate_temporary_password(exclude=user.username)
    with directory.transaction():
        directory.set_password_hash(
            user.username,
            hash_password(password),
            must_change=True,
            locked=False,
        )
        directory.write_audit(
            AuditRecord(
                timestamp=timestamp,
                actor=actor,
                action="password_reset",
                target=user.username,
                ticket=ticket,
                success=True,
                details={
                    "display_name": user.display_name,
                    "identity_check": "passed",
                    "must_change_password": True,
                    "unlocked": True,
                },
            )
        )
    return ResetResult(
        username=user.username,
        display_name=user.display_name,
        unlocked=True,
        must_change_password=True,
        temporary_password=password,
    )


def _identity_matches(
    directory: DirectoryBackend,
    user: User,
    *,
    employee_id: str,
    manager_last_name: str,
) -> bool:
    if user.employee_id.casefold() != employee_id.strip().casefold():
        return False
    if not user.manager_username:
        return False
    manager = directory.get_user(user.manager_username)
    if manager is None:
        return False
    return manager.last_name.casefold() == manager_last_name.strip().casefold()
