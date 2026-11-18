# Direct native cron script feasibility audit

This examines a DIFFERENT architecture from an in-process callback: an app-owned
native cron script directly drives pure Maintenance/Library using public
ScriptContext session helpers and session read/Stop MCP tools. Routes and Library
remain frozen during UI installation; no production code or native state changed.

## Verified blocking contract

The actual host explicitly refuses session control for app-owned scheduled jobs.
In `dashboard/session_control_parts/caller_access.py:417`,
`_app_owned_cron_refusal(state,caller_key)` resolves the signed cron's JOB and
checks its recorded ownership. Jobs created through the app CronSDK carry
created_by=`app:<app-name>`. That check returns this exact diagnostic:

    app-owned scheduled jobs cannot create or control sessions
    code: app_owned_cron_caller

The alternate native job writer's session_key owner is also checked, and missing
job/unverifiable ownership fails closed. The source explains this is deliberate
app confinement, not a missing configuration toggle. An app-owned cron must not
manufacture persistent non-app sessions through the ordinary session interface.

The public MCP session_stop tool is identity=strict and delegates to
POST /api/session-control/stop. Its native stop_target calls authorize_target;
the caller authorization checks `_app_owned_cron_refusal` before reaching Stop.
Public session_read_message is identity=strict and delegates to
GET /api/session-control/read; these session-control surfaces share the native
caller confinement. ScriptContext.call_tool does not remove those checks: it
propagates the script's signed `cron:<job.id>` identity to its MCP subprocess.
There is no supported reason to substitute another caller identity.

ScriptContext.open_session and send_to_session are real supported methods for
eligible cron callers, and open_session returns a slot key rather than a name
prefix. set_session_mode also documents creator checks, but grants broad trust
and is excluded from this design. Even if a session helper could create a
session through some path, the public session_stop authorization above still
refuses an APP-owned cron. Launching a model turn without the required authorized
Stop/settlement path would violate the daily deadline contract.

## Why a per-user scope registry does not remove this refusal

An app-owned registry could safely bind a host job.id to a user-selected Store
and explicit scope when configured under the authenticated user. That would
address Store selection without trusting JSON store_id and would reuse the
existing durable budget engine. It does NOT grant native session-control rights:
the host's check independently reads native app ownership of that same job.
Changing created_by, registering it as a person-owned cron, rewriting caller
identity or switching to an unrestricted agent would defeat that confinement.
None was attempted. A tool-free agent prevents children, but does not change
which caller may stop its session.

Therefore no backend/scheduled_maintenance.py execution adapter or placeholder
script was added, no jobs were registered, no native databases/credentials were
read or edited, no extra daemon/dependency was introduced, and no code/core/auth
changes were made. Pure Maintenance/Library and the manual native runner remain
available. Default desired schedules remain Dreaming 02:00 and Cleaning 02:30,
Europe/Paris, 1800 seconds each; they are not falsely shown as activated.

## Source evidence and verification limits

Inspected these actual native source files read-only:

- cron_script_context.py:182–250: public open_session/send_to_session and trust
  mode helper contracts; :76–116 assigns the cron identity for call_tool.
- mcp_dashboard_session_tools.py:230–256 and :877–917: strict public session_stop
  and session_read_message tool routes and schemas.
- mcp_dashboard_session_runs.py:326–347 and :903–969: actual tool delegation and
  formatted responses. Stop receipt says Stop SENT; it is not termination proof.
- dashboard/session_control_parts/caller_access.py:417–514: explicit app-cron
  refusal, job ownership lookup and fail-closed handling.
- dashboard/session_control_parts/target_authorization.py:477–506 and :765–788:
  caller creation/control eligibility applies the app-cron refusal.
- dashboard/session_control_parts/turn_control.py:41–118: stop_target calls
  authorize_target before the native Stop path.

No runtime credential import/introspection probe was retried. No live model,
session-control request or cron job was launched merely to exercise a documented
security refusal. This is source-contract evidence, not a claim that a real
scheduled same-store model run succeeded. The exact blocker is authorized native
Stop for an app-owned cron; no raw-store or session-prefix workaround is proposed.

UI/parent handoff: keep schedules inactive, preserve the desired defaults, and
surface this explicit capability limit. Continue installed manual acceptance in
the requested order: Dreaming FIRST, then Cleaning. No new manifest/entry is
requested for this unsupported architecture. Receipt:
proof/maintenance-direct-script-audit.json.
