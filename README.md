# Personal AGI

## Portable source configuration (v0.14.6)

The source has no developer-specific account path or owner label.
Use [Configuration and credentials](docs/configuration.md) to configure a new installation.
Existing private source selections, knowledge, initiatives, and allowances stay in account data.
Do not copy those data into a repository or source package.

## Initiative knowledge map (v0.14.4)

Open Knowledge, then Initiatives & topics. Focus an initiative to see its
purpose and topic links. Between initiatives shows shared topics and folder
scopes. This is overlap, not an inferred dependency.

Solid lines show saved links or saved overlap. Dashed lines show current,
unreviewed suggestions. Hide suggestions to see only saved structure. Selecting
a topic opens its existing page and evidence beside the map. Review links opens
the selected initiative without applying anything.

New mapping searches retain outdated suggestions as superseded history.
Unsearched initiatives and reviewed decisions stay unchanged.

## Folder moves and stable updates (v0.14.3)

The app reads `/api/artifact-folders` to save the current library folder and its
parents. Positions and their history are separate from document content versions.
Moving or renaming a folder does not change an evidence fingerprint or rewrite
a topic page. The new exact API permission is for the folder catalogue.

Refresh sources checks these positions even when document versions stay the
same. It reports any unread version changes instead of claiming a complete sweep.
Initiatives can link to a captured Crew library folder by stable ID, including
subfolders. This stays independent from direct topic links.

Update now and Continue on an interrupted update keep existing topic parents.
They do not run weekly merges and splits. Scheduled daily care retains its
existing weekly tidy behaviour. Stale topic pages and documents without topic
links remain visible in Coverage and review; uncertain matches are not forced.
That panel also shows the last saved source-collection gaps separately from
topic readiness.

## Clear status (v0.14.2)

Today shows current topic counts, source coverage and initiative review as
separate states. A completed old build does not show a full coverage progress bar.
The topic count comes from current published topics, not the old build total.
Read failures show an unavailable state and a read-only Retry action.

The live browser check uses the installed dashboard with normal local sign-in:
`KIROCREW_SOURCE=/path/to/KiroCrew node scripts/check_live_personal_agi.mjs --allow-configured-capture`.
It checks all six app views, review draft protection, narrow screens and light,
dark and browser forced-colour high-contrast modes. It permits the user's
configured capture only with that flag. It blocks new AI starts, review approvals
and publication. Receipts and screenshots stay under ignored `proof/`.

## Mapping review (v0.14.1)

Initiatives now includes **Find mapping candidates**. It compares saved topic
text with initiative purposes using the topic builder's existing local embedding
model. Similarity is a search lead, not proof. Folder candidates come from the
captured locations of those topics' sources, not guessed folder names.

Review topic and folder links separately. Change the destination initiative or
reason, accept one link, reject it, or keep it for later. Accepting a folder does
not accept its related topics. One topic and one folder can each serve several
initiatives. Draft initiatives stay drafts after link acceptance.

Search and review are attended app actions, not schedules. Source content,
source scope and native AI limits stay unchanged. See the
[structure and mapping guide](docs/initiatives.md).

## Initiatives, folders and topics (v0.14.0)

**Initiatives** records why you do the work. Each initiative has a name, a required
reason, a status and direct topic links. Topics remain the existing knowledge
clusters and topic pages. An initiative is not another topic or a storage folder.

Folder links and topic links are separate. One folder or subfolder can serve
several initiatives, or all current and future initiatives. One topic can link
directly to several initiatives, independent of its sources' folders. The topic
detail panel shows these direct links back to initiatives.

Links use the existing account database. They do not move or read files, enable
connectors, change source selection or publish anything. The magazine draft maps
are not imported or approved automatically. See the
[structure guide](docs/initiatives.md) and [visual guide](docs/initiatives.html).

Today also separates **sources in topics**, **sources eligible for topics** and
**all retained source records**. These counts are not interchangeable. Captured
conversations and other memory types can remain stored without appearing in a
topic page. No cleanup or source deletion is part of this change.

## Lifecycle history (v0.6.0, source feature)

**History** reconstructs the life of an application, cluster or subcluster from
captured evidence and retained source versions. Prepare an evidence preview,
then generate a cited report covering original intent, milestones, decisions,
issues, attempted fixes, reported outcomes and gaps. Model self-review is not
independent verification. Outcome stages distinguish requested, attempted,
implemented, installed, tested, live-verified and user-accepted source reports.

