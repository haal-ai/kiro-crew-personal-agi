# Maintenance runner integration (proof of concept)

Implemented. Main mounts one cached `MaintenanceRunner(store, ctx)`
per authenticated Store; never create a separate runner per request. Async
API: plan, start, status, stop, archive_selected, restore, configure_schedule,
wake, activate_schedules and shutdown.
Native dispatch must persist a reservation before invoking the host, and native stop
must confirm termination before releasing the durable maintenance lease.
No changes to routes, manifest, UI, installation or core belong to this component.

## Exact route wiring for main

Import `MaintenanceRunner` from backend.maintenance_runner. Main's authenticated
route handler obtains its EXISTING per-user Store, then caches runner instances by
canonical Store.path in gateway app state. Construct as `MaintenanceRunner(store,
ctx)`. AppContext comes from the existing backend.hooks.routes contract. It must
carry http_app with the real state; no raw HTTP client, copied credential or new
daemon is used. Do not put awaitable calls in the existing synchronous perform()
closure. These runner methods already offload SQLite reads/writes themselves.

Suggested authenticated POST actions (names chosen by main, no route added here):

- maintenance_plan: `await runner.plan(mode, subject_ids, web=False)` returns
  the persisted plan, selected subject/source snapshots and a plan id. Limits:
  1–5 subjects, 20 sources, 40000 source characters, 20 steps. Cleaning also
  returns a structural duplicate preview. No model dispatch happens in plan.
- maintenance_start: `await runner.start(plan_id, operation_id, seconds=60)`.
  operation_id MUST be stable across retries of one click, and NEW for a deliberate
  resume. Returns immediately after claim is persisted and the watchdog task is
  created. Status includes request_id, slot, next_step, operations and claim.
  Returns refusal if exhausted. A duplicate never authorizes another launch.
- maintenance_status: `await runner.status(plan_id=None)`. Returns durable runs
  and budget/active leases. A missing in-memory task is NOT evidence of native
  completion. After restart call stop to reconcile an unresolved run.
- maintenance_stop: `await runner.stop(plan_id)`. Waits for native stop confirmation
  then records elapsed usage. Unconfirmed native stop returns status=fenced with
  active durable lease retained. Never report it as stopped. No hard kill or trust
  escalation is introduced. Main should allow a pending response and poll status
  rather than impose its existing 15-second local-write timeout on this await.
- maintenance_archive: `await runner.archive_selected(cleaning_plan_id, ids)`.
  Only explicitly selected eligible preview IDs, at most 20, are accepted. Each
  item is revalidated transactionally. Multi-item application is per-item atomic;
  main should select one item for the acceptance smoke.
- maintenance_restore: `await runner.restore(kind, id)` delegates reversible Undo.
- maintenance_schedule_scope: `await runner.configure_schedule(mode, plan_id)`
  persists explicit subjects for that mode. Does NOT activate any native job.
- The installed authenticated scheduled entry invokes `await runner.wake(mode)`
  for its SAME user Store. It refreshes snapshots from configured subject IDs,
  binds one persistent mode/local-date plan, then starts one bounded step. A
  repeated wake on the same day uses the same operation ID and cannot relaunch.
  One useful step is the default daily work; 1800 seconds is a maximum, not an
  obligation to consume the full period. Manual resume can use additional steps
  within the same daily counter.

On native app teardown/main gateway shutdown, `await runner.shutdown()` for each
cached runner. That stops active owned work and retains fences on uncertainty.
Do not drop the cache while tasks are active. Main still applies visibility
overlays in Library and supplies Archived/Undo UI as documented in maintenance.md.

## Native transport prerequisites and exact calls

NativeSlotTransport uses AppContext.http_app['state'] and the verified native
`acquire_worker_slot(state, ctx.name, key, project=store.path.parent,
agent=configured_agent, timeout=2)` API. No trust=True or trusted_patterns are
passed. `slot.enqueue_or_run_prompt(prompt, _run_chat, state)` starts the native
turn without touching private slot ownership/trust fields. This public slot
admission API and native `_run_chat` callable were checked against actual source;
the internal `_run_chat` import is isolated in the adapter and remains a version
coupling requiring installed smoke on upgrades. It never calls ctx.spawn because
SpawnSDK offers run/is_done but NO stop method.

MAIN MUST package a dedicated agent in its own app agents declarations (the normal
manifest app installation mechanism, not a direct trust-root write) and configure
ctx.config['maintenance_agent'] to the installed declared agent name. Its effective
global spec must have tools=[], allowedTools=[], mcpServers={}, resources=[] (or
omitted), hooks={} (or omitted), includeMcpJson=false. Native roster resolution
must point to THIS app's `<app-name>--...json`, with no project shadow. The adapter
checks that before each acquire and refuses if missing/unrestricted. Backend model
selection remains the native user's setting. No model API/dependency/runtime added.
Live acceptance must verify that the current harness honors this tool-free spec;
the Python fake-native tests do not establish runtime tool enforcement.

The tool-free restriction is what makes no-child work possible. This version
does not advertise web, tools, Memory or new searches to the model. Optional web
requests fail with a narrow capability explanation; a future native connector
adapter needs its own authorized read-only scope and confirmed child cancellation.
Do NOT relax tools merely to make web work under the current watchdog.

