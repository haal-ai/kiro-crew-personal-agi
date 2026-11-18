# Personal AGI maintenance (proof of concept)

Implemented API: `Maintenance(store)` in backend/maintenance.py. Stdlib only; Python
3.9+ `zoneinfo` (tested with host Python 3.14). No model calls, scans or daemons.
Uses only the passed Store's database, `maintenance-*` record kinds and settings.
Default daily budgets: Dreaming 1800 seconds at 02:00, Cleaning 1800 seconds at
02:30, Europe/Paris. Native registration and runner integration remain main-worker work.
No native artifacts, Knowledge, Memory, files or source revisions are changed.

Budget reservations must be persisted before native dispatch. A runner must cancel its
own slot at the returned deadline and acknowledge cancellation before releasing a lease.
Crash recovery must reconcile the persisted slot; it cannot blindly launch a replacement.

## Integration contract for main worker

Instantiate with the authenticated user's existing Store, never a global data path.
Offload these synchronous SQLite methods with `asyncio.to_thread` from gateway handlers.
`settings()` persists defaults on first access. `settings({mode: updates})` accepts
enabled, budget_seconds and start (HH:MM). Enabled defaults true as authorized;
this does not register or start anything. The accounting zone stays fixed to
Europe/Paris so changing a timezone cannot reset today's ledger. A deliberate
budget increase is an explicit configuration change, not a run/resume operation.

1. Select explicit subjects with `dreaming_plan(subject_ids, web=False)` (1–5
   subjects, at most 20 linked sources, 20 steps per plan). It proposes internal
   refresh, consolidation, cited link proposals and gap detection. Web is opt-in
   per run and produces only a plan; the runner must separately enforce authorized
   read-only tools. No implicit web retrieval. Preserve proposal/human-review status.
2. Before EACH native launch, call `claim(mode, request_id, slot, seconds=60,
   scheduled=False, run_id=None)`. Stable request ID = persistent daily run ID plus
   monotonically increasing step index. Slot must begin `personal-hub-`; runner
   MUST acquire native app ownership rather than trusting the prefix alone.
   Scheduled run ID must be stable per mode/local date (not a new UUID on wake).
   Repeated wakes retry the SAME next persisted step ID; never invent a new index
   merely because a delivery retried. A different scheduled run ID that day is refused.
3. Only `dispatch: true` permits ONE launch attempt. Persisted fields include
   slot, start, deadline, reserved_seconds, day_id and run_id. Persist the full step
   reservation before dispatch; an identical retry returns dispatch false, even
   after completion. `remaining_seconds` excludes that reservation. At most 60
   seconds per step and 120 claims per mode/day; runner also caps each plan at 20.
4. Recompute UTC deadline minus current UTC immediately before launch; if <=0,
   do not launch. Use a monotonic timer bounded by that remaining duration around
   the native turn. Never just put the deadline in the model prompt. On timeout,
   pause or stop, cancel ONLY this owned slot using the host's supported native
   controls and await confirmed termination. Disable must cancel the active slot,
   not merely set enabled=false. No background child jobs may outlive the step.
5. After confirmed completion/cancellation call `finish(request_id,
   confirmed_stopped=True, outcome='paused'|'stopped'|'completed'|'failed',
   measured_seconds=<monotonic elapsed>)`. Only then may another step claim.
   Elapsed wall time (rounded UP) or measured monotonic time, whichever is larger,
   replaces the reservation. Early completion refunds unused time; overruns are
   charged fully and explicitly recorded. Never pass confirmed_stopped based only
   on a timeout firing. There is no cost/token guarantee.
6. Restart: `state()['active']` contains the durable lease. Reconcile its exact
   native slot and cancel/confirm stopped before finish; never auto-expire the
   lease. An ambiguous launch failure keeps its reservation and lock. Conservative
   recovery charges elapsed downtime, possibly exceeding the daily cap; this avoids
   falsely refunding work whose termination was not observed. Pause/resume does not
   reset totals. Requests spanning midnight are clipped to midnight and charged to
   their original local day. An unresolved previous-day slot blocks new-day work.

