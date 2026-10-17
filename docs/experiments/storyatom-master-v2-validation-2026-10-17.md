# Story Atom master v2: implementation, experiments and promotion decision

**Date:** 2026-10-17. **Branch:** `experiment/laya-temporal-ingest`. **State:** research implementation; MCP integration is NOT enabled.

## 1. Authority and immutable source

Nik explicitly designated the uploaded **Story Atom Master Architecture & Technical Specification v2.0** as the authoritative implementation contract. It supersedes earlier Figma sketches, the 15-whitespace-token experiments, and earlier prototype choices. The exact uploaded Markdown is retained without editing at [the authoritative specification](../specifications/story-atom-master-specification-v2.authoritative.md).

Specification SHA-256: `e65d9e4487cc900366fa44371c4c9861db767769208d71967887cde207556e59`. The exact snapshot has a path-specific Git attribute preventing line-ending/filter substitutions. Both its staged blob and a fresh Windows index checkout were verified byte-identical; the uploaded Markdown hard-break spaces were retained.

The implementation preserves all listed enum names, fields, payload contracts, and declared dependency lists. The document's heading says 35 types but its table enumerates **39**. No four types were deleted to force a count of 35. The A2 heading says six flags but explicitly lists seven; all seven are present. Neither finding authorizes an unrecorded semantic redesign.

The v2 entry point is `src/core/laya/v2/pipeline.js`. Earlier modules remain historical comparison fixtures only; they are not fallback defaults for v2. No new code is registered in the production MCP tool router, no SDK core is synchronized, and no database migration or media request is performed.

## 2. What was implemented

| Area | Implemented contract | What was actually validated | Remaining boundary |
| --- | --- | --- | --- |
| Authoritative enum and node envelope | Exact 39 listed types, payload validators, original dependency table, common envelope | Every listed type has a positive shape fixture; invalid types, payloads and dialogue stages are rejected | Shape correctness does not prove story meaning or complete semantic notes |
| Tier A | 25 actual Laya tokens, 10-token warm-up and cool-down; 5 core, 7 additional, 8 spatial decision heads | All 1,351 source slices sent through the live typed decision layer; source evidence cannot escape the core | Candidate discovery uses PDF geometry plus limited literal lexicons; general extraction is unproven |
| Tier B scheduling | Deterministic 750 **combined source plus emitted-slice tokens**, bounded source evidence windows | 91 checkpoints, 92 scoped temporary-graph reads; every pending observation carried to its review packet | Whole-source harness does not perform live identity coalescence or write to the standing canonical graph |
| Tier B specialist interfaces | Version-pinned identity comparisons, 500-token dialogue continuity, per-character speaker checks, ordinal beat scoring | Contract tests plus 60 real source-based dialogue comparisons with positive/negative controls | Dialogue accuracy failed; full identity and speaker generalization remain unverified |
| Tier C | 1,000-source-token macro checkpoints; fixed-enum categories, beat-density metrics and recurrent motif candidates | 34 real macro classifications with bounded response enums; deterministic metrics tested | Enum membership is not semantic correctness; no human-labeled macro accuracy benchmark |
| Beat coalescence | Exact weights L6 .40 / L5 .22 / L4 .20 / L3 .10 / L2 .05 / L1 .03, threshold .70 | Weights, explicit lane cuts and uncertain boundaries tested | Full-script neighbor similarities remain unknown; 1,351 conservative provisional beats are NOT validated dramatic beats |
| Space and custody | Named zones, lane-scoped inertia, explicit MOVE/arrival/EXIT, source-derived flags, stale-holder rejection | Deterministic spatial transitions and inventory contracts tested | Automatic source-to-spatial-triple extraction across the screenplay and native SpatialLang compilation are unproven |
| Graph operations | Orphan/time/cycle checks, explicit sparse bridges, revision checks, reversible alias coalescence, reverse dependency ripple | Positive/negative contract tests and isolated graph-store round trips | No canonical Cloud graph read or write occurred |
| Tier D and application lenses | Host semantic adapter, bounded context views, target-dependent media gate, six-node density mode, trailer view, spoiler masking | Mock host handoff, budget refusal/splitting, hidden-info masking including Time raw text | Live host LLM note authoring and MCP persistence round trip have not occurred |
| Persistence and recovery | Source/config-scoped journal, idempotency, checksum verification, atomic local snapshots, CAS, restart, head/receipt recovery | Real local filesystem tests and provider-run resumption after throttling | This is an isolated research store, not a replacement canonical database or distributed writer |
| Promotion | Readiness gate requires spec consistency and measured semantic/provider/canonical integration evidence | Tests prove green mocks cannot enable MCP registration | Gate is currently CLOSED |

