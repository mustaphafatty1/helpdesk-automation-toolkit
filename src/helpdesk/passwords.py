"""Temporary passwords for the mock directory.

The mock stores a PBKDF2-HMAC-SHA256 hash. Active Directory or Entra would
hash the password themselves; this code exists so the demo never writes
the plaintext to disk. ``--demo`` is the only way the CLI prints it.
"""

from __future__ import annotations

import hashlib
import secrets

# Ambiguous characters are left out so a technician can read the password
# over the phone: no 0/O, 1/l/I.
LOWER = "abcdefghijkmnopqrstuvwxyz"
UPPER = "ABCDEFGHJKLMNPQRSTUVWXYZ"
DIGITS = "23456789"
SYMBOLS = "!@#$%&*?"
ALPHABET = LOWER + UPPER + DIGITS + SYMBOLS

# Demo work factor. High enough that a stolen database file is not a
# plaintext list, low enough that the sample company loads quickly.
HASH_ITERATIONS = 100_000
HIDDEN_PASSWORD = "(hidden, pass --demo to print it)"
_PREFIX = "pbkdf2_sha256"


def generate_temporary_password(length: int = 16, *, exclude: str = "") -> str:
    if length < 12:
        raise ValueError("Temporary passwords must be at least 12 characters.")
    blocked = exclude.casefold()
    for _ in range(50):
        characters = [
            secrets.choice(LOWER),
            secrets.choice(UPPER),
            secrets.choice(DIGITS),
            secrets.choice(SYMBOLS),
        ]
        characters.extend(secrets.choice(ALPHABET) for _ in range(length - 4))
        _shuffle(characters)
        password = "".join(characters)
        if blocked and blocked in password.casefold():
            continue
        return password
    raise RuntimeError("Could not generate a temporary password.")


def hash_password(password: str, *, iterations: int = HASH_ITERATIONS) -> str:
    if iterations < 1:
        raise ValueError("iterations must be positive")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return f"{_PREFIX}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != _PREFIX:
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return secrets.compare_digest(digest, expected)


def display_password(password: str, *, reveal: bool) -> str:
    if reveal:
        return password
    return HIDDEN_PASSWORD


def _shuffle(characters: list[str]) -> None:
    for index in range(len(characters) - 1, 0, -1):
        swap = secrets.randbelow(index + 1)
        characters[index], characters[swap] = characters[swap], characters[index]
