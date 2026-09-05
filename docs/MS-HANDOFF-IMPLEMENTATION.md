# MS handoff implementation

Status: in progress; not an end-to-end release.

Fetched Story Atom main: `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`.
Fetched Morpheus main: `52048324a38297bbb9a029e30a7e99e5f23837fc`.
These match the supplied audited baselines. Existing user work is preserved in
the original checkouts. The shared checklist is maintained in Morpheus's
`docs/05-reports/MS Handoff Implementation.md`.

Story Atom owns shared contracts, authored story/coverage, typed closure,
look resolution and package production. Morpheus owns cloud production,
budget/receipts, media evidence, acceptance, directors and provider dispatch.
The supplied schema and exact director release are the boundary; synthetic
fixtures do not authorize paid calls or certify media quality.

Cloud migration must retain old records and report missing source bytes.
SQLite can be a bounded processing checkpoint, but no completed job or next
worker may depend on the local processing directory surviving.

## Foundation verification (2026-09-05)

Python 3.12.13, installed with uv, matching the deployment interpreter family.

- Baseline: `python -m unittest discover -s tests`: 1,638 tests, 191 failures,
  6 errors, 5 skipped.
- Foundation: same command: 1,649 tests, 191 failures, 6 errors, 5 skipped.
  Comparison of failure/error signatures found no new failures.
- Focused: `python -m pytest tests/test_ms_handoff.py
  tests/test_video_v2_review_regressions.py tests/test_acting_pace_notes.py -q`:
  31 passed, 16 subtests passed.
- `python -m compileall -q storyatom/contracts storyatom/context/closure.py`: passed.
- Supplied schema SHA-256 preserved:
  `f9dbda9ffa16d5054c30b0dc20ee2970ea494f90502f2e51f9ee01e999bc00a1`.

Implemented boundaries: exact schema and mechanical JSON subprocess SDK,
canonical hashing, cloud URI validation, frame-band/candidate allocation,
required closure traversal, director permissions/selection checks, approved
look inheritance, presence patch-target parity, early extra/crowd ownership,
and removal of automatic pace rewriting from video emit validation.

These foundations are not yet a complete producer/runtime integration. Existing
CLI/web projects still use the old sandbox execution; new typed closure and
look services are not yet used by all authoring/package call sites. Full source
continuation, coverage authoring, cloud standalone lifecycle, catalog/PDF and
the complete adaptive image/video release remain unverified/unimplemented.
No fixture result proves paid generation or cinematic quality.

## Takeover: authoring completion and required context

The first runtime audit found two active bypasses of the target contract:
`has_more` was report-only, and the authoring working set stopped after three
hops. These now have producer integration, not only standalone SDK helpers.

- Every dispatched authoring call records started/complete/incomplete/unparsed
  execution facts in the SQLite checkpoint. Scope and exact subject identify
  which later call may supersede an incomplete result; history is retained.
- An unfinished wave stops before the next wave or approval gate. Resuming at
  a later wave cannot skip its unfinished owner. CLI authoring failures return
  exit 2. No automatic continuation or extra paid call has been added.
- Manual packaging marks all packages unavailable and emits an
  `authoring_incomplete` gap. The graph projection carries the same findings;
  rebuilding from it cannot lose the blocker. The final video-v2 handoff also
  preserves the blocker, and package fingerprints change with it.
- Runtime working-set traversal reaches a fixed point within the role's
  permitted namespaces. Cycles and renamed handles terminate, wrong-scope
  records remain unresolved, and a resource overflow raises explicitly.
  Explicit hop bounds remain a diagnostic API and report unloaded references.

Validation: 21 focused tests and 16 subtests passed, including a follow-up
regression proving upstream waves can be reauthored without erasing a later
unfinished subject. The full pytest run at the first takeover code revision
(`e495395`) reports
1,605 passed, 198 failed, 5 skipped and 3,656 passing subtests. A fresh run on
the untouched published baseline has the same 107 unique failing test identities
(pytest counts failed subtests separately): no new failing identities. This is
not a green suite. Reports are recorded under the shared central project logs.

The checkpoint tests here are deterministic fixtures. Hosted execution must
still persist the checkpoint to Supabase Storage before relying on it; no local
file is a production authority. Complete source-span accounting, bounded
continuation, revision-pinned context lookup, cloud standalone lifecycle,
coverage producers, look/catalog integration and director execution remain open.
Legacy graphs lacking completion findings are not retrospectively certified.

The Morpheus baseline's actual gitlink is `8d933f78a118e957351e9d37472587ab99ab1b7a`,
although its pin file names `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`.
The dependent draft must repair this mismatch and name the tested published
Story Atom commit. Neither repository is to be merged or deployed to production.
