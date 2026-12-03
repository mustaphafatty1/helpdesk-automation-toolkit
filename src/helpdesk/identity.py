"""Username, email, and employee-id rules shared by onboarding and the demo seed."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from helpdesk.errors import InvalidEmployeeId, InvalidName

DEFAULT_DOMAIN = "northwind.example"
_EMPLOYEE_ID = re.compile(r"[Ee](\d+)")


def letters_only(value: str) -> str:
    """ASCII letters, with accents dropped (José -> Jose)."""
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return "".join(character for character in ascii_text if character.isalpha())


def build_username(first_name: str, last_name: str) -> str:
    """First initial plus last name, lowercase.

    "Casey Dalton" -> cdalton. A second Casey Dalton becomes cdalton2.
    """
    first = letters_only(first_name)
    last = letters_only(last_name)
    if not first:
        raise InvalidName("First name must contain at least one letter.")
    if not last:
        raise InvalidName("Last name must contain at least one letter.")
    return f"{first[0]}{last}".lower()


def allocate_username(first_name: str, last_name: str, taken: set[str]) -> str:
    base = build_username(first_name, last_name)
    if base not in taken:
        return base
    number = 2
    while f"{base}{number}" in taken:
        number += 1
        if number > 9999:
            raise InvalidName(f"Too many accounts already use the username {base}.")
    return f"{base}{number}"


def email_for(username: str, domain: str = DEFAULT_DOMAIN) -> str:
    return f"{username}@{domain}"


def canonical_employee_id(value: str) -> str:
    text = value.strip()
    match = _EMPLOYEE_ID.fullmatch(text)
    if match is None:
        raise InvalidEmployeeId(f"Employee ID {value!r} must look like E10021.")
    return f"E{match.group(1)}"


def next_employee_id(existing: Iterable[str]) -> str:
    """Next id above the highest E-number already reserved.

    With no existing ids, numbering starts at E10001.
    """
    highest = 10000
    width = 5
    for value in existing:
        match = _EMPLOYEE_ID.fullmatch(value)
        if match is None:
            continue
        digits = match.group(1)
        highest = max(highest, int(digits))
        width = max(width, len(digits))
    return "E" + str(highest + 1).zfill(width)