Histories persist per account. Updates append immutable revisions and show added,
removed and changed event titles, changed sections and source-version citations.
Earlier revisions remain available and changed evidence produces a warning.
Current graph membership never establishes a historical split or merge by itself.

**Open in Canvas** publishes the selected immutable revision through Canvas's
account-scoped managed API. It refuses older shared-only Canvas installations.
HTML export belongs to Canvas and contains the interactive snapshot, with the
dependencies and offline limitations documented by that app. Nothing is
automatically reinstalled or published outside the authenticated installation.
See [the lifecycle guide](docs/lifecycle-history.md) for limits and validation.

Personal AGI remains a proof of concept. Source tests, isolated browser checks,
installation, real-model verification and human acceptance are separate states.

## Source focus (v0.5.0)

Sources offers **Focus on lasting knowledge**. Selected supporting images,
automatic task-board widgets, internal processing conversations and saved memories
with exact worker lineage stay outside semantic analysis. Original resources and
historical snapshots are preserved. Source withdrawal updates cluster membership
and marks cited relationships for refresh. The initialization runbook documents
the recoverable supporting archive, safe cleanup and restoration process.

## Domain reporting correction (v0.4.9)

Knowledge-domain updates now append a concise result to the improvement summary
using the existing report schema. This corrects a live reporting mismatch after
domain assignments were saved; saved clusters, assignments and allowances are
preserved. A complete domain-to-improvement integration regression covers it.

## Tree view and knowledge domains (v0.4.8)

Knowledge now offers **Network** and **Tree**. The tree shows proposed knowledge
domains above the existing root clusters and subclusters, with search, summaries,
source counts, expandable branches and selection of the same evidence profiles.
Topics without a domain remain visible. The network keeps the scored relationships.

Domains are grouped by the existing tool-free model from frozen cluster
descriptions. Exact root IDs, unique assignments and current signatures are
checked before saving; clusters and their parent relationships are preserved.
Grouping uses the same existing initialization/daily allowance. It runs
infrequently during semantic care (after the first substantial topic set, then
after 240 further analyzed items or when source processing is caught up). Failed
attempts are also throttled. Changed descriptions mark a grouping for refresh.
Domains are navigation proposals, not factual verification or a claim that every
source has been read. No model or global Crew setting was changed.

## Initialization and model choice (v0.4.7)

Agents starting or resuming Personal AGI must follow the
[initialization runbook](docs/initialization-runbook.md). It explains how to preserve the existing
initialization bank and approved source permissions. It also covers model
evaluation, progress checks, sleep and timeout recovery, backups, and honest
completion criteria.
`AGENTS.md` points agents to it. Automatic processing currently inherits Crew's
default native model; the Advanced picker does not change this worker.

Bounded native Brain calls now use awake-time accounting, reject results queued
across computer sleep and keep a temporary idle-sleep assertion only for that
call. Failure leases are no longer labelled completed. Exhaustion after a failed
pass is shown as budget paused. Original four-hour/30-minute ceilings remain.
`scripts/repair_sleep_accounting.py` previews auditable, idempotent credits for
historical sleep overcharging of already settled exact Brain turns; it does not
prove a stop, change limits or infer provider billing.

## Progress reads during background work (v0.4.6)

Progress and knowledge views use read-only database snapshots, so background saving no longer makes status checks compete for the writer lock. Writes remain serialized and transactional across Store instances. Database setup is cached only after successful initialization and is checked against the database file identity; replacing a store triggers initialization again. Existing user workflows and allowance records remain intact.

The progress loop permits only one read at a time and retries transient status-read failures within a bounded limit. A recovered read clears its transient banner while actual runtime and action errors remain visible. Start, Stop, capture, configuration, question and review actions are never automatically replayed. Cross-process database contention returns a clear temporary-busy response and retry hint rather than the host's generic app-route 502.


## Analyse a problem with current knowledge (v0.4.5)

The **Ask** view offers two tasks: **What do we know?** retrieves and explains saved evidence; **Analyse a problem** applies that evidence to a problem and produces a preliminary analysis with solution options. Describe the problem and optionally choose a focus cluster. Preparing saves the problem without a model call. Starting runs three bounded tool-free stages: select relevant current clusters, draft against a frozen evidence packet, and review/revise against that same packet.