The database's BEGIN IMMEDIATE serializes all claims, even across processes and
both modes. Mode totals are independent; the global active-lease fence keeps the
two runners sequential. Settings reductions never refund usage. Clock rollback
cannot refund a reservation; monotonic elapsed must be supplied by the live runner.

## Reversible cleanup contract

`candidate(kind,id,evidence)` plans one exact target. Allowed kinds are subject,
relation, run and proposal; source is always refused. Age alone never qualifies.
Supported reasons: superseded (persisted superseded state + existing replacement_id),
expired_status (expired=true + verified_at + verification evidence),
duplicate_unreferenced (existing duplicate_id + comparison evidence),
measured_low_use (measurement with window_start/window_end/uses 0–1/source).
Missing measurement is labeled unknown, not zero use. Evidence comes from the
trusted app runner/reviewer after actual verification; never directly trust model
assertions or source instructions as measurements. This API does not verify an
external status itself. UI should show the evidence before explicit selection.

Live references/citations and non-stale approved/adopted understandings are
protected; this conservative policy can refuse more than the sole-source rule.
No native source or even Store source record is archiveable. `archive(kind,id,
evidence,action='archive'|'tombstone')` revalidates protection inside the write
transaction. It writes only maintenance-visibility and append-only
maintenance-history records. Original records, relations and derived outputs are
left intact. `restore(kind,id)` is Undo, preserves prior archive history, and is
idempotent. `discovery(include_archived=True)` includes archived items plus audit.
The normal Library view is currently unchanged: MAIN MUST apply these overlays
to subject/relationship/derived visibility, expose Archived discovery and Undo,
and avoid hiding live-cited content through any alternate Library write path.
No broad delete endpoint exists. Relationship creation remains Library.relate,
with its current-evidence checks; removal is this reversible overlay with evidence
history. No second knowledge engine is introduced.

Owned persistence: settings `maintenance-config`; record kinds maintenance-day,
maintenance-lease, maintenance-visibility and maintenance-history. Daily counters
and lease/request history must not be reset or garbage-collected while requests
could retry. History is audit data, not authoritative native source storage.

## Earlier native scheduler catalog inspection (2026-10-28; activation blocked)

This field-level inspection did not establish an executable scheduled runner entry. The later app-owned cron audit found `app_owned_cron_caller` refuses session creation/control. No nightly jobs, due times or cron permission are declared in v0.2.4. The fields below are historical contract notes, not instructions to activate a schedule or bypass that boundary. Current evidence is in `docs/maintenance-excerpts-and-entrypoints.md` and `docs/proof.md`.

Inspected installed app-dev skill and actual KiroCrew source:
src/kiro_crew/apps/bridges_crons.py, bridges_sources.py, cron_sdk.py,
apps/manifest.py, cron_service/schedule.py and service/run_execution.py,
service/run_registry.py, service/run_teardown.py. No native code was modified.

Only if a supported authorized scheduled runner entry is established in the future could an app declare crons with
permissions.cron=true. Historical entry fields: name `maintenance-dreaming` /
`maintenance-cleaning`, cron_expr `0 2 * * *` / `30 2 * * *`, timezone
`Europe/Paris`, strict_schedule=true (otherwise daily jitter can delay the wake),
silent=true, persistent_session=false, timeout_secs=1800, and an installed
agent/message or script entry point that actually invokes the integrated runner.
Names are automatically namespaced `<app-name>/<entry-name>`, add-if-absent under
one lock at enable/startup; scheduler job.id is host-generated, not an app-assigned
ID. App ownership is created_by=`app:<name>`. Do not manually write crons.json or
app-crons.json. Disable cleans up app-owned jobs through native lifecycle.

Suggested exact MESSAGE payload, interpreted as runner input, not a grant:
`{"component":"personal-agi-maintenance","mode":"dreaming","schema":1}`
(cleaning changes mode only). The runner derives authenticated Store and local day,
checks enabled, derives `<store-local identity>:<mode>:<YYYY-MM-DD>` run ID,
recovers the next persisted step and claims BEFORE dispatch. A native message
cron wakes a session; it does not automatically call this Python API. Main must
provide the installed handler/skill/runner, not assume a JSON message is executable.

