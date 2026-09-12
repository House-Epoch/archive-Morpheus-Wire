---
tags: [type/report, area/pipeline, status/blocked]
updated: 2026-09-12
---
# Orchid release verification and first recovery

The release passed its gates. The same Orchid project's first live Chrono
repair failed completeness and stopped safely. No accepted authoring revision,
generation handoff, references, or Director v2 media proof resulted from this
recovery. Further paid retries are stopped pending a targeted Chrono contract
repair; the user has frozen architectural changes.

## Verified release

- Story Atom #126 merged at `84fbb573f3fc6c1a925ba1ac76a8f2558fe346bb`.
- Both Morpheus pin authorities use that exact published main commit.
- PR #769's final CI run `34691974886` passed all four gates on
  `445aeb31d6513b86e1e0312e9a3a62082c96533c`: 4,675 backend tests passed,
  5 skipped, 1 deselected; 10 explicit frozen-package tests passed. Frontend,
  Playwright and production SQL jobs passed. Earlier projection/fixture failures
  were corrected; this final full run is green.
- Morpheus #769 merged at `6e1e79c590fe5a10b4d3291d19c90c96242edaae`.
- Web deployment `49264a40-61f2-4162-8d61-dead475886ab` and worker deployment
  `ea7aef92-69a0-446b-a1c6-0b9ded721afa` both serve that merged commit.
- `/version` reports `6e1e79c590fe`, actual Story Atom equal to pinned
  `84fbb573f3fc6c1a925ba1ac76a8f2558fe346bb`, and `storyAtomPinMatches=true`.
  Direct reads inside both deployed containers confirmed the installed stamp
  and pin. The running worker's commit environment also matches the merge.
- Required post-deploy probe run `34692652715` passed. Report timestamp:
  `2026-09-12T12:06:16Z`. All three signed-in browser checks passed, gateway
  p95 was at most 284 ms against the 1,500 ms budget, and gateway stalls were zero.

## Exact recovery and money evidence

Project:
`orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a`.

The existing `atom_outline` job was resumed through the authenticated application
retry route at `2026-09-12T12:08:30Z`. The replacement worker recorded cloud
hydration before executing phase 1. Vendor run:
`01a09585-308f-724e-8e4b-494dc955ef3f`; new authoring sequence 72.

| Evidence | Result |
|---|---|
| New Dialogue submissions / provider usage calls | **0 / 0** |
| New Chrono calls | **1**, whole-graph main subject, GPT-5.6 Sol / medium |
| Other new semantic calls | **0** |
| Project customer credit transactions before / after | **0 / 0** |
| Project net customer credits before / after | **0 / 0** |
| Recovery usage status / cost class | `failed` / `platform_loss` |
| Morpheus canonical cost for this attempt | **$3.422492**, `rate_card_estimate` |
| Provider-reported dollar cost | unavailable |
| Story Atom ledger cost | **$3.967654**; distinct from Morpheus's rate-card estimate |

The original baseline remains 71 authoring calls, including 28 Dialogue and
2 Chrono calls, with $39.8943466 canonical cost and no customer charge. Including
this failed repair, canonical project cost is $43.3168386 across 72 calls.
Historical failed spend was not rebilled. No successful duplicate or semantic
fan-out replay occurred in this recovery.

## Why recovery stopped

Chrono's response ended normally (`finish_reason=stop`) and explicitly set
`has_more=true`. It emitted one lane and 200 happenings, ending around source
rows 675–681, rather than completing the whole source.

The raw and persisted-graph ownership checks agree:

| Check | Count |
|---|---:|
| Required `spk_` units | 906 |
| Claimed exactly once | 178 |
| Unclaimed | 728 |
| Multiply claimed | 0 |
| Malformed speech happenings | 0 |
| Bare Dialogue / invalid speech references | 0 / 0 |

All 728 blocking findings are unclaimed speech units. The response is already
compact JSON: 136,965 characters, with 41,394 reported output tokens including
936 reasoning tokens, against 272,584 input tokens. This was a model-declared
partial answer, not an observed provider truncation. The repeated per-happening
fields make output size a relevant question for a targeted contract repair;
this report does not establish a hard minimum token bound or authorize a schema
redesign. Another identical paid submission was not started.

The pipeline stopped at Chrono with `storyatom_authoring_incomplete` and exit 2.
It purchased no automatic continuation or downstream work. The incomplete
response and checkpoint were uploaded to Supabase and downloaded read-only
with matching checksums for this audit:

- Checkpoint asset `cea1a51c-982d-4f10-95c9-1a77eb17e721`, SHA-256
  `2d1d6cf58678cf6b8d9e3f87530a5430f82c85087f845b10574ef37780fc8856`.
- Paid output asset `bf2cf766-3ba8-4149-a88a-bd4ba6eb6040`, SHA-256
  `2dfdb071adb7bd36c5bd630ad7ecb96bc097d1238dc81c2b39b14d85ea38d60b`.
- Prompt asset `e9b0bf70-36c4-4aa7-a75b-525106e59643`, SHA-256
  `6684619d33e94c7f2e37dc7211088c2c1d71aacf5238903089afd73acdd4780a`.

## Live Studio and remaining proof

The same signed-in Orchid workspace now shows a disabled main control:
“Story authoring needs repair. … Automatic continuation stopped. Preserved work
is available for system repair.” It shows zero credits used and no main Retry.
Frames and Video remain disabled. Two residual projection details remain:
the World journey label still says Creating, and the recovery job initially
inherited an old reference-rendering progress message even though the executing
subject was Chrono. These are recorded observations, not additional changes.

The read-only workers route also refused with `authoring_incomplete` for the
historical entity-review state; the explicit outline retry route succeeded.

