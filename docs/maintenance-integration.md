# Stable UI/backend integration contract

Existing actions keep their response shapes. Integration must preserve saved
Library records and complete relevant regression checks. Actions below are authenticated POST
`/api/apps/personal-hub/{action}` unless noted. Errors return {error:string} with
HTTP 400, authentication failures 401. There is no native source delete/archive.

## UI contract (implement against these exact shapes)

- maintenance_config: GET returns {settings:{zone,dreaming,cleaning}}. POST body
  {dreaming?:{enabled,budget_seconds,start},cleaning?:{...}} returns same envelope.
  Defaults Europe/Paris; Dreaming 1800/02:00 and Cleaning 1800/02:30, enabled.
- maintenance_plan: body {mode:'dreaming'|'cleaning',subject_ids:[id],web:false};
  returns {plan:<persisted runner plan>}. plan.id is needed for subsequent calls;
  Cleaning plan.candidates is a preview, never an archive instruction.
- maintenance_start: body {plan_id,operation_id,seconds?:1..60}; returns
  {run:<runner record>,pending:boolean}. Stable operation_id across HTTP retries;
  new operation_id only for an intentional new step/resume. run.claim contains
  deadline/reserved_seconds. pending=true means starting/running/stopping, NOT done.
- maintenance_status: GET for all, POST {plan_id?} for one; returns
  {runs:[runner records],budget:{settings,days:{dreaming,cleaning},active:[leases]}}.
  Each day has charged_seconds and remaining_seconds; active reservations count.
- maintenance_stop: body {plan_id}; returns {run:<record>,pending:boolean}.
  Stop is queued to an owned task; HTTP may return pending before acknowledgement.
  Poll status. status=fenced means termination UNCONFIRMED and budget lease held;
  display that plainly. Do not present it as stopped or launch replacement work.
- maintenance_scope: body {mode,plan_id}; returns {mode,plan_id,activated:false}.
  Stores explicit subject scope; does not silently register jobs.
- maintenance_wake: body {mode}; returns {run,pending}; normal authenticated user
  only. Scheduled auth entry must establish the SAME user identity before calling.
- maintenance_cleanup: body {plan_id} returns {plan:<record>,candidates:[...]};
  preview only. Candidate {kind,id,reason,evidence,eligible,protection,usage}.
- maintenance_archive: body {plan_id,ids:[exact candidate IDs]}; returns
  {archived:[visibility records]}. Selected app-owned records only; no broad apply.
- maintenance_restore: body {kind,id}; returns {restored:<visibility record>}.
- maintenance_discovery: GET or POST {include_archived?:true}; returns
  {items:[{kind,record,archived}],history:[audit events]}. Native sources excluded
  from archive targets and retained in normal Library source discovery.
- relation_review: body {id,action:'accept'|'dismiss'|'later',rationale?:string};
  returns {relation:<persisted relation>}. Current selected source citations are
  revalidated. State becomes accepted/dismissed/proposed respectively; append-only
  review_history records action, prior state, date and rationale. No source edit,
  no implicit human adoption of an entire subject or native Memory/Knowledge write.
  Library/map relation data retains review_history and review_state (the persisted
  accepted/dismissed/proposed state) even when displayed state is needs_refresh
  because a citation changed. Show the citation refresh cue without losing review history.
- library: existing POST {query?,include_archived?:false}; returns existing
  {subjects,sources,workflows,runs}, plus {archived_items,archive_history}.
  Normal view excludes archived app-owned subjects/relations/runs/proposals.
  include_archived=true includes them with archived=true and exposes Undo targets.
  Original native-backed source records always remain discoverable.

Runner states: planned, starting, running, stopping, paused, stopped, completed,
failed, fenced; Cleaning can be preview_ready. Pending responses use starting,
running or stopping. A fenced state is a safety fence requiring reconciliation.
The backend caches one runner per authenticated canonical Store.path in gateway
app state and provides teardown shutdown. No per-request runner replacement.

## Manifest work requested from UI owner

Package a dedicated app agent through the existing agents manifest mechanism,
with a UNIQUE declared name (suggest personal-hub-maintenance), and effective
spec tools=[], allowedTools=[], mcpServers={}, resources=[], hooks={},
includeMcpJson=false. Set app config maintenance_agent to that declared name.
Do not edit trust-root agent files directly. Native roster must resolve to this
app's own `<app>--...json` without project shadow. Runner uses owned native slots,
not ctx.spawn (which has no cancellation API). No blanket trust or spawn permission
is required for this restricted slot adapter. Main/parent verifies live tool-free
enforcement after install. Current native AppContext.http_app is available because
backend.hooks.routes is declared.

Verified native teardown declaration: backend.hooks.on_shutdown is
`backend.maintenance_integration:on_shutdown`. Native hooks_integration.py invokes
it on disable/uninstall and gateway shutdown. Do not use onDisable/onUninstall
under backend.hooks (those are different shell lifecycle keys).
Cron permission and schedule activation stay off until an installed authenticated
entry is actually proven runnable. Default targets remain 02:00/02:30 Europe/Paris.

## Validation coordination

Restore installed UI FIRST and write proof/ui-restore-status.json restored=true.
Then backend integrates routes and Library. UI owner installs the stable package
after backend proof says ready_for_install=true; do not install during edits.
Installed acceptance order: Dreaming first, then Cleaning, as detailed in
maintenance.md. Use dedicated personal-hub-maintenance smoke slots only; no shared
chat-slot cancellation. No commits until coordinated source integration is stable.

## Integrated backend milestone

