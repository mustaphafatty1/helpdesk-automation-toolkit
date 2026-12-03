# Help desk automation toolkit

A small IT help desk toolkit for onboarding, offboarding, password resets, and device inventory. It runs on your own machine against a mock directory, so you can demo it in an interview without an Active Directory domain or a Microsoft 365 tenant.

The sample company is fictional. Account names, employee IDs, and devices are made up. Nothing in this repository is a real credential.

## What it does

1. **Onboarding.** Read a CSV of new hires. For each person, generate a username, create the account, assign groups and licenses from the department policy, and set a temporary password that must be changed at first login.
2. **Offboarding.** Disable the account, remove its groups, reclaim its licenses, and write an audit record of exactly what was removed. The account row stays so the history still has someone to point at.
3. **Password reset.** Check the requester's identity, and only then generate a temporary password, unlock the account, require a change at first login, and log the action. A failed check is logged too, and it does not say which fact was wrong.
4. **Device inventory.** Read a device export and write a CSV and an HTML report. Devices are flagged for low disk, an outdated OS, a stale check-in, or disk encryption that is off.

## What a full run leaves behind

After the walkthrough below, the local directory has:

- 3 new accounts: Avery Kim (`akim`), Noah Alvarez (`nalvarez`), and Casey Dalton (`cdalton2`, because `cdalton` was already taken)
- Chris Dalton (`cdalton`) disabled, with no groups and no licenses
- Luis Romero (`lromero`) unlocked, with a new temporary password that must be changed at first login
- `reports/device-inventory.csv` and `reports/device-inventory.html` (7 devices, 6 flagged)
- an audit log with one row per action, including the failed identity check

## Tools

- Python 3.11 or newer
- SQLite, `csv`, `hashlib`, and `secrets` from the standard library
- pytest, for the tests
- GitHub Actions, which runs the tests on Python 3.11 and 3.12 and then runs `scripts/demo.sh`

There are no third-party libraries at runtime. `pip install` is only needed so the `helpdesk` command and pytest are available.

## Why Python

Help desk work is often written in PowerShell against Active Directory. This project uses Python so the same commands run on Windows, macOS, and Linux, including a GitHub-hosted runner, with nothing extra to install beyond Python.

The workflows are the same shape as the PowerShell you would write against a real directory:

| This toolkit | What you would call in production |
| --- | --- |
| `helpdesk onboard` | `New-ADUser`, or a Microsoft Graph create-user call, plus group and license assignment |
| `helpdesk offboard` | `Disable-ADAccount`, remove group membership, remove licenses |
| `helpdesk reset-password` | `Set-ADAccountPassword` and `Unlock-ADAccount`, after the identity check your desk already does |
| `helpdesk inventory` | an Intune or RMM device export, then the same flag rules |

PowerShell 7 can call the `helpdesk` command from a script. This repo does not ship a second copy of the logic in PowerShell, so the two cannot drift apart.

## What this does not do

`SqliteDirectory` is the only directory backend. Workflows talk to the `DirectoryBackend` methods in `src/helpdesk/directory.py`. A Graph or Active Directory backend would implement those methods and leave the workflows alone.

That backend is not in this repository. These commands do not connect to Active Directory, Entra ID, or Microsoft 365, and they will not until someone writes that class.

The license labels (`M365-E3`, `M365-E5`, `VISIO`) are names in the mock catalog. They are not Microsoft Graph `skuId` GUIDs.

## Layout

```
src/helpdesk/          workflows and the SQLite directory
data/                  sample company, CSV files, and the two policy files
tests/                 pytest
scripts/demo.sh        the walkthrough, including the two commands that should fail
.github/workflows/     CI
```

| If you are walking someone through... | Open |
| --- | --- |
| Usernames and employee IDs | `src/helpdesk/identity.py` |
| The new-hire CSV | `src/helpdesk/onboarding.py` |
| Disable, groups, licenses | `src/helpdesk/offboarding.py` |
| The identity check | `src/helpdesk/password_reset.py` |
| Flag rules | `src/helpdesk/inventory.py` |
| The storage seam | `src/helpdesk/directory.py`, then `sqlite_directory.py` |
| Password hashing and `--demo` | `src/helpdesk/passwords.py` |

