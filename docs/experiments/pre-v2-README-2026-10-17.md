# Historical README before authoritative v2

This snapshot is retained for experiment traceability. Its 15-word defaults and earlier Figma choices are superseded by the uploaded master v2 specification. Do not use it as the active v2 contract.

# Experimental Laya Temporal Ingest

> **2026-10-17 implementation & measured change ledger:** [Figma-informed Laya research](docs/experiments/laya-evidence-first-2026-10-17.md). Evidence-first cue joins and provisional speaker matching, optional 15/25-token context overlap, 750-token incremental investigators and taxonomy drift are now scaffolded and tested in this branch. **Not deployed or connected to canonical Story Atom writes.**
>
> **Full Julie screenplay:** 836/836 exact reconstructed lines from verified PDF geometry at both widths; 835/835 distinct neighboring lines protected by verified source boundaries, with no Laya calls for known cues. **200 live Laya ablation calls** showed poor raw dialogue filtering and mixed/negative overlap effects. See the ledger for failed variants and explicit limitations.
>
> **Regression:** 29/29 focused Laya tests passed. Full repository suite: 129 tests, 127 passed, 1 skipped, 1 failed; the `Narrative development` MCP prompt assertion also failed on main before these changes. **Do not claim full-suite green.**



> **Branch:** `experiment/laya-temporal-ingest` · **Status:** design / experimental only. No production integration is implied. Do not merge to main, sync into SDK, or deploy before verified tests.

## Goal and boundaries

Make **untuned Laya the fast first-pass recognition and reconciliation layer** for Story Atom, using the existing standing graph as reference. A connected host agent subsequently interprets, corrects, and enriches that graph. Story Atom MCP remains the sole canonical persistence and revision authority. This experiment does **not** modify the separately fine-tuned, packaged Electron model.

