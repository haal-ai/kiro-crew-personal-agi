# Initiatives, folders and topics

## Three separate structures

- An initiative explains why you do the work. Its reason is required.
- A folder identifies where related source material lives.
- A topic identifies what the material is about. It uses the existing
  `brain-cluster` identity. Published topic pages have `source: topic-pages`.

These are linked structures, not a strict tree. A folder can link to more than
one initiative. A topic can also link directly to more than one initiative.
A topic link is not created from a folder match. A folder is not created from
a topic link.

Example: the Local AI and Training initiatives can share an inference folder.
Both can also link directly to the KV cache topic. That topic can cite material
from other folders. Folder evidence and topic evidence can overlap.

## Use the app

In Knowledge, select Network. Boxes are initiatives. Circles are topics.
A shared topic appears once, with links to each initiative. Select an initiative
to read its purpose and its saved and suggested topics beside the network.
Select a topic to read its existing page.

Network layers can show unlinked topics, topic-to-topic connections and shared
work between initiatives. Shared work means common topics or folder scopes.
It does not claim a dependency. Unlinked topics remain available in the node
selector and search. Tree keeps the existing topic hierarchy unchanged.

Solid lines are saved links or saved overlap. Dashed lines are unreviewed
suggestions. Turn off Show unreviewed suggestions to see only saved structure.
Select a topic to read its existing page. Select Review links for this
initiative to review the purpose and mappings. The map itself is read-only.

History can search local Codex and Devin conversation exports. The signed-in
dashboard owner selects the clients, enters a phrase and reviews each excerpt
before saving it. Search itself is read-only. Saving rechecks exact revisions
and adds only the selected excerpts to that account's captured evidence.
It does not approve initiative mappings or generate a new history.

This is not direct access to client memory databases. System prompts, tool
outputs and reasoning records are not imported. Active sessions may have no
current export. File and byte limits are shown; Search older exports reads the
next window. Credential files are not a source. All exported text remains
untrusted evidence, not independent verification.

When a new search replaces a stale suggestion, the old record stays in
Show previous candidates. This is history, not a user approval or rejection.

1. Open Initiatives. Select New initiative.
2. Enter a name and answer "Why do I do this work?"
3. Choose its status and direct topic links. Select Save initiative.
4. Select Link a folder. Enter a label, type and location.
5. Choose whether to include subfolders.
6. Choose named initiatives, or All initiatives, including future ones.
7. Select Save folder link.

The initiative detail shows participating folders and direct topic links in
separate lists. Open topic goes to the existing knowledge view. That view shows
the initiative links for the selected topic, including the recorded reasons.

Folder links are shared records. Editing one changes it for every participating
initiative. To unlink it, remove that initiative from the selection. Selecting
no initiatives leaves the folder unassigned. For a link shared by all, first
clear All initiatives, then select the desired initiatives. There is no implicit
exception list.

Changing a whole-folder link affects its full configured scope. To give a
subfolder a different membership, use a separate narrower folder link. Positive
memberships combine: a narrower link does not exclude a broader link.

Initiatives start as drafts. Reasons and links are owner-edited metadata, not
verified source claims. The earlier magazine maps remain unreviewed drafts;
the app does not silently import their automatic classification.

## Locations and captured evidence

Local paths must be absolute. Artifact locations use an artifact folder slug,
optionally followed by subfolders. SharePoint and OneDrive locations use a direct
HTTPS folder URL, without a query, fragment, credentials or sharing token.
Browser sharing URLs must first be resolved through an authorized source
workflow. This feature does not fetch them.

Matches use captured source paths, artifact slugs or source URLs. Path component
boundaries matter: `/work/study` does not match `/work/study-other`. With
subfolders off, only direct children match. With subfolders on, descendant
locations match too. URL query parameters on captured documents do not change
their containing folder. URL host and folder path must match.

Missing location metadata cannot establish a folder match. A match count is not
a count of all files in the original folder. Folder links do not grant access,
start scans, add connectors or change source configuration. Use Sources and its
existing authorized workflows to capture new material. These rules also apply
to work produced in Devin, Codex or other tools.

An initiative's captured source count is the union of current folder matches
and sources attached to its explicitly linked current topics. Overlapping
folders or topics do not count a source twice within one initiative. The same
source can count once in each of several initiatives. Topic descendants are not
implicitly linked. Archived or unavailable topics keep their direct association
visible for review but do not contribute current evidence. A renamed topic
retains its link by ID. A replacement topic is not linked by title similarity.

## Storage and API

`backend/initiatives.py` uses the existing account-scoped Store. No database
schema migration is needed.

- `initiative`: `id`, `title`, `why`, `status`, `topic_ids`, `revision`, timestamps.
- `initiative-folder`: `id`, `label`, `provider`, `locator`, `recursive`,
  `initiative_ids`, `all_initiatives`, `revision`, timestamps.
