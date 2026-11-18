# Repository sources: originals first

Personal AGI remains a proof of concept. Registering a repository now makes its
selected original documentation available directly. No import, embeddings, model
calls or per-page review are required for listing, literal search or bounded
reading. Existing titles, YAML tags, Markdown links and publication mappings are
mechanical observations, not new semantic conclusions.

Connect shows two separate states: **Available from repo** and **Enriched in Crew
Knowledge**. Optional native enrichment controls are collapsed and display actual
estimates before confirmation. Existing indexed sources remain searchable. Bulk
Confluence enrichment remains unconfirmed; the previously completed one-page
Benchmark pilot is paused. No further confirm/resume was sent for this change.

The backend contract is docs/repository-sources.md. Its authenticated per-user
registry stores only name/root/subroots/native-source references. Default
registration calls op=add only, without a native source create/confirm request.
The backend supplies Git-tracked preview, case-insensitive literal Git grep and
bounded exact-file reading, with no new index, crawler, daemon or model engine.

Adapter exports added in ui/repository_sources.mjs:
- searchOriginalRepositories(api, query, collections): up to five registered
  collection IDs, literal single-line query1–300 characters, at most five hits
  per collection. Requests op=search and validates literal_git_worktree,
  indexed=false and semantic=false.
- normalizeRepositoryExcerpt(hit, collection): preserves collection identity,
  exact file/byte hash, excerpt hash/bounds, Git HEAD and per-file dirty state,
  recorded publication URLs, existing tags and explicit links, private scope and
  external_use_authorized=false. Foreign collections and unsafe paths fail closed.
- readRepositoryExcerpt(api, reference, {length}): op=read, maximum8000 characters
  with expected_hash from the searched source. Changed hash refuses rather than
  combining source versions.
- searchRepositoryMaterials(api, query, collections): originals first, with
  already-indexed native Knowledge added only for linked sources that actually
  have indexed items. Matching original and enriched paths remain one evidence
  unit with attached native references.
- repositoryCollectionKey uses app collection ID even without a native source ID.
  loadRepositoryCollections can return original repositories even when native
  Knowledge catalog access is unavailable.

The checked collection scope reaches direct repository search, subject discovery
and Ask. Ask carries repositoryExcerpts separately from knowledge; raw originals
are never labelled native indexed knowledge. Existing explicit subject snapshots
and separately labelled Artifact results remain available. A user may explicitly
link one hash-checked bounded excerpt as an app source snapshot for existing
citation workflows; this is not wholesale import or enrichment. Source originals
and registry bodies remain unchanged.

Git anchors are HEAD baselines. A dirty worktree excerpt is labelled as such and
does not imply its bytes are committed. Confluence links are exact recorded
mapping URLs; missing URLs stay absent, currency is unverified and local/published
copies are one evidence chain. Explicit metadata does not require hundreds of
manual page approvals. Important new semantic conclusions, contradictions and
proposed relationships remain reviewable through scoped Dreaming under the
configured30-minute daily budget. Nightly native scheduling remains inactive.

Source verification:65 focused Node tests pass, including direct-only discovery
and Ask, no import/model calls, scope and expected-hash refusal, native catalog
denial, separate repository context and enriched-copy deduplication. The actual
built frontend fixture proves no-import registration/search/read, readable
title/path/dirty Git/published citation, optional consent and light/dark/320px
layout. See proof/repository-sources-ui-fixture.json.

Real read-only backend-source verification used the existing Benchmark original
at pages/benchmark/page.md: one literal hit, title Benchmark, exact source/excerpt
hash b6105276ffef56ab6fa694b0ec6df54f6ec2557c66dfebbc7f6ea7cc6e0f67fa,
recorded Confluence URL and hash-pinned read; indexed=false, semantic=false.
This was source-level filesystem verification, not an installed HTTP claim.
Final installed acceptance awaits the coordinated backend/source update, including
Stop reconciliation and capture idempotence. No app update, repository edit,
publication, additional enrichment or maintenance launch occurred in this change.
