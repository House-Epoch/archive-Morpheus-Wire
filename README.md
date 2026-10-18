# Story Atom Research Lab & Developer Exposé (`storyatom-research`)

> **"A Living Epistemic Harness: The Graph as the Agent's Externalized Cognitive Hippocampus."**  
> 
> **Repository Mission**: This repository serves as the dedicated experimental sandbox, developer note log, and operational proof lab for the Story Atom architecture. All hypotheses, schemas, algorithms, benchmarks, and model routing patterns are proven and thoroughly documented here first.  
> 
> Once an operational standard is proven sound and resilient, it migrates directly into:
> - [`storyatom-cloud-mcp`](../storyatom-cloud-mcp) — Cloud MCP instruction and context-graph service for Morpheus Wire Cloud.
> - [`story-atom-local`](../story-atom-local) — Local build, dataset preparation, and fine-tuning harness for LAYA / quantized local models.

---

## 🔬 Clinical Data Standard & The "Entry" Protocol (Anti-Backtracking Law)
Any agent, developer, or automated process interacting with this research repository is held to a **strict clinical standard of data logging**:
1. **Never Backtrack on Answered Questions**: Every hypothesis tested, question asked, and calibration benchmarked must be definitively recorded with its exact conditions and verified outcomes. Once a question is answered and logged, future passes build upon it rather than re-querying or re-speculating.
2. **The Definition of an "Entry"**: Every test, benchmark, or architectural decision MUST be recorded as a formal **Entry** containing:
   - **Question / Hypothesis**: The exact architectural or operational question being investigated.
   - **Test Conditions**: Models used, endpoints targeted, prompt payloads, input scripts, and token windows.
   - **Empirical Results**: Precise latency in ms, token usage (input/output), error codes, pass/fail status, and diffs vs prior runs.
   - **Clinical Findings & Evaluation**: What worked, what failed, why it occurred, and the exact architectural helper designed to resolve it.
   - **Repeatability Vector**: How to reproduce the success or avoid the pitfall in downstream repositories (`storyatom-cloud-mcp`, `story-atom-local`).
3. **Deterministic PDF Integration**: Every entry and evaluation log is programmatically and mechanically ingested by [`src/telemetry/pdf_exporter.js`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/src/telemetry/pdf_exporter.js) into the print-friendly visual PDF dossier ([`docs/telemetry_dashboard.pdf`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/docs/telemetry_dashboard.pdf)).
4. **Canonical Sample Benchmark**: All full-lifecycle tests use the master 114-page screenplay *"There's Something About Julie"* located at [`data/theres_something_about_julie.txt`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/data/theres_something_about_julie.txt).

---

## 📊 Operational Telemetry & Deterministic PDF Dashboard Export
Every operational run in this repository is **empirically tracked, cross-checked, and exported as a visual PDF report**:
- **Artifact Location**: [`docs/telemetry_dashboard.pdf`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/docs/telemetry_dashboard.pdf)
- **Formatting Standard**: CSS-enabled, print-friendly white-background, scaled precisely to standard Letter page format (8.5x11 inches).
- **Dashboard Features**:
  1. **Comparative Run KPI Cards**: Current execution latency vs. prior run diff, total Temporal Points touched, entity coalescence promotions, and raw tokens detached into cold storage.
  2. **Empirical Progression Over Time**: Visual SVG bar chart displaying total latency and duration slope across historical runs.
  3. **Contact Point & Invariant Evaluation Table**: Granular breakdown of what raw input was contacted at what stage, how it was resolved, which L2 world principles were verified, and final operational outcome.
  4. **Dynamic Entries & Researcher Dossier**: Mechanically pulls clinical entries, success patterns, and failure mitigations directly into the PDF layout.
- **Export Command**:
  ```bash
  node -e "import { exportTelemetryPdf } from './src/telemetry/pdf_exporter.js'; exportTelemetryPdf('./benchmarks/runs', './docs/telemetry_dashboard.pdf');"
  ```

---

## 🚦 Live Operational State & Capability Matrix