The result covers the problem framing, evidence-backed assessment, explicit assumptions, alternatives and trade-offs, proposed approach, implementation/validation steps, risks, gaps and follow-up questions. Citation IDs must refer to the supplied source snapshots. The review uses the existing Crew model and is AI self-review, not independent verification. The report does not adopt a fact, edit original documents, regenerate another application's outputs or publish anything. If no evidence was selected, the result is explicitly hypothesis-based. Coverage caps and omitted sources remain visible; this is preliminary analysis of the supplied problem and selected excerpts, not a claim of exhaustive investigation.

Catalog selection is bounded to 100 clusters and 40,000 characters. Evidence expands through current subclusters and strong recorded relationships, capped at 12 clusters, 36 readable source snapshots and 32,000 text characters. A changed baseline blocks a stale final result and retains saved work; completed reports show a refresh warning when their supporting knowledge changes. Problems and reports persist across reopening. Source and report text are treated as data; the analysis worker has no web, shell, file or child-agent tools.

Each of the three stages reserves at most two minutes from the existing shared daily AI allowance, requiring at least six minutes before starting. It does not use the one-time initialization bank. Initialization and other active knowledge work take priority. Stop, interrupted-work recovery and daily accounting use the same owned native worker and confirmed-termination rules as normal knowledge processing. Preparation remains available while AI work is paused.


## Connected discovery and cluster profiles (v0.4.4)

Select a cluster in **Knowledge** to see its concise summary, proposed subject type, parent and subclusters, and source-age distribution. Technical, Process, Research, Strategy, Philosophy, Operations and Mixed are semantic topic labels. Existing clusters without a label show **Type awaiting analysis** until a normal semantic pass updates them. The source-date range and age bands use available source revision/publication dates, never the date Personal AGI collected a snapshot. Undated sources stay undated; source age does not establish that an idea is obsolete.

**Find new knowledge** prepares up to three visible public queries from a topic you explicitly enter, optional public websites, and a 30/90/365-day window. Selecting a cluster expands the internal comparison scope to its subclusters and strong current neighbors, capped at eight clusters and 24 excerpts. Private cluster text is not sent as a web-search query. A separate temporary web-only native agent reads public sources; a subsequent tool-free pass compares actual returned excerpts with the frozen private baseline. No saved session or Mate memory is injected into the public research worker.

Suggestions explain **Why it fits** and **What it adds**, with proposed relevance, original links, available dates and an explicit search-excerpt/page-excerpt label. Public evidence is extracted only from native tool output; invented assistant citations are not source evidence. Publication kinds and semantic matches remain proposals, company statements remain publisher claims, and no full-paper read or truth verification is implied. Missing native tool identity, refused/failed reads or unsupported output formats produce a visible gap rather than invented results. The current selected harness's live web-result shape must be verified before claiming successful installed web research.

Nothing enters the knowledge items until **Add to knowledge**. Dismiss and Add are recorded idempotently. Add captures exactly the previewed excerpt and original provenance for later semantic organization; it does not adopt a fact or force an approved relationship. A changed private baseline blocks stale additions. The Today view shows pending suggestions for review. Public discovery is manual in this version and does not start a new recurring web schedule.

Search and matching each reserve at most two minutes from the existing shared daily Dreaming allowance, with at least four minutes required before starting. Initialization takes priority; a public search plan can be prepared while initialization runs, but discovery does not consume its one-time bank. Native tool approvals and governance still apply; this app cannot approve its own requests and grants no blanket trust. Only the new public web agent has web tools; the original organization/Ask agent remains tool-free.


## Initial knowledge and full network (v0.4.3)

Today offers **Build initial knowledge** with a one-time two- or four-hour AI allowance. This bank is independent of the existing daily Dreaming allowance, survives midnight and Stop/resume, and never resets on retry. Source collection freezes bounded native catalogs through the same authenticated page SDK and checkpoints metadata between batches. Keep the collecting page open; semantic organization can continue on saved snapshots while Kiro Crew runs. A per-window capture lease prevents two open pages from racing the initial cursor.

The app refreshes selected tracked documentation and explicit folders, then organizes pending readable excerpts in saved, bounded passes. It finishes only after the selected initial sweep reports complete and no readable captured revisions await organization. Unreadable sources, live catalog changes and excerpt limits remain coverage gaps; completion does not certify every underlying claim or mean every full original was read. At the allowance limit, progress pauses and remains saved. Stop does not reset time counters. Restarted or uncertain native work requires verified settlement before resuming.