## 3. Corrected tokenizer and full-source run

Input: *There's Something About Julie*, revision 2.8, 114-page PDF.
PDF SHA-256: `99358b9eb1a4a1a37a40f39d990b26ebc7677bf2b372459541c0afbed9b65ac2`.
Normalized screenplay body text SHA-256: `d15a5b63118c45eb2a57d53fec528388940d7c50084889c713ef907986294af6`.

The previous 20,706-token count was actually a whitespace-word count. V2 uses the cached **Laya tokenizer**, not an approximation:

- Model/tokenizer identity: `convaiinnovations/laya`.
- Pinned revision: `7b928d828b7b0e022f929d9bd2e44165aa270148`.
- Tokenizer file SHA-256: `6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30`.
- **33,752 model tokens**, **1,351 immutable 25-token core slices**, final partial slice preserved.
- Core-slice texts re-encode to **33,752 additive tokens**. Combined scheduling counts each consumed source token once plus emitted core text once, excluding contextual overlap. First Tier B trigger is at 375 consumed source tokens when the combined total reaches 750.
- **91 horizontal checkpoints**, including end-of-source remainder; **34 macro checkpoints**, also including the remainder.
- **2,947 source-assisted observations**, retained as **2,948 node proposals** including the Time container.

Observation counts: characters 904; dialogue fragments 1,242; props 221; movement 195; locations 133; ambience 71; wardrobe 69; color 43; sound 28; factions 24; story_time 17. Multiple observations do not equal distinct canonical identities. No camera candidate was found by the limited literal recognizer; that is not proof that the source contains no camera directions.

The whole-source Tier A/C run recorded **1,385 unique successful provider requests** and **4,551,206 provider-reported input tokens**. These receipts span the initial interrupted attempt and its successful resumption. Failed 429 attempts before attempt instrumentation are not included in that success count. The resumed invocation itself used 1,001 new successful requests and took 269,268 ms. These timings are one execution measurement, not a throughput guarantee.

Provider input usage includes question-conditioned evaluation. It is not the same quantity as the 33,752-token source, and it is not the semantic LLM's context cost.

## 4. Live model outcomes: positive and negative evidence

### A. Full-source dialogue presence

Gold labels are PDF-layout-derived speech spans projected into the real tokenizer coordinates. The evaluation covers **832 speech-bearing slices** and **519 non-speech slices**, not 836 complete dialogue lines.

| Score cutoff | True positive | Missed speech slices | False positive | True negative |
| --- | ---: | ---: | ---: | ---: |
| 0.50 | 19 | 813 | 3 | 516 |
| 0.70 | 2 | 830 | 0 | 519 |
| 0.80 | 0 | 832 | 0 | 519 |

AUC: **0.6340**. Classification scores have weak discrimination and are not calibrated probabilities of correctness. This fails an operational speech-recognition gate. **All observations remain available**; no low score deletes source evidence or authorizes a canonical write.

### B. Prompt-format experiment, fixed v2 coordinates

A bounded matched sample used 25 speech-bearing and 25 non-speech slices distributed over the same screenplay. Both alternatives used the exact same 25-token target and 10+10-token context. **100 additional live requests**, 11,500 input tokens, no errors.

| Form | Correct speech detections | Missed speech | False positives | Correct non-speech | Abstentions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original full-run binary question, cutoff .50 | 0 | 25 | 0 | 25 | Not enabled by threshold |
| Short binary question, cutoff .50 | 4 | 21 | 2 | 23 | Not enabled by threshold |
| Explicit dialogue / not_dialogue / unresolved choice | 0 | 25 | 0 | 25 | 0 |

