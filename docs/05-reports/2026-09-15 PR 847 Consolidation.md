---
tags: [type/report, area/production]
updated: 2026-09-15
---
# PR 847 Consolidation and Premerge Verification

## Scope

Consolidation base: `11fdc45550d75f490dc3bd19edc0930a180f1134`; target main:
`d63104dcdf4c245f4256ea0104187336b8f20b6e`. Vendor stays
`47f991211042a25283ae89ab93477ff4ec1e0a3f`. No migration, deployment, live
queue claim, paid generation, or protected-main merge is part of this change.

The useful compatible production fixes are adapted into one implementation,
not merged as old branch stacks. This ledger distinguishes implemented fixes
from valuable but unfinished separate work. Closing a PR is not evidence that
its whole feature was delivered. Keep older branches until the combined PR is
accepted; do not delete deferred work without preserving its commit/reference.

## Source disposition

| PR | Reviewed source head | Disposition | Preserved value / exclusion |
|---|---|---|---|
| [#692](https://github.com/House-Epoch/morpheus-wire/pull/692) | `c7159e324fa640d979f9eed3073d4aa9c0f6bf60` | Separate capability deferred | Operator multi-video AV audits require their own current provider, financial and recovery integration. |
| [#708](https://github.com/House-Epoch/morpheus-wire/pull/708) | `b1c0713f7e99ed601ddc25680b1eddbdfb879ce7` | Separate capability deferred | Paired AV/Whisper funding depends on the audit proposal and is not silently enabled on current thin automatic production. |
| [#760](https://github.com/House-Epoch/morpheus-wire/pull/760) | `5afd3f8ff4bc1499ab28e316dbb091123816645a` | Superseded approach; retain source for reference | Current semantic Director, thin compiler, cinematic craft and #847 shot guidance cover the principal goal. Alternate legacy validation bypass is excluded. |
| [#762](https://github.com/House-Epoch/morpheus-wire/pull/762) | `b8b719d2b6d31e60698ff070c13f4647cf88b0b4` | Consolidated | Authenticated export helper, streamed gateway exports, canonical CHR Project projection and compatibility tests. Source projection was corrected for ambiguous lineage and current activity labels. |
| [#780](https://github.com/House-Epoch/morpheus-wire/pull/780) | `a6605922054ae57e3e23a7174ad6aa645b088a70` | Historical evidence consolidated | The original dated readiness assessment is preserved in the vault, labelled historical rather than current certification. |
| [#783](https://github.com/House-Epoch/morpheus-wire/pull/783) | `80f3015fb2594e8c43a7a3f7555dac89251800f3` | Superseded production path | Main decouples Viewer from outline progression; do not restore an obsolete vendor pin or Viewer requirement. |
| [#784](https://github.com/House-Epoch/morpheus-wire/pull/784) | `260a7a48c649ee1300c7d4dca03c9de7c52a950c` | Historical evidence consolidated | The dated security release appendix is preserved in the vault. The old operational handoff state is not substituted for current status. |
| [#785](https://github.com/House-Epoch/morpheus-wire/pull/785) | `aa801f2fe8629fe0175bcede6397af80421b16bc` | Partly consolidated; remaining recovery deferred | Saved stage-1 intake policy recovery is consolidated: cloud-hydrated creative freedom/expand settings remain authoritative and identity/scope conflicts fail explicitly. Current spend readers and tagged clip repair cover overlap. Executor renewal/expired-plan review and parked reservation cleanup remain deferred; summary-specific paid repair is superseded by summary normalization/composition. |
| [#787](https://github.com/House-Epoch/morpheus-wire/pull/787) | `a601adc94fb7bdeceb7db9af5581b03ce3f45ad0` | Partly covered; unique appearance enforcement deferred | Current revision-bound cache, strict scheduler binding identities and #847 catalog/original separation cover common goals. The trusted catalog/state policy helpers were not fully wired into production in this PR and are not added as unused alternate validators. |
| [#788](https://github.com/House-Epoch/morpheus-wire/pull/788) | `68705f3a67b19c71532ceb7ff1e89e57ac713bf4` | Alternate integration deferred | Do not restore the hard accepted-frame cap or scene-free alternate scheduler. Exact prompt authority and full appearance timeline enforcement require separate integration with current semantic contracts. |
| [#789](https://github.com/House-Epoch/morpheus-wire/pull/789) | `c1f706acc5dc5cc1f0fdeb36e60b123ee74d5f14` | Separate migration deferred | Graph v2/audience context is broader than Viewer decoupling and needs a coordinated current vendor migration. No historical vendor downgrade. |
| [#803](https://github.com/House-Epoch/morpheus-wire/pull/803) | `c3bad8250f747c7dc7b067fa369849f46dbcefbd` | Consolidated | Closed evidence IDs, no fabricated-claim pruning; corrected source-clip support, schema aliasing and historical request replay. |
| [#804](https://github.com/House-Epoch/morpheus-wire/pull/804) | `7004555568be870d81595cd156f9376b17595f63` | Separate product decision deferred | Removing script approval changes authorization, rather than merely normalizing outputs; historical reference approvals cannot silently acquire new authority. |
| [#806](https://github.com/House-Epoch/morpheus-wire/pull/806) | `b37725280ce495f9dea874a8004a283e4765903b` | Consolidated | Pinned Story Atom prepare/compose behind a saved request version; existing locked-field/reference/version normalization runs before composition. |

## Premerge test strategy

1. Run actual pinned Story Atom prepare/compose, frame/video compilation and
   historical/new cloud artifact cold restoration. No paid provider is involved.
2. Verify evidence rejection without mutation, legitimate clip citations and
   catalog survey identities.
3. Exercise authenticated owner/unauthorized export routes, streaming cleanup,
   canonical story projection, and frontend regression/build checks.
4. Run all database contracts and the full offline backend suite; report failures
   explicitly rather than treating targeted green checks as full readiness.
5. Inspect real Studio components in the in-app browser using labelled deterministic
   fixtures. This validates rendering and interactions, not signed-in live production.
6. Push the exact candidate to #847 so CI tests that commit before merge. If GitHub
   billing prevents jobs starting, local results remain evidence but do not replace
   required hosted checks or justify bypassing protection.

A configured isolated cloud environment can host the same PR image and migrations
for a signed-in end-to-end canary before merge. Do not start a local worker against
production as a substitute. Real generation requires a named test project and
existing approved spending scope. No such live canary was executed in this change.

## Results

- Full frontend: 632 passed in 89 files; Studio TypeScript/Vite build passed.
- Changed frontend files: ESLint passed.
- Database contracts: 556 passed, zero failures (PGlite, not live Postgres).
- Export/gateway: 21 passed, including unauthenticated/wrong-owner denial and
  actual ASGI start/body failure and cancellation cleanup, without manually
  closing the response iterator in failure tests.
- Source-owned direction: 27 passed plus one strengthened single-summary case,
  using the pinned Story Atom subprocess and cloud artifact cold restoration.
- Observer: 19 passed plus four strengthened old/new still/clip restore cases.
- Project projection: 20 Python tests and eight component tests passed.
- Saved intake policy: 98 passed, one skipped; sidecar/workspace classification:
  32 passed. The policy recovery regression persists, discards scratch, rehydrates,
  and resumes through the cloud artifact path with a Storage double.
- Vendor pin/gitlink agree; generated emit drift check passed; prompt checker
  passed all 26 expected-accept/reject checks.
- Browser: inspected actual Studio components with deterministic fixtures for five
  CHR moments/three spoken lines/two silent moments, partial/enriched progression,
  comic Pages navigation and expanded production details. No warning/error console
  messages were reported. This is fixture UI evidence, not production readiness.

Independent Astra High review found and rechecked fixes for the old export patch's
ASGI disconnect resource leak and imported text encoding. No remaining blocking
findings were reported in the consolidation code review. The broad backend run and
final combined regression run are recorded below when complete; the counts above
are overlapping suites and must not be added together.


## Combined candidate verification

Consolidated implementation commit: `d2a3ed866f1ff16819d0854d9636c7c534318a6f`.
Final selected combined regression run: **256 passed, one skipped** in 187.10 s.
This covers frame/video prepare/compose and media restoration, observer evidence,
cache/rolling board, Project projection, authenticated/streamed exports, saved
intake recovery, worker/sidecar classification and documentation links.

GitHub CI run [35038978293](https://github.com/House-Epoch/morpheus-wire/actions/runs/35038978293)
for this exact commit completed with four failed jobs and **zero job steps**.
The backend check annotation states: "The job was not started because recent
account payments have failed or your spending limit needs to be increased."
This is an external CI execution block, not a test failure or a green check.

The broad offline suite began before final fixture/checkpoint refinements. Its
results are reported separately from the final selected suite. A documentation
UTF-8 failure was repaired and the documentation test rerun successfully.


## Broad-suite reconciliation

The initial broad offline run reported progress through 79% and was interrupted
while investigating slow progress. On Windows the interrupt terminated the process
without a final traceback or JUnit report. It had advanced immediately before the
interrupt; this is **not evidence of a production hang**, and it is not an
uninterrupted all-green full-suite result.

Remaining test files were selected from collection position 3800 onward (before
the interrupted boundary, deliberately overlapping completed work), excluding only
the frozen rehearsal being run independently. This final segment passed **1,226
tests, three skipped**, in 297.98 s. The frozen rehearsal independently passed in
141.94 s; its diagnostic stack and CPU progress showed active frame-copy/planning
work, not a reproduced recovery hang.

The identified broad-run failures were reconciled with focused reruns:

- Documentation index contained an invalid UTF-8 dash; repaired encoding and the
  entire vault link check passes.
- Capacity test doubles omitted saved CALL metadata already required by the prior
  #847 correction. Four constructions now explicitly model historical inputs;
  all **30 observer capacity tests pass**, without changing production bounds or
  removing assertions.
- Two paid-capacity tests had the same missing saved context. One rolling-board
  test incorrectly expected no originals even though #847 retains verified clean
  candidates. The test now checks exact IDs, roles and the catalog policy;
  the combined affected modules pass **48 tests**.
- A projection test assumed mandatory per-reference inheritance constraints were
  omitted and imposed an extra 3,600-character margin. Those constraints were
  deliberately restored by `be0e13a3`, before consolidation. The actual prompt is
  3,868 characters, below the unchanged installed 4,096-character route limit.
  The test now checks the installed limit and exact preserved constraints;
  all **10 projection tests pass**. No provider limit or source constraint changed.

These suites overlap. Do not add their counts or represent the interrupted run
as a clean full-suite pass. All identified failures have passing scoped reruns;
required hosted CI and a signed-in live end-to-end canary remain separate gates.

## Cleanup disposition

After #847 is accepted, #762/#803/#806 can be retired as consolidated. #780/#784
have their historical evidence preserved here. #760/#783 have superseded runtime
approaches. Do not delete unique deferred #785/#787/#788/#789/#692/#708 work as if
it shipped; its exact source heads and remaining scope are retained above. #804
remains a separate approval-policy decision. No older PR was closed or branch
removed during verification.
