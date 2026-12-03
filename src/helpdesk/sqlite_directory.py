from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from helpdesk.errors import DatabaseNotFound, HelpdeskError, UserNotFound
from helpdesk.models import AuditRecord, User

_SCHEMA = """
CREATE TABLE users (
    username TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL UNIQUE,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    title TEXT NOT NULL,
    manager_username TEXT,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    locked INTEGER NOT NULL CHECK (locked IN (0, 1)),
    must_change_password INTEGER NOT NULL CHECK (must_change_password IN (0, 1)),
    password_hash TEXT NOT NULL,
    start_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    disabled_at TEXT
);

CREATE TABLE groups_catalog (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

CREATE TABLE licenses_catalog (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE user_groups (
    username TEXT NOT NULL,
    group_name TEXT NOT NULL,
    PRIMARY KEY (username, group_name),
    FOREIGN KEY (username) REFERENCES users(username),
    FOREIGN KEY (group_name) REFERENCES groups_catalog(name)
);

CREATE TABLE user_licenses (
    username TEXT NOT NULL,
    sku TEXT NOT NULL,
    PRIMARY KEY (username, sku),
    FOREIGN KEY (username) REFERENCES users(username),
    FOREIGN KEY (sku) REFERENCES licenses_catalog(sku)
);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    ticket TEXT NOT NULL,
    success INTEGER NOT NULL CHECK (success IN (0, 1)),
    details TEXT NOT NULL
);
"""