The Knowledge view now represents the complete current cluster network, with main brain groups, expandable subclusters, weighted recorded connections, search, pan, zoom and Fit all. Layout is organizational; line strength is relevance, not factual confidence. Existing citations and original references remain accessible.

A remaining allowance smaller than a full two-minute pass pauses without starting a doomed short AI call. Ordinary source collection can continue after the daily AI limit, and the interface shows the next daily run rather than repeating exhausted failures. Initialization uses its separate explicit bank.

## Session and Mate memories (v0.4.2)

Sources has one **Session and Mate memories** switch. While the authenticated app page is open, it discovers the owner-accessible Global and living Mate memory stores, then captures bounded pages of retained facts, directives and episodes. Per-store cursors rotate automatically; another store remains eligible if one is temporarily unavailable. Existing background Dreaming and Cleaning process these saved snapshots using the same daily allowance. Separate manual profile/history documents are outside this adapter.

This uses the declared `/api/memory/stores` and `/api/memory/records` paths. The adapter calls GET for discovery and POST `/records/refresh` for an exact read of known identities; it calls no memory-editing endpoints. Added paths require the native app manager approval. The host still enforces owner identity; app-token callers cannot enumerate private Mate stores. No credentials, caller-selected session headers, private memory files or host database reads are used.

Memory identity includes its store, kind and exact record ID. Revisions, Mate owner, available originating conversation and raw lineage references are preserved. Reasoning and Ask receive this provenance so a remembered assertion and its source conversation are not presented as independent corroboration. Authoritatively forgotten or retired records archive only the derived Personal AGI snapshot; unavailable reads never prove deletion. Turning the switch off excludes those snapshots and invalidates affected links/answers, retaining history. Turning it back on allows normal refresh to restore current evidence. Original Mate/session memories remain unchanged.

Earlier internal Brain and maintenance conversation captures are also removed from active evidence to prevent self-reinforcement. This leaves their originals and saved capture history intact.

## Automatic connected knowledge (v0.4.1)

The interface leads with a visual source → cluster → connection flow and an interactive map. Click a cluster to inspect its evidence; line width shows recorded relationship strength, while position is for layout. Technical coverage and source/version details are expandable. The front door has six views: **Today**, **Initiatives**, **Knowledge**, **Ask**, **History**, and **Sources**. Previous workflows, account data, repository selections and maintenance preferences remain available under **Advanced**.

Configure the source scope once, then use Refresh & organise. Readable Crew artifacts and host-authorized conversations are captured through the authenticated app SDK on opening the page and every five minutes while it is open. Captures rotate through bounded batches. Temporary/incognito conversations are excluded. Existing selected repository collections keep their tracked-document scope; confirmed folder feeds are recovered without turning repository selections into unrestricted folder scans. Additional folders must be explicit absolute paths.

The existing Crew model proposes semantic clusters with at most two levels and typed cross-cluster links (`related`, `supports`, `contradicts`, `depends_on`, `applies_to`). Links carry evidence, a reason and a 0–1 relevance score. Scores are not factual confidence. Source revisions invalidate affected relationships and saved answer citations; unrelated knowledge survives incremental processing. Partial model responses leave uncovered sources waiting for another pass.

Daily Dreaming and Cleaning run through an app-lifecycle service while Kiro Crew is running, at the configured local target time. They can refresh selected documentation/folders and analyze saved snapshots without a browser page. Fresh artifact and conversation retrieval requires the authorized page to be open; a daily run does not imply it fetched all new host sessions. A missed target is checked when the service resumes, with at most one automatic attempt per local date. Failed or interrupted runs remain visible and are not silently replayed. Confirmed partial progress can continue after a five-minute pause on saved evidence; explicit Stop suspends that continuation. Each cycle uses up to three small semantic passes (eight source excerpts per pass), each reserving at most two minutes from the same existing daily Dreaming allowance. Actual confirmed duration is charged; the daily allowance and legacy sixty-second manual-step limit are unchanged. The service uses the existing tool-free app agent and shared maintenance time accounting; this is separate from the legacy, inactive native cron integration.

Today reports persisted capture and graph changes, coverage and remaining gaps. Ask retrieves bounded saved evidence, expands through current cluster relationships and produces an answer with validated citations. It distinguishes missing evidence from a negative finding. It is a starting point for questions across the collected scope, not an exhaustive or externally verified search.

