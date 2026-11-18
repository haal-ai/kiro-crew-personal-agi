# Lifecycle history

Implemented in isolated source for review. Personal AGI remains a proof of concept.

The feature reconstructs an application's, cluster's or subcluster's history
from account-accessible captured evidence. It preserves source versions,
provenance and uncertainty. A current graph alone does not establish past splits
or merges. Repeated conversations and source-derived memories do not constitute
independent corroboration.

Preparation freezes a bounded evidence packet without inference. Generation and
AI self-review reuse the existing owned native worker, cancellation fence and
daily allowance. Updates append immutable revisions with an explicit change
summary. Historical revisions remain available and show stale evidence warnings.

Canvas owns publication and standalone HTML export. Personal AGI emits a
deterministic interactive report from a validated revision, without aliases in
named imports. Publication requires Canvas's account-owned managed-publication
capability; an older Canvas installation fails closed without shared fallback.

No installed app code or Kiro Crew core is changed. Installation and human
acceptance remain separate from source, fixture and browser validation.

## Using the feature

Open Knowledge's History tab, or use Lifecycle history from a selected cluster.
Choose application, cluster or subcluster, then Prepare evidence. Application
suggestions use captured application provenance; entering an application name also
matches saved source titles. Review coverage and omissions before Generate history.
This reuses captured evidence; it does not search ChatGPT, Devin or host session
databases directly. Capture accessible originals using the existing Sources flow
first. Exact `evidence_ids` can supplement selection through the API.

Generation and AI self-review share the existing native knowledge lane, Stop
fence and daily allowance. Admission requires four remaining minutes; each call
reserves at most two minutes. Initialization retains priority. Preparation,
reopening, status checks and Canvas publication do not call a model. A failed,
stopped, restarted or stale run cannot replace an earlier saved revision.

Saved histories reopen without inference. Choose a revision to inspect the
historical interpretation, citations and evidence. Refresh history status checks
for changed captured knowledge; Prepare update creates a new frozen plan.
Generation appends the next revision. Changes lists changed sections, added,
removed and changed event titles, and source-version citation differences.

Open in Canvas publishes the exact selected revision using the authenticated
browser SDK. Canvas deep-links to that immutable report. Use Canvas's Export HTML
action for a standalone, interactive snapshot. To refresh the historical analysis,
prepare an update in Personal AGI and publish its new revision; the earlier Canvas
is preserved. Canvas does not silently regenerate managed history reports.

## Evidence and assurance

Each plan freezes at most 36 permitted captured items and three retained versions
per item (earliest available and latest two), sharing 32,000 text characters.
Packets are capped at 220,000 JSON characters; reports at 100,000. Coverage states
omitted items/versions, truncated excerpts and current-graph limits. An absent
source date stays unknown; capture time is recorded separately. Original revision,
hash, excerpt hash and provenance metadata stay attached to each citation.

The generator must distinguish requested, attempted, implemented, installed,
tested, live-verified and user-accepted outcomes. These are **source-reported
stages**: generation does not perform fresh implementation verification or supply
human acceptance. The second model call is AI self-review, not independent review.
Known conversation copies share provenance groups; incomplete lineage is disclosed.
Current cluster membership does not prove a historical split, merge or causal link.
Unsupported chronology and contradictions must remain explicit gaps.

Saved revisions contain their frozen source excerpts, so historical evidence
remains readable after current source choices change. New plans obey current
account and source filters. No account/database selector is accepted. Records use
the existing per-account Store; another account cannot list or select them.

## API and persistence

`POST /api/apps/personal-hub/lifecycle_history` accepts actions:

- `targets`: bounded suggestions from permitted captured knowledge.
- `prepare`: target_type, target_id, optional title, history_id and evidence_ids.
- `start`: exact plan_id and a caller-generated operation_id for idempotency.
- `stop`: exact run_id; termination settlement remains owned by the native lane.
- `status`: optional history_id, owning revision_id or run_id.
- `canvas_source`: exact history_id and revision_id; deterministic TSX plus pins.

Store kinds are lifecycle-history, lifecycle-plan, lifecycle-run and
lifecycle-revision. Revision writes, history index updates and run completion are
one transaction. The report and packet have separate SHA-256 digests. Concurrent
evidence or revision changes reject a stale result. Prior saved revisions remain
immutable, including after successful updates and idempotent retries.

Canvas integration uses `scope: account` and
`managed: {kind,historyId,revision,reportDigest,sourceDigest}` with a deterministic
`account~personal-agi-history-HISTORY_ID-vN` handle. Request identity supplies the
owner, never caller metadata. Exact retry is idempotent; a conflicting pinned
revision returns 409. See Canvas's docs/managed-publication-contract.md and
docs/export-contract.md in the separate source repository.

The reusable report provides four-section navigation and explicit outcome and
coverage distinctions. Original development conversations, private exemplars and
their report artifacts are not distributed or silently imported into any account.

## Validation and limits

- 17 focused backend tests pass, including all target types, exact citations,
  provenance, versions, revisions, isolation, stale results, Stop settlement,
  allowance refusal, native fencing and initialization priority.
- Full backend regression: 444 tests, 440 pass, four existing test_brain errors.
  The same four fail in the untouched source: the host temporary directory has a
  hidden `.kiro` ancestor rejected by the existing document-folder safety guard.
  That production guard was preserved.
- Existing frontend tests: 198 pass, six skipped, no failures.
- Actual source UI and both apps' HTTP routes pass application/cluster/subcluster
  creation, reopen, update, prior-revision preservation, account isolation,
  managed publication, idempotency/conflict and Canvas-owned HTTP export checks.
- All three generated reports pass navigation, tables, search, citation selection,
  evidence expansion and light/dark checks through the unchanged installed Canvas
  loader. Their HTTP-exported HTML remains interactive with networking disabled.

Browser fixtures use synthetic evidence, separate account data and fake inference.
They prove integration behavior, not a live-model historical synthesis or installed
application acceptance. No app was reinstalled. No KiroCrew core or installed app
code was edited. Canvas's standalone export bundles React and its shim/runtime;
opening that HTML needs a modern browser and no server/CDN/login. Generating it
requires Canvas's documented Node/compiler dependencies. Original evidence links
may require their own application/login; exports carry captured excerpts, not
copies of every linked original.

Reproduce from this source worktree with the existing Crew Python environment:
run unittest discovery for test_lifecycle_history.py, the full test_*.py suite,
and `node --test tests/*.test.mjs`. Set KIROCREW_SOURCE to the existing Crew source
and CANVAS_SOURCE to the updated Canvas source, run
`node scripts/build_lifecycle_preview.mjs`, then
`node scripts/check_lifecycle_ui.mjs`. It binds only 127.0.0.1, creates isolated
test-results data and never uses host account credentials or installs apps.
