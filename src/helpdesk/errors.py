"""Failures a technician can correct. The CLI prints these and exits 2."""


class HelpdeskError(Exception):
    """Expected failure with a message safe to show on a shared screen."""

    exit_code = 2


class DatabaseExists(HelpdeskError):
    """A directory database is already at the requested path."""


class DatabaseNotFound(HelpdeskError):
    """The directory database has not been created yet."""


class UserNotFound(HelpdeskError):
    """No account matches the username."""


class IdentityCheckFailed(HelpdeskError):
    """The caller did not satisfy the password-reset check."""


class AccountDisabled(HelpdeskError):
    """The identity check passed, but the account is disabled."""


class InvalidName(HelpdeskError):
    """A first or last name cannot be turned into a username."""


class InvalidEmployeeId(HelpdeskError):
    """An employee id is not in the E##### form used by this directory."""


class UnknownDepartment(HelpdeskError):
    """The department has no onboarding policy."""


class BatchRejected(HelpdeskError):
    """A CSV was rejected. No accounts from that file were written."""
