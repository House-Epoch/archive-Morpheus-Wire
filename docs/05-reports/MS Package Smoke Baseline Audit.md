---
tags: [type/report, project/morpheus-wire, testing]
updated: 2026-09-05
---
# MS Package Smoke Baseline Audit

The three package-smoke failures found during the MS integration were reproduced
unchanged in an isolated `origin/main` worktree at
`52048324a38297bbb9a029e30a7e99e5f23837fc`, using the same Python 3.12.13
environment and installed Story Atom SDK as the integration checkout. They were
stale expectations for the earlier reference-authority fix in `acc3ade8`.

The failing test identities were
`test_current_orchid_trace_exercises_supplied_and_generated_branches`,
`test_current_orchid_trace_fails_the_declared_short_film_handoff`, and
`test_canonical_frozen_graph_is_the_complete_media_free_smoke_source` in
`tests/test_storyatom_package_smoke.py`. The first test is now named
`test_current_orchid_trace_preserves_authored_generation_over_upload_aliases`.

## Cause and structural proof

`resolve_bindings` now consults mutable uploaded aliases only when the authored
package has `source_mode == "supplied"`. The frozen package fixtures declare the
three affected roots as generated. Their smoke state nevertheless contains
uploaded aliases. The old expectations incorrectly let those aliases override
the authored generation branch. The production authority rule is retained.

Substituting the pre-`acc3ade8` resolver in memory reproduced both former blessed
hashes exactly. A structural comparison isolated the following movement:

| Fixture | Affected roots | Resolved bindings | Generated branches | Supplied branches |
| --- | --- | --- | --- | --- |
| `orchid_reference_contract_20260818` | `pkg_cast_mei`, `pkg_loc_alley`, `pkg_prop_carriage` | 3 → 0 | 50 → 53 | 3 → 0 |
| `orchid_confident_short_film_20260818` | `pkg_cast_aqiao`, `pkg_loc_carriage`, `pkg_prop_bronze_mirror` | 59 → 56 | 28 → 31 | 3 → 0 |

Only these packages' supplied assets, resolved bindings, binding digests,
effective branches and derived report fields changed. Source graph and package
bytes, source hashes, package identities and order, readiness, coverage, gaps,
drops and graph-handoff observations remain unchanged. Canonical missing binding
count remains 720, including 153 place misses.

## Corrected contract and hashes

The canonical `expectations.json` now requires no supplied entity kinds; it
previously required cast, prop and location although those branches were authored
as generated. No story graph, generation-package, production-state or smoke-asset
fixture was changed. The lossy fixture's desired short-film contract still asks
for supplied kinds and now explicitly reports `supplied_entity_kind_missing`.

| Trace | Previous expected hash | Current hash |
| --- | --- | --- |
| Lossy reference contract | `1fb83e8a045bd469c333378b7f2a9e90826aa25a4e1c6f544d8db53136eec4c9` | `bab5748da3b6a6d63b5d7b9c597de056da48b7194256e1cd9a08b880ea814729` |
| Canonical frozen graph | `fba5c4e3cdb12bc5ac42518f9b78554bce1f206833a0e6f0f9732279e07f960b` | `2d93bbc7d15d9a6830b0de1fb00e43db375dd6a5c3e0bab29045b9b91d885649` |

Before correcting its expectation JSON, the canonical trace was
`6c2b79e7fc8c24cdc0682b341952c8a5bc49f3e9c09b2c03134405adf41535a1`;
its only extra expectation failures were the three required supplied kinds.
The test and explicit CI CLI now share the corrected canonical hash. This audit
supersedes the current hash in the historical PR #633 note in
[[WP-8 Test Suite Rebuild]].

The related Studio smoke and frozen executor rehearsal had two further stale
assertions from the same authority change: three supplied zero-cost operations
become generated operations, and the recording provider sees 69 reference calls
instead of 66. The rehearsal now verifies generated provenance for those exact
three roots and verifies that changing an unrelated upload alias causes no new
request or frame invalidation. Genuine supplied-reference adoption remains
covered by `test_reference_package_contract_v1.py`.

The package-smoke and reference-package contract tests passed together (17 tests).
The explicit CI package/Studio/frozen-rehearsal group passed (10 tests), and the
CLI with `--verify-repeat` reproduced the corrected canonical hash with zero
provider calls.
This is deterministic, media-free contract verification; it does not establish
live UI readiness, provider behavior or generated-video quality.

Evidence is retained under the central `morpheus-wire/logs` directory:
`20260905-origin-main-package-smoke.xml`,
`orchid_reference_contract_20260818-authority-structural-diff.json`, and
`orchid_confident_short_film_20260818-authority-structural-diff.json`.

## Full backend comparison and reference ownership

The isolated baseline run of the CI command, with the shipped non-spatial flags
and live/network/e2e tests excluded, finished with 3,232 passed, 8 failed,
18 skipped and 1 deselected. The integration run finished with 3,549 passed,
6 failed, 8 skipped and 1 deselected. These runs used Windows Python 3.12.13;
they are not a substitute for Linux CI or live deployment proof. The integration
run collected before the two additional smoke assertion corrections above.

Five baseline failures were the frozen expectations documented above. The
baseline also had a vendor pin/gitlink mismatch (`32b33f65…` versus `8d933f78…`)
that the final integration's matching SDK pin resolves.

The remaining two baseline failures were actual reference ownership errors,
not expectation drift. Main commit `0ab7b788` extended the graph-native exception
to every prop, location and sublocation while restoring extra/crowd descendants.
A partial authoritative package handoff could consequently price missing base
identities from graph rows. The exception now includes only extra/crowd identities
and their exact authored lineage. The existing explicit named-room placeholder
recovery path remains intact. Both original negative assertions now pass, with
an added positive extra/crowd regression; the stage-spend file passes 29 tests.
The broader reference/spend/native-runtime/age-state/contract group passed 73
tests, retaining the existing explicit placeholder and extra/crowd behavior.

The integration-only full-suite failures were unresolved documentation links and
an event-loop `shutil.rmtree` in export cleanup. Both were corrected separately;
the combined documentation/loop/output check passed 22 tests. Full-suite logs and
JUnit results are `20260905-ms-full-backend-origin-main.*` and
`20260905-ms-full-backend-current.*` under central logs. A subsequent final suite
is reported separately rather than rewriting this comparison's evidence.
