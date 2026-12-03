"""CSV and HTML renderers for the device report.

The HTML file is self-contained: no scripts, no remote assets, so it opens
from disk during a walkthrough.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from html import escape
from pathlib import Path

from helpdesk.inventory import FLAG_LABELS, FLAG_ORDER, DeviceFinding
from helpdesk.models import InventoryPolicy, format_timestamp


def write_reports(
    findings: list[DeviceFinding],
    output_dir: Path,
    *,
    policy: InventoryPolicy,
    as_of: date,
    generated_at: datetime,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "device-inventory.csv"
    html_path = output_dir / "device-inventory.html"
    csv_path.write_text(render_csv(findings), encoding="utf-8")
    html_path.write_text(
        render_html(findings, policy=policy, as_of=as_of, generated_at=generated_at),
        encoding="utf-8",
    )
    return csv_path, html_path


def render_csv(findings: list[DeviceFinding]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "hostname",
            "assigned_user",
            "os_name",
            "os_version",
            "last_checkin",
            "disk_free_gb",
            "disk_total_gb",
            "disk_free_percent",
            "encryption_enabled",
            "flags",
            "needs_attention",
        ]
    )
    for finding in findings:
        device = finding.device
        writer.writerow(
            [
                _csv_safe(device.hostname),
                _csv_safe(device.assigned_user),
                _csv_safe(device.os_name),
                _csv_safe(device.os_version),
                device.last_checkin.isoformat(),
                _format_number(device.disk_free_gb),
                _format_number(device.disk_total_gb),
                f"{finding.disk_free_percent:.1f}",
                "yes" if device.encryption_enabled else "no",
                ";".join(finding.flags),
                "yes" if finding.needs_attention else "no",
            ]
        )
    return buffer.getvalue()


def render_html(
    findings: list[DeviceFinding],
    *,
    policy: InventoryPolicy,
    as_of: date,
    generated_at: datetime,
) -> str:
    total = len(findings)
    attention = sum(1 for item in findings if item.needs_attention)
    healthy = total - attention
    counts = {
        flag: sum(1 for item in findings if flag in item.flags) for flag in FLAG_ORDER
    }
    cards = "\n".join(
        [
            _card("Devices", str(total)),
            _card("Need attention", str(attention)),
            _card("Healthy", str(healthy)),
        ]
    )
    flag_cards = "\n".join(
        _card(FLAG_LABELS[flag], str(counts[flag])) for flag in FLAG_ORDER
    )
    rows = "\n".join(_row(finding) for finding in findings) or (
        "<tr><td colspan=\"7\">No devices in this export.</td></tr>"
    )
    minimums = ", ".join(
        f"{_html(name)} {_html(version)}" for name, version in policy.minimum_os
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Device inventory {escape(as_of.isoformat())}</title>
  <style>
    body {{ margin: 2rem; font-family: "Segoe UI", system-ui, sans-serif; background: #f4f6f8; color: #1c2833; }}
    h1 {{ font-size: 1.5rem; margin-bottom: 0.25rem; }}
    p {{ color: #425466; }}
    .cards {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin: 1rem 0; }}
    .card {{ background: #fff; border-radius: 8px; padding: 0.7rem 1rem; min-width: 7.5rem; box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
    .card strong {{ display: block; font-size: 1.35rem; }}
    .card span {{ color: #5c6b7a; font-size: 0.85rem; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; }}
    th, td {{ text-align: left; padding: 0.55rem 0.7rem; border-bottom: 1px solid #e6ebf0; vertical-align: top; }}
    th {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: .03em; color: #5c6b7a; }}
    tr.flagged {{ background: #fff8f1; }}
    .flag {{ display: inline-block; margin: 0 0.3rem 0.3rem 0; padding: 0.1rem 0.45rem; border-radius: 999px; background: #fde8d0; color: #8a4b08; font-size: 0.85rem; }}
    .ok {{ color: #1e7a46; }}
    .legend {{ max-width: 46rem; }}
    @media print {{
      body {{ background: #fff; margin: 0.5in; }}
      .card {{ box-shadow: none; border: 1px solid #ddd; }}
    }}
  </style>
</head>
<body>
  <h1>Device inventory</h1>
  <p>As of {escape(as_of.isoformat())}. Generated {escape(format_timestamp(generated_at))}.</p>
  <div class="cards">
    {cards}
    {flag_cards}
  </div>
  <table>
    <thead>
      <tr>
        <th>Hostname</th>
        <th>User</th>
        <th>OS</th>
        <th>Last check-in</th>
        <th>Free disk</th>
        <th>Encrypted</th>
        <th>Flags</th>
      </tr>
    </thead>
    <tbody>
      {rows}
    </tbody>
  </table>
  <h2>How a device gets flagged</h2>
  <ul class="legend">
    <li>Low disk: free space under { _number(policy.low_disk_free_percent) }% or under { _number(policy.low_disk_free_gb) } GB.</li>
    <li>Outdated OS: older than {minimums}, or an operating system that is not on that list.</li>
    <li>Stale check-in: last check-in more than {policy.stale_checkin_days} days before {escape(as_of.isoformat())}.</li>
    <li>Not encrypted: disk encryption is off.</li>
  </ul>
  <p>This file was built from an export. It does not connect to Intune or any other management service.</p>
</body>
</html>
"""


def _html(value: str) -> str:
    # Brace-escape after HTML-escape so a hostname like "{x}" cannot break
    # the f-string that assembles the page.
    return escape(value, quote=True).replace("{", "&#123;").replace("}", "&#125;")


def _card(label: str, value: str) -> str:
    return (
        f'<div class="card"><strong>{_html(value)}</strong>'
        f"<span>{_html(label)}</span></div>"
    )


def _row(finding: DeviceFinding) -> str:
    device = finding.device
    if finding.flags:
        flags = "".join(
            f'<span class="flag">{escape(FLAG_LABELS[flag])}</span>'
            for flag in finding.flags
        )
        kind = "flagged"
    else:
        flags = '<span class="ok">Healthy</span>'
        kind = "healthy"
    free = (
        f"{_format_number(device.disk_free_gb)} GB of "
        f"{_format_number(device.disk_total_gb)} GB "
        f"({finding.disk_free_percent:.1f}%)"
    )
    encrypted = "yes" if device.encryption_enabled else "no"
    return (
        f'<tr class="{kind}">'
        f"<td>{_html(device.hostname)}</td>"
        f"<td>{_html(device.assigned_user)}</td>"
        f"<td>{_html(device.os_name)} {_html(device.os_version)}</td>"
        f"<td>{_html(device.last_checkin.isoformat())}</td>"
        f"<td>{_html(free)}</td>"
        f"<td>{encrypted}</td>"
        f"<td>{flags}</td>"
        "</tr>"
    )


def _format_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.1f}"


def _number(value: float) -> str:
    return _html(_format_number(value))


def _csv_safe(value: str) -> str:
    # Excel treats a leading =, +, -, or @ as a formula. Device names come
    # from an export, so prefix those characters before a technician opens
    # the file.
    if value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