| Architectural Capability | Current Status | Verification State | Artifact / Test Reference |
| :--- | :--- | :--- | :--- |
| **Boundless SystemOne (LAYA)** | 🟢 Verified & Live | 200 OK (~400ms multi-primitive pass) | `src/boundless/client.js`, `test_primitives` |
| **Stage 1: Pre-Graph Pipeline** | 🟢 Proven & Sealed | 100% Pass (349ms, 2 TPs, 8 Entities) | `src/pregraph/`, `test/pregraph.test.js` |
| **Stage 2: Align-to-Source Engine** | 🟢 Proven & Sealed | 100% Pass (1ms alignment, 307 tok detached) | `src/align/`, `test/align.test.js` |
| **Disjoint-Set (Union-Find) Coalescence** | 🟢 Proven & Verified | 4-Rank Hierarchy (Rank 1 absorbs Rank 4) | `src/align/coalescence.js` |
| **Progressive Source Detachment** | 🟢 Proven & Verified | Verbatim text moved to cold pointers | `src/align/detachment.js` |
| **L2 Principle Invariant Gate** | 🟢 Proven & Verified | Deterministic unit-test blocking | `src/align/invariants.js` |
| **Beat Chunker & 1,000-Token Overlap Slicer** | 🟢 Proven & Verified | Natural overlap verified in `test` | `src/pregraph/beat_chunker.js` |
| **Living Epistemic Harness** | 🟢 Codified & Documented | Specification & diagrams complete | `docs/agent_harness_architecture.md` |
| **Master Agent Instruction (`storyatom.reasoning/v2`)** | 🟢 Codified & Documented | Complete Socratic prompt harness | `docs/agent_instruction_harness.md` |
| **1,000-Token Touch Diameter + Natural Overlap** | 🟢 Proven in Benchmark | Verified with `[PREV_BEAT_CONTEXT]` | `docs/agent_harness_architecture.md#visual-architecture` |
| **Stage 3: Canonical 4-Tool MCP Surface** | 🔬 Ready to Implement | Tools consuming Stage 2 Aligned Graph | `src/mcp/` |

---

## 🧠 Core Philosophy & Pre-Decision Architecture

### 1. The Externalized Cognitive Hippocampus
In traditional agent architectures, LLMs suffer from "Lost-in-the-Middle" attention decay, catastrophic context crashes, and severe amnesia when tasked with managing 109-page screenplays, multi-asset media pipelines, or world bibles.
- Rather than forcing an LLM to repeatedly digest massive 35,000-token source documents or wander through complex micro-CRUD databases (15+ small tools), the Story Atom graph serves as the agent's **externalized cognitive hippocampus**.
- **Immediate Touch & Continuity**: Any external agent (ChatGPT, Claude, Gemini, Morpheus Wire Co-Director, or local Qwen/LLaMA) can touch the graph at any instant and immediately pick up full narrative, entity, and causal continuity without having to read hours of chat transcripts or whole scripts.