**Direction:** the short binary form gives a small improvement with added false positives; the categorical form gives no gain. Neither is ready for automatic filtering. This study changed wording, criteria and state serialization together, so it does not isolate which change caused the outcome. It is same-source exploration, not held-out validation. V2's mandated slice sizes were not changed.

### C. Tier B source-grounded speech continuity

The reusable `investigateSpeechJoin` function was tested against 30 genuine continuation pairs and 30 distinct utterance pairs sampled across the actual source. Each decision sees the full applicable **500-token source window**, exact fragment spans and original words. Ground-truth PDF cue IDs are not sent to the model.

**60 live requests**, 40,018 input tokens, no errors. Using provisional yes >=.80 / no <=.20:

- 17/30 genuine continuations proposed joined; 13 remained uncertain.
- **19/30 distinct pairs incorrectly proposed joined**; 11 remained uncertain.
- No pair was confidently classified as a split.

**Direction:** negative. This narrower investigator still joins too aggressively, so it cannot safely decide line identity without stronger evidence or review. Nothing was merged into the canonical graph. This is an isolated specialist test, not proof of the complete attributed-dialogue pipeline.

Across the whole-source run and these two studies: **1,545 successful validation requests**, **4,602,724 provider-reported input tokens**. The separate single health request and failed/throttled attempts are excluded. No media was generated.

### D. Tier C observations are not validated story facts

The 34 macro windows produced syntactically valid enums, but selections vary: genre included comedy in19 windows, western6, horror3, sci_fi2, fantasy2 and drama2. Narrative voice identified screenplay in only1 window, prose26, conversational6 and unresolved1. These are recorded raw model choices, **not an authored genre/voice determination**. There is no human-labeled macro benchmark yet; automatically promoting these choices would overstate the evidence.

## 5. Change / warrant / direction log

| Change | Warrant | Direction and evidence |
| --- | --- | --- |
| V2 authoritative import and literal registry | User explicitly replaced previous planning choices with the uploaded document | Structurally positive: source SHA is checked, all39 listed payloads tested; original contradictions preserved |
| True pinned model tokenizer | Legacy whitespace counts could not implement 25-token model exposure | Positive: 33,752 model tokens and1,351 core slices; old15-word defaults no longer govern v2 |
| Byte-preserving source loading | Initial Windows run rejected `TOKEN_SOURCE_MISMATCH`: source writer introduced CRLF while tokenizer text read normalized it | Positive: read original UTF-8 bytes, converted codepoint offsets to UTF-16; actual CRLF+emoji regression accepted17tokens/1slice with line endings retained |
| Combined-token scheduling | Earlier investigator schedule counted source words, not source plus emitted slices | Positive: first375-source-token trigger,91 checkpoints, no pending observation lost from review packets |
| Provider pacing and retry receipts | Initial live run hit HTTP429 after more than315points | Positive: serialized pacing, Retry-After handling, bounded backoff, same-journal resumption; 1,001 additional requests completed without error |
| Alternative decision questions | Poor full-run speech recall | Mixed/negative: short binary4/25 vs0/25 baseline, but2 false positives; categorical still0/25 |
| Wider occurrence-targeted speech investigator | Need to reconstruct lines without confusing repetition or another speaker | Negative:19/30 false joins in hard controls; keep proposals uncommitted |
| Exact source revision and candidate-content checks | An ID/revision pair alone could be reused with substituted candidate text | Positive contract tests: foreign source, substituted words and altered candidate payload rejected |
| Producer-version-pinned derived checkpoints | A changed recognizer/prompt could otherwise reuse old derived results under the same source | Positive contract tests: explicit adapter revisions and question fingerprints; stale derived journal use rejected. Historical live run remains preserved unchanged |
| Promotion remains closed | Structural test success is not semantic/graph/compiler readiness | Correct safety outcome: no MCP tool is registered and no Cloud graph migration, write or deployment occurs |

## 6. Internal specification findings, not silent rewrites

These are actionable validation findings **inside the governing document**, not a reason to restore old code choices:

