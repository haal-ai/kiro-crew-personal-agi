# Targeted installed Stop fence fix

FINAL SUPERSEDING CONTRACT: `docs/maintenance-excerpts-and-entrypoints.md` and `proof/backend-stop-excerpts-ready.json`. The actual installed trace proved non-Stop `{mid}` meta masking typed cls. Native done, not Stop acknowledgement, is the verified settlement boundary. Expected audited total is30seconds/1770remaining if no other work, superseding earlier20second expectations below. Missing/conflicting settlement refuses correction. Actual live ledger remains unchanged by this worker. Earlier investigation notes below are historical.

Updated after v0.2.2 reconciliation rejection: native live cards encode host Stop JSON in `cls`; HTTP projection adds `meta`. The prior guard and fixture checked only projected `meta`. Native `state_parts/transcript_rows.py:is_stop_event_row` explicitly documents this distinction. Source now accepts either typed carrier only for system rows while retaining exact owner, prompt, turn, idle, queue and timestamp guards. Tests include native `cls` without `meta`, assistant spoof and malformed JSON rejection. The exact affected slot was re-read after reload: owner matches, generation1, idle/no task/no queue, original host card still present. Live correction still awaits UI installing the updated source and invoking the same `maintenance_reconcile` request. Latest packaging receipt and hashes: `proof/backend-recovery-capture-repositories-status.json`; 72 affected tests pass.

Affected plan: 1e73370b565e4d34; resumed request/slot suffix -1. The authenticated
native read showed the exact selected slot idle, queue empty, turn generation 1,
and one original user prompt followed by a host system stop_event:
stop-a7740038853444b1891cc0a3184d3f34, state stopped, outcome soft,
ts_start 2026-10-28T16:09:10.330423+00:00,
ts_end 2026-10-28T16:09:10.330995+00:00. Reservation began
2026-10-28T16:09:10.120225+00:00. The earlier cited proposed result
ad8b157ccdad487a remained in the run's results. Daily accounting retained 19s
completed plus the 10s active reservation; Cleaning remained at zero.

This proves the native turn DID dispatch and native cooperative Stop DID settle;
neither a missing-dispatch assumption nor timeout/idle inference is needed.
The app nevertheless retained a fenced lease. The original adapter returned only
Boolean confirmation and had no path to reconcile an acknowledged native Stop
after its conservative task/queue/ownership/settlement checks returned false.
It also charged until the reconciliation call, which could count downtime after
an already-acknowledged stop. Those are the demonstrated reconciliation defects.
The precise original false-return branch was not recorded by that version; task
replacement or a five-second wrapper race is NOT claimed as proven. The fix now
records exact cancel reasons and exposes scoped native diagnostics for a chosen
plan, so future cases can identify the branch rather than infer one.

Only maintenance.py, maintenance_runner.py, maintenance_integration.py and focused
tests changed. Routes/Library were not edited by this fix. No native core, UI,
manifest, installed file, credential or private native database was changed.

## Verified recovery path after UI installs the stable source

UI/parent installs the package and performs its required backend reload. Do not
manually clear leases or reset budgets. The OLD shutdown hook may conservatively
charge the whole elapsed wall time before the new code loads; that is why this
fix also supports an audited correction of a finalized lease, not only an active
one. In the same authenticated browser user context, issue EXACTLY:

POST /api/apps/personal-hub/maintenance_reconcile
body {"plan_id":"1e73370b565e4d34"}

No event, timestamp, receipt, store identity or charge is supplied by the caller.
The backend reads its persisted request/slot and inspects only that native slot.
It requires the same app owner, one turn (native generation 1), one user prompt
EXACTLY equal to the persisted selected-snapshot prompt, an empty queue, no live
native task/turn, and one typed HOST system stop_event after that prompt with a
valid terminal outcome and ordered timestamps. A replacement turn, different
prompt, wrong app owner, active task, queue or missing/assistant-authored event
REFUSES reconciliation without changing the lease/counter. A running local
runner watchdog also prevents concurrent reconciliation.

On success, Maintenance.reconcile_finish adjusts only that exact request's
reserved/finalized charge to ceil(native_stop_end - reservation_start), appends
maintenance-reconciliation audit (previous charge, verified charge, native event
and prompt hash), marks the lease stopped and releases only its owned worker
lease. This replaces an unspent 10s reservation with 1s verified elapsed use;
the original 19s remains. Expected daily total is 20s with 1780s remaining if no
other Dreaming work occurred. Repetition is idempotent by native event ID.
The proposal/results and Cleaning counter remain intact. This is evidence-based
accounting reconciliation, not deletion, an arbitrary refund or a cap reset.

Then read POST maintenance_status with the same plan_id. Confirm stopped/no active
lease, preserved cited proposal and the recorded stop_receipt/reconciled_lease.
The response also includes native_status diagnostics for this exact plan only.
Proceed with coordinated Dreaming Stop/resume acceptance and only THEN Cleaning.
This worker did not start additional modes or install the fix itself.

## Focused validation

36 budget/runner/authenticated-integration tests passed in 1.508s. Added observed
native stop event regression: prior 19s + 10s reservation, delayed reconciliation
uses 0.210770s native stop => 1s rounded charge, total20s, original proposal intact.
Negative tests refuse wrong app, active slot, queued work, newer native generation,
wrong prompt and assistant-written stop JSON. Another test proves an old shutdown
3619s downtime charge becomes 20s only through verified native evidence, with one
audit event and idempotent repeat. Existing duplicate launch, timeout, replacement
task, privacy, Stop, budget, cleanup and route contracts also pass.

Actual installed reconciliation remains pending UI installation. Receipt:
proof/backend-stop-fix-status.json, including current source hashes.
