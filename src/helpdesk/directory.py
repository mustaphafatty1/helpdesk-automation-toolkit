"""Directory storage seam.

Workflows call ``DirectoryBackend``. ``SqliteDirectory`` is the implementation
in this repository. A Microsoft Graph or Active Directory backend would
implement the same methods and the workflows would stay as they are.

No Graph or Active Directory backend is included, and these workflows do
not talk to a tenant.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Protocol

from helpdesk.models import AuditRecord, User


class DirectoryBackend(Protocol):
    def transaction(self) -> AbstractContextManager[None]:
        """Commit on success, roll back on any exception."""

    def get_user(self, username: str) -> User | None:
        """Return the account, or None. Lookup is case-insensitive."""

    def list_users(self) -> list[User]:
        """Return every account, including disabled ones."""

    def group_catalog(self) -> dict[str, str]:
        """Map group name to description."""

    def license_catalog(self) -> dict[str, str]:
        """Map license SKU label to a display name."""

    def add_user(self, user: User, password_hash: str) -> None:
        """Insert an account plus its groups and licenses. Must run in a transaction."""

    def update_user(self, user: User) -> None:
        """Replace mutable fields, groups, and licenses. Must run in a transaction."""

    def set_password_hash(
        self,
        username: str,
        password_hash: str,
        *,
        must_change: bool,
        locked: bool,
    ) -> None:
        """Replace the stored hash and the lock / must-change flags."""

    def write_audit(self, record: AuditRecord) -> None:
        """Append an audit row. The details mapping must not hold a password."""

    def list_audit(self, limit: int = 50) -> list[AuditRecord]:
        """Return the oldest-to-newest slice of the most recent rows."""