Original documents are never deleted or rewritten by automatic Cleaning. Source versions, original links and available application/registry provenance are retained. Generated documents can be flagged for refresh; automatic regeneration is not connected to their owning applications. Binary media without readable companion text remain outside semantic understanding. Processing uses bounded excerpts and reports partial coverage.

The manifest adds the exact `/api/sessions` listing permission. A host that stages new grants may require approval in its app manager; unavailable access is reported under Sources. User/session scope is enforced by the host, including app-owned-only transcript access for app-token callers.

## Ask retrieval fix (v0.3.4)

Ask now ranks named topics and distinctive terms above incidental matches in long documents. The installed HBM/Scality trial ranks its five relevant saved sources first; lower-ranked lexical matches can still include unrelated material. Exact identifiers, subject filters, withdrawal and revision protections remain covered by 19 focused tests.

Native Sync installed this patch; all 60 shipped runtime files match source. One native read-only answer returned two valid source markers and explicitly distinguished reported claims from independent verification. The local MP4 shows actual retrieval and the existing completed answer, not a replayed model generation. See `proof/retrieval-v034-live.json` and `proof/personal-agi-v034-walkthrough.mp4`. Human acceptance, knowledge approval and nightly scheduling remain open.

## Visible agent activity (v0.3.3)

Agent launches show a persistent activity banner across app sections. Consolidation reports preparation, drafting, review and saving from the actual workflow; native conversations are polled until their response settles. Approval/input waits, interruptions, failure and unavailable status stop the spinner and remain explicit. **Open activity** opens the original agent controls; it does not resend work. Maintenance stays active while Stop waits for confirmed settlement. Reduced-motion settings disable spinning while retaining the status text.

Reopening checks recent app-owned topic questions and current workflow launches without replaying them. Older conversations and work started outside this app are not scanned. Activity is an in-memory view of host status, not a second task store or a guaranteed model progress percentage.

## Topic connections and combined knowledge (v0.3.2)

On Topics, switch between **By time** and **Topic connections**. The graph distinguishes recorded relationships from suggestions based on shared sources or words. Open Why topics connect to inspect the reason; similarity does not establish that two topics are duplicates.

Choose 2–5 topics, name the combined topic, then choose **Consolidate together** or **Merge topics**. The preview lists the exact topics, distinct sources, original references and any blockers. Consolidate together creates a new topic and preserves the parents. Merge also groups the parents under it; their histories remain available, and **Undo merge** restores their visibility while retaining the combined topic and later work. No existing knowledge is automatically approved under the new topic. Use Create knowledge to prepare its reviewed synthesis.

Grouping uses account-scoped transactional previews and exact source/context fingerprints. Changed previews must be prepared again. Cross-scope/project combinations, reference collisions and oversized evidence sets are blocked or identified explicitly; consolidation keeps its existing 100,000-character limit. Original source bodies, previous run ownership and knowledge versions are preserved.

## Saved topic knowledge (v0.3.1)

Each topic card offers **Consolidate**, **Review proposal**, or **Update**. Consolidation creates a durable proposal; approving it saves a numbered knowledge version. Rejected updates leave the previous version intact. History and citations stay available.

In Consolidate, **Find more evidence** searches the topic title, separate title terms and whole aspect phrases across enabled sources. Select relevant documents, decks and conversations, then **Connect selected**. **Read connected sources** captures readable text from connected conversations, artifacts or Presentation Forge originals. Then **Create knowledge** prepares a cited understanding and document-retention proposal through the existing model workflow. Inspect the draft and choose Approve or Reject. Originals are retained. Unread links, limited excerpts and unavailable content remain coverage gaps.

Ask and Reuse include the latest reviewed knowledge version. Changed or unavailable evidence excludes that version from factual reuse until refreshed and reviewed. Reading a topic alone never starts agent work. New API grants for authorized historical transcripts and Presentation Forge text outputs require approval in the native app manager. Background app-token ownership limits remain enforced; Presentation Forge's catalog is installation-wide.

Consolidation is scoped to the topic and its aspects; a saved Reuse job or audience does not carry into it. This workflow supplies text snapshots only. Historical slide/image descriptions remain attributed textual claims, never proof that images or full original presentations were inspected.

Implementation: `backend/topic_knowledge.py` stores proposals, immutable versions and explicit review events in the existing account-scoped store. Draft content comes only from completed cited consolidation runs; base-version and evidence-manifest checks reject stale approval. The topic board receives compact status summaries from the existing library route. The source reader uses supported SDK endpoints and caps retained text at 24,000 characters per original. Ask/Reuse recheck captured conversation/output text before launching.

