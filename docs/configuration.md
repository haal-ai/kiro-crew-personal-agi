# Configuration and credentials

Configure Personal AGI for the current user and deployment. Keep private values outside the source repository.

## Install and select sources

1. Use the Kiro Crew app manager to install or update the app from the source repository.
2. Open Personal AGI through the signed-in dashboard.
3. In **Sources**, select the permitted source families and specific document folders.
4. Configure automation and inference allowances through the app's normal controls.
5. Check the installed version and source coverage before starting work.

Folder paths, selected repositories, connectors, knowledge, and initialization state belong to the account's local app data. They are not portable defaults. A source selection does not grant access to unreadable information.

The app uses Kiro Crew's authenticated SDK and native inference. Authorize supported connectors through the host. Do not put a password, token, host secret, session cookie, or account database in source files, examples, or command arguments.

## Preserve an existing installation

Use the existing account namespace, source selections, initialization bank, and approved limits. Do not reset a ledger or create a new bank to bypass an exhausted allowance. Use SQLite's backup API for an authorized live database backup; copying a database file alone can omit WAL data.

Confirm that active and interrupted inference has settled before changing deployed code, settings, or source scope. Use the normal app lifecycle and gateway controls. A source commit does not prove that the installed application is updated or idle.

## Optional legacy metadata labels

The topic selector excludes generic owner/user/requester progress messages and other maintenance metadata. Older installations can have progress messages that use a person's name instead of a generic role.

For those installations, put the private labels in `~/.config/kiro-crew/private-integrations.json`. An explicit `KIRO_CREW_PRIVATE_CONFIG` path can override that location. The app reads this file without modifying it and reloads changed values on the next check. A synthetic configuration is:

```json
{ "personal_agi": { "legacy_metadata_labels": ["Sample Owner"] } }
```

Alternatively, supply `PERSONAL_AGI_META_LABELS` in the process environment. Use a comma-separated list. Both sources are combined. Labels are literal text, not regular expressions. A synthetic environment example is:

```sh
export PERSONAL_AGI_META_LABELS='Sample Owner,Example Requester'
```

Keep the real values in the deployment's private environment configuration. Do not commit them. Preserve the same labels during an existing installation's migration if its previous source used those labels to exclude progress records. Without this optional setting, those legacy messages can become eligible lessons. A malformed existing private file stops eligibility checks rather than silently dropping its exclusions. Review this setting before deploying the portable version to an existing account.

The private JSON file can be updated without a gateway restart. Do not restart a gateway with active or unconfirmed inference just to change an environment variable. Apply it through the deployment's normal maintenance procedure after work has settled.

## Developer checks

Use the existing Kiro Crew Python environment for Python tests and manifest validation. Tests create their own temporary fixture data.

```sh
python -m unittest discover -s tests -v
node --test tests/*.test.mjs
```

Browser fixture tests use the existing host dependencies when `KIROCREW_SOURCE` identifies a Kiro Crew source checkout. They can be skipped when that checkout is not available. Preview scripts can also use `CANVAS_SOURCE`, `PLAYWRIGHT_EXECUTABLE`, `BROWSER_EXECUTABLE`, or `KIROCREW_PYTHON` where their argument checks require them. Use paths from the current machine; do not hardcode a developer's home folder.

Live verification scripts are separate from isolated tests. Read the script and its explicit action flags before running it. They can capture selected sources or update topic pages. They require the normal authenticated dashboard session and any documented backup and consent conditions.

Build a source-only archive with:

```sh
python scripts/package_app.py
```

Inspect the archive before distribution. It must exclude `.git`, `data`, credentials, account databases, `proof`, `test-results`, and prior release artifacts. Keep real screenshots, logs, account evidence, and backups in private storage.
