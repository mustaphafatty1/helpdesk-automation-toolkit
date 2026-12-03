"""Command-line front end for the four help desk workflows."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from helpdesk import __version__
from helpdesk.errors import HelpdeskError
from helpdesk.identity import DEFAULT_DOMAIN
from helpdesk.inventory import FLAG_LABELS, FLAG_ORDER, export_inventory, source_for
from helpdesk.models import User
from helpdesk.offboarding import OffboardResult, offboard_user
from helpdesk.onboarding import OnboardResult, onboard_file
from helpdesk.passwords import display_password
from helpdesk.password_reset import ResetResult, reset_password
from helpdesk.policy import load_department_policies, load_inventory_policy
from helpdesk.seed import initialize_database
from helpdesk.sqlite_directory import open_database

_TICKET_HELP = "Ticket or request number to store on the audit row, such as ONB-1001."


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except HelpdeskError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return exc.exit_code
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="helpdesk",
        description=(
            "IT help desk toolkit for onboarding, offboarding, password resets, "
            "and device inventory. Uses a local mock directory, not a live tenant."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="Create the local directory from the sample files.")
    _add_db(init)
    init.add_argument("--data-dir", type=Path, default=Path("data"))
    init.add_argument("--force", action="store_true", help="Replace an existing database.")
    init.set_defaults(handler=command_init)

    listing = commands.add_parser("list-users", help="Show every account in the directory.")
    _add_db(listing)
    listing.set_defaults(handler=command_list_users)

    show = commands.add_parser("show-user", help="Show one account.")
    _add_db(show)
    show.add_argument("--username", required=True)
    show.set_defaults(handler=command_show_user)

    onboard = commands.add_parser(
        "onboard",
        help="Create accounts from a CSV of new hires.",
        description=(
            "Create accounts from a CSV of new hires. The whole file is checked "
            "before any account is written.\n"
            "Columns: first_name, last_name, department, title, manager_username, "
            "start_date. Optional column: employee_id."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    _add_db(onboard)
    onboard.add_argument("--csv", type=Path, required=True, help="Path to the new-hire CSV.")
    onboard.add_argument(
        "--policy",
        type=Path,
        default=Path("data/department_policy.json"),
        help="Department to groups and licenses.",
    )
    _add_ticket(onboard)
    _add_actor(onboard)
    onboard.add_argument(
        "--demo",
        action="store_true",
        help="Print temporary passwords. Off by default so a shared screen stays safe.",
    )
    onboard.add_argument("--domain", default=DEFAULT_DOMAIN, help="Email domain for new accounts.")
    onboard.set_defaults(handler=command_onboard)

    offboard = commands.add_parser(
        "offboard",
        help="Disable an account, remove groups, and reclaim licenses.",
    )
    _add_db(offboard)
    offboard.add_argument("--username", required=True)
    _add_ticket(offboard)
    _add_actor(offboard)
    offboard.set_defaults(handler=command_offboard)

    reset = commands.add_parser(
        "reset-password",
        help="Check identity, set a temporary password, and unlock the account.",
        description=(
            "The identity check is the employee ID plus the last name of the "
            "manager on the account. A failed check does not say which fact was wrong."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    _add_db(reset)
    reset.add_argument("--username", required=True)
    reset.add_argument("--employee-id", required=True)
    reset.add_argument("--manager-last-name", required=True)
    _add_ticket(reset)
    _add_actor(reset)
    reset.add_argument(
        "--demo",
        action="store_true",
        help="Print the temporary password. Off by default so a shared screen stays safe.",
    )
    reset.set_defaults(handler=command_reset)

    inventory = commands.add_parser(
        "inventory",
        help="Read a device export and write CSV and HTML reports.",
    )
    _add_db(inventory)
    inventory.add_argument("--input", type=Path, default=Path("data/devices.json"))
    inventory.add_argument("--policy", type=Path, default=Path("data/inventory_policy.json"))
    inventory.add_argument("--output-dir", type=Path, default=Path("reports"))
    inventory.add_argument(
        "--as-of",
        default=None,
        help="Report date YYYY-MM-DD. Defaults to today. Pin it to reproduce the sample.",
    )
    inventory.add_argument("--ticket", default="", help="Optional ticket stored on the audit row.")
    _add_actor(inventory)
    inventory.set_defaults(handler=command_inventory)

    audit = commands.add_parser("audit", help="Show the audit log, oldest first.")
    _add_db(audit)
    audit.add_argument("--limit", type=int, default=50)
    audit.set_defaults(handler=command_audit)
    return parser


def command_init(args: argparse.Namespace) -> None:
    directory = initialize_database(args.db, args.data_dir, force=args.force)
    try:
        users = directory.list_users()
        groups = directory.group_catalog()
        licenses = directory.license_catalog()
        print(
            f"Created {args.db} with {len(users)} users, "
            f"{len(groups)} groups, and {len(licenses)} license SKUs."
        )
        print("The audit log is empty. Device data stays in the export file.")
        print()
        print(format_user_table(users))
    finally:
        directory.close()


def command_list_users(args: argparse.Namespace) -> None:
    with open_database(args.db) as directory:
        users = directory.list_users()
    noun = "user" if len(users) == 1 else "users"
    print(f"{len(users)} {noun} in {args.db}")
    print()
    print(format_user_table(users))


def command_show_user(args: argparse.Namespace) -> None:
    with open_database(args.db) as directory:
        user = directory.get_user(args.username)
        if user is None:
            raise HelpdeskError(f"No account named {args.username}.")
        manager = directory.get_user(user.manager_username) if user.manager_username else None
        catalog = directory.license_catalog()
    print(format_user(user, manager=manager, license_catalog=catalog))


def command_onboard(args: argparse.Namespace) -> None:
    _require_ticket(args.ticket)
    policies = load_department_policies(args.policy)
    with open_database(args.db) as directory:
        results = onboard_file(
            directory,
            args.csv,
            policies,
            ticket=args.ticket,
            actor=args.actor,
            now=_now(),
            domain=args.domain,
        )
        catalog = directory.license_catalog()
    print(format_onboard(results, reveal=args.demo, catalog=catalog, source=args.csv, ticket=args.ticket))


def command_offboard(args: argparse.Namespace) -> None:
    _require_ticket(args.ticket)
    with open_database(args.db) as directory:
        result = offboard_user(
            directory,
            args.username,
            ticket=args.ticket,
            actor=args.actor,
            now=_now(),
        )
        catalog = directory.license_catalog()
    print(format_offboard(result, catalog=catalog, ticket=args.ticket))


def command_reset(args: argparse.Namespace) -> None:
    _require_ticket(args.ticket)
    with open_database(args.db) as directory:
        result = reset_password(
            directory,
            args.username,
            employee_id=args.employee_id,
            manager_last_name=args.manager_last_name,
            ticket=args.ticket,
            actor=args.actor,
            now=_now(),
        )
    print(format_reset(result, reveal=args.demo, ticket=args.ticket))


def command_inventory(args: argparse.Namespace) -> None:
    policy = load_inventory_policy(args.policy)
    as_of = _parse_as_of(args.as_of)
    with open_database(args.db) as directory:
        findings, csv_path, html_path = export_inventory(
            directory,
            source_for(args.input),
            policy,
            as_of=as_of,
            output_dir=args.output_dir,
            ticket=args.ticket,
            actor=args.actor,
            now=_now(),
        )
    print(format_inventory(findings, as_of=as_of, csv_path=csv_path, html_path=html_path))


def command_audit(args: argparse.Namespace) -> None:
    if args.limit < 1:
        raise HelpdeskError("--limit must be at least 1.")
    with open_database(args.db) as directory:
        records = directory.list_audit(limit=args.limit)
    if not records:
        print("No audit records yet.")
        return
    headers = ["Time", "Actor", "Action", "Target", "Ticket", "Result"]
    rows = [
        [
            record.timestamp,
            record.actor,
            _action_label(record.action),
            record.target,
            record.ticket or "-",
            "ok" if record.success else "failed",
        ]
        for record in records
    ]
    print(render_table(headers, rows))
    print()
    for record in records:
        print(
            f"{record.timestamp}  {record.action}  {record.target}  "
            f"{json.dumps(record.details, sort_keys=True)}"
        )


def format_user_table(users: list[User]) -> str:
    headers = ["Username", "Employee ID", "Name", "Department", "State"]
    rows = [
        [user.username, user.employee_id, user.display_name, user.department, _state(user)]
        for user in users
    ]
    return render_table(headers, rows)


def format_user(
    user: User,
    *,
    manager: User | None,
    license_catalog: dict[str, str],
) -> str:
    if manager is None:
        manager_text = user.manager_username or "(none)"
    else:
        manager_text = f"{manager.display_name} ({manager.username})"
    lines = [
        f"{user.display_name} ({user.username})",
        f"  Employee ID: {user.employee_id}",
        f"  Email: {user.email}",
        f"  Department: {user.department}",
        f"  Title: {user.title}",
        f"  Manager: {manager_text}",
        f"  Start date: {user.start_date}",
        f"  Enabled: {_yes_no(user.enabled)}",
        f"  Locked: {_yes_no(user.locked)}",
        f"  Must change password: {_yes_no(user.must_change_password)}",
        f"  Groups: {_names(user.groups)}",
        f"  Licenses: {_licenses(user.licenses, license_catalog)}",
        f"  Created: {user.created_at}",
    ]
    if user.disabled_at:
        lines.append(f"  Disabled: {user.disabled_at}")
    return "\n".join(lines)


def format_onboard(
    results: list[OnboardResult],
    *,
    reveal: bool,
    catalog: dict[str, str],
    source: Path,
    ticket: str,
) -> str:
    noun = "account" if len(results) == 1 else "accounts"
    lines = [f"Created {len(results)} {noun} from {source} for ticket {ticket}."]
    if reveal:
        lines.append(
            "Demo mode is on. Temporary passwords are printed below and are not "
            "written to the database or the audit log."
        )
    for result in results:
        lines.extend(
            [
                "",
                f"{result.display_name} ({result.username})",
                f"  Employee ID: {result.employee_id}",
                f"  Email: {result.email}",
                f"  Department: {result.department}",
                f"  Title: {result.title}",
                f"  Manager: {result.manager_username}",
                f"  Groups: {_names(result.groups)}",
                f"  Licenses: {_licenses(result.licenses, catalog)}",
                f"  Temporary password: {display_password(result.temporary_password, reveal=reveal)}",
                "  Must change at first login: yes",
            ]
        )
    return "\n".join(lines)


def format_offboard(
    result: OffboardResult, *, catalog: dict[str, str], ticket: str
) -> str:
    if result.status == "already_disabled":
        return (
            f"{result.display_name} ({result.username}) is already disabled. "
            f"No groups or licenses were changed.\n"
            f"Audit ticket {ticket}."
        )
    return "\n".join(
        [
            f"Offboarded {result.display_name} ({result.username}).",
            "  Account disabled.",
            f"  Groups removed: {_names(result.groups_removed)}",
            f"  Licenses reclaimed: {_licenses(result.licenses_reclaimed, catalog)}",
            f"  Audit ticket {ticket}.",
        ]
    )


def format_reset(result: ResetResult, *, reveal: bool, ticket: str) -> str:
    lines = [
        f"Unlocked {result.display_name} ({result.username}) and set a temporary password.",
        "  Must change at first login: yes",
        f"  Temporary password: {display_password(result.temporary_password, reveal=reveal)}",
        f"  Audit ticket {ticket}.",
    ]
    if reveal:
        lines.insert(
            1,
            "Demo mode is on. The temporary password is printed below and is not stored.",
        )
    return "\n".join(lines)


def format_inventory(
    findings: list,
    *,
    as_of: date,
    csv_path: Path,
    html_path: Path,
) -> str:
    total = len(findings)
    attention = sum(1 for item in findings if item.needs_attention)
    healthy = total - attention
    device_word = "device" if total == 1 else "devices"
    if attention == 1:
        attention_text = "1 needs attention"
    else:
        attention_text = f"{attention} need attention"
    counts = {
        flag: sum(1 for item in findings if flag in item.flags) for flag in FLAG_ORDER
    }
    lines = [
        f"Device inventory as of {as_of.isoformat()}",
        f"{total} {device_word}: {attention_text}, {healthy} healthy.",
    ]
    for flag in FLAG_ORDER:
        lines.append(f"  {FLAG_LABELS[flag]}: {counts[flag]}")
    lines.append(f"Wrote {csv_path.as_posix()}")
    lines.append(f"Wrote {html_path.as_posix()}")
    return "\n".join(lines)


def render_table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))

    def paint(row: list[str]) -> str:
        return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()

    lines = [paint(headers), paint(["-" * width for width in widths])]
    lines.extend(paint(row) for row in rows)
    return "\n".join(lines)


def _add_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", type=Path, default=Path("helpdesk.db"))


def _add_actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--actor",
        default=os.environ.get("USER") or os.environ.get("USERNAME") or "helpdesk",
        help="Name written on the audit row.",
    )


def _add_ticket(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--ticket", required=True, help=_TICKET_HELP)


def _require_ticket(ticket: str) -> None:
    text = ticket.strip()
    if not text or any(character.isspace() for character in text) or len(text) > 40:
        raise HelpdeskError("Ticket must be 1 to 40 characters with no spaces.")


def _parse_as_of(value: str | None) -> date:
    if value is None:
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HelpdeskError("--as-of must be YYYY-MM-DD.") from exc


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _state(user: User) -> str:
    if not user.enabled:
        return "disabled, locked" if user.locked else "disabled"
    return "enabled, locked" if user.locked else "enabled"


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _names(values: tuple[str, ...]) -> str:
    return ", ".join(values) if values else "(none)"


def _licenses(skus: tuple[str, ...], catalog: dict[str, str]) -> str:
    if not skus:
        return "(none)"
    return ", ".join(f"{catalog.get(sku, sku)} ({sku})" for sku in skus)


def _action_label(action: str) -> str:
    if action == "password_reset":
        return "password reset"
    return action
