#!/usr/bin/env bash
# Run the walkthrough from a clean directory database.
# Requires the `helpdesk` command (pip install -e ".[dev]") and a shell
# started in any directory; the script cds to the repository root.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v helpdesk >/dev/null 2>&1; then
  echo "helpdesk is not on PATH. From the repository root run:"
  echo '  python -m pip install -e ".[dev]"'
  exit 1
fi

rm -f helpdesk.db
rm -rf reports

helpdesk init
helpdesk list-users

set +e
helpdesk onboard --csv data/new_hires_invalid.csv --ticket ONB-1002 --actor a.tech
status=$?
set -e
if [[ "$status" -ne 2 ]]; then
  echo "expected the invalid CSV to exit 2, got ${status}"
  exit 1
fi

helpdesk onboard --csv data/new_hires.csv --ticket ONB-1001 --actor a.tech --demo
helpdesk show-user --username cdalton2

helpdesk offboard --username cdalton --ticket OFF-2044 --actor a.tech
helpdesk show-user --username cdalton
helpdesk offboard --username cdalton --ticket OFF-2045 --actor a.tech

set +e
helpdesk reset-password \
  --username lromero \
  --employee-id E10023 \
  --manager-last-name Wrong \
  --ticket INC-3390 \
  --actor a.tech
status=$?
set -e
if [[ "$status" -ne 2 ]]; then
  echo "expected the bad identity check to exit 2, got ${status}"
  exit 1
fi

helpdesk reset-password \
  --username lromero \
  --employee-id E10023 \
  --manager-last-name Okonkwo \
  --ticket INC-3391 \
  --actor a.tech \
  --demo
helpdesk show-user --username lromero

summary="$(helpdesk inventory --as-of 2026-12-01 --output-dir reports --ticket RPT-1201 --actor a.tech)"
printf '%s\n' "$summary"
printf '%s\n' "$summary" | grep -q "7 devices: 6 need attention, 1 healthy."
test -s reports/device-inventory.csv
test -s reports/device-inventory.html

helpdesk audit
echo
echo "Demo finished. Open reports/device-inventory.html to see the device report."
