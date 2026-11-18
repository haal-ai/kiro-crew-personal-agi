# Bounded Dreaming excerpts and one daily-budget execution path

Source-ready proof: `proof/backend-stop-excerpts-ready.json`. Personal Hub remains a proof of concept until UI installs and validates the exact source batch. No native install or model run was performed by the backend worker.

## Actual Stop failure and settlement

`proof/ui-native-stop-diagnostic.json` is the actual installed transport trace: every owner/idle/queue/generation/task/sole-user/exact-prompt/user-time check passed. The system row had `meta={mid:...}` and the typed Stop only in JSON `cls`; dict-first selection counted zero events. Carrier selection now checks typed events in both carriers, tolerates unrelated row-id metadata, refuses conflicting event fields/kinds or malformed claimed Stop JSON, and never accepts user/assistant content as a host card. Existing ownership, exact prompt, generation1, settled task and ordered-time guards remain.

Native `chat_api/turn_stop.py:_make_stop_resolver` resolves the card on cooperative cancellation acknowledgement. `chat_turn/queue_cycle.py` appends `done` before clearing `slot.task` and broadcasting terminal state. They are distinct boundaries. Recovery now additionally requires exactly one native done row after the sole prompt, with timestamp at or after Stop acknowledgement. The receipt retains `stop_acknowledged_at` but uses native done as `stopped_at`, labelled `settlement_source=native_done`. A missing/contradictory/out-of-order done row refuses recovery. A bounded15-second owned-task settlement wait allows the observed10.3-second native wrapper to finish; timeout still retains the fence and never resets a cap.

Actual reservation:16:09:10.120225; Stop acknowledgement16:09:10.330995; done16:09:20.412318 UTC. Verified elapsed10.292093seconds rounds up to11. With the prior19seconds, expected audited day total is30seconds and remaining1770, if no other work occurred. Old1214seconds is corrected only by existing exact lease/event reconciliation after installation. No live correction, timestamp edit, source rewrite, proposal deletion or counter reset occurred here. The regression reproduces the observed meta/cls/done shapes and old1214total, verifies30total and one idempotent reconciliation audit event, and preserves the original proposal.

## Excerpt contract without raising caps

Existing `maintenance_plan` and `maintenance_start` actions retain their envelopes and arguments. New plans pin `source_manifest[]` entries `{id,version,hash,characters,title}` plus `cursor={source_index,offset}`. `sources[]` now contains the current preview/request's exact excerpts, with `excerpt_start,excerpt_end,excerpt_hash,total_characters` alongside original full-source id/revision/hash/title/text. Total excerpt text per step is at most32000characters. Selected source count<=20, subjects<=5, plan steps<=20, max step reservation60seconds and the shared per-mode1800seconds/day caps remain.

`coverage={covered_characters,total_characters,complete}` reflects successfully persisted analysis only. Source order is the explicit selected-subject source order. A43,609-character source progresses0:32000 then32000:43609. A window may finish one source and continue into the next, preserving exact ranges for each; it does not search or follow unrelated material. The cursor stops at the20-step/daily cap even when coverage is incomplete. No crawler/index/network/model runtime was added.

Before dispatch `_prepare` persists an immutable `step_snapshots[request_id]` with exact sources/current cursor/next cursor. Same operation id never dispatches again. Successful result persistence validates current pinned evidence/access, exact range/body/hash and the immutable request snapshot, then writes proposals/links and advances cursor in one transaction. Duplicate result persistence cannot advance twice. Stop/failure/refusal/restart keeps the uncompleted cursor; a new operation id repeats the same range after confirmed settlement. The latest request excerpt remains unchanged after advancement, preserving exact prompt reconstruction for Stop audit. Existing pre-excerpt plans retain their original prompt bytes and interpretation.

Proposals and relations retain original citation ids/revisions and add `evidence_coverage[]` and `analysis_scope=selected_excerpts_only`. Prompt explicitly says unseen portions were not analysed. Coverage is inspection scope, not truth certification or automatic adoption. Once coverage is complete, another start refuses with review/new-plan guidance. UI should display coverage counts/ranges and incomplete status, and disable Resume when complete or step cap exhausted.

## Public daily-cap bypass closed

`routes.py` now refuses legacy `exploration` operations start/resume/reserve and `cleanup` operations start/resume/scan, directing users to shared `maintenance_plan/start`. This is a server-side gate, so stale UI or direct route calls cannot launch another autonomous mode using per-run counters. UI must route subject refresh/Cleaning execution controls to Maintenance and hide/disable the old launch controls. No second budget engine or historical counter migration was created.

Legacy view/configure/observe/checkpoint/history, exact user-reviewed archive/evidence, stop/settle of already-pending old work, and restore/Undo remain available. Reading/Undo do not consume the shared model budget. A persisted legacy `pending_slot` fences new shared maintenance until explicitly inspected/stopped/settled; nothing is silently deleted or declared idle. Generic explicit user-question/workflow routes are separate user-directed work and must not be offered as a Dreaming/Cleaning bypass. Native schedules remain parked.

## Installed acceptance order

1. UI verifies final eight backend hashes and installs the app-only package.
2. Read diagnostic for plan1e73370b565e4d34: typed Stop selected, one native done, all guards pass. Invoke exact `maintenance_reconcile`, then verify30seconds/1770remaining if unchanged otherwise, no active lease, preserved proposal and one audit correction. Repeat reconciliation: unchanged totals/audit count.
3. Dreaming FIRST: create a plan for the real large Agent Commander subject, confirm explicit initial range<=32000characters and incomplete coverage. Run one bounded step, verify cited proposal plus persisted range/hash and cursor. Stop/resume with remaining daily budget; failed/stopped work cannot advance the cursor. Reopen/reload and check immutable last request and daily totals survive.
4. Cleaning SECOND: preview, select exact eligible app-owned items, archive, reload archived discovery, restore/Undo; verify original sources/outputs unchanged. Verify legacy autonomous actions refuse and reads/Undo leave daily budget unchanged.
