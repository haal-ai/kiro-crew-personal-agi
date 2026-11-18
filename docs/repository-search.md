# Repository originals search

Personal AGI searches only tracked eligible text files beneath the authenticated collection's registered documentation roots. It does not import, index, call a model, or alter originals.

## Measured defect

On 2026-10-29, `Agent Commander` matched six of 357 eligible Confluence repository originals. Git pathname order placed the generic overview first; excerpts used the first body mention instead of the dedicated section. The glossary and overview both contain an exact `### Agent Commander` section. No matching dedicated tracked pathname exists; the complete six-file literal match set contains no page titled exactly Agent Commander. The UI requests five hits, excluding the sixth by output limit, not the old forty-candidate inspection limit.

## Matching and ranking

The unchanged single-line query (1–300 characters) is a case-insensitive literal phrase, passed to Git with `-F -e` as an argument, never a shell expression or user regular expression. Registered collection scope remains authoritative; request-supplied roots cannot broaden it. Matching filenames additionally normalize hyphens, underscores and slashes to spaces, so a slug such as `agent-commander` can match `Agent Commander` without any body mention. No stemming, synonyms or semantic inference occur.

Candidates come from native Git literal worktree matches plus eligible path matches. Inspect at most 200 candidates and 8 MiB of decoded candidate bytes; individual bodies retain the existing 1 MiB bound. Path matches are inspected first, then pathname order. All inspected candidates are ranked before applying the requested 1–20 result limit. This removes the previous early result-limit cutoff and forty-file cutoff. No persistent index or new scan service is introduced.

Strongest match rank, lower first: exact title (0), title phrase (1), normalized path (2), frontmatter tag (3), exact Markdown heading (4), heading phrase (5), whole body phrase (6), body substring (7). Equal ranks use exact relative pathname as a stable tie-break. A body substring can still match plurals such as `commanders`; it is explicitly weaker than a whole phrase. Metadata parsing retains existing limits: title first 16,000 characters, frontmatter first 8,192 characters, up to thirty tags of 100 characters. Heading/body matches use the bounded complete candidate body.

## Additive response contract

Existing hit provenance and `retrieval=literal_git_worktree`, `indexed=false`, `semantic=false` remain. Each hit adds `match` with `kind` (`title`, `path`, `tag`, `heading`, `body`), `rank`, `query`, bounded `text`, `start`, `end`, and one-based `line`. `start/end` are original source Unicode-character offsets of the query occurrence, end-exclusive. Path/tag matches use null offsets/line and a beginning-of-document excerpt; they do not fabricate body occurrences. Other excerpts begin up to 200 characters before the strongest occurrence, capped at 1,600 characters, preserving exact source/excerpt hashes. `match.text` names the heading/tag/path or matched body phrase; it is display context, not an offset-addressed quote. Treat it as untrusted display text.

Coverage retains `eligible_files`, `matched_paths`, `returned`, `skipped_unreadable_or_changed`, `truncated`, and registered `scope`. Additions: `inspected_candidates`, `candidate_limit`, `inspected_bytes`, `byte_limit`, `ranking_complete`, `output_limited`, `ordering`, and `path_matching`. `matched_paths` includes path-only candidates; it is not a semantic hit count. `ranking_complete=false` means unreadable/changed candidates or candidate/byte limits prevented complete ranking. `output_limited=true` means more successfully ranked hits exist than requested. `truncated` also covers skipped candidates. No claim is made about untracked files or other collections. The Git listing/grep subprocess limits remain ten seconds and 4 MB of captured output, refusing an oversized result instead of claiming full coverage.

The actual query's five returned files remain in the same order because both first files have exact topic headings and the feedback page has a heading phrase. Their relevance is real. The concrete improvement is the overview excerpt now addresses its dedicated section (line 126, source offset 8582) rather than the introductory plural mention (offset 334); feedback now addresses its dedicated section (line 58, offset 6512) rather than its summary bullet (offset 346). The glossary already excerpted the definition (line 38). Six candidates / 73,897 bytes were inspected completely; the sixth result is excluded only by the UI's five-hit limit.

UI owner: preserve/display the additive match reason and coverage; no request-shape change is required. Parent relays this contract because session messaging tools are unavailable in this worker.

## Verification and boundary

Fourteen focused tests cover real Git argument handling, a dedicated title after forty-five incidental matches, title/path/tag/heading/body ranking, deterministic ties, strongest-match excerpts, Unicode offsets, both scan caps, scope exclusions, dirty-worktree hashes, recorded publication URLs, and existing authenticated collection/read behavior. Fixture Git writes occur only in temporary repositories. Real selected repository checks are read-only. Source readiness is recorded separately in `proof/backend-repository-search-ready.json`; UI582 alone installs the app. Installed acceptance remains pending.
