# Feed consent and maintenance refresh

`feedResearchPrompt(question, feed, context, allowWeb=false, readSelectedUrl=false)`
is exported by `ui/feed_research.mjs` and re-exported from `ui/feeds.mjs`.
Selecting a URL keeps it `reference_not_read`. The separate exact-read checkbox
authorizes only that selected URL; changing any feed revokes it. The additional
public-search checkbox authorizes only generic public queries after internal
findings. Neither choice implies the other. Native task execution and approvals
remain visible in the existing conversation; task creation is not retrieval proof.

`meetingResearchTask(question, references, {allowWeb, readSelectedUrl})` validates
an exact URL against selected URL references. All task modes forbid private
Memory, meeting/internal text, names, IDs and private/internal URLs in outbound
queries or request payloads. Internal private evidence may inform reasoning, but
does not grant outbound disclosure. A private-specific search need is a gap until
a reviewed sanitized public query is supplied. This is a native task instruction
boundary; this app does not intercept the native harness's individual web calls
and does not claim a new network enforcement layer.

Daily-question coverage persists `exactUrlRead` and `web` independently. No exact
consent means URL content remains unread, even if additional public search is on.

`MaintenancePanel` accepts optional async `onChanged`. Library passes its existing
`load`; Archive and Undo await it before reporting success. A newly observed
completed Dreaming result signature also awaits it. Parent map state therefore
uses the backend's current archive overlays and proposal data without reload.
Zero daily budgets remain zero through the nullish fallback; loading settings
never raises them. Nightly schedules remain inactive/unavailable under current
native app permissions; saved times/budgets are preferences for permitted work.

Source tests: 51 pass. The actual built-frontend fixture verifies separate consent
modes, selection reset, zero-budget loading, completed Dreaming refresh and map
visibility after Archive/Undo. Services are mocked in that fixture. Installed
acceptance awaits the backend's real Stop fix and the next coordinated update.