1. The heading states35 types; the enumerated table contains39. All39 are preserved.
2. Tier A2 says6 flags but lists7. All7 run.
3. The strict lower-level-only law conflicts with19 declared dependency edges at the same level or upward, for example `space -> time`, `principles -> era`, and `motifs -> color`.
4. `motifs -> color -> motifs` is a real cycle under the declared dependency table. Literal table preservation and a global DAG constraint cannot both pass without an accepted clarification.
5. Six-node sparse mode cannot satisfy every full-schema named dependency. The implementation records explicit sparse bridges rather than claiming full population.
6. The spatial contract supplies pixel offsets but no world-unit conversion or exact native StageDSL/ActDSL grammar. Symbolic bridge output is not proof of a runnable 3D build.
7. Action/dialogue ratio is undefined when there is no dialogue. The research metric remains unresolved rather than storing Infinity or fabricating zero.

The complete machine-readable audit is retained in [aggregate results](results/storyatom-v2-validation-2026-10-17.json). No canonical dependency edge was reclassified just to make tests green.

## 7. Test status and scope

**86 v2-focused tests passed**:39 payload fixtures plus timing, spatial, graph, dialogue, provider, recovery, masking and rejection tests. Passing tests include deliberate rejection of contradictory graphs; they do not mean the uploaded document is internally consistent.

The final full repository run had **215 tests: 213 passed, 1 skipped, 1 failed**. The failure remains the known pre-existing MCP prompt assertion: `Story Atom prompt missing canonical level content: Narrative development`. Do not describe the full suite as green. After the producer-revision and source-byte fixes, a new full-source structural run also completed successfully without new provider calls; it retained the same 1,351 slices and 2,947 source-assisted observations.

Real full-source source-assisted transport/scheduling, real provider decisions, synthetic unit fixtures, deterministic PDF parsing, and host semantic synthesis are distinct measurements. Only the first two were exercised as live v2 model work here. The complete Story Atom semantic graph, exact beats, stateful identities and canonical MCP persistence have **not** passed end-to-end acceptance.

## 8. Reproduction and preservation

Use a private output directory. Never commit the screenplay, token index containing source offsets, provider key loader, raw decision journal, or candidate graph from the user's script.

```bash
# Prepare a source text whose UTF-8 bytes exactly match the layout fixture's source_text.
# Python dependency: tokenizers. No model weights or GPU required for tokenization.
python scripts/storyatom-v2-tokenize.py SOURCE.txt INDEX.json --tokenizer /path/to/pinned/laya/tokenizer/tokenizer.json
node scripts/storyatom-v2-validate.mjs --source SOURCE.txt --index INDEX.json --layout LAYOUT.json --out PRIVATE_STRUCTURAL_DIR
# Supply BOUNDLESS_API_KEY through a private process environment, never an argument.
node scripts/storyatom-v2-validate.mjs --source SOURCE.txt --index INDEX.json --layout LAYOUT.json --out PRIVATE_LIVE_DIR --live
node scripts/storyatom-v2-prompt-study.mjs SOURCE.txt INDEX.json PRIVATE_LIVE_DIR PRIVATE_PROMPT_DIR
node scripts/storyatom-v2-dialogue-study.mjs SOURCE.txt INDEX.json PRIVATE_LIVE_DIR PRIVATE_DIALOGUE_DIR
node --test tests/laya-v2.test.js tests/laya-v2-investigators.test.js
npm test
```

The final derived-cache protocol adds adapter revisions after the reported live baseline. An attempt to reuse an old output directory now deliberately fails a scope/input check. Preserve the historical baseline folder and use a new directory for changed implementations; never erase or rewrite the old result to disguise a failed variant. Provider pacing-only recovery of the original run reused identical model requests correctly.

## 9. Promotion decision and next validation target

**Do not activate v2 as a production MCP process yet.** The branch implementation is a useful research checkpoint, not a declaration that the complete concept passed.

Remaining gates: an accepted treatment of the document's contradictory dependency rules; independently labeled extraction and identity tests across source formats and categories; reliable dialogue and beat decisions; actual Tier D host-LLM refinement; revision-safe round trips through the existing canonical graph owner; and a native SpatialLang consumer contract.

The useful result so far is a verifiable structure with exact coordinates, reproducible model failures, and recoverable runs. The next research target is the decision/extraction contract and semantic handoff, not changing v2 defaults or masking failed benchmarks.