Still required: successful bounded Chrono repair, accepted authoring revision,
generation-package handoff, references, explicit v2 production run, accepted
frame, next Frame Director consuming accepted history, accepted clip and
continuation. Story Atom #90 remains open until the replacement is proven.

This report is a local release artifact. It does not introduce a new application
commit or invalidate the exact deployed commit verified above.


## Follow-up: preserved speech registry and output feasibility

The immutable cloud checkpoint above was opened read-only. No production graph,
paid artifact, source Dialogue, or accepted receipt was changed for this audit.

- Current Dialogue: 1,229; performable under the pinned rule: 799; nonperformable: 430.
- Current speech units: 906, across 896 parents (886 with one child, ten with two).
- Median speech length: eight words; p95: 14; mean: 8.09; one-word units: 54.
- No duplicate current IDs, missing parents, empty units, units over 15 words,
  unknown speakers, missing parent dependency edges, or stale-flagged speech units.
- **97 speech units refer to parents that are now nonperformable.** Their old
  quoted text survived a Dialogue replacement that changed the parent's mode.
- **Six currently performable parents retain surplus children.** Their current
  word sequence does not reconstruct from their saved children. Example:
  `dlg_13018` now needs one chunk, but its historical second chunk remains current.
- 397 inherited metadata field mismatches were found across the speech registry;
  this is a field count, not 397 distinct nodes.
- Recomputing the pinned segmentation function against current paid Dialogue,
  without writing, yields **803** expected units and 6,615 words, versus 906
  current units and 7,331 words. This is compatibility reconciliation, not a
  reason to repurchase Dialogue or alter its semantic text.

The historical extraction mostly already used short Dialogue rows. Therefore
this is not evidence that the current mechanical splitter turned a few hundred
long utterances into 906 fragments: 886 parents have only one speech child.
The source-to-Dialogue extraction's semantic completeness was not re-proven by
this parent-to-child audit.

The deployed worker reports no OPENAI_MAX_OUTPUT_TOKENS environment override and
an effective configured ceiling of **128,000**. Attempt one used 41,394 output
tokens (including 936 reasoning tokens) for 200 events, 178 speech-bearing.

| Projection from observed answer | Estimated output tokens |
|---|---:|
| 906 events at observed average, no extra nonspeech events | 187,515 |
| 906 speech events with observed nonspeech mix | 210,691 |
| Compact representation, 906 speech units and observed mix | 89,862 |
| Compact representation, 803 reconciled units and observed mix | 79,646 |

Compaction removes only repeated tags, grain, and derived relationship edges
from the measured sample: 136,965 compact JSON characters become 58,417 (57.35%
reduction). All 1,002 sample edges exactly match derivation from dialogue and
participants; no edge carries extra evidence. The projections use character
ratios calibrated to billed output tokens. They are not tokenizer-exact bounds
and do not guarantee that a complete semantic answer will fit. A tokenizer
installation was unavailable on this ARM64 Python runtime; no provider call was
used for measurement.

The contract audit confirms has_more is requested by shared envelopes, emit
examples, agent thinking prompts, and scope segmentation directives. Presence
also ties missing_upstream to that flag. A separate upstream worktree now holds
an unmerged cleanup that forbids the field before writes and independently
blocks missing_upstream. All 35 emit syntax checks pass at this intermediate
checkpoint. This is not a released fix or a complete regression result.

Attempt two remains unpurchased. Required work before dispatch: finish and test
compact emission/derived fields, deterministic speech compatibility reconciliation
with cloud checkpoint recovery, bounded whole-graph replacement diagnostics,
and a conservative pre-purchase feasibility guard. Keep historical paid bytes
and accepted Dialogue receipts. Do not accept attempt one's partial chronology
or patch only its missing tail. Successful-repair billing settlement, Viewer and
States completeness, accepted revision publication, package handoff, and media
proof remain unproven.


## Compact repair release checkpoint

Story Atom #127 merged at `0cba3ca9962affcc482662c63aaa403a09910ea0` on
2026-09-12 13:11:23 UTC. The 96 focused checks pass; all 35 emit syntax checks
pass. Full suite: 1,839 tests, the same 167 failures and 20 errors as merged
baseline, no new failing test identity. Full upstream suite is not green.

The candidate reconciled a disposable copy of the immutable cloud checkpoint:
103 children retired, 803 remain, zero new speech-node writes, unchanged accepted
Dialogue artifact fingerprint, preserved historical rows. A second reconciliation
made zero changes. Attempt one's remaining coverage after this reconciliation is
151 valid claims, 27 obsolete claims, and **652 missing valid claims**; it cannot
be accepted as repaired chronology.

The Morpheus CloudArtifacts test exercises two complete upload/discard/restore
cycles. It preserves the accepted Dialogue receipt, reconciles obsolete children,
persists that result, restores it again, and reuses accepted Dialogue without a
second provider purchase. Storage and Postgres are represented through the test
adapter; this is an integration test, not another live production recovery.

With 15% estimate variability, 4,096 tokens of envelope headroom, and 20% of the
provider ceiling reserved, the empirical guard estimates 107,438 tokens for the
unreconciled 906-unit registry (blocked) and 95,689 for the reconciled 803-unit
registry (passes a 102,400-token planning allowance). The underlying compact
point estimate is approximately 79,646 tokens, not the guard's padded estimate.

For attempt two, capture actual active speech units, speech-bearing Chrono nodes,
exactly-once placements, missing/duplicate/malformed claims, total Chrono nodes,
output tokens, deployed output-ceiling utilization, canonical/provider-reported
cost evidence, and credit transaction/hold settlement deltas. Compare actual
output with the 79,646-token point estimate and retain the result as empirical
capacity evidence. Every live value is pending until the matching web/worker
release is verified and the same Orchid project is resumed.