References: [Electron `laya-local-ingest`](https://github.com/House-Epoch/morpheuswire-local-electron/tree/laya-local-ingest) and [Story Atom `greenfield-laya-pipeline`](https://github.com/House-Epoch/storyatom-cloud-mcp/tree/greenfield-laya-pipeline). Electron's current adapter defaults to **50** tokens; this experiment deliberately specifies **15** as Nik's new requirement.

## System flow

```mermaid
flowchart TD
  A["Screenplay / conversation / correction"] --> B["Source ledger + deterministic tokenization"]
  B --> T["Immutable source exposure points: 15 tokens per point"]
  T --> S["Concurrent specialist observations at each point: L2-L6"]
  S --> O["Provisional typed facts + exact source evidence"]
  O --> H["Horizontal reconciliation ~every 1,000 tokens or incremental update"]
  G["Current standing Story Atom graph"] --> H
  H --> C["Evidence-backed coalescence and candidate graph operations"]
  C --> V["MCP schema, revision, scope and provenance validation"]
  V --> G
  G --> L["Host agent: fix exceptions, interpret, direct"]
  L --> V
  G --> D["Director Board / media consumers"]
```

**Time is a measurement, not a model decision.** The segmenter creates exposure points deterministically and **no LLM or Laya decision moves them**. Exposure order is not fictional chronology. Flashbacks retain exposure positions; in-world order can be represented separately. L1 Genre and Theme are contextual or span-level facts, not compulsory per-point classifications. The specialists identify L2 foundations, L3 world/events, L4 entities/narratives, L5 development/relations/states, and L6 dialogue/movement/expression from the **same 15-token slice**. Preserve a contextual lookback without changing the coordinate or claiming evidence outside its actual source span.

**Horizontal specialists** reconcile each category against the **latest standing graph** (including prior agent corrections), not merely the last thousand tokens. Coalesce persistent identities only with evidence. Preserve all original observations, child links, aliases, temporal edges, source spans, provenance and revision history. Separate dialogue lines and movements remain distinct occurrences, even with the same actor. Beats are derived spans of unchanged Time points, not replacements.

### Identity worked example

```text
T001  "Ben"           -> provisional identity A
T013  "Mr. Waters"    -> provisional identity B
T027  "Ben Waters"    -> evidence for A == B
horizontal specialist -> canonical Ben Waters; aliases Ben, Mr. Waters
T001, T013, T027 remain intact and retain their original references.
```

The preferred display name is evidenced **first name + last name** where available; name similarity is not sufficient to merge people. An ambiguity remains a candidate until evidence or agent correction resolves it. A mistaken merge must be reversible.

## Dialogue-only contextual reconstruction (proposals implemented; production wiring pending)

**Current priority, explicitly confirmed by creator:** **Dialogue only.** Do not spend experimental engineering or tests on scene grouping. The existing beat strategy remains unchanged; scene grouping was an informal possibility and is **out of scope**.

**Approved lifecycle:** `Utterance → Line → Dialogue`. These are distinct processing states, not three new canonical Vault node kinds.

```mermaid
flowchart TD
  S["Versioned screenplay / source text"] --> T["Immutable 15-token source-exposure Time points"]
  T --> U["Level 6 capture: utterance fragments, even if speaker unknown"]
  U --> W["Pass 1: reopen 250 source tokens around nearby speech points (configurable)"]
  W --> L["Reconstruct evidence-grounded continuous lines"]
  W --> R["Ambiguous fragments remain in review, never discarded"]
  L --> A["Pass 2: consult source context and latest standing graph"]
  A --> D["Attributed dialogue candidate, with evidence"]
  A --> X["Speaker unknown: keep provisional Line for agent correction"]
  D --> V["Story Atom writer validates canonical speaker and Time anchor"]
```

### Stage 1: Utterance, provisional capture

At **each 15-token exposure point**, L6 recognizes any language occurrence as a candidate: spoken, written, thought, reported, sung, etc., as supported by source. Persist **source ID and revision, exact source token/character ranges, immutable point IDs, extracted words, delivery clues and confidence** in a recoverable ingestion/review layer. A speaker is *not* compulsory at this stage. This stage does not author canonical L6 dialogue records.

### Stage 2: Line, dialogue-only reconstruction

Reopen **250 source tokens by default** (configurable up to 1,000) centered on the detected utterance fragments. The initial 500-token default exceeded Boundless Laya's default request budget when instructions were included, causing HTTP 422; a controlled test succeeded at 250 or when explicitly increasing the provider budget. Compare the candidate fragments against actual source wording and formatting, surrounding dialogue cues, Time-point adjacency, and explicit breaks. Decide whether fragments form **one continuous original utterance**, not whether they have identical words. Preserve a reconstructed Line with its **exact source words**, ordered fragment IDs, complete source extent, all source-exposure point IDs, possible delivery class and uncertainty. For example, fragments T1–T3 can form one line *when source evidence proves continuity*; a repetition at T28 remains a distinct occurrence. A larger context window is evidence for the grouping; its length alone does not authorize a merge. Never silently alter the text, collapse repeated speeches, or drop unjoined fragments.

### Stage 3: Dialogue, speaker attribution

For **each reconstructed Line**, make a separate source/context pass using the **current standing Story Atom graph**, character candidates, screenplay speaker labels, nearby movements and conversational turns. Propose the most supported canonical speaker with evidence and alternatives. If speaker identity is ambiguous or missing, retain the provisional Line for the connected LLM to repair. **No invented character or placeholder speaker is permitted.** Under the existing Cloud Level 6 contract, canonical Dialogue requires one validated `fields.speaker` reference and one valid story Time anchor. Preserve the Line's *multi-point source exposure extent* separately: those source Time coordinates are not automatically separate fictional story events.

### Implementation boundary and acceptance checks

- This specialization is **dialogue-only**. Other 28-category first-pass recognition continues unchanged; existing beat derivation remains authoritative. **No scene grouping implementation.**
- `src/core/laya/dialogue.js` currently proposes pairs of adjacent source fragments for review, **not** source-reviewed Line construction, reliable speaker attribution, or canonical graph writes.
- Acceptance: recover a continuous utterance spanning T1–T3 with exact punctuation, distinct utterance boundaries in the same 15-token point, and repeated words at T28 without merging them.
- Acceptance: preserve source revision, original fragments, points, offsets, confidence and source windows through both passes; never substitute the **250-token default review window** for the exact utterance extent.
- Acceptance: unknown or ambiguous speaker remains a reviewable Line, while an evidenced and version-validated character can produce a canonical dialogue candidate.
- Acceptance: rerunning after agent corrections checks the updated standing graph and does not mutate immutable exposure evidence. Verify mocked contract behavior separately from live Laya accuracy; do not imply runtime integration before tests.

**Status:** The fragment-continuity proposals, source-grounded Line reconstruction, and provisional graph-candidate attribution interfaces are implemented and locally unit-tested; an actual Laya-driven SRT transcript probe is documented below. The generic screenplay candidate extractor, production wiring, canonical Story Atom graph validation/writes, and representative unstructured screenplay accuracy remain unproven. No production changes.

## Live unseeded SRT transcript test (2026-10-16 Arizona; desktop, isolated branch)

**User-directed test:** A real 8-caption SRT excerpt supplied by the user in this conversation was passed to the hosted **`convaiinnovations/laya`** Boundless model. This was **not a synthetic source** and no utterance fragments, merge scores or speaker decisions were mocked or pre-seeded. The source consists of **129 whitespace-v1 source tokens, 9 immutable 15-token exposure points, and 24 raw nonblank SRT rows**: 8 genuine spoken-text rows plus 16 numbers/timestamps.

**Candidate proposal vs model extraction:** Code enumerated **every source row deterministically**, recording its exact character/token offsets without deciding whether it was speech. Laya then classified each source row with one `noul` question. For this explicitly tagged SRT (`assistant:` and `user:`), the source-local literal-speaker-tag question produced **8/8 true speech detections, 0 false positives, 0 misses**, using an **experimental 0.50 cutoff**. The wording was **critical**: a vague “is this a spoken utterance?” prompt performed poorly and misclassified timestamps; those failed attempts must not be masked by the final successful prompting. The model is a classifier, **not a free-form generator**; this does **not** prove discovery in unlabeled screenplay prose.

**Pass 1, source-aligned lines:** From Laya-selected rows, deterministic token-to-Time projection generated **12** fragment observations without manually supplying fragments. At four actual 15-token boundaries, Laya was asked whether paired fragments were continuous within the **exact source SRT caption**. Its four returned probabilities were **0.9401, 0.9148, 0.9489 and 0.9087**; **4/4 joins** yielded the expected **8 complete, exact-source Lines**, with original point IDs and text preserved. A generic 250-token source-window question had instead returned **0.28–0.38** on these same true joins. Source-local cue anchoring is necessary for the observed success.

**Pass 2, source-tag attribution:** Using the exact original SRT row and source-derived `assistant`/`user` options, Laya proposed the correct explicit speaker label on **8/8 Lines**, with **0 abstentions** using experimental selection rules. These are temporary **source label options**, *not* actual resolved Cloud Story Atom Character nodes. No canonical Time-anchor resolution or graph write was attempted.

**Execution:** **36 live Boundless requests**, about **7.3 seconds** for the final passing run as measured on the user's Windows desktop, with the API key read only into a local test process. No model answers were mocked, no secret was printed or committed, and no production service/database was changed. The earlier misframed live variants are recorded here as honest negative controls. The full pipeline probe used a **temporary, uncommitted harness** in the isolated desktop checkout; reproducing it elsewhere requires the source SRT and a credential. Do **not** claim there is a committed automated end-to-end live test.

**Independent local unit tests:** After changing the dialogue review default to **250 tokens** and correcting one stale test assumption that expected a remote cue to remain inside that window, Desktop Commander reported **22/22 focused Laya tests passed** on experimental commit `11dc392`. These unit tests employ injected/mocked decision heads; only the separate transcript run above used actual Laya inference.

**Limitations and next gates:** The strong outcome relies on explicit SRT speaker tags, source-local cue boundaries, and carefully specified yes/no questions. No guarantee exists for unlabeled or messy screenplay dialogue, overlapping voices, reported speech, missing labels, speaker identity aliasing, precision/recall outside this small excerpt, or canonical Story Atom writes. **The next honest proof** is to run an actual unlabeled, differently formatted story transcript/screenplay with a generic source-grounded candidate discovery strategy, evaluate every missed and spurious utterance, and verify safe abstentions. The connected LLM may resolve unresolved speakers later; high-risk guesses must never be committed automatically.

## Incremental inputs and ownership

Treat a script, conversation message, and later edit as typed source envelopes with source ID, revision, sequence and token spans. A conversation correction can *refer to* a story Time point but must not invent its own fictional-time coordinate. Process only new or changed evidence; do not rescan an unchanged screenplay or overwrite creator canon from a guess.

**Laya proposes; the host interprets; Story Atom validates and persists.** Laya can issue structured candidates such as `observe`, `link`, `alias`, `merge_candidate`, `state_occurrence` or `needs_review`. The MCP enforces source ownership, allowed node and edge types, idempotency keys, expected versions and stale-write rejection. Unresolved observations stay traceable in a review lane instead of silently disappearing or being treated as canon. The SDK displays progress and exceptions, without becoming a second source of truth.

The cloud experiment can call the standard Boundless Laya API using server-only `BOUNDLESS_API_KEY`. Do not place keys in git, logs or browser SDK. Model availability, free-tier pricing, limits and actual decision schemas require verification. If API access fails, mark the test blocked or use an **explicitly labeled mock**; do not claim mock accuracy as a Laya result. No new database, deployment, or paid service is required just to document the design.

## Full L2-L6 breadth test (2026-10-16 Arizona / 2026-10-17 UTC)

**Schema authority:** `docs/contracts/vault-skeleton.md` plus current `prompts/levels/2.md` through `6.md`. The taxonomy covers **28 classified kinds** in L2 (4), L3 (6), L4 (5), L5 (7), and L6 (6), not only characters. `src/core/laya/taxonomy.js` labels observations by appropriate **disposition**. In particular, L5 goals/conflicts/arcs are owner context rather than compulsory new notes; relationship is a proposed edge; perspective is point knowledge; L6 dialogue/movement are separately addressable occurrences. Unknown kinds remain review candidates rather than being silently discarded.

**Mock integration breadth:** `tests/laya-taxonomy.test.js` processes all **28 categories in one L2-L6 pass**, with a second dialogue occurrence and an unknown L3 observation retained, all at a stable 15-token source coordinate. The tests also reject Level-1 classification and retired pseudo-kinds like age, sublocation and mode as canonical L4 kinds. Desktop Commander `node --test tests/laya-*.test.js`: **11 passed / 0 failed** on isolated experimental checkout at `3f36971`. This is **schema coverage, not inference accuracy**.

**Real Boundless five-level probe:** One source excerpt of **exactly 15 whitespace tokens**: `Julie opens the bar door during rain, wearing a red coat, whispers 'Leave,' and runs.` All ten `noul` decisions ran in **one real API call** across L2 through L6, with **563 provider-reported input tokens**:

| Level | Candidate | Model probability |
|---|---|---:|
| L2 | Tone conveys urgency or apprehension (interpretive) | 0.6163 |
| L3 | Rain ambience (supported) | 0.8381 |
| L3 | Shapeshifter species explicitly established (unsupported) | 0.0070 |
| L4 | Julie identified (supported) | 0.9180 |
| L4 | Bar location explicitly present (supported) | 0.5889 |
| L4 | Hospital explicitly present (unsupported) | 0.0001 |
| L5 | Julie wears red coat (supported) | 0.9514 |
| L5 | Julie is sister of Ben (unsupported) | 0.0007 |
| L6 | Whispered dialogue `Leave` (supported) | 0.5732 |
| L6 | Julie runs (supported) | 0.9725 |

**Interpretation:** The single synthetic cross-level probe is encouraging but **not a calibrated quality benchmark**. The L2 interpretation, L4 location and L6 dialogue were less decisive than wardrobe/movement. Keep **all observations** and route ambiguous candidates to agent cleanup. This does not prove recognition of all 28 kinds, source-evidence precision, a production extractor, merge correctness or canonical persistence. Neither the live call nor the Node tests changed production or wrote Story Atom records.

## Identity reconciliation scaffold (2026-10-16 Arizona)

- Added `src/core/laya/identity.js` (`compareIdentityCandidates`): matches incoming identities against the standing graph and one another **within the same project, level and kind**. The results are scored comparisons with source-Time evidence, returned as review proposals; the module **never applies a merge**.
- Evaluates candidate pairs in bounded batches while **retaining every result regardless of score**. Existing canonical entities are not reconsidered against one another without fresh observations.
- Unit checks cover **Ben / Mr. Waters / Ben Waters**, unchanged canonical node IDs and evidence, all-zero candidate batches (28 comparisons preserved), and rejecting cross-project candidates.
- Verified on Desktop Commander, isolated branch checkout at commit `22964cb`: `node --test tests/laya-ingest.test.js` **8 passed, 0 failed**.
- **Not yet verified:** actual Laya same-identity inference, a calibrated merge threshold, evidence-based automatic canonicalization, historical edge repointing, temporal state handling, checkpointed persistence or a live Cloud graph round trip. Avoid mistaking **proposal generation** for identity resolution being operational.

## Recall-first evaluation and candidate batching (2026-10-16 Arizona)

**Live hosted discrimination probe (temporary test process only, synthetic fictional passage):**
- Passage mentions **Ben Waters**, **Julie** and **a bar**; it contains neither **Mara** nor **a hospital**.
- One real Boundless `convaiinnovations/laya` `POST /v1/systemone` with five `noul` decisions returned **Ben 0.8181, Julie 0.7907, bar 0.9156, Mara 0.0, hospital 0.0**.
- Provider reported **287 input tokens**; desktop-measured round trip **386 ms**. This demonstrates discrimination on **one synthetic example only**, not general accuracy, confidence calibration or throughput at screenplay scale.
- Follow-up alias-versus-distinct-identity probe was not completed; **identity merge correctness remains unverified**.

**Change to suit the creator's recall-first operating rule:** `src/core/laya/boundless.js` now divides arbitrary-length candidate lists into bounded batches (default eight questions per provider request), preserving original order and **every probability**. No candidate is thrown away on the basis of a probability; uncertain and false candidates remain available for subsequent graph and LLM reconciliation. The pipeline still returns proposals only, never authoritative graph writes.

**Verified locally using Desktop Commander:** after pulling experiment commit `dde5c903`, `node --test tests/laya-ingest.test.js` returned **6 passed / 0 failed**. The added test passes **18 candidates** through three batches **[8, 8, 2]** without loss, including a zero-probability candidate. Mock and real tests are clearly separated.

**Pending:** calibrate an actual held-out dataset, compare alias equivalence vs same-name different people, verify specialist state/graph feedback, source-grounded candidate generation, resilient network behavior, canonical preservation and durable writes. Do not infer that the untuned model is automatically reliable from this tiny discrimination test.

## Live Boundless connectivity smoke test (2026-10-16 Arizona / 2026-10-17 UTC)

- **Executed via Desktop Commander** on `DESKTOP-MKGHKEL`. Source credential found at `Dropbox/bots/CENTRAL_ACCESS_LIBRARY.env` under `BOUNDLESS_API_KEY`.
- The credential was loaded into **only the temporary PowerShell test process**; it was not displayed, copied into the repository, committed, or forwarded to the chat. The test process removed its environment variable afterward.
- Direct HTTPS `POST https://api.inference.boundless.network/v1/systemone` with `model: convaiinnovations/laya` and a single `noul` question **succeeded**. Model reply probability was `0.7067` and reported `usage.input_tokens: 50`.
- This is **real hosted inference**, but it is only a provider-credential/connectivity smoke test. The result is **not a calibration benchmark**; no screenplay ingestion, horizontal merging, Graph write, or service deployment was performed. Next test is invoking the committed `src/core/laya/boundless.js` adapter with representative candidate sets and measuring discrimination against negative controls.
- Existing experimental branch remains isolated; no production service or user file was modified by this API call.

## Local execution verification (Desktop Commander, 2026-10-16 Arizona / 2026-10-17 UTC)

Authorized Windows device: `DESKTOP-MKGHKEL`, Node `v26.7.0`, Git `2.52.0`. A **separate temporary clone** of `experiment/laya-temporal-ingest` at `2f5abe9` was used. No production project, device repository, database, or Railway setting was changed.

- `node --test tests/laya-ingest.test.js`: **5 passed, 0 failed**. Typed `noul` transport used a fake HTTP response, not a live Boundless request.
- `npm ci --ignore-scripts --no-audit --no-fund`: completed successfully.
- `npm test` (with PGlite / reference hash pretest): **105 tests, 103 passed, 1 failed, 1 skipped**. The sole failure was `tests/mcp.test.js` test `tool lists follow the orchestration bucket`, which reports `Story Atom prompt missing canonical level content: Narrative development`.
- Clean **`main` baseline** clone at `c36e12e`, same host: `npm run build` then `node --test tests/mcp.test.js` reproduced **the identical failure** (`tests/mcp.test.js:63`), establishing it predates the Laya branch.
- The branch was not deployed and no live Laya inference, canonical graph write, or full end-to-end test has run.

**Interpretation:** the new Laya scaffold's current five focused mock tests pass under real Node; the repository-wide suite is **not green**, but its known failing Story Atom prompt assertion also fails on `main`. Keep that separate from Laya implementation acceptance.

## Corrected candidate / decision boundary (2026-10-16)

The Electron implementation was confirmed directly in `House-Epoch/storyatom-cloud-mcp` `greenfield-laya-pipeline`, specifically `src/adapters/layaHttpAdapter.ts` and `src/engine/levelSpecialistCrosshatch.ts`: **Laya is a typed decision/scoring model, not a text extractor.** A separate recognizer supplies candidate nodes/names, and Laya evaluates them using `noul`, `choice` and `score` questions. The horizontal pass reconciles candidates and repairs graph pointers. This is **existing reference behavior**, not a novel discovery in this Cloud experiment.

Changes now committed on this branch:
- `src/core/laya/boundless.js`: pinned server-only Boundless `POST /v1/systemone` client, named typed questions (`model`, `state`, `questions`), and an adapter that scores pre-extracted candidate labels with `noul` probabilities. No text generation or autonomous graph writes.
- `src/core/laya/pipeline.js`: `extractCandidates` is a separate injected recognizer; `scoreCandidates` is the injected Laya decision head; `reconcile` returns uncommitted graph proposals. A probability is recorded as unreviewed evidence, not treated as a calibrated truth.
- `tests/laya-ingest.test.js`: mock HTTP/test cases for typed questions, immutable exposure coordinates, extraction/scoring separation, and rejection of invalid scores.
- Isolated V8 execution of five behavioral checks **passed with deterministic-hash and AbortSignal stubs**; these are *not* a complete Node `npm test` pass or a real Boundless inference test.

**Still missing:** real candidate recognizer, live provider-key invocation, true tokenization parity, input-budget management and decision calibration, level-specific horizontal comparison heads, revised standing-graph snapshots between checkpoints, durable ingestion/persistence/recovery and Cloud graph writer integration. Existing experimental code is **not production-ready**. The standard untuned checkpoint must be benchmarked against held-out extraction decisions before its probabilities can be relied upon for automatic merges. The uploaded Railway credential remains server-side and is not consumed by this branch until a separate test deployment or permitted execution path is configured.

## Scaffold status (2026-10-16)

**Committed on this branch, not deployed:**
- `src/core/laya/clock.js`: deterministic whitespace-v1 exposure coordinates (15 tokens/point), source-revision-bound IDs and approximately 1,000-token reconciliation windows.
- `src/core/laya/contracts.js`: typed L2–L6 observation and candidate-operation validation.
- `src/core/laya/pipeline.js`: API-agnostic parallel specialist interfaces and a horizontal reconciliation interface; returns **proposals only**.
- `tests/laya-ingest.test.js`: mock-only coverage of point boundaries, repeatability, windows and immutability.

**Not implemented:** actual Laya API adapter, full six-level category schemas, tokenization parity with Laya's tokenizer, graph snapshot refresh between reconciliation windows, production-approved write adapter, persistent checkpoints, merge rollback, real-inference quality or end-to-end tests. **No tests have been executed in this change set yet.** The simple scaffold intentionally does not claim the full README contracts are satisfied. The currently injected standingGraph snapshot stays fixed within one `planIngestion` call; refreshing it after validated reconciliations is future work. No API key needed until provider testing.

## Experimental milestones and acceptance tests

1. **Deterministic clock:** Every source token belongs to exactly one ordered 15-token point; final partial slice is retained. Tokenizer identity, source revision and offsets are recorded. Repeat runs produce identical coordinate IDs; a source change never silently reindexes existing evidence.
2. **Vertical L2-L6 decisions:** Each specialist sees the same point; output is schema-constrained, span-attested and linked to that point. Empty/uncertain results are valid.
3. **Horizontal reconciliation:** Test Ben / Mr. Waters / Ben Waters, distinct similar-name people, and wrong-merge rollback. All aliases, child edges and historical time links survive.
4. **Occurrence preservation:** Dialogue, movement and wardrobe conditions remain anchored to actual source points. Repeated speakers never cause distinct utterances to coalesce.
5. **Standing-graph feedback:** An agent correction to canon changes later candidate matching without rewriting earlier evidence. Incremental conversation or correction ingest touches only affected nodes and dependent outputs.
6. **Persistence and recovery:** Revision conflicts, retries, duplicate batches, interruptions and resumed checkpoints cannot corrupt canonical graph state. Verify output compatibility with Cloud's six-level graph and its Time/Character queries.
7. **Compare performance and accuracy:** Run the same held-out Julie excerpts through current Cloud flow, Electron Laya reference and the experiment. Report measured latency, calls/tokens, precision/recall, unresolved candidates, cross-window identity accuracy and actual agent cleanup time. Distinguish local mocks from real Boundless inference.

**Promotion gate:** tests must establish correct source coverage and graph invariants, not just quick ingestion. Commit code on this experiment branch only; review before a PR, SQL migration, SDK sync or production deployment.

---

# Existing Cloud MCP baseline documentation

# morpheus-cloud-mcp

> **Cloud execution conversion branch:** backend-only provider dispatch and recovery substrate is under verification.
> See [cloud execution contracts](docs/contracts/cloud-execution.md) for implemented behavior and required release gates.
> `PROVIDER_DISPATCH_ENABLED` defaults to false. Pre-authorized budgets, async ingestion and end-to-end operational parity are not yet complete.
> Do not sync changes into or deploy the SDK repository from this branch.

The general Morpheus Wire MCP service. Any MCP host can connect to it with one link,
`https://morpheus-cloud-mcp-production.up.railway.app/mcp`. It mirrors the desktop app's project, Story Atom graph,
media and document actions against the shared Supabase project without depending on the desktop app.

The inline `ui://` workspace for ChatGPT and Claude is served by its sibling service, **morpheus-cloud-sdk**
(`House-Epoch/morpheuswire-cloud-sdk`). Both run the same core, which lives here in `src/core` and is copied there by
`scripts/sync-core.mjs`.

## How a request is handled

1. **OAuth 2.1.** `/.well-known/oauth-protected-resource` and `/.well-known/oauth-authorization-server` advertise the
   endpoints. Registration, authorize, token and revoke answer at `/oauth/*` and at the root (`/register`,
   `/authorize`, `/token`, `/revoke`). PKCE S256 is required. Sign-in and consent happen on the homepage
   (`HOMEPAGE_ORIGIN/#/connectors?request=…`).
2. **Early exit.** The homepage asks `/oauth/requests/:id` with the person's session. When that person already
   approved the same client for the same access, the response says `prior_approval: true` and the homepage approves
   at once, so nobody sees consent twice. Re-approval reuses the existing connection instead of adding another.
3. **Capability router** (`src/core/router.js`). Each `/mcp` request needs a bearer token. The router reads the
   `?client=` hint, the `initialize` clientInfo (remembered per connection, since transport is stateless), the OAuth
   client name and the User-Agent. It then sets four buckets:
   - `surface`: `inline_app` (only on the sdk service), `chat_exposed` or `compact_receipt`
   - `orchestrate`: `autonomous_loop` (atomic tools plus `verify_workspace`) or `server_batched` (the `run_*` macros)
   - `media_drive`: `stream_and_sync` or `reference_only`
   - `reasoning`: `read_write` or `read_only`, from the connection's scopes; the SQL gateway enforces ownership
4. **Surfaces** (`src/core/surfaces.js`).
   - `inline_app`: a one-line `content`, a `structuredContent` digest for the model (`morpheus.llm_digest/v1`: every
     id it can act on, about 1,500 tokens) and the full payload in `_meta['mw/payload']`. Hosts pass `_meta` to the app
     and not to the model. Signed preview URLs travel only in `_meta`.
   - `chat_exposed`: Markdown tables, an inline SVG graph and an `<mcp_display_directive>` in `content`, plus
     `_meta.returnDisplay`.
   - `compact_receipt`: one JSON receipt with the batched steps and a link back to the homepage.

Eight skills live in `skills/<name>/SKILL.md`: `morpheus_story_atom`, `morpheus_moodboard`, `morpheus_reference_plates`, `morpheus_director_boards`, `morpheus_video`, `morpheus_audio_and_assembly`, `morpheus_provider_execution` and `morpheus_workflow_orchestrator`. Each is the exact operating procedure for its stage: tool calls in order, argument shapes, inspection checks and recovery. They reach hosts two ways with the same text: `prompts/list` and `prompts/get`, and the read-only `get_skill` tool, which lets the model load a skill itself (ChatGPT and most chat hosts have no prompt picker). Story Atom is its procedure followed by the six canonical level prompts in `prompts/levels/1.md` through `6.md`; the agent records sequential validated level passes without a per-level approval, then obtains one approval at the story-to-media transition. Media planning tools prepare provider requests; they do not claim an image or clip was generated or persisted. Provider submissions still require the exact job approval through the confirmed browser-session flow.

Media routes (`src/core/execution/plates.js` `ROUTES`, mirrored in the `morpheus_provider_execution` route table and checked by `tests/skills.test.js`) name Higgsfield MCP catalog model ids and sizes. Every plan returns `prepare.arguments` (`{ params: { model, ... } }`, prompt at `params.prompt`) and `prepare.medias` (input order and provider roles). Hosts pass `prepare.medias` as `inputs` and the plan's `association` to `prepare_provider_job`: at dispatch the service carries each input to the person's Higgsfield account (reusing the Higgsfield job that made it, or importing a five-minute signed URL), and `collect_provider_job` polls the provider read-only, verifies and stores each result in the private bucket and links it (docs/contracts/cloud-execution.md). Paid media is approved in four generation waves (references, cover, frames, output): `estimate_wave` counts and prices a wave's items from the graph, `request_wave_approval` freezes it and returns the homepage approval page (`#/approve?wave=…`), and jobs prepared with its `wave_id` and the plan's `prepare.item_key` are admitted against its ceiling (`read_wave`). Jobs outside a wave keep the per-job approval. Video renders at 480p standard bitrate: Higgsfield video models default to 720p, so the routes name 480p and `prepare_provider_job` adds it when missing and refuses a higher resolution or high bitrate unless `allow_above_480p` records that the person asked.

## Hosts

| Host    | Service | Surface         | Orchestration   |
| ------- | ------- | --------------- | --------------- |
| ChatGPT | sdk     | inline_app      | autonomous_loop |
| Claude  | sdk     | inline_app      | autonomous_loop |
| Gemini  | mcp     | chat_exposed    | autonomous_loop |
| Grok    | mcp     | chat_exposed    | server_batched  |
| Kimi    | mcp     | chat_exposed    | server_batched  |
| Grokbot | mcp     | compact_receipt | server_batched  |

`GET /connection-catalog` lists these hosts with a per-host link (`…/mcp?client=<id>`) for the homepage.

## Tools

- **reasoning:** projects, documents and the graph:
  - project and document tools: `list_projects`, `create_project`, `open_project`, `open_workspace`,
    `list_documents`, `read_document`, `write_document`
  - graph tools: `read_graph`, `query_graph`, `save_graph`
  - Story Atom mirrors of the desktop actions: `get_project_context`, `graph_node`, `update_story_node`,
    `generate_story_bible`, `questionnaire`
  - scoped story reads: `get_story_node`, `get_chr_window_graph` (the 10-CHR window)
  - guided stages: `get_project_state` (resume), `complete_stage`, `reopen_stage`, `set_cut`
  - `verify_workspace`
  - pinned desktop doctrine and plans: `get_workflow_contract`, `get_stage_doctrine`, `list_workflow_instructions`,
    `read_workflow_instruction`, `create_workflow_plan`, `read_workflow_plan`
- **media_drive:** `list_media`, `get_media_delivery`, `link_node_media` (links an asset to nodes with a role),
  `list_node_media`, `unlink_node_media`. The inline app also gets `reserve_media_upload`, `finalize_media_upload`,
  `select_media` and `refresh_media_preview`; every other surface is refused them.
- **macros:** `run_graph_batch` (one transaction, every host), and for `server_batched` hosts `run_workspace_snapshot`,
  `run_link_media` and `run_story_bible`.

The data contracts are in [docs/contracts/](docs/contracts/README.md). Story nodes are identified by
`(project_id, cid, scope)` and carry `version`, `revision_id`, `is_stale` and `locked`; writes take `expected_version`
and fail with `REVISION_CONFLICT` when it is behind. Media meets nodes only through associations with a role. The
graph document (`graph/project_graph.json`, `storyatom.graph/v1.5`) is now an export of the tables; its
`fields.media_id` is read-only, derived from the node's primary thumbnail.

The cloud service does not run the Story Atom wave engine, local models or paid media generation. Hosts author the
graph with the tools above, using the pinned doctrine.

## Media providers (Higgsfield, Runway)

Morpheus Wire connects to each provider's MCP server as an OAuth client (`src/core/providers.js`): standard discovery
(protected-resource metadata → first authorization server), dynamic client registration, PKCE S256 and the `resource`
parameter. The homepage drives it with the person's session:

- `POST /providers/:id/start` → the provider's authorize URL
- `GET /providers/:id/callback` (the provider redirects here) → `#/connectors?tab=media&provider=…&status=…`
- `GET /providers/:id/check` → signs in to the provider's MCP server with the stored token and lists its tools
- `GET /providers/connections`, `POST /providers/:id/disconnect`

Tokens and PKCE verifiers are sealed with AES-256-GCM (`PROVIDER_TOKEN_KEY`, 32 bytes base64, the same on both
services) before they reach Supabase (`mwcp_provider_*`, service role only), and refresh a minute before expiry.
Agents see connections through `list_media_providers`. The execution branch adds schema-checked provider calls behind a default-off gate and an exact-request approval fallback.
The agreed pre-authorized budgets and durable async ingestion remain release blockers; see the execution contract.

## Data

Supabase project `morpheus-wire` (`kvxxkubbdhexasypmvil`). The migrations in `migrations/` carry the version numbers
they were applied with. Every project, graph and media call goes through `mwcp_gateway`, which checks the token hash,
scope and resource and scopes rows by `owner_user_id`. Row-level security is on for every table.

Since v0.6 the story lives in `mwcp_story_nodes` (with immutable history in `mwcp_story_node_versions`) and
`mwcp_story_edges` (authored and derived); media links in `mwcp_node_media`; stage state in `mwcp_stage_state`.
`mwcp_graph_nodes` and `mwcp_graph_edges` were read once by the v0.6 backfill and dropped in v0.10.

Media lives in the private `mwcp-media` bucket and is reachable only through five-minute signed URLs.

## Configuration

See `.env.example`.

- `PUBLIC_ORIGIN`: this service's origin. `PLUGIN_ORIGIN` is still read.
- `SDK_ORIGIN`: the sdk service, used for catalog links.
- `HOMEPAGE_ORIGIN` and `HOMEPAGE_ALLOWED_ORIGINS_JSON`: where consent happens and which browsers may call the
  consent API.
- `SUPABASE_URL` and `SUPABASE_SECRET_KEY`
- `TERMS_VERSION`: consent requires the current beta terms.
- `OAUTH_REDIRECT_URIS_JSON`: extra callbacks.
- `OPENAI_APPS_CHALLENGE`: OpenAI's domain-verification token for a ChatGPT plugin submission, served as plain text at
  `/.well-known/openai-apps-challenge` (404 when unset).

## Commands

```bash
npm ci
npm test
npm start
node scripts/sync-core.mjs ../morpheuswire-cloud-sdk
```

`npm test` builds `build-data/` from the hash-checked `reference/` first. Tests run the real SQL in PGlite.
`sync-core` needs the shared files committed first.

Railway service `morpheus-cloud-mcp` (project `morpheuse-wire`, production) deploys `main`.