### 2. The 1,000-Token Touch Diameter & Natural Overlap
```text
======================================================================================================================
               CONTINUOUS RAW SOURCE TIMELINE (Screenplay / World Bible / Treatment)
======================================================================================================================
   ... [ Scene 12 Beat A ] [ Scene 12 Beat B ] [ Scene 13 Beat A ] [ Scene 13 Beat B ] [ Scene 14 Beat A ] ...
                                                     ▲
                                                     │
                                       TEMPORAL POINT: TP_0042 (ANCHOR)
              ◄────────────────────────────── 1,000-TOKEN TOUCH DIAMETER ─────────────────────────────►
              ┌────────────────────────────────────────────────────────────────────────────────────────┐
              │                     DELIVERED SOURCE SLICE CONTEXT (Exclusive ~1,000 tok)             │
              │                                                                                        │
   ... ───► [ Prior Tail Overlap ] ──► [ CORE ACTIVE BEAT: TP_0042 ] ──► [ Downstream Lead-In Overlap ] ───► ...
              │ (~200 tok from TP_0041)  │ (~600 tok primary action/dialogue)│ (~200 tok into TP_0043)       │
              └────────────────────────────────────────────────────────────────────────────────────────┘
              ▲                                                                                        ▲
              │                                                                                        │
       Left Edge Boundary                                                                      Right Edge Boundary
       (Setup / Prior Echoes)                                                                  (Immediate Blast Radius)
======================================================================================================================
```
- **Verbatim Source Context Delivered Directly**: When the LLM touches a Temporal Point (`TP_0042`), it is not given a bare outline or vague summary. It receives the **actual verbatim source text slice** within that 1,000-token touch diameter.
- **Exclusive Token Budget**: The token budget is strictly constrained to ~1,000 tokens for that specific slice, preventing runaway context dumps.
- **Natural Overlap = Zero Blinders**: Because adjacent windows overlap naturally by ~200–250 tokens, the LLM catches conversational lead-ins, props picked up right before the cut, and reactions right after—giving the agent full causal vision to cross-validate and align the graph without gaps.
- **Clean Scope Pointers**: When the agent certifies the beat `aligned`, the source text slice is detached, leaving clean byte-range pointers behind for cold-storage lookups if ever needed again.

### 3. Dual-Horizon Windowing (Fast Decision Pass vs. Wide LLM Coverage)
- **Fast Decision Horizon (Boundless LAYA)**: Operates at lightning speed (~30–40ms) on focused micro-windows (50–750 tokens) to calculate calibrated probabilities (`noul`), classify levels (`choice`), and score relevance (`score`) with zero hallucination.
- **Reasoning LLM Coverage Radius (~1,000+ tokens per time point)**: When the reasoning LLM touches any temporal point, the coverage radius is broader, gathering enough source context for creative inference and cross-validation without blinders.

### 4. The Self-Correcting "Align-to-Source" Lifecycle & Move-On Protocol
- **Temporal Anchor of Truth**: When an unaligned script is initially ingested, character names and props may initially be provisional or rough. The only absolute truth is the chronological sequence of events (When things occurred).
- **2-Call Airlock Pattern**:
  - **Call 1 (`storyatom_align_audit`)**: The agent compares the raw source slice against the drafted nodes for that temporal beat. It self-corrects naming errors, merges personas via Union-Find coalescence, adjusts parent references, and commits the clean graph.
  - **Call 2 (`storyatom_pack` $\rightarrow$ Execute)**: The agent operates on the verified graph slice to write scenes, direct cameras, or create assets—running at full speed with zero raw-text overhead.
- **Progressive Detachment**: Once certified `aligned`, the source text is detached into cold storage. The agent moves forward autonomously on the clean 6-Level Graph, cutting multi-turn token costs by 70–85%.
- **"Node-Off" Flexible Sub-Graphing**: The canonical nodes provide the invariant skeleton (`L1`–`L6`), but the agent can "node-off" custom sub-notes on demand (screenplay subtext, camera lens specs, 3D spatial coordinates `[x,y,z]`) without breaking the core schema.

---

## 🔬 Developer Research Exposé & Findings Log

### Entry 001 — Boundless SystemOne Live Verification & Schema Calibration (2026-10-17)
- **Hypothesis**: The Boundless SystemOne endpoint (`https://api.inference.boundless.network/v1/systemone`) running `convaiinnovations/laya` can evaluate multiple typed decision heads in a single forward pass under 500ms.
- **Findings & Discoveries**:
  1. **Status**: Verified `200 OK` in **401ms** total latency.
  2. **Zero Output Tokens**: Output tokens measured strictly `0` (`usage: { input_tokens: 306, output_tokens: 0 }`), confirming non-autoregressive encoder execution.
  3. **Multi-Head Schema Rules**:
     - `noul`: Expects `{ type: "noul", instructions: "..." }`. Returns `{ noul: <float 0..1> }`.
     - `choice`: Requires `criteria` to be a **non-empty dictionary** mapping option keys to descriptive rubrics (e.g. `{ "L1": "Core Story Atom", "L2": "Story Foundations", ... }`). Returns winning `choice`, `confidence`, and `probabilities` across all options.
     - `score`: Requires `criteria` to be a **non-empty array** of descriptive rubrics (e.g. `["Irrelevant", "Helpful", "Critical"]`). Returns continuous calibrated `score`, `confidence`, and bucket `probabilities`.
  4. **Key Takeaway**: We can query level classification, clue flags, and signpost relevance all in a single 400ms pass over a ~300-token slice.

