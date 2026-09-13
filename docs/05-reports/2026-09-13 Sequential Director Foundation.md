---
tags: [type/report, project/morpheus-wire, sequential-director]
updated: 2026-09-13
status: integration-required
---
# Sequential Director foundation

This is an implemented, unit-tested foundation and two bounded corrections,
not a completed scene-independent runtime or production approval. Follow
[[Sequential Director Integration Handoff]] for integration and remaining work.

## Exact scope

Consumer base: `aa801f2fe8629fe0175bcede6397af80421b16bc` (PR #785).
Implementation commit: `df8d907765d5084098f7bbf1e99d161c1f0880a5`.
Branch: `director/sequential-contract-foundation-20260913`.
The PR is stacked on `codex/pipeline-contract-alignment` to keep the incremental
diff separate from #785's recovery work. It does not modify that branch.

The linked vendor correction is StoryAtom #135, head
`a858b9baf11da2058c42bddf554f98d6e41b1a15`, base
`d050322f5b1fcf96f141b0a1b4e1cd1e837e0251`. Its body-roster registry omission is
fixed, with prompt philosophy aligned to the existing complete-call checker.
StoryAtom #134 remains separate opt-in single-summary work, not superseded.

## Changes

- `sequential_contract.py`: strict versioned policy for semantic-only authoring,
  creative frame limits, declared coverage, and resolved clip-wide state
  requirements. Rejects generic cast substitutes and includes later entrants.
  No graph inference, production dispatch, database writes, or spend authority.
- `director_cache.py`: opt-in layout separates the changing media catalog from
  the stable story/look prefix. Historical no-policy requests retain exactly
  their former layout. Full story and catalog remain present.
- `reference_bindings.py`: duplicate hydrated artifact IDs cannot be hidden by
  dictionary replacement. Explicit new state-reference policy requires actual
  selected state-role bindings, not unselected catalog membership.
- Three new test modules with 43 tests; companion operator read-only SQL and
  integration handoff. No production migration or dependency pin was changed.

The source manifest beside this report records the six code/test blob hashes.
Those remote blobs were checked against the exact locally tested files.

## Executed evidence

Environment: Linux, Python 3.13.5. The container could not resolve GitHub for a
clone and had no direct repository/cloud credentials. Source came from the
connected GitHub read, not guessed snippets. Existing reconstructed files were
checked against their full Git blob hashes before editing:

| Source | Original Git blob SHA |
| --- | --- |
| `pipeline/directing/director_cache.py` | `e0c9eca740df56c13aee09b8a2919fa512e3bd31` |
| `pipeline/directing/reference_bindings.py` | `d32842636bd237ae7761503c17a7fac54b62772d` |
| Unchanged import dependency `pipeline/directing/prompts.py` | `ac72623c3082430cae34dadb59db4fdd3c7a33b2` |
| Vendor `storyatom/context/registries.py` | `7e7a0eed3ee5ba01c2157cf9cc73542e98cdca6f` |

The 43 Morpheus tests executed against the actual selected source modules,
including the unchanged prompt import module, with no package-import stubs.
Results: 43 passed, zero failures or skips; module/test byte compilation passed.
The retained log is `evidence/2026-09-13-sequential-foundation/morpheus-contract-tests.txt`.
These tests do not exercise the complete repository, installed vendor, database,
provider, browser, or production runtime. Re-run under supported Python 3.12.

A separate differential check of 100 synthetic legacy task variations found
identical serialized transport between the verified original cache module and
the modified module with no layout selected. The committed frozen baseline hash
also guards the representative legacy fixture. This is not a claim about every
possible saved request. The baseline reference-binding function accepted a
repeated hydrated artifact; the new regression rejects it.

The vendor's eight tests executed in an isolated source-replay harness with
package-import/namespace/Segment/storage fixture boundaries. Before correction:
8 tests ran, 10 failure records including subtests. After: 8 passed. This is
explicitly not an installed-package/SQLite/CLI test. Full-package commands and
cold-recovery requirements are in vendor #135's report.

## Runtime observations, not acceptance

The read-only Supabase snapshot at 2026-09-13 09:52:17 UTC returned 27 complete and
9 error job rows over 72 hours. Mixed and maintenance jobs are included; this
is not a production success rate. Latest frame diagnostics remained blocked
with `production_input_required`. Recent incident classes included
`storyatom_authoring_incomplete`, `storyatom_outcome_unknown`, and HTTP errors;
these historical rows do not prove the same faults persist in new code.

Railway reported SUCCESS for web deployment
`d80ef049-85f2-43d8-af9d-d50e9ff30e56` and worker deployment
`fa9d4001-6508-4da2-a51a-2695b3af6ae3`. Worker startup reported revision
`3e69a425bb92`, not the reviewed integration head. Healthy startup is not a
source-to-final-output proof. No live repair, new job, provider call, migration,
merge, or deployment was performed in this review.

## Remaining activation requirements

The production scheduler does not yet select the new scene-independent policy.
The consumer still has scene/coverage/look prerequisites on existing routes.
Remove those only for the new version; do not insert synthetic scenes. Persist
policy before request purchase and bind all derived inputs to the exact
owner/run/revision/fence. Runtime/DB enforcement must reject missing or downgraded
policy on a new run; the presence of a helper is not an authorization boundary.

The appearance helper validates a resolved declared timeline, not the actual
Graph-to-state resolver. Implement and test age ownership, competing bases,
mid-event state triggers, lane changes, explicit visibility and real artifact
bindings. Its coverage helper checks declared storyboard mappings, not finished
video speech or final export completeness.

Wire rolling Directors with whole-story pacing, material preparation, eligible
model selection, qualified anchor-plus-reference inputs, 16:9 output validation,
and resumable selected-take finishing. Add atomic frame-position admission and
recovery; durable progressive publication; revision-safe Studio hydration;
actual trace/cache/reference/finishing metrics; full browser and long-form proof.
The handoff gives acceptance tests and the PR integration order.

All new prompt releases and context-layout choices must be explicit, immutable,
and stored before use. Preserve old requests, raw responses, receipts, and
accepted artifacts. No historical paid work is repurchased merely because the
vendor pin or a newly assembled context changes.

## Disposition

HOLD for release. Safe to review and combine on an owned non-production
integration branch. Exact-head/base director clearance remains required under
#786 for main merges and separate production operations. Local test evidence
cannot be upgraded into a claim that the full customer journey has passed.
