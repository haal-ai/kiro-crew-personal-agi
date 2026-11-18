# Personal AGI nightly schedule status

Nightly work is opt-in. Choose account-specific times and budgets.
This document grants no permission to activate schedules.

## Implemented evidence surface

`backend/schedule_status.py` exposes desired settings separately from actual
native registration. The authenticated `maintenance_schedule_status` route runs
the lookup off the gateway event loop. The Maintenance panel displays each
mode's desired start, local day, charged/remaining seconds, selected-scope
presence, last recorded runner result, real job ID and next local/UTC due time.
The latter fields remain empty without a registered native job. Reading status
does not register anything. Cost remains unknown, not a guaranteed currency cap.

The existing Maintenance ledger tests cover competing claims, restart,
duplicate-run idempotency, shared resume accounting, midnight clipping and
Europe/Paris DST transitions. These are source tests, not scheduled live runs.

## Activation blocker

Native host source deliberately rejects app-owned cron session creation/control
with `app_owned_cron_caller`. The runner needs owned session Stop and settlement
to enforce deadlines. Public ScriptContext provides no proven authenticated
per-user entry into the cached app runner that removes this limitation.
See `docs/scheduled-maintenance.md` and
`proof/maintenance-direct-script-audit.json` for the inspected native contracts.
Per-job native timeouts alone do not enforce the shared local-day budget or
prove that an outstanding native model turn terminated.

No jobs, placeholder scripts, caller-identity substitutions, protected config
changes or core changes were made. Native job IDs and next due times are unset.
Actual native missing/repeated-hour behavior has not been observed for these
unregistered jobs. Daily-ledger DST tests do not substitute for that evidence.

## Remaining acceptance gaps

- A supported authenticated native scheduled entry with owned cancellation and
  verified settlement is needed before registering either job.
- The installed 0.2.2 recovery receipt reports a rejected reconciliation and
  downtime charge (1,214 seconds); no fabricated receipt/reset was applied.
  `proof/ui-stop-fix-install-reconcile.json` records the exact outcome. Backend
  recovery and the coordinated app-only installer own the next live action.
- Separate subject-exploration and cleanup-scan per-run budgets are not yet
  universally charged to the Maintenance local-day ledger. The day cap must not
  be advertised as covering those separate paths until integrated and tested.
- Europe/Paris is currently the fixed ledger timezone. Arbitrary per-mode
  timezone changes require an explicit durable accounting migration; not done.
- Schedule-status UI syntax and backend tests pass; this new status surface has
  no fresh browser screenshot or installed/live proof in this receipt.

Targeted verification: 17 tests passed via `python -m unittest
tests.test_schedule_status tests.test_maintenance -v`. The complete source
verification commands also passed; their outcomes are in `proof/checks.json`.
Nothing here claims that nightly Dreaming or Cleaning is active.