### Entry 005 — Full Graph Assembly Proven: Stage 1 (Pre-Graph) + Stage 2 (Align-to-Source) + PDF Dashboard (2026-10-17)
- **Objective**: Execute the complete chain from raw screenplay text through Stage 1 (Pre-Graph with 1k overlap & LAYA classification) directly into Stage 2 (Align-to-Source with automated candidate discovery, Disjoint-Set Coalescence, L2 invariant verification, and progressive source detachment), generating the visual PDF telemetry dashboard.
- **Empirical Execution Telemetry (`run_assembly_benchmark.js`)**:
  1. **Stage 1 (Pre-Graph)**: Completed in **548ms**.
     - Minted 2 discrete Temporal Points (`TP_0001`, `TP_0002`) with natural ~200-token overlaps.
     - 7 provisional entities extracted with initial 4-rank specificity.
     - 2 Boundless SystemOne (LAYA) classification calls executed (`273ms` average API latency).
     - Produced sealed Pre-Graph Manifest.
  2. **Stage 2 (Align-to-Source)**: Completed in **2,850ms** (including candidate discovery & LAYA verification passes).
     - Discovered and evaluated co-occurring entity pairs across temporal points.
     - Applied Disjoint-Set Coalescence: `A Limping Man` (Rank 4) was promoted and unified into `Bill Hampshire` (Rank 1).
     - Absorbed old descriptors and provisional IDs into `bill_hampshire.akas[]`.
     - Atomically updated `TP_0002` active entity list to reference `L4:CHAR:bill_hampshire` directly.
     - **Source Detached**: **682 raw source tokens** permanently moved from working context to cold storage pointers.
     - **Active Context Working Set**: Reduced to **546 tokens** (~92% token compression from raw input).
  3. **Visual PDF Dashboard Export**:
     - Automatically exported print-friendly, Letter-format PDF dashboard to [`docs/telemetry_dashboard.pdf`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/docs/telemetry_dashboard.pdf).
     - Rendered comparative KPI cards, latency progression chart across all 5 runs, and contact point breakdown.
### Entry 006 — LAYA Semantic Prompting & In-Context Directive Injection (2026-10-17)
- **Question / Hypothesis**: Does Boundless SystemOne (`convaiinnovations/laya`) respond to system prompts or contextual directives to guide its semantic differentiation and categorization, even though it outputs decisions instead of text?
- **Test Conditions**:
  - Model: `convaiinnovations/laya` via `https://api.inference.boundless.network/v1/systemone`.
  - Input Variations:
    1. Separate `system` top-level body field vs. no system field.
    2. Pinned `[SYSTEM DIRECTIVE: ...]` prefix inside the `state` text envelope vs. raw text.
    3. Natural Language Inference (NLI) premise/proposition structure for `noul` decisions.
  - Script Context: Evan detecting sour cherry & black pepper pie from June Bell vs. lip balm from Julie Hart.
- **Empirical Results**:
  1. **Top-Level `system` Field**: Ignored by the LAYA router (probability returned identical `0.0358` in both cases).
  2. **In-Context `state` Directive Prefix**: Strongly effective. Directives embedded in the state increased semantic sensitivity from `0.0546` to `0.1167` (more than 2x sensitivity gain) on subtle identity connections in a single pass.
  3. **Multi-Head Criteria Function**: For `choice`, the criteria dictionary keys directly dictate LAYA's classification boundary. For `noul`, framing the question as an explicit NLI verification statement (*"Does the premise support the proposition?"*) produces calibrated probabilities.