After claim, the runner computes UTC deadline minus current UTC, starts the owned
native turn, and uses asyncio.wait with a monotonic timeout plus a Stop event.
Canceling the result-await task is not treated as canceling native work. On every
termination path the adapter invokes native `stop_slot_turn(state, slot,
source='app:'+ctx.name, escalate=False)` when active and awaits the exact native
task. Only idle, empty-queue, same-app slots confirm termination. A missing slot,
another owner, a nonempty queue, a native timeout or uncertain termination keeps
the durable active lease fenced. Native cooperative stop may itself take time;
actual overrun/cancellation latency is charged, never hidden as a cost guarantee.
The adapter retains the exact native task object in-process and refuses to stop
a different task in the same slot. After restart it cannot prove a live task's
identity from a slot name alone, so a still-running task remains fenced for
native/operator reconciliation; it does not blindly cancel a replacement task.

Restart recovery reads only the persisted exact slot. It never dispatches a
replacement and never infers that a missing slot means the remote turn died.
Unknown outcomes require native confirmation. The static tool-free agent prevents
child launches; there is no claim that canceling an arbitrary parent kills its
children. No stop is issued to shared chat, other apps' slots or a new unrelated
turn. Slot names include a hash of this Store's canonical path plus plan/step IDs.

## Results and cleaning

Dreaming validates JSON bounded text, 1–20 actual snapshot citations, current
unwithdrawn source revision/hash and selected subject endpoints. At most five
links may be returned. It calls EXISTING Library.relate through a transaction
Store adapter sharing the already-validated SQLite transaction, then writes an
app-owned hypothesis proposal and result IDs atomically. All remain proposed;
no adoption, publication, Memory/Knowledge edits or source updates. A changed or
invented source/ref, invalid endpoint or malformed link refuses the entire result.
The transaction adapter does not add a second knowledge store.

Cleaning computes actual duplicate relation signatures over the selected subjects
(endpoints, reason, citation revision list), retains one and previews up to 20
others with exact comparison evidence. It does not invent expired statuses or
low-use measurements. Starting Cleaning refreshes that preview locally under its
own daily claim/finish; no unnecessary native model turn occurs. Archive is always
an explicit selection, never automatic model-directed deletion. Original records
are unchanged and existing protection/Undo/history still apply.

## Native schedule integration and narrow remaining entry gap

ONLY main explicitly calls `activate_schedules(entries, entry_probe=probe)` AFTER
install and runnable entry smoke. `entries` must contain exactly dreaming and
cleaning, each an actual installed native script spec `relative/path.py:function`.
Native resolve_script_path confines it to this app's installed bundle; the native
CronSDK additionally vets it. The async probe(mode,spec) must return True only
after verifying the actual authenticated installed callback for THIS Store can
reach runner.wake(mode). Do not substitute a constant true in production.
Both mode subject scopes must already be configured. Missing cron capability,
missing scope, unresolved script or failed probe refuses activation before jobs
are created. No placeholder jobs were registered during this work.

The exact SDK calls are ctx.cron.add_job_if_absent_async and update_job_async,
with list_jobs offloaded, plus set_enabled_async for existing jobs. Names are
`<app>/maintenance-<store-path-hash>-dreaming` and the corresponding cleaning name;
the native SDK owns created_by=app:<app> and generated job.id. Default cron_expr
is `0 2 * * *` then `30 2 * * *`, timezone=Europe/Paris, strict_schedule=true,
silent=true, persistent_session=false, script set to the installed spec,
timeout=1800 and timeout_secs=1805 (native cleanup allowance). Returned native
IDs persist in settings maintenance-runner-schedules. Script replacements refuse
in-place update because the SDK treats scripts as create-only. No cron store
files are written directly. Main adds permissions.cron=true if enabling schedules.

NARROW GAP: ScriptContext is a sandboxed subprocess with call_tool and specific
session helpers; it is NOT AppContext and does not expose a documented generic
authenticated app-route callback. A cron message also does not execute this Python
runner automatically. This component therefore supplies the runnable async wake
method and the actual native registration/update implementation, but intentionally
does not ship a fictitious script entry or auto-register a message placeholder.
Main must connect an existing authorized native capability to the authenticated
wake route and prove user-store identity in the probe, or keep schedules inactive
and report this exact callback gap. Do not use ScriptContext private _post,
duplicate credentials, a new daemon, blanket approval or native core changes.

Native source signatures were imported successfully from the actual KiroCrew
venv: agent scope global; stop_slot_turn supports source/escalate/cancel_key;
CronSDK.add_job_if_absent_async supports timezone/strict_schedule/script/timeouts.
Native dispatcher and stop have not yet been exercised in the installed app.

## Validation and main's live order

Final fake-native run: `python3 -m unittest tests.test_maintenance_runner
tests.test_maintenance -v` passed 26 tests in 1.226 seconds. The fake native
transport has a separate active lifetime: canceling its result waiter does not
stop it. Tests prove claim before launch, one launch per retry/concurrent start,
real one-second asyncio timeout invoking native cancel, exhaustion, Stop/restart
budget retention, uncertain-stop fence/no release, cited proposal/link persistence,
changed-source rejection, atomic invalid-link rollback, Cleaning preview/selected
archive/restore/original equality, optional web refusal and schedule registration
gating/two owned timezone jobs/idempotent update, daily wake idempotence,
Stop-during-acquire preventing late dispatch and foreign/replacement-task
cancellation refusal. These are component proofs,
not a native live smoke or schedule activation claim.

Main must follow maintenance.md's ordered installed acceptance recipe: Dreaming
FIRST (real capped dispatch -> persisted proposed cited result -> Stop/resume
budget retained), then Cleaning (preview -> ONE selected reversible archive ->
archived discovery -> restore -> exact originals unchanged). Lower temporary
budgets demonstrate enforcement; no 30-minute wait is needed. Coordinate the exact
dedicated test slot with main; do not run native smoke against a shared slot.