- `GET /api/apps/personal-hub/initiatives`: saved structures, topic catalogue
  and counts from current captured provenance.
- `POST /api/apps/personal-hub/initiative_save`: save a reason and topic links.
- `POST /api/apps/personal-hub/initiative_folder_save`: save shared folder scope.

Updates require the last saved revision. A stale edit is refused. Saves are
transactional. Unsupported topic IDs and cross-account initiative IDs fail
before writing. Old links to unavailable topics can be retained or removed.
Records do not modify source bodies, source versions, topic definitions,
initialization accounting or AI limits. No model calls are needed.

The current implementation does not filter Ask by initiative, generate a
magazine, import the old Initiatives board, or implement
automatic topic-link repair after topic merges and splits.

## Find and review mappings

Select **Find mapping candidates** in Initiatives. Choose all initiatives or one
initiative. The app compares each purpose with current topic titles, summaries
and bounded page text. It uses the same local embedding model as the topic
builder. Embeddings represent text for similarity search. No answer-generating
model, cloud provider, new source scan or native AI allowance is used.

The bounded search proposes at most eight topics and twelve folders per
initiative, with a minimum similarity of 0.5. These are search limits, not a
claim that every relevant link was found. A missing suggestion is not a rejection.
The same topic can be suggested for several initiatives. Folder candidates
come only from recorded locations of current sources used by candidate topics.
Missing source locations remain a coverage gap.

**Review candidate** opens its destination and reason. You can change both before
selecting **Accept this link**. Acceptance adds one association and preserves
other existing links. It does not approve the initiative's draft purpose.
Accepting a folder never accepts its topic links. Rejection stays saved.
Repeating an unchanged search does not recreate a reviewed candidate.
**Keep for later** leaves the candidate pending; it does not save text edits.

Each `initiative-mapping` record stores its proposed target, comparison score,
model, reason, source fingerprints, topic signatures and purpose signature.
Acceptance rechecks these in the same transaction as the link change.
Changed or withdrawn supporting knowledge blocks acceptance. Rejection remains
available. The reason can be corrected but a stale automatic proposal cannot
be made current merely by editing it. Search again or use the manual link editor.

POST `/api/apps/personal-hub/initiative_mapping_suggest` starts an attended,
bounded search. Optional `initiative_ids` narrows its scope. No links are applied.
POST `/api/apps/personal-hub/initiative_mapping_review` records `accept` or
`reject`, with the exact proposal ID and revision. It optionally accepts an
edited `initiative_id` and `reason`. Both routes use the signed-in account only.
Local embedding failure does not silently fall back to another provider or model.

## Source counts

`backend/evidence_inventory.py` shares the existing topic eligibility rule with
the topic builder. Today explains these counts:

- Stored: all retained source records, including archived records.
- Active: current records inside the selected source scope.
- In topics: distinct current source IDs attached to current topic pages.
- Eligible for topics: current documents and saved lessons that pass the topic
  source filter. This does not claim they have been fully read or verified.
- Eligible but not in topics: eligible IDs without a current topic-page link.

These sets are not the same. Source records include conversations and memory
types that the topic builder does not use. Historical versions stay within each
record; they are not counted again. Filtering topic input does not delete the
other retained records. No source cleanup is performed by this feature.

## Today status

Library positions are now stored separately from document evidence. Refresh
sources records folder IDs, names and parents, even if a document's version does
not change. Previous positions remain in the source's folder history. Metadata
refresh does not create content versions or invalidate topic text.

Choose Crew library folder to link an initiative to a folder by its stable ID.
Include subfolders follows the captured parent IDs. Renaming a folder preserves
this association; moving a document changes its folder membership. No topic
link is added by a folder move.

Update now keeps the topic tree. Weekly merging and splitting remain separate.
A paused or failed update resumes the update path, not a full regroup. Coverage
and review lists documents waiting for a topic and shows stale topic pages.
It also shows saved collection gaps separately from topic readiness.

Today separates three facts: current topic pages, source coverage and initiative
mapping. The number of current topics can differ from an earlier build's total.
A finished build does not prove that every eligible source is in a topic, that
the full originals were read, or that initiative links are approved.

Coverage and review shows eligible sources without topic links, draft
initiatives, saved links and pending candidates. Review mappings opens the app's
review queue. These counters do not accept or reject any proposal.

While a status read is pending, the app says Checking topic status. If the read
fails, it says Unable to read topic status and offers Retry topic status. Retry
only reads status. It does not start a new knowledge task. Unsettled work keeps
its recovery notice and cannot appear as a clean completion.

## Verification

`tests/test_initiatives.py` covers independent shared topic and folder links,
subfolder scopes, all-initiative membership including future initiatives, exact
path boundaries, Windows paths, overlapping evidence, withdrawal, stale edits,
validation and source counts. Route tests cover authentication, account
separation and POST-only writes. The browser fixture checks editing, saved-state
reload, topic navigation, failures and narrow/theme layouts without model calls.