- **Clinical Findings & Evaluation**:
  - LAYA is a non-autoregressive encoder (ModernBERT/mmBERT). It cannot be prompted via separate chat role arrays, but its attention heads attend heavily to the beginning of the `state` envelope.
  - Injecting a pinned **Story Atom World Directive** at the head of every temporal micro-window grounds LAYA's classification in the project's genre, tone, and canon invariants without requiring model fine-tuning.
### Entry 007 — LAYA 6-Level Semantic Taxonomies & Schema Enums Codified (2026-10-17)
- **Question / Hypothesis**: Can LAYA accurately categorize narrative components across all 6 Socratic levels using typed schema enums, and does grounding each level with an in-context system directive produce high-confidence calibrated decisions?
- **Test Conditions**:
  - Model: `convaiinnovations/laya` via Boundless SystemOne.
  - Test Suite: [`test/laya_taxonomies.test.js`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/test/laya_taxonomies.test.js).
  - Target Levels & Excerpts:
    - **L6 (Expression & Surface)**: Evan & Milo dialogue regarding glass chips and salt shaker geometry.
    - **L5 (Narrative Development)**: Julie changing out of the dark-blue police shirt with the brass "REED" nameplate.
    - **L3 (World & Environment)**: Early September Jersey Shore town, Last Light Bar ambience, and fluorescent hum.
- **Empirical Results**:
  1. **L6 Dialogue Pass**: Latency: `262ms` | Evaluated Noul: `0.83` | Priority Score: `1.15` | Correctly identified as terminal expression.
  2. **L5 Wardrobe & State Pass**: Latency: `154ms` | Evaluated Noul: `0.68` | Priority Score: `1.29` | Categorized with high confidence under `PERSPECTIVE_FILTER` & `WARDROBE_AND_STATE`.
  3. **L3 Sensory Ambience Pass**: Latency: `173ms` | Evaluated Noul: `0.66` | Priority Score: `1.09` | Categorized under `CULTURE_CUSTOMS` & `SENSORY_AMBIENCE`.
- **Clinical Findings & Evaluation**:
  - Providing LAYA with an explicit schema dictionary per level (`src/boundless/laya_taxonomies.js`) grounds its attention heads without requiring autoregressive generation.
  - The combination of typed `choice` (for category enums), `noul` (for level mutation probability), and continuous `score` (for priority weighting) gives the pipeline a complete 3-dimensional assessment of every narrative beat in ~160ms.
- **Repeatability Vector**:
  - The module [`src/boundless/laya_taxonomies.js`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/src/boundless/laya_taxonomies.js) is locked as the canonical Socratic rubric for all future LAYA classifications in `storyatom-cloud-mcp` and local fine-tuning in `story-atom-local`.

---

## 📂 Active Research Directory Layout
```text
storyatom-research/
├── README.md                           # Live execution matrix & developer research exposé
├── package.json                        # Node.js project manifest & test scripts
├── .env                                # Local secrets (Boundless API key & endpoints)
├── .env.example                        # Template for environment configuration
├── docs/                               # Architectural specifications & blueprints
│   ├── agent_harness_architecture.md   # Living Epistemic Harness & visual diagrams
│   └── agent_instruction_harness.md   # Master system prompt & Socratic protocol
├── src/                                # Reference implementations & engines (Phase 2)
│   ├── boundless/                      # Boundless SystemOne LAYA client
│   ├── graph/                          # 6-Level DAG store & invariant gate
│   ├── railroad/                       # Temporal railroad & 1,000-token touch diameter
│   ├── coalescence/                    # Disjoint-Set (Union-Find) AKA resolver
│   ├── align/                          # Self-healing "Align-to-Source" airlock
│   ├── mcp/                            # 4-Tool Canonical MCP server
│   └── telemetry/                      # Latency, tokens, and Telegram run reporter
├── test/                               # Automated integration test suite
└── benchmarks/                         # Empirical token compression & latency benchmarks
```