Department policy (`data/department_policy.json`):

| Department | Groups | Licenses |
| --- | --- | --- |
| Engineering | All-Staff, Engineering, VPN-Users | M365-E3, VISIO |
| Sales | All-Staff, Sales, VPN-Users | M365-E3 |
| Finance | All-Staff, Finance, VPN-Users | M365-E3 |
| IT | All-Staff, IT, VPN-Users, Helpdesk-Operators | M365-E5 |
| HR | All-Staff, HR, VPN-Users | M365-E3 |

A new hire in a department that is not on this list is rejected. Editing the file changes the next run. You do not need to re-seed the database for a policy change.

Device rules (`data/inventory_policy.json`), applied on the report date you pass with `--as-of`:

- Low disk: free space under 15% or under 20 GB
- Outdated OS: older than Windows 10 22H2, Windows 11 23H2, or macOS 14.0. Anything not on that list is flagged too.
- Stale check-in: last check-in more than 14 days before the report date
- Not encrypted: disk encryption is off

## Run it

Run everything from the repository root.

### 1. Setup

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

If `helpdesk` is not on your PATH, the same commands work as `python -m helpdesk`.

### 2. Tests

```bash
pytest
```

### 3. Walkthrough

`bash scripts/demo.sh` runs every step below, and it expects the invalid CSV and the bad identity check to exit 2. Run the steps yourself when you want to stop and show one screen at a time. On Windows, use the commands in PowerShell. The shell script is the bash copy of those same steps.

Start clean. Skip this on a fresh clone.

```bash
rm -f helpdesk.db
rm -rf reports
```

```powershell
Remove-Item -Force -ErrorAction SilentlyContinue helpdesk.db
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue reports
```

Create the directory and look at who already works here. Luis Romero is locked. That is the account the reset will unlock.

```bash
helpdesk init
helpdesk list-users
```

`list-users` prints the same table again, with a count on the first line. `init` prints this:

```
Created helpdesk.db with 6 users, 8 groups, and 3 license SKUs.
The audit log is empty. Device data stays in the export file.

Username  Employee ID  Name          Department   State
--------  -----------  ------------  -----------  ---------------
sokonkwo  E10021       Sam Okonkwo   IT           enabled
mpatel    E10022       Maya Patel    IT           enabled
lromero   E10023       Luis Romero   Sales        enabled, locked
pnair     E10024       Priya Nair    Finance      enabled
cdalton   E10025       Chris Dalton  Engineering  enabled
nshah     E10026       Nina Shah     HR           enabled
```

Reject a bad CSV before you create anyone. `data/new_hires_invalid.csv` has two bad rows and one good row (Avery Kim). The good row is not created either. This command exits 2.

```bash
helpdesk onboard --csv data/new_hires_invalid.csv --ticket ONB-1002 --actor a.tech
```

```
Error: No accounts were created.
data/new_hires_invalid.csv line 2: No onboarding policy for department 'Marketing'. Known departments: Engineering, Finance, HR, IT, Sales.
data/new_hires_invalid.csv line 3: No manager named 'nobody'.
```

Onboard the real file. `--demo` prints the temporary passwords on your screen. Leave it off on a shared screen and that line reads `(hidden, pass --demo to print it)`. The sample below uses a placeholder instead of a password, so this file never contains one. Yours will be 16 characters, different every run, and it is not written to the database or the audit log.

```bash
helpdesk onboard --csv data/new_hires.csv --ticket ONB-1001 --actor a.tech --demo
```

