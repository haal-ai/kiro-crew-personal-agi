# Personal Hub v0.1.1 source design

## Responsibilities

- `backend/store.py`: SQLite transactions; immutable source revisions and provenance; active-source lexical retrieval; pinned reusable workflow definitions; stage citation validation; proposal and human-decision states; invalidation and review-bundle composition.
- `backend/routes.py`: external AppRoute adapter. Every route is authenticated and every store/ZIP operation runs through `asyncio.to_thread` under a 15-second wait. Identity namespaces live under `ctx.data_dir`. SQLite lock timeout is 5 seconds. A timed-out local transaction may still complete: the response explicitly instructs refreshing before retrying.
- `backend/repo_export.py`: validates a selected existing repository and safe new docs/ paths; prepares four immutable files, applicable patch and digest under app data. Separate native read-only plan and explicit draft-PR prompts preserve approvals, exact target and unrelated work. This module performs no Git/network operations.
- `ui/native.mjs`: permission-scoped host chat adapter, settled JSON parsing, grounded Ask prompt construction. Slot creation selects the model; background chat send does not. Native refusal stops execution.
- `ui/index.mjs`: host React UI, shared Btn (with feature-detected old-host fallback), host SDK, actual theme tokens, rail/content layout, capture autosave, host speech/optimizer calls, source selection, routine execution and explicit human decisions. No fake host permission UI.
- `scripts/`: inspectable recipe, isolated source-only preview and browser verification harness. These are development tools, not extra installed runtimes. The app does not depend on this machine's source-checkout path.

## State and invalidation

A source correction appends a revision without editing the old one. A changed artifact slug/version/URL/session timestamp also creates a revision. Repeated identical content and provenance do nothing. Withdrawal sets a retained marker. Corrections and withdrawals invalidate every dependent run and supersede its proposals in the same SQLite transaction. Retrieval excludes withdrawn sources and uses only the latest active revision. Historical exports already downloaded cannot be recalled; current stale-run export is refused.

Runs snapshot workflow definitions and source revision references. Ordered output completion is transactional and refuses duplicates/out-of-order results. Citations must reference selected pinned revisions; unknown inline citation markers are refused. This checks provenance integrity, not whether every natural-language claim is entailed. Human review remains necessary. Source assertions, assumptions and model inferences do not become verified facts through citation validation.

Architecture and Research/decision use identical stage mechanics. Workflow instructions are editable data; no step is executed as code. Architecture pins 2–4 distinct requested models. Each review receives the same frozen pre-review outputs, source revisions and principles; SHA256 fingerprints are persisted. Each uses a separate temporary native slot, with no peer critiques in its prompt. The sole final reconcile stage sees all reviews, including dissent. Public usage uniquely correlated to the response timestamp is labeled observed host telemetry; missing/ambiguous identity remains unknown. There is no provider-attestation claim or model fallback.

## Boundaries and known limits

- No private memory/credential/host database access. The original Brain implementation was inspected only as a reference; none of its private result-file or usage-file reads were copied.
- No new provider, local model, external daemon, package download or global memory engine.
- Source capture max 200000 characters; selected run-source text max 100000 characters; at most 12 workflow stages. Lexical retrieval scans this small app-owned store; large-scale FTS/vector indexing is outside this PoC.
- Long transcripts require selecting a smaller set; source data is not silently truncated for workflow runs.
- Native connector checks are requested read-only through the existing authorized session. Missing connectors must be explicit. This app provides no separate Jira/Confluence/GitHub credentials or direct connector client.
- Workflow progress is persisted between stages. Native conversations are durable host records; app state stores their deterministic slot IDs and requested model selections. Source-only preview uses service fixtures, not live approvals/models.
- Routine actions are attended and stage-by-stage. There is no unattended scheduler, automatic cross-member memory retrieval or automatic model fan-out.
- A human approval records approval of the proposed bundle, not scientific proof of its assumptions. No merge, publish or PR action follows it.
- Design/diagram exports are extracted from the reconciled Markdown when supplied; absent sections remain explicitly absent. There is no image/model/diagram renderer download.
- Cost is unknown by default. The UI reads a real per-stage usage endpoint; this is not a measured whole-workflow cost. Requested model identity is distinct from actual per-turn identity.
- The PoC does not yet have full-text chunking, large-corpus ranking, source ACL revocation propagation, a background run reaper, automatic connector capability discovery, or a native approval-transaction API for domain decisions. Selected-repository draft-PR dispatch is implemented; actual GitHub publication needs an explicitly selected real repository and native permissions.

## UI reference

Read actual Issue Radar `IssueRadarPage.tsx` and `Workspace.tsx` in the installed Crew source checkout. Issue Radar imports shared `Btn`, uses `bg-bg text-text`, border tokens and a persistent rail/list/detail shell. Personal Hub uses the same exported button through the shared module map and host `--bg`, `--text`, `--muted`, `--border`, `--card`, `--accent`, `--accent-fg`, `--accent-subtle`, `--bg-hover`, `--border-strong`, `--danger` tokens. All app CSS is scoped under `.ph`; focus and selected states use accent tokens. Preview copies unmodified actual host design tokens and existing compiled CSS, and bundles actual shared Btn. No alternative app palette is defined.