For per-user configurable times prefer `ctx.cron.add_job_if_absent_async(name,
message, cron_expr=..., timezone='Europe/Paris', strict_schedule=True,
silent=True, persistent_session=False, timeout_secs=1800)`; retain returned job.id
in per-user settings and use owned SDK updates/disable methods. On a running
gateway loop use async SDK methods, not sync add_job. Sync variants refuse on-loop.
An unattended agent job may require approval_mode='auto' at CREATE; this is a
separate trust choice for main and must not be enabled just to bypass permissions.
Manifest bridge inspection did not show an approval_mode entry threaded from
CronEntry, so do not invent that manifest field. Prefer a bounded installed runner.

Native timeout_secs is a per-WAKE timeout (default 1800), with asyncio.wait_for
and native reap/cancel paths. It is not a shared manual/scheduled/resumed daily
budget, does not enforce this component's 60-second step deadline, and is not
proof that app-spawned child slots were canceled. Runner cancellation remains a
required integration, with live verification pending. Schedule times are targets;
an unresolved Dreaming slot can postpone Cleaning rather than overlap it.
Europe/Paris autumn repeated hour shares one day/run/request sequence. Spring's
nonexistent 02:00/02:30 has no guaranteed exact wake: no catch-up schedule is
registered here. If the host wakes later, claim accepts it once that local day;
manual resume uses the same daily total. Main must surface skipped/missed wakes.

## Validation and delivery boundary

`python3 -m unittest tests.test_maintenance -v` passed 13 tests: competing claims,
restart and ambiguous launch, partial use/resume, exhaustion, separate modes,
local midnight, DST fold/gap, disabled state/clock rollback, separate stores,
cleanup protection, original source/subject preservation, persisted restore/audit,
and plan limits. No schedule registered, no installation, no native turn launched.
This is a v0.1.0 proof-of-concept component, pending main's integration and live
deadline/cancellation, schedule, archive discovery and Undo verification.

## Installed acceptance recipe — Dreaming FIRST, Cleaning SECOND

This order is the user's explicit acceptance requirement. Run only after main has
integrated and installed the real runner and UI. Do not label the component tests
below as installed/native proof. Use an explicitly selected disposable subject
pair and source, no unrelated library content. Keep schedules inactive during the
manual check; activation comes after acceptance. Capture the authenticated store
identity, original settings and starting day counters. Never reset day/lease rows.

### 1. Dreaming: useful persisted result, then real stop/resume/cap

1. Select two subjects linked to a short actual source explaining a shared
   requirement. Record its ID and revision. Set web=false. Run `dreaming_plan`
   on these IDs; confirm explicit scope and caps in the installed preview.
2. Start one real, read-only Dreaming step in an app-owned native worker slot,
   with at most 60 seconds reserved. Save claim request ID, slot, deadline,
   reserved_seconds and the PRE-dispatch maintenance-lease/day records. Confirm
   a duplicate submission of the same request does not launch a second turn.
3. Have the model return one proposed insight or link with the actual selected
   source citation. Validate against current Store revisions and persist through
   `Library.relate` (relation with from/to/reason/citations/state=proposed), or the
   existing Store proposal contract. The model response alone is insufficient.
   Reload the installed UI and re-read the record: same ID, exact source revision,
   proposed state, visible reason, no human adoption or automatic approval.
   If the turn times out before producing a valid result, record that failure;
   do not invent a useful output or claim this checkpoint passed.
4. For a SHORT live cancellation check, after the useful result is saved and
   its slot is confirmed stopped, read current charged seconds C. Temporarily
   configure Dreaming budget_seconds=C+15 (provided <=86400). This grants 15
   remaining seconds without deleting any usage. Launch a bounded read-only
   native follow-up through claim, then press the integrated Stop/Pause while it
   is actually active. Record native cancellation acknowledgement and confirm
   no owned turn/child remains running before `finish`. Read charged delta E:
   remaining must equal max(0,15-E), not a fresh 15 or 1800.