```
Created 3 accounts from data/new_hires.csv for ticket ONB-1001.
Demo mode is on. Temporary passwords are printed below and are not written to the database or the audit log.

Avery Kim (akim)
  Employee ID: E10027
  Email: akim@northwind.example
  Department: Engineering
  Title: Junior Systems Administrator
  Manager: sokonkwo
  Groups: All-Staff, Engineering, VPN-Users
  Licenses: Microsoft 365 E3 (M365-E3), Visio Plan 2 (VISIO)
  Temporary password: <printed on your screen>
  Must change at first login: yes

Noah Alvarez (nalvarez)
  Employee ID: E10028
  Email: nalvarez@northwind.example
  Department: Sales
  Title: Sales Development Representative
  Manager: sokonkwo
  Groups: All-Staff, Sales, VPN-Users
  Licenses: Microsoft 365 E3 (M365-E3)
  Temporary password: <printed on your screen>
  Must change at first login: yes

Casey Dalton (cdalton2)
  Employee ID: E10029
  Email: cdalton2@northwind.example
  Department: Engineering
  Title: IT Support Specialist
  Manager: sokonkwo
  Groups: All-Staff, Engineering, VPN-Users
  Licenses: Microsoft 365 E3 (M365-E3), Visio Plan 2 (VISIO)
  Temporary password: <printed on your screen>
  Must change at first login: yes
```

Casey is `cdalton2` because Chris Dalton already owns `cdalton`. The rule is the first letter of the first name plus the last name, lowercase, letters only. Accents are dropped (`José Nuñez` becomes `jnunez`).

```bash
helpdesk show-user --username cdalton2
```

The `Created` time is the moment the command ran. The rest matches the block above, and the manager is shown as `Sam Okonkwo (sokonkwo)`.

Offboard Chris. Then run it again. The second run does not remove the licenses a second time.

```bash
helpdesk offboard --username cdalton --ticket OFF-2044 --actor a.tech
helpdesk show-user --username cdalton
helpdesk offboard --username cdalton --ticket OFF-2045 --actor a.tech
```

```
Offboarded Chris Dalton (cdalton).
  Account disabled.
  Groups removed: All-Staff, Engineering, VPN-Users
  Licenses reclaimed: Microsoft 365 E3 (M365-E3), Visio Plan 2 (VISIO)
  Audit ticket OFF-2044.
```

```
Chris Dalton (cdalton)
  Employee ID: E10025
  Email: cdalton@northwind.example
  Department: Engineering
  Title: Systems Engineer
  Manager: Sam Okonkwo (sokonkwo)
  Start date: 2024-08-19
  Enabled: no
  Locked: no
  Must change password: no
  Groups: (none)
  Licenses: (none)
  Created: 2024-08-19T15:00:00+00:00
  Disabled: <the time you ran offboard>
```

```
Chris Dalton (cdalton) is already disabled. No groups or licenses were changed.
Audit ticket OFF-2045.
```

Reset Luis's password. The check is his employee ID (`E10023`) and his manager's last name (`Okonkwo`). The wrong name exits 2, leaves the account locked, and still writes an audit row.

```bash
helpdesk reset-password --username lromero --employee-id E10023 --manager-last-name Wrong --ticket INC-3390 --actor a.tech
```

```
Error: Identity check failed for lromero. The account was not changed.
```

```bash
helpdesk reset-password --username lromero --employee-id E10023 --manager-last-name Okonkwo --ticket INC-3391 --actor a.tech --demo
helpdesk show-user --username lromero
```

```
Unlocked Luis Romero (lromero) and set a temporary password.
Demo mode is on. The temporary password is printed below and is not stored.
  Must change at first login: yes
  Temporary password: <printed on your screen>
  Audit ticket INC-3391.
```

`show-user` then reports `Locked: no` and `Must change password: yes`. Sam Okonkwo has no manager on the account, so this check cannot pass for him. A disabled account is not reset either. Try Chris after the offboard if you want to show that.

Build the device report. `--as-of 2026-12-01` keeps the flags stable no matter when you run it. Open the HTML file afterward. It has no remote assets.

```bash
helpdesk inventory --as-of 2026-12-01 --output-dir reports --ticket RPT-1201 --actor a.tech
```

```
Device inventory as of 2026-12-01
7 devices: 6 need attention, 1 healthy.
  Low disk: 3
  Outdated OS: 3
  Stale check-in: 2
  Not encrypted: 1
Wrote reports/device-inventory.csv
Wrote reports/device-inventory.html
```

