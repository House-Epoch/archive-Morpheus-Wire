# Laya / Story Atom ingest research: change and outcome ledger

**Date:** 2026-10-17 (America/Phoenix) · **Branch:** `experiment/laya-temporal-ingest` · **Status:** isolated experiment, proposals only. No production deploy, SQL migration, SDK sync or canonical Story Atom writes.

**Source:** *There's Something About Julie*, revision 2.8; 114-page PDF; SHA-256 `99358b9eb1a4a1a37a40f39d990b26ebc7677bf2b372459541c0afbed9b65ac2`. Private screenplay text and provider credentials stay on the authorized desktop, not in Git.

## Design sources, boundaries and hypotheses

[Story Atom Figma file](https://www.figma.com/file/rKShgd7vcQAauRcOoJb0r9?node-id=0:1), including: Decisions / Ingest, Atom Map, Gap Review, six levels, timeline, specialist heads, investigators, dialogue 1–3, Time-to-beats, and Lucid Lines Developer notes.

- Latest creator instruction: **15 tokens** per immutable exposure point. Figma proposes **25 tokens**, warmup/cooldown 10 (possibly 5). Treat 25 and overlap as experimentally selectable variants, **not a silent default change**.
- **Tokenizer-parity warning:** Figma calls 25 tokens roughly 15–20 words, but experimental `whitespace-v1` counts whitespace-delimited words rather than Boundless subword tokens. This ablation tests 15/25 **whitespace** tokens, not true model-token parity; source-coordinate migrations must be explicitly versioned.
- Figma investigates **100–250 source tokens every 750 tokens**, refreshing against the latest standing graph. Earlier scaffold waited approximately 1,000 tokens then reconciled after full ingestion with a stale snapshot.
- Laya is a typed decision model, not a text generator. Source-local evidence is authoritative for parsing; Laya proposes uncertain classifications or comparisons; Story Atom validates and owns persistent canon. No automatic merge on an uncalibrated probability.
- **Dialogue-only enrichment** remains the goal: Utterance → source-grounded Line → attributed Dialogue. **No scene grouping.** Existing beats unchanged.
- Source exposure order, fictional chronology, canonical story Time, and Story Time/telling order are different coordinates. Context overlap must never redefine an observation's exact source span.

## Original real-screenplay baseline and failure evidence

The PDF layout extractor identified character cues near x=266 and dialogue bodies near x=180. Source ledger: **20,706 whitespace-v1 tokens**, **1,381 15-token points**, **836 dialogue blocks**, **1,236 fragments**, **400 exact internal joins**, **836/836 exact source line reconstructions**, **16 normalized cue-derived speaker labels**. These are PDF geometry results, **not** independent Laya recognition or canonical graph writes.

| Prior live Laya audit | Measured result | Engineering conclusion |
|---|---|---|
| Generic dialogue screening: 836 speech / 113 action | At score >=0.70: TP 234, FN 602, FP 27, TN 86; means speech 0.5572, action 0.5073 | **Negative:** don't discard low-score speech; classes overlap heavily |
| Contextual continuity: 400 actual joins / 95 distinct pairs | 399/400 true joins approved, **95/95 false joins approved** | **Negative:** generic yes/no 'same utterance?' is not a safe join gate |
| Contextual speaker attribution: 836 lines | 233 correct high-margin selections, 603 abstentions; incorrect option higher in 245 cases | **Negative:** explicit source cues and graph aliases must outrank weak model guesses |
| Provider | 190 screening + 1,331 contextual live requests, zero errors | Connectivity was not the problem |

Original raw audit outputs remain in the private local workspace: `_julie_laya_full_audit.json` and `_julie_laya_contextual_review.json`. These are not confidence-calibrated scores.

## Implemented changes and signed results

| ID | Source / change | Warrant | Direction / result |
|---|---|---|---|
| C1 | `src/core/laya/context.js`: independent target evidence and warmup/cooldown at 15/25-token widths | Figma overlap idea; no coordinate drift | **Mixed.** Live ablation below. 15+10 had better ranking but worse threshold decisions. 25+10 ranked worse |
| C2 | `context.js`: bounded 250-token investigator windows fired at 750 tokens | Figma horizontal schedule | **Structurally positive; live identity accuracy unproven.** 28 windows for Julie; source points unchanged |
| C3 | `evidence-first.js`: trusted exact-source cue continuity gate, fallback to model only if unresolved | Laya approved all 95 false joins | **Positive on formatted PDF.** 400/400 known joins and 835/835 distinct neighboring lines preserved, without model calls |
| C4 | `evidence-first.js`: cue-to-existing-label-or-alias with collision/unknown abstention | Model attribution was unreliable | **Positive on formatted PDF.** 836/836 cues mapped to **temporary source-derived candidates**, not to the real Story Atom graph |
| C5 | `incremental.js`: true point-ordered specialist pipeline and checkpoint-time fresh graph reads | Old pipeline waited until all points processed and held stale graph | **Structurally positive; unverified live graph loop.** Tests verify new revisions at later checkpoints. Writes prohibited |
| C6 | `taxonomy-research.js`: versioned Figma schema proposal with explicit drift | Figma's expanded ontology differs from Cloud's 28 L2–L6 kinds | **Discovery positive, promotion blocked.** 25 unchanged kinds, 3 moved, 11 added (including 4 L1 roots). No Cloud schema change |
| C7 | `dialogue-review.js`: decision provenance and evidence in proposals | Review needs to distinguish source rule from model guess | **Auditability positive.** Existing tests remain green; no automatic canonical writes |
| C8 | Portable extractor, evaluator and ablation CLI under `scripts/` | Reproducibility and negative-case logging | **Positive.** Clean fresh extraction and 15/25 evaluations reproduced full source results |
| C9 | `clock.js` exports one authoritative `tokenizeSource`; context/dialogue import it | Duplicate tokenizer implementations risk silently moving source evidence | **Consistency positive; no live accuracy claim.** 29/29 focused tests passed without changed coordinates |

### Reproduced source-first full screenplay comparison

| Metric | 15-token points | 25-token points |
|---|---:|---:|
| Exposure points | 1,381 | 829 |
| Dialogue fragments | 1,236 | 1,089 |
| Verified joins | 400/400 | 253/253 |
| Distinct neighboring lines not joined | 835/835 | 835/835 |
| Exact-source reconstructed lines | **836/836** | **836/836** |
| Provisional cue-to-source-candidate assignments | 836 | 836 |
| 750-token investigator windows | 28 | 28 |
| Model fallback calls for known cues | 0 | 0 |
| Canonical graph writes | 0 | 0 |

**Caveat:** The PDF layout itself supplies line boundaries and speaker cues, and the provisional candidate index is generated from those same labels. This demonstrates correct *orchestration* of stronger input evidence, not greater Laya language-model accuracy. No canonical Story Atom identity was fetched or mutated.

### Ablation on actual flattened screenplay source: Laya dialogue/no-dialogue

Four configurations used **the same 25 known dialogue and 25 known non-dialogue source centers**, selected with consistent ground-truth labels at both widths. Each question instructed the model to classify the **TARGET** only, excluding the before/after context from evidence. **200 real Laya requests, 0 API errors.** AUC evaluates ordering rather than operational decisions.

| Width / overlap | AUC | Mean dialogue score | Mean action score | TP/FN at 0.50 | FP/TN at 0.50 | Balanced accuracy |
|---|---:|---:|---:|---:|---:|---:|
| 15 / 0 | 0.6496 | 0.3834 | 0.2873 | 9/16 | 3/22 | **0.62** |
| 15 / 10 | 0.7248 | 0.3436 | 0.2376 | 3/22 | 2/23 | **0.52** |
| 25 / 0 | 0.6976 | 0.4065 | 0.3011 | 7/18 | 3/22 | **0.58** |
| 25 / 10 | 0.6288 | 0.3546 | 0.2852 | 5/20 | 2/23 | **0.56** |

At threshold 0.70, every configuration missed **23–25 of 25** real dialogue samples.

- **Mixed result:** 15+10 improved ranking AUC by **0.0752** versus 15+0 but reduced balanced accuracy at 0.50 by **0.10**. Do not treat improved AUC as operational improvement.
- **Negative result:** 25+10 lowered AUC by **0.0688** compared with 25+0. Overlap may confuse which words belong to the target.
- **Current decision:** Keep **15 / 0** as default. Support alternative widths/overlap as optional benchmarks. Fifty examples is too small to pick a universally best tokenizer.
- **Critical weakness remains:** Untuned Laya cannot safely filter raw screenplay dialogue by a generic yes/no score. Uncertain evidence must remain available for the LLM.

### Ontology deltas raised by Figma, without schema migration

The 28-kind experiment covers L2–L6. The Figma references propose L1 Time/Space/Genre/Theme; L2 Story Time and Progression; L4 Information; L5 Narrator, Motif and Character Interior; L6 Camera and Narrative Voice. **Moved:** Progression L6→L2, Ambience L3→L6, Wardrobe L5→L6. Separating source Time from Story Time helps chronology, reveal and adaptation. Reconcile with Cloud canonical definitions and writers before any level migrations. A recognized category is not automatically a new stored node.

## Regression and risks

- `node --test tests/laya-*.test.js`: **29 passed / 0 failed** on the isolated branch after implementation.
- `npm test`: **129 total, 127 passed, 1 failed, 1 skipped**. The failure is the pre-existing `tests/mcp.test.js` assertion: `Story Atom prompt missing canonical level content: Narrative development`; an earlier clean-main run reproduced the same failure. The full suite is **not green**.

- New focused tests: immutable context overlap, 750-token windows, fresh graph revisions, trusted-cue joins/splits, unlinked and ambiguous speakers, taxonomy drift, and blocking out-of-range probabilities.
- The PDF layout recognizer is intentionally **format-specific** (positions must be verified before reuse); its extraction results do not generalize to arbitrary transcripts, Fountain, handwritten prose or PDF scans. Other source types need their own recognizer.
- The typed Laya adapter remains available for unresolved cases, but no live benchmark established a safe auto-join/auto-link threshold.
- The new incremental path is experimental and receives a graph reader by dependency injection; it has not been connected to the actual canonical Story Atom database.
- Production, SDK, local Electron repository, story canon and beats remain unchanged.

## Reproduction (private working directory; never commit source fixture or keys)

```bash
python scripts/laya-extract-layout.py /path/to/Julie_2_8.pdf --output /tmp/julie-layout.json --cue-x 266 --dialogue-x 180 --action-x 108
node scripts/laya-evaluate-layout.mjs --fixture /tmp/julie-layout.json --output /tmp/julie-width15.json --width 15
node scripts/laya-evaluate-layout.mjs --fixture /tmp/julie-layout.json --output /tmp/julie-width25.json --width 25
# Only when a private process-scoped BOUNDLESS_API_KEY is available:
node scripts/laya-context-ablation.mjs /tmp/julie-layout.json /tmp/laya-ablation.json
node --test tests/laya-*.test.js
npm test
```

Provider keys are loaded only into a process environment and never logged, copied into tracked files, or sent to the SDK. Private fixture JSON contains the source screenplay; commit only aggregate metrics.

## Next acceptance gates

1. **Across source formats:** Held-out untagged fiction, plaintext/Fountain and evolving conversation. Measure missed and spurious candidates for each L2–L6 kind, not characters alone.
2. **Source-local decisions:** When evidence is genuinely ambiguous, benchmark Laya `noul` / `choice` / `score` against hard positive/negative controls. Retain null and alternatives. Never conflate scores with calibrated certainty.
3. **Horizontal identity and state:** Compare Ben, Mr. Waters and distinct people across 100–250-token windows, fresh graph corrections, reversibility, alias and edge preservation.
4. **Real canonical graph:** Validate reader scope, single writer, revision conflicts, checkpoint retry/recovery and story-Time linkage before connecting the experimental pipeline or opening a promotion PR.
5. **Downstream efficiency:** Score graph coverage, correctness, agent correction time, prompt cost and time-to-usable notes, not raw number of tiny Laya calls.

**Conclusion:** The evidence-first approach is a verified improvement for this source's explicit layout. Generic Laya screening and merger probabilities remain unsafe. The proposed incremental, contextual and ontology changes are testable research surfaces, not production claims.