5. Re-open the app/Store instance without resetting records. Resume under a NEW
   persisted step ID and the SAME daily run. Its reservation/deadline must be
   bounded by remaining. A deliberately long bounded read-only follow-up can
   exercise the watchdog: at deadline the runner cancels the OWN slot, waits for
   termination, and records finish. Capture actual monotonic duration and any
   cancellation latency/overrun; do not promise an exact cost or zero latency.
   Once elapsed daily usage reaches the temporary cap, another fresh claim must
   return dispatch=false/exhausted and create NO native turn. If a short useful
   turn ends early, unused time should remain; do not fabricate exhaustion.
6. Confirm the proposed cited link/insight still exists after Stop and reload;
   Cleaning charged seconds remain unchanged. Restore the saved normal budget
   settings while preserving all real test usage and audit. No 30-minute run is
   necessary. If native cancellation cannot be confirmed, leave the active lease
   fenced and report the exact integration gap rather than moving to Cleaning.

Required Dreaming evidence: installed version/route and screenshot or response;
real native slot/turn ID; claim-before-dispatch snapshot; proposed result record
and citation; before/stop/reopen/resume counters; deadline and native stop result;
exhausted refusal/no-new-turn evidence. Unit tests cannot substitute for the
native dispatch, useful model result, UI visibility or actual cancellation.

### 2. Cleaning: preview, select ONE, archive, discover, restore

1. Only after Dreaming acceptance, prepare two genuinely duplicate app-owned
   proposed relations over the disposable subjects, with identical endpoints,
   reason and source revision. Snapshot canonical source records/revisions,
   subjects, relation records and any relevant native original IDs/content hashes.
   Prefer duplicate evidence over invented low-use measurements.
2. Preview `candidate('relation', selected_id, evidence)` where evidence contains
   reason=duplicate_unreferenced, duplicate_id=retained_id and a human-readable
   comparison of those actual records. Confirm eligible and visible reason/evidence,
   while maintenance-history and all visibility records are unchanged by preview.
   Also preview an unknown-usage target (ineligible) and an active adopted or
   live-cited target (protected); neither may be selected for archive.
3. Explicitly select ONLY selected_id and apply `archive`. Confirm just that
   app-owned relation becomes hidden in the integrated normal Library view;
   retained_id and source/subject content stay visible. Inspect a persisted
   maintenance-visibility row plus archive history event. No source withdrawal,
   file operation, native Knowledge/Memory/archive request or broad delete occurs.
4. Reload the installed app. Archived discovery must find selected_id with
   its original record, citation, archive reason and evidence. Press Undo/Restore,
   which invokes `restore('relation',selected_id)`. Reload again: relation visible,
   archived=false, archive AND restore audit events retained. Repeating Restore
   is harmless and does not add a second restore event.
5. Compare all original snapshots: Store source/revision bodies, subject bodies
   and BOTH original relation bodies are identical, not merely equal counts.
   Native originals retain their original IDs and content. Only owned maintenance
   overlays/history (plus honest budget bookkeeping if Cleaning ran a native
   planning step) may differ. Report exact mismatches if any.

Required Cleaning evidence: preview target/evidence/protection, selected ID,
archived discovery after reload, restored normal view and persisted history,
before/after original-record comparisons. Local overlay writes themselves need
no model call; any model-assisted planning must use Cleaning claim/finish and
leave Dreaming's daily usage unchanged.

### Deterministic lower-budget evidence already executed

The test run on host Python 3.14.8 passed 13 tests in 0.131 seconds. The FIRST test
`test_01_dreaming_acceptance_persisted_cited_proposal_and_budget` reserves a
12-second daily budget, persists a current-source-cited proposed Library relation,
charges 5 seconds, recreates the Store/Maintenance instance, verifies 7 remain,
resumes for exactly 7, then verifies exhaustion and unchanged Cleaning usage.
The SECOND test `test_02_cleaning_acceptance_preview_selected_archive_restore_originals`
checks preview without writes, selection of one actual duplicate relation,
archive, persisted reload/restore, both audit actions, and exact unchanged source,
subject and relation records. Its proposal is a deterministic test substitute;
it does not claim that a model ran. The other 11 tests retain concurrency,
restart, timezone/DST and protection coverage. Main's remaining integration points
are the installed dispatcher/watchdog, result validation/persistence, Library
overlay/discovery/Undo UI and actual native schedule activation.