`LAP-1042` is the healthy machine. `LAP-1510` still flags low disk at 28% free, because 18 GB is under the 20 GB floor. `LAP-1302` has all four flags. Change a number in `data/devices.json` or in `data/inventory_policy.json` and run the command again.

Read the audit log. Times will be the moment you ran the commands. The failed reset is in there, and none of the rows contain a password.

```bash
helpdesk audit
```

```
Time                       Actor   Action          Target            Ticket    Result
-------------------------  ------  --------------  ----------------  --------  ------
<your timestamp>           a.tech  onboard         akim              ONB-1001  ok
<your timestamp>           a.tech  onboard         nalvarez          ONB-1001  ok
<your timestamp>           a.tech  onboard         cdalton2          ONB-1001  ok
<your timestamp>           a.tech  offboard        cdalton           OFF-2044  ok
<your timestamp>           a.tech  offboard        cdalton           OFF-2045  ok
<your timestamp>           a.tech  password reset  lromero           INC-3390  failed
<your timestamp>           a.tech  password reset  lromero           INC-3391  ok
<your timestamp>           a.tech  inventory       device-inventory  RPT-1201  ok
```

Each row is followed by a JSON line. The offboard row lists the groups and licenses that were actually removed:

```json
{"display_name": "Chris Dalton", "groups_removed": ["All-Staff", "Engineering", "VPN-Users"], "licenses_reclaimed": ["M365-E3", "VISIO"], "status": "offboarded"}
```

The second offboard is `"status": "already_disabled"` with empty lists. The bad reset is `{"identity_check": "failed"}`.

To do the whole thing in one shot:

```bash
bash scripts/demo.sh
```

Run `helpdesk init --force` to replace the database and start over. Add `--demo` only when you are fine with the password being on screen.

## How a password is handled

- The generator builds 16 characters with a lower-case letter, an upper-case letter, a digit, and a symbol.
- It skips characters that sound alike on a phone call: `0`, `O`, `1`, `l`, and `I`.
- The database stores `pbkdf2_sha256` with a random salt and 100,000 iterations. The plaintext is not stored.
- The audit row says a password was issued. It does not contain the password.
- `--demo` is the only way the CLI prints it. Without that flag the line is `(hidden, pass --demo to print it)`.
- Seeded staff get a random password that is thrown away during `helpdesk init`. A reset is how you put a known temporary password on an existing account.

The work factor is for this mock. Active Directory or Entra would hash the password themselves. A production backend would not store this hash.

## Talking points for an interview

- The new-hire file is checked before anyone is created. One bad row rejects the batch, including rows that were fine. I can show that with `data/new_hires_invalid.csv`, and the test that locks it in is `tests/test_onboarding.py`.
- Usernames are a rule, not a hand-typed value. Casey Dalton becomes `cdalton2` because Chris already has `cdalton`. A second new Dalton in the same file would be `cdalton3`.
- I do not log the temporary password. The hash is PBKDF2, the audit record only says that a password was set, and `--demo` is an explicit choice for a screen I control. Printing the result object also masks the value.
- A password reset has to match the employee ID and the manager's last name. The error does not say which one missed. The miss is still an audit row, and the account is unchanged. When it passes, the account is unlocked and the user must change the password at first login.
- I will not reset a disabled account. After Chris is offboarded, a correct identity check still refuses the reset.
- Offboarding disables the account instead of deleting it, pulls every group, and reclaims every license. The audit row names what was removed. Running it twice does not invent a second reclaim.
- The device rules are data. `LAP-1510` has 28% free and is still low disk, because 18 GB is under 20 GB. I can change the threshold in `data/inventory_policy.json` and rerun the report without touching the workflow. `--as-of` pins the date so the demo does not change next month.
- The workflows never import SQLite. They call `DirectoryBackend`. Replacing the mock means writing a new class for Graph or Active Directory. I can point at the method list. I will not claim that class already exists.
- The tests cover the collision, the batch rollback, the failed identity check, the flag boundaries, and the README commands. GitHub Actions runs those tests and `scripts/demo.sh`.

## License

MIT. See [LICENSE](LICENSE).