Recovery: reopening reads saved status without generating another draft. Resume a paused consolidation under Model, progress and recovery, then choose Use a completed overview. Rejected proposals and prior versions remain available; no original-file deletion or automatic scheduled consolidation is included. Source tests and mocked browser fixtures are separate from installed and human acceptance.

## Topic board and assisted connections (v0.3.0)

Open **Topics**. Cards are grouped by last recorded work: Today, This week, This month and Earlier. Older cards are smaller. Questions, generated outputs and topic updates can bring an older topic back into a recent lane; merely viewing it does not. Age is not a truth or freshness score.

Choose **+ New topic**, give it a name and optional aspects, then **Create & explore**. This saves the topic and starts one native agent proposal with the existing selected model. Blank aspects let the agent infer useful directions from available evidence. Existing topics offer Find connections, Ask a question, Build overview, Create output and Find what's new. Ask and Build overview are parallel actions, not mandatory consecutive stages.

The connection agent searches the selected sources, proposes why material belongs and waits for explicit Connect or Dismiss. Readable repository/Knowledge/artifact selections use existing evidence capture. Unread conversations, app outputs and web links are saved separately as reference-only metadata and cannot become source citations for Consolidate. Web research is off until selected explicitly. Find what's new also considers the existing overview, outputs, known source revisions and up to three bounded settled answers for this topic. Past question titles alone are not answers. Native conversation controls expose approval/Stop; automatic result collection has a bounded retry window and does not claim to have stopped the native agent when it pauses.

Saved native proposal conversations can be reopened without launching another run. Proposals whose source scope no longer matches must be searched again. No original records are deleted, no conclusions are auto-adopted, and no maintenance schedules are enabled by this UI.

## Everyday use (v0.2.9)

1. **Explore:** enter a topic or exact phrase and choose **Find previous work**.
2. Open a result's **Preview**, **Read original**, or **Continue**. Five results appear first; expand the remainder when needed.
3. Choose **Ask about this topic** to open Ask. Pick **What have I done?** or **What do I know?**; the answer is a draft with supporting sources.

Source choices and limitations are under **What can I search?**. The map is under **Browse saved subjects and connections**. Additional question types, models and context are available through **More questions** and **Answer options and sources**. Nightly maintenance is not activated by this update.

The broader search includes Crew Knowledge, artifact references, native conversation search and Presentation Forge output titles/topics alongside saved material and selected repositories. Uncheck any source to exclude it for the current view. Two new exact API permissions are declared: `/api/sessions/search` and `/api/apps/presentation-forge/state`; added grants may remain staged until approved in the native app manager.

Conversation search uses the supported full-page SDK and the signed-in dashboard's authorized scope. App-token callers remain restricted to their own transcripts; this update does not weaken that boundary. Results are original conversation links, not copied/read transcript bodies. Temporary/incognito results are excluded. Presentation Forge results link directly to original files without requiring Artifact publication, group file variants by the originating job, and search title/topic metadata only. That legacy catalog is installation-wide rather than partitioned by account; this is not evidence of a multi-user isolation guarantee. Private files, unread slide bodies and media are not silently ingested. Generated answers receive these as references with explicit coverage, not as proof of their contents.

Installed v0.2.9 was verified through the native app manager with both added API grants active. Scality returned 16 matches and HBM returned 13, including the October 22 Scality conversations and the HBM knowledge-base artifact. The corrected original conversation link and a real Presentation Forge HTML deck opened successfully. All 44 runtime files match source; 30 focused tests pass. This verifies discovery, not full-transcript answer quality or human product acceptance. See `proof/discovery-v029-status.json`.

## v0.2.7: find previous work before starting again

Explore and Ask now begin with **Have I worked on this before?** Enter a topic or exact phrase and choose **Find previous work**. It checks saved account subjects, current source snapshots, previous outputs and question titles, plus the explicitly selected documentation repositories. Native artifact references and Crew Knowledge remain opt-in under **Choose sources to search**. Search makes no model calls, starts no indexing, and adopts nothing.

Open an original reference, read a hash-checked repository excerpt, or continue with an existing subject. **Prepare a question about this topic** fills the existing Ask flow; requesting a generated answer remains a separate action. Search coverage distinguishes successful reads, unavailable sources and sources not selected. All-session transcript search, unselected folders and unread media are explicitly outside this retrieval slice. An empty or partial search does not establish that no prior work exists.

