# Story Atom Research Lab & Developer Exposé (`storyatom-research`)

> **"A Living Epistemic Harness: The Graph as the Agent's Externalized Cognitive Hippocampus."**  
> 
> **Repository Mission**: This repository serves as the dedicated experimental sandbox, developer note log, and operational proof lab for the Story Atom architecture. All hypotheses, schemas, algorithms, benchmarks, and model routing patterns are proven and thoroughly documented here first.  
> 
> Once an operational standard is proven sound and resilient, it migrates directly into:
> - [`storyatom-cloud-mcp`](../storyatom-cloud-mcp) — Cloud MCP instruction and context-graph service for Morpheus Wire Cloud.
> - [`story-atom-local`](../story-atom-local) — Local build, dataset preparation, and fine-tuning harness for LAYA / quantized local models.

---

## 📊 Operational Telemetry & Deterministic PDF Dashboard Export
Every operational run in this repository is **empirically tracked, cross-checked, and exported as a visual PDF report**:
- **Artifact Location**: [`docs/telemetry_dashboard.pdf`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/docs/telemetry_dashboard.pdf)
- **Formatting Standard**: CSS-enabled, print-friendly white-background, scaled precisely to standard Letter page format (8.5x11 inches).
- **Dashboard Features**:
  1. **Comparative Run KPI Cards**: Current execution latency vs. prior run diff, total Temporal Points touched, entity coalescence promotions, and raw tokens detached into cold storage.
  2. **Empirical Progression Over Time**: Visual SVG bar chart displaying total latency and duration slope across historical runs.
  3. **Contact Point & Invariant Evaluation Table**: Granular breakdown of what raw input was contacted at what stage, how it was resolved, which L2 world principles were verified, and final operational outcome.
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

### Entry 004 — Stage 2 Proven: Disjoint-Set Coalescence & Progressive Source Detachment (2026-10-17)
- **Hypothesis**: Stage 2 can consume the sealed Stage 1 Pre-Graph Manifest, resolve provisional personas using Union-Find coalescence, block L2 principle violations, rewrite historical temporal pointers atomically, and detach source text into cold storage in under 50ms.
- **Empirical Results (`test/align.test.js`)**:
  1. **Run Status**: `PASSED` (Exit Code 0 across both Stage 1 and Stage 2 test suites).
  2. **Stage 2 Alignment Duration**: **1ms** execution latency.
  3. **Disjoint-Set Coalescence Mechanics**:
     - `A LIMPING MAN` (Rank 4 provisional stub: `L4:CHAR:provisional_a_limping_man`) was merged with `BILL HAMPSHIRE` (Rank 1: `L4:CHAR:bill_hampshire`).
     - **Winner Promotion**: `L4:CHAR:bill_hampshire` retained master canonical status with Rank 1.
     - **AKA Absorption**: `"A LIMPING MAN"` and its provisional ID were absorbed into `bill_hampshire.akas[]`.
     - **Historical Pointer Rewriting**: `TP_0002` active entity list was atomically updated to index `L4:CHAR:bill_hampshire` directly, with the provisional stub removed.
  4. **Progressive Source Detachment**:
     - **307 raw source tokens** were detached from working memory into cold storage.
     - `TP_0001` and `TP_0002` active objects dropped verbatim `source_slice` text, leaving only clean `cold_source_pointer` byte offsets (`byte_start`, `byte_end`, `token_count`).
     - Working context reduced to ~420 tokens total for the entire active graph.
  5. **L2 Principle Gate Verification**:
     - Attempted injection of `L4:PROP:magic_wand` ("casting a psychic spell") was strictly blocked by `InvariantGate`, identifying violation of `"No supernatural elements allowed"`.
  6. **Telemetry Artifact**: Run output permanently logged to [`benchmarks/runs/benchmark_run_stage2_1792281427565.json`](file:///d:/Developer%20Portal/Story%20Atom/storyatom-research/benchmarks/runs/benchmark_run_stage2_1792281427565.json).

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