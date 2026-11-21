# MS handoff implementation

Status: in progress; not an end-to-end release.

The current continuation implements source-owned catalog/look/coverage and
separate clip planning/performance producers, exact video-tool selection, and
their coordinated Morpheus worker/Studio caller. See
[the current video and production contract](ms_video_tools_v2.md) for the
implemented operations and remaining installed/live release gates. The dated
foundation findings below retain their historical test baselines.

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
Story Atom commit. These foundations do not certify the full production release.

## Refused authorship is incomplete (2026-09-05)

Valid JSON and `has_more: false` previously allowed non-video calls to be marked
complete even when intake refused nodes, patches or edges. The runner now records
these execution failures separately as `blocking_problems`, stops downstream
waves, and retains their reasons in the checkpoint and graph projection. Missing
or non-boolean completion flags are incomplete, never inferred false. Duplicate
node identities in one response retain the first write and refuse the ambiguous
later write; the exact complete response remains in its output receipt.

Naming, wardrobe and speech quality diagnostics for content that was stored
remain advisory. Existing video advisory notes also remain advisory. This change
does not downgrade a paid artifact or buy an automatic authoring retry.

Older completion checkpoints gain an empty diagnostics column without clearing
unfinished calls. The CLI reports authoring failure with exit 2, retains usage
and output receipts, and does not start later waves. Package and recovery gates
keep their existing `authoring_incomplete` behavior.

Verification: 44 focused tests and 20 subtests passed, including checkpoint
compatibility. The full run before that additional compatibility test passed
1,613 tests and 3,660 subtests, with 198 failures and 5 skips. All 107 failing
identities match the previous `7924479` run; no new failing identities remain.
Legacy success-path test fixtures now use stored advisory diagnostics instead
of expecting refused writes to advance; dedicated rejection tests assert the
new failure behavior. The suite is still not green. Complete source/utterance
accounting and the rendered-image director loop remain separate open work.

## Required context stops before submission (2026-09-05)

The runtime previously rendered missing load-bearing IDs under a warning and
told the downstream agent to compose from what was present. It now rejects the
payload before provider submission when the working set has unresolved IDs,
belongs to another scope, overflows its explicit object bound, or loses its
required target. Exact IDs and the failure code are persisted atomically as an
incomplete authoring subject with `context_preflight: provider_submitted=false`.
This is execution evidence, never a fabricated model response or zero-cost
settlement. The run report records the blocker and later waves stop.

The existing checkpoint/graph/package gate carries that finding. A previous
successful authoring call cannot hide a new failed preflight. Supplying the
missing object and successfully reauthoring that exact subject can supersede
the failure; historical rows remain. Other subjects and scopes cannot clear it.
The guard follows the existing declared load-bearing namespaces. It does not
certify complete canonical production context or replace its typed producer.

Verification: 32 focused tests and 20 subtests passed. The full suite reports
1,618 passed, 198 failed, 5 skipped and 3,660 passing subtests; all 107 failing
identities match the previous published feature head. Success-path fixtures now
declare their required dependencies. Tests for absent events assert zero model
attempts and retained execution findings. Hosted cloud evidence belongs to the
dependent Morpheus probe; no local checkpoint test proves cloud recovery alone.