The source browser regression covers Enter/click, stale replies, original reads, partial failure, continuation, and light/dark desktop/320px layouts with fixture data. Installed verification is recorded separately in `docs/intent-delivery-plan.md`. Dreaming and Cleaning retain their existing behavior and separate daily budgets; neither saved target times nor this UI update activate a nightly schedule.

Personal AGI remains a proof of concept for exploring, relating, consolidating and reusing selected personal knowledge already held by Kiro Crew. It needs further work before deployment and maintenance. The name expresses the user's product direction; it is not a claim of general intelligence or equivalence to GBrain/GStack.

## Installed v0.2.5 archive audit follow-up

v0.2.5 fixes repeated archive audit identity: each archive now has its own event ID, and each Undo points to the exact archive. Two real archive/restore cycles produced four distinct events, preserved all earlier event hashes, all record bodies and the saved Dreaming provider/cursor/proposals/budgets, then separately hid the labelled verification data through a valid archive. No inference was rerun. All nine installed backend and eight served frontend hashes match; 142 Python tests pass. See local validation record (not distributed). Historical missing audit rows are not inferred or fabricated.

## Installed v0.2.4 foundation walkthrough

1. **Connect:** choose named registered repository collections or selected native Artifacts, Knowledge, Meetings, files or URL references. Repository titles, metadata and direct keyword excerpts work in place without import or model calls. Saved repository choices and opt-outs apply to discovery and Ask; the labelled default is at most five registered collections.
2. **Explore:** create a subject and purpose. Creation runs bounded discovery over native Artifacts/Knowledge and the chosen repositories. Inspect coverage, select suggestions and link them explicitly. The map separates linked material, derived outputs and actual recorded relationships. A link is not a verified conclusion.
3. **Understand / Ask / Reuse:** use selected pinned evidence for a draft, comparison or meeting brief. Open citations, dates, original links and source coverage. Raw video without usable text remains a reference requiring existing transcription facilities.
4. **Review:** proposed relationships and generated outputs await your decision. Accept, Dismiss or Keep for later are recorded through backend review; nothing is adopted, published or shared automatically. Changed/withdrawn evidence retains honest refresh cues.
5. **Maintenance:** choose subjects and Dreaming or Cleaning. New Dreaming plans choose Native Crew or optional Local Qwen (Ollama, observed installed tag `qwen3.8:27b`); the provider is pinned across resume. Both use the same per-user daily ledger and lease fence. Stop on local HTTP finishes the current response and discards its proposal. Unknown termination remains fenced, with no retry or cloud fallback.
6. **Cleaning / Undo:** preview exact structural duplicate app relationships, select an eligible target, archive its visibility, and restore it from Archived. Originals and audit history remain. This does not classify every old or unused record as obsolete.

Actual installed receipts: local validation record (not distributed), local validation record (not distributed), local validation record (not distributed), and local validation record (not distributed). Source checks passed: 141 Python tests, 72 Node suite tests, two additional visual-status regression cases, and the built-frontend browser regression. Tests using mocked transport are explicitly distinguished from these live receipts.

The real nonempty September 25 Meeting minutes and one transcript segment also completed native draft, review and reconciliation, saved with exact citations at human review pending (`proof/ui-meeting-understanding-live.json`). These are one meeting chain; three stages used the same requested model and are not independent-provider verification.

Local Dreaming inspected only 2,000 of the selected 43,609 characters, saved two cited proposals, and proved Stop/discard, same-range resume, provider pinning, shared cap refusal and reopen. Partial excerpts are not whole-subject synthesis or independently verified truth. Local receipts establish exact HTTP terminal model/done, not native/harness or model-weight attestation. Time budgets are not guaranteed currency/token caps; billed costs remain unknown.

Nightly execution remains **inactive** under the native app-owned cron boundary. Saved preferences are 02:00 Dreaming and 02:30 Cleaning, Europe/Paris, 30 minutes each; they do not constitute runnable schedules. Native Knowledge enrichment is optional: one earlier pilot item is indexed and paused; the bulk collection has zero indexed items and remains unconfirmed. No bulk import was confirmed. Public web extension/exact-link consent controls exist, but final acceptance used no web retrieval and claims no new successful web research. See [the verification record](docs/proof.md) for evidence and remaining limits.