class SqliteDirectory:
    """Local stand-in for a user directory. The file is a normal SQLite database."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        try:
            # isolation_level None: this connection does not open transactions
            # on its own. Writers go through transaction() so a batch commits
            # or rolls back together.
            self._conn = sqlite3.connect(self.path, isolation_level=None)
        except sqlite3.Error as exc:
            raise HelpdeskError(f"Could not open {self.path}: {exc}") from exc
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._tx_depth = 0

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SqliteDirectory:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def create_schema(self) -> None:
        self._conn.executescript(_SCHEMA)

    def ensure_schema(self) -> None:
        needed = ("users", "groups_catalog", "licenses_catalog", "audit_log")
        found = {
            row["name"]
            for row in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if any(table not in found for table in needed):
            raise DatabaseNotFound(
                f"{self.path} is not a help desk directory. Run: helpdesk init"
            )

    @contextmanager
    def transaction(self) -> Iterator[None]:
        if self._tx_depth != 0:
            raise RuntimeError("Directory transactions do not nest.")
        self._tx_depth = 1
        self._conn.execute("BEGIN")
        try:
            yield
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._tx_depth = 0

    def _require_transaction(self) -> None:
        if self._tx_depth == 0:
            raise RuntimeError("Directory writes must run inside transaction().")

    def insert_group(self, name: str, description: str) -> None:
        self._require_transaction()
        self._conn.execute(
            "INSERT INTO groups_catalog (name, description) VALUES (?, ?)",
            (name, description),
        )

    def insert_license(self, sku: str, name: str) -> None:
        self._require_transaction()
        self._conn.execute(
            "INSERT INTO licenses_catalog (sku, name) VALUES (?, ?)",
            (sku, name),
        )

    def get_user(self, username: str) -> User | None:
        row = self._conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        if row is None:
            return None
        return self._user_from_row(row)

    def list_users(self) -> list[User]:
        rows = self._conn.execute("SELECT * FROM users").fetchall()
        users = [self._user_from_row(row) for row in rows]
        return sorted(users, key=_employee_sort_key)

    def group_catalog(self) -> dict[str, str]:
        rows = self._conn.execute(
            "SELECT name, description FROM groups_catalog ORDER BY name"
        ).fetchall()
        return {row["name"]: row["description"] for row in rows}

    def license_catalog(self) -> dict[str, str]:
        rows = self._conn.execute(
            "SELECT sku, name FROM licenses_catalog ORDER BY sku"
        ).fetchall()
        return {row["sku"]: row["name"] for row in rows}

    def add_user(self, user: User, password_hash: str) -> None:
        self._require_transaction()
        if not password_hash or password_hash == user.username:
            raise HelpdeskError("Refusing to store an empty password hash.")
        self._conn.execute(
            """
            INSERT INTO users (
                username, employee_id, first_name, last_name, email, department,
                title, manager_username, enabled, locked, must_change_password,
                password_hash, start_date, created_at, disabled_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user.username,
                user.employee_id,
                user.first_name,
                user.last_name,
                user.email,
                user.department,
                user.title,
                user.manager_username,
                int(user.enabled),
                int(user.locked),
                int(user.must_change_password),
                password_hash,
                user.start_date,
                user.created_at,
                user.disabled_at,
            ),
        )
        self._replace_groups(user.username, user.groups)
        self._replace_licenses(user.username, user.licenses)

    def update_user(self, user: User) -> None:
        self._require_transaction()
        cursor = self._conn.execute(
            """
            UPDATE users SET
                employee_id = ?,
                first_name = ?,
                last_name = ?,
                email = ?,
                department = ?,
                title = ?,
                manager_username = ?,
                enabled = ?,
                locked = ?,
                must_change_password = ?,
                start_date = ?,
                created_at = ?,
                disabled_at = ?
            WHERE username = ?
            """,
            (
                user.employee_id,
                user.first_name,
                user.last_name,
                user.email,
                user.department,
                user.title,
                user.manager_username,
                int(user.enabled),
                int(user.locked),
                int(user.must_change_password),
                user.start_date,
                user.created_at,
                user.disabled_at,
                user.username,
            ),
        )
        if cursor.rowcount == 0:
            raise UserNotFound(f"No account named {user.username}.")
        self._replace_groups(user.username, user.groups)
        self._replace_licenses(user.username, user.licenses)

    def set_password_hash(
        self,
        username: str,
        password_hash: str,
        *,
        must_change: bool,
        locked: bool,
    ) -> None:
        self._require_transaction()
        cursor = self._conn.execute(
            """
            UPDATE users
            SET password_hash = ?, must_change_password = ?, locked = ?
            WHERE username = ? COLLATE NOCASE
            """,
            (password_hash, int(must_change), int(locked), username.strip()),
        )
        if cursor.rowcount == 0:
            raise UserNotFound(f"No account named {username}.")

    def password_hash_for(self, username: str) -> str:
        """Mock-only. A real directory would not hand the hash back."""
        row = self._conn.execute(
            "SELECT password_hash FROM users WHERE username = ? COLLATE NOCASE",
            (username.strip(),),
        ).fetchone()
        if row is None:
            raise UserNotFound(f"No account named {username}.")
        return str(row["password_hash"])

    def write_audit(self, record: AuditRecord) -> None:
        self._require_transaction()
        self._conn.execute(
            """
            INSERT INTO audit_log (
                timestamp, actor, action, target, ticket, success, details
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.timestamp,
                record.actor,
                record.action,
                record.target,
                record.ticket,
                int(record.success),
                json.dumps(record.details, sort_keys=True),
            ),
        )

    def list_audit(self, limit: int = 50) -> list[AuditRecord]:
        if limit < 1:
            raise ValueError("limit must be positive")
        rows = self._conn.execute(
            """
            SELECT id, timestamp, actor, action, target, ticket, success, details
            FROM audit_log
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        records = [self._audit_from_row(row) for row in rows]
        records.reverse()
        return records

    def _replace_groups(self, username: str, groups: tuple[str, ...]) -> None:
        self._conn.execute("DELETE FROM user_groups WHERE username = ?", (username,))
        self._conn.executemany(
            "INSERT INTO user_groups (username, group_name) VALUES (?, ?)",
            [(username, name) for name in groups],
        )

    def _replace_licenses(self, username: str, licenses: tuple[str, ...]) -> None:
        self._conn.execute(
            "DELETE FROM user_licenses WHERE username = ?", (username,)
        )
        self._conn.executemany(
            "INSERT INTO user_licenses (username, sku) VALUES (?, ?)",
            [(username, sku) for sku in licenses],
        )

    def _user_from_row(self, row: sqlite3.Row) -> User:
        username = str(row["username"])
        groups = tuple(
            str(item["group_name"])
            for item in self._conn.execute(
                "SELECT group_name FROM user_groups WHERE username = ? ORDER BY rowid",
                (username,),
            )
        )
        licenses = tuple(
            str(item["sku"])
            for item in self._conn.execute(
                "SELECT sku FROM user_licenses WHERE username = ? ORDER BY rowid",
                (username,),
            )
        )
        manager = row["manager_username"]
        return User(
            username=username,
            employee_id=str(row["employee_id"]),
            first_name=str(row["first_name"]),
            last_name=str(row["last_name"]),
            email=str(row["email"]),
            department=str(row["department"]),
            title=str(row["title"]),
            manager_username=None if manager is None else str(manager),
            enabled=bool(row["enabled"]),
            locked=bool(row["locked"]),
            must_change_password=bool(row["must_change_password"]),
            start_date=str(row["start_date"]),
            created_at=str(row["created_at"]),
            disabled_at=None if row["disabled_at"] is None else str(row["disabled_at"]),
            groups=groups,
            licenses=licenses,
        )

    def _audit_from_row(self, row: sqlite3.Row) -> AuditRecord:
        details = json.loads(str(row["details"]))
        if not isinstance(details, dict):
            raise HelpdeskError(f"Audit row {row['id']} has unreadable details.")
        return AuditRecord(
            id=int(row["id"]),
            timestamp=str(row["timestamp"]),
            actor=str(row["actor"]),
            action=str(row["action"]),
            target=str(row["target"]),
            ticket=str(row["ticket"]),
            success=bool(row["success"]),
            details=details,
        )


def _employee_sort_key(user: User) -> tuple[int, str]:
    digits = user.employee_id[1:] if user.employee_id.startswith("E") else ""
    number = int(digits) if digits.isdigit() else 0
    return number, user.username


def open_database(path: Path) -> SqliteDirectory:
    path = Path(path)
    if not path.is_file():
        raise DatabaseNotFound(
            f"No directory database at {path}. From the repository root, run: helpdesk init"
        )
    directory = SqliteDirectory(path)
    try:
        directory.ensure_schema()
    except Exception:
        directory.close()
        raise
    return directory