Restore gate was verified from proof/ui-restore-status.json before routes/Library
edits. Routes now call the async cached action layer; normal/Archived Library
views apply overlays; relation_review validates current linked source revisions
and records app-owned review history. Existing GET draft/library_input reads are
preserved, while mutating actions require POST. Disable through maintenance_config
queues native Stop for active matching-mode runs; it does not just flip a flag.
The on_shutdown hook attempts all cached runner shutdowns and refuses to discard
the cache if native work remains fenced. UI should report that narrow state.

Python suite: native KiroCrew venv `python -m unittest discover -s tests -p
'test_*.py'` passed 67 tests in 1.895 seconds. Seven integration tests exercise
real aiohttp authenticated routes, per-user cached isolation, duplicate-relation
preview/archive/Archived/restore with exact original equality, citation-checked
Accept/Dismiss/Later history, accepted relation protection, asynchronous native
start/Stop response, disable configuration and legacy GET reads. Native transport
remains fake in these tests. Installed Dreaming/Cleaning proof is still pending.

## Optional research path and verified capability limits

The connector/UI owner ALREADY provides `meetingResearchTask(question,
selectedReferences,{allowWeb:false|true})` in ui/crew_sources.mjs. Reuse that
separate user-triggered research path via the EXISTING authorized native
conversation submission/collection UI, keeping the native transcript visible.
Its prompt is internal-first: selected subjects and source evidence, authorized
calling-session Knowledge/Memory where relevant, recorded gaps, THEN optional
existing host web/browser tools only when the user enables allowWeb. It is a
handoff with reviewable native execution, not proof that a web tool ran. Missing
host web tools must remain an explicit gap. Do not pass allowWeb into the
tool-free maintenance dispatcher or claim its separate native research task has
the maintenance watchdog. Do not read all private stores or install a web stack.
This backend continues to refuse maintenance_plan web=true; UI routes optional
research deliberately through that existing native connector path instead.

Verified scheduler gap: actual AppContext has CronSDK, EventBus publishing,
SpawnSDK and JobSDK, but no generic authenticated self-route caller. ScriptContext
public helpers are call_tool, open_session/send_to_session/set_session_mode and
notifications, not an authenticated AppContext invocation. EventBus has publish
and publish_to_app only, no app-side subscription to native cron wakes. The host
POST /api/mcp-apps/call endpoint is a session/spool/callback-capability gated
embedded MCP App relay, not a generic arbitrary tool or self-route API. Existing
route authentication selects the Store from the host-verified request user; a
script cannot safely invent that identity. No public native scheduled self-route
entry was found in these inspected interfaces. Native cron message prompts do
not execute Python routes. Therefore scheduled activation stays inactive until
an actual permitted authenticated entry is supplied and proven; no placeholder
jobs, private ScriptContext._post, copied credentials, native core edits or new
daemon were introduced. Manual wake is implemented and authenticated.

Backend source is ready for UI owner's stable-package installation. Add the
verified on_shutdown manifest hook and tool-free agent declaration above. Write
an installation receipt and coordinate exact dedicated smoke plan/slot IDs before
native Dreaming FIRST, then Cleaning. No live native turn was started by this
backend integration worker; no installed copy or manifest was edited here.

## Follow-up audit: cron call_tool to an app maintenance_wake tool

Checked this proposed bridge against the actual native implementation. It does
not provide the missing authenticated in-process entry in the inspected contract:
HooksConfig supports only routes/on_startup/on_shutdown, not an app tool hook.
Manifest mcpServers declares separate stdio or HTTP MCP servers, which do not
share the gateway's cached MaintenanceRunner or AppContext/event loop. The native
ScriptContext passes `cron:<job.id>` to KeptMcpServers; cron_script_mcp hard-assigns
that session after sanitized environment overlays. This is the cron's identity,
not proof of the dashboard user whose request selected this app Store. Its
resolver reads the default kirocrew agent's configured MCP command server; it
does not inject an authenticated per-user app invocation context.

Therefore registering a narrow tool name alone would not establish same-store
authorization or allow it to call the cached runner directly. A JSON store_id or
requested user is not authority, and no such parameter was added. A separate
server would still need a verified public authenticated gateway bridge, which
the proposed hook does not supply. No placeholder tool or native schedule was
registered. Entry probe and native job IDs remain absent, rather than invented.
Detailed evidence: proof/maintenance-scheduler-mcp-audit.json. An extra mocked
runtime probe was blocked by automatic security review under its credential-mint
rule; it was not rerun or respelled. Source inspection and earlier successful
native dataclass-field introspection support the findings; no end-to-end native
same-store invocation is claimed. Manual authenticated runner integration remains
available and the installed Dreaming-first/Cleaning-second acceptance is unchanged.
# Final Stop/excerpt/public-entrypoint batch

Current installation gate: `proof/backend-stop-excerpts-ready.json`; current contract and exact installed acceptance recipe: `docs/maintenance-excerpts-and-entrypoints.md`. Native recovery uses typed Stop carriers plus native done settlement; actual affected step rounds to11seconds, day total30seconds if unchanged otherwise. Plans now expose `source_manifest,cursor,coverage,step_snapshots`; `sources` holds explicit current excerpts, maximum32000characters per step. Show proposed-result `evidence_coverage` and `analysis_scope`. Legacy autonomous exploration start/resume/reserve and cleanup start/resume/scan are now server-gated to shared Maintenance; UI should direct those controls there. Existing reads/Undo remain available without shared model-budget charges. Pre-excerpt persisted plans preserve original prompt reconstruction.