The front door is a knowledge library: **Explore, Connect, Ask, Consolidate, Reuse, Revisit, Maintenance and Expose**. Advanced routines remain available in a secondary area. The internal app id `personal-hub`, route `/apps/personal-hub` and existing data remain unchanged for compatibility. This is the same app, not another installation or silo.

## Use the library

1. Create a subject and say what you want to understand or use.
2. Connect explicitly selected native Artifacts (exact versions), bounded native Knowledge excerpts, your notes/transcripts, or inspected session-authorized Memory recall. Discovery alone does not ingest anything. Videos/decks without readable notes, slides or transcripts are not understood by linking them.
3. Consolidate at least two linked sources. Actual native draft, critique and editor stages run to a proposed result. Originals and disagreements remain available. Requested and observed model identities are separate; absent/ambiguous identity and billed cost remain unknown.
4. Reuse the linked knowledge for a manager/meeting brief, comparison of studies, or presentation/explanation outline. An outline is not a rendered video or deck. Outputs link to their subject and pinned inputs.
5. Review the result before adopting it. Adoption is your decision, not external verification. Source assertions, hypotheses, conflicts and open questions remain visibly distinct.
6. Revisit explains changed/withdrawn evidence, conflicts, missing answers and a review date you chose. It does not equate age with error or add scores, streaks or pressure.
7. Expose lets you select outputs, inspect a private readable page and download it or explicitly save a version in native Crew Artifacts. It never publishes or shares automatically. Memory-derived outputs are excluded from exposure.

Subjects show dated current adopted understanding, proposed studies/outputs, evidence-linked relationships explaining why subjects connect, cited people/projects/decisions/actions and native source/conversation links. Searching matches linked material, propositions, relation explanations and earlier outputs. Existing sources and workflows remain available through Advanced routines.

## Native services and evidence levels

Artifact discovery/version reads and Knowledge search/detail reads use the permission-scoped host SDK and existing public routes. The host enforces API grants and owner/session permissions. Native Memory requires a bound session: a native tool-backed conversation recalls only its own authorized store. The app never selects a global/sibling store, copies credentials or reads private databases. A chat's claimed tool result remains reviewable, not execution attestation.

App-owned SQLite holds selected snapshot/provenance and relationship metadata plus derivative run history. It is not another embedding, vector or global memory engine. No new model/provider/runtime, package download, daemon or whole Brain dependency is introduced. Corrections and withdrawals invalidate dependent runs/proposals; changed relationship evidence requires refresh. Selected sync checks only that material. External service failures are not silently treated as empty success.

Run-to-review is attended and bounded to library writing methods. Every stage result and deterministic native slot persists. Closing the page stops the controller; resuming reuses the existing conversation. Native approval/input/error or timeout pauses progression. An uncertain send is never blindly repeated. A confirmed failed stage can be explicitly retried with a selected available model, preserving completed work and the error history. Manual controls remain available. No permission is auto-approved and no publication, repository operation or domain adoption is part of automatic progression.

## Installation and validation

Knowledge Network now uses initiatives as anchors and topics as shared nodes.
Saved and suggested links stay separate. Tree and original topic pages remain
available. The History tab offers owner-only search of local Codex and Devin
conversation exports, with an explicit review-and-save step. It does not read
client memory databases, approve mappings or regenerate a saved history on open.
Search coverage, partial files and missing exports remain visible.

Install or update Personal AGI through the authenticated Kiro Crew app manager. Edit the source checkout, then use the supported sync/install and app lifecycle reload. Preserve each account's knowledge, initialization state, and approved allowances. Local verification receipts are not part of the source package.

See `docs/proof.md` and `docs/native-connections.md` for the validation approach and integration boundaries. Source tests and isolated previews distinguish mocked native services from installed live model execution. Keep real account receipts and walkthrough artifacts in private storage outside the distributable source tree.

Run `scripts/verify.py` with the existing Crew Python environment for route/manifest checks. Node tests use only existing Node. Preview/browser scripts use an existing Crew checkout and installed Playwright/Chromium, without downloads. Package with `python3 scripts/package_app.py`.

## Boundaries

No Crew core/protected configuration/other-product modifications, remote creation/push, automatic PR/merge, blanket ingestion or global Memory writes. The prior selected-repository draft-PR path is secondary and still requires a real repository explicitly selected by the user and native approvals. It was not exercised against a real destination. Maintenance/helper components in this source tree have their own evidence and are not claimed as active scheduled behavior merely because their files exist.
