> ## MANDATORY RULE: CLEAR AUTHORITY, one owner per job, never intertwined (EJ, 2026-10-26)
> - **Story Atom (`story-atom`) owns and runs the story engine:** the graph, the source cut, the Time Graph, the name merge pre-binding, binding, every graph prompt, the build.
> - **Morpheus Wire media (`morpheus-media`, `morpheus-media-sdk`) makes the media from that graph.** It reads Story Atom's graph and never writes the story.
> - **Story House Studio (`cloud-studio`, `local-studio`) owns the chat agent integration and every external service, SDK and app surface, nothing more.** It calls Story Atom and Morpheus Wire media through their tools; it holds no engine and no media code.
> - **Never intertwined.** No repo imports, copies or reads another repo's code or files; they meet only through the owner's tools and APIs. Work lands only in the repo that owns it. Wiring the repos into each other breaks things the same way code validators around the LLM do.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-Clear-Authority.md`.

> ## MANDATORY RULE: no code checks on LLM output (EJ, 2026-10-26)
> Applies to every agent and every change in Story Atom and Morpheus Wire. Read it before writing any code that touches an LLM call or a graph write.
> - **The graph is purely semantic.** Every merge, edge, parent and owner is a meaning the LLM decided. Code never computes, infers, adds, splits or removes a relation.
> - **Never** write code that checks, verifies, validates, gates, filters, ranks away, corrects or overrides what an LLM returned, or what it does to the graph.
> - What the LLM **leaves out stays out**. What it **merges is merged**; what it **edges is edged**. A node it creates **incomplete stays incomplete**.
> - **No deterministic checks.** The one allowed deterministic step is the **name merge PRE-BINDING**, which shrinks the blast radius for the LLM's investigation. Nothing deterministic runs after an LLM answer.
> - **Code changes only from experiments EJ explicitly approved.** A mechanical guardrail for these operations is impossible and must never be attempted. A wrong LLM result is fixed in the prompt, never by code around the answer.
>
> Full rule: business-vault `Projects/MorpheusWire/Rule-No-Code-Checks.md`.

# Story Atom Cloud MCP

## Story Atom: Core Foundation

A **Story Atom** is the foundational structure for understanding, constructing, searching, growing, and delivering a story. It starts with three root atoms and expands into a time-oriented dependency graph. The architecture describes an **order of context discovery and delivery**, not a claim that every node has only one parent or that every story is created in a fixed sequence.

The archived `House-Epoch/archive_story_atom` repository is a **reference for agent prompting and prior terminology**, not implementation authority for this cloud rebuild. This README is the working design authority. No code or deployment work is authorized by this document.

## Six Levels

### Level 1 — Root Atoms

1. **Time** — the universal navigation and planning spine: when story elements exist, occur, change, and are known.
2. **Genre** — conventions and expectations shaping what the story can become.
3. **Theme** — underlying meaning, ideas, and thematic direction.

**Genre and Theme alone may exist outside Time.** Every other story element must have a temporal relationship, even when it spans an era or the entire story. Time is the primary navigator, not necessarily a single linear clock.

### Level 2 — Story Foundations

- **Setting** — the general circumstances and environment in which the story takes place.
- **Era** — the historical or fictional period and its recognizable context, such as mid-Ming Dynasty; distinct from technological advancement.
- **Principles** — the defining rules and characteristics of reality: physical and supernatural laws, powers, deities, traditions, cultural rules, and other governing constraints. In the archive these were rules of the world that visibly shape downstream things.
- **Tone** — the story's emotional and expressive register.

### Level 3 — World and Events

- **World** — the established reality emerging from the foundations.
- **Culture** — social customs, traditions, values, and shared practices within that world.
- **Existence** — what categories of things can exist, including **species and beings**, organic, inorganic, artificial, and supernatural as applicable.
- **Advancements** — development of technologies, crafts, infrastructure, and capabilities; distinct from Era.
- **Events** — occurrences and changes anchored to Time; they form the temporal material from which later narratives can be organized.
- **Ambience** — time-dependent sensory atmosphere emerging from Setting, Era, Principles, and Tone, further shaped by world conditions, culture, and events. Distinct from Tone and from rendered audio.

Levels 1–3 establish the shared foundational context used by later searches and authoring.

### Level 4 — Entities and Narratives

- **Characters**
- **Locations**
- **Props**
- **Factions**
- **Narratives**

These are the primary conversational search and graph traversal surfaces. They inherit relevant context from the preceding levels. Narratives organize established story material and events; they are **not** a Level 2 primitive.

### Level 5 — Narrative Development

- **Goals** — desired outcomes of characters or other actors.
- **Conflicts** — opposition between incompatible forces, conditions, desires, or states. Conflict can exist before a fully formed narrative; it may arise from governing principles, circumstances, and goals.
- **Arcs** — development and change across time.
- **Plot** — the arranged causal and dramatic progression of events.
- **Perspective** — whose knowledge and interpretation are represented, including **per-character perspective** and **Viewer**.
  - **Viewer** is defined **under Perspective**, not as a separate Level 6 node.
  - Viewer perspective has four working classifications: **Background** (contextual information available to the audience), **Unknowing** (canonical information withheld), **Knowing** (information acquired or disclosed), and **Subjective** (information presented through a situated interpretive lens). These are not necessarily mutually exclusive; knowledge changes are anchored to Time.
  - Viewer tracks what the audience knows, does not know, and discovers at each point in time.
  - Viewer provides direction for what information is delivered, withheld, or revealed, influencing the expression of the **entire story**.
  - Character and viewer knowledge can differ; that difference enables suspense, surprise, dramatic irony, and revelation without altering canonical events.
- **Wardrobe** — shaped by characters, factions, locations, narratives, and the relevant earlier world context.
- **Relationships** — relationships among story entities, established and changing at particular times. Relationships originate here, rather than being duplicated as Level 6 expression facts.

### Level 6 — Expression

- **Color**
- **Media Style**
- **Sound** — audible expression, including environmental sound, effects, music, and silence; it may express Level 3 Ambience without owning it.
- **Progression**
- **Movement**
- **Dialogue** — the final expression component in this hierarchy. Dialogue is referenced at the time it exists in the story; being last in the context hierarchy does **not** mean every line is written or spoken last chronologically.

Expression translates established context into a particular experience. Viewer, defined within Level 5 Perspective, directs what the audience receives through expression. Delivery may differ by medium without rewriting canonical truth.

## Visual Architecture

These diagrams use GitHub-native **Mermaid**, so they render directly in the README without external image hosting. Solid arrows show the conceptual context flow; dotted arrows show navigation or influence, **not** mandatory parenthood.

### 1. Six-level context hierarchy

```mermaid
flowchart TB
  subgraph L1["01 · ROOT ATOMS"]
    direction LR
    T["Time · navigation spine"]
    G["Genre · timeless"]
    H["Theme · timeless"]
  end
  subgraph L2["02 · STORY FOUNDATIONS"]
    F["Setting · Era · Principles · Tone"]
  end
  subgraph L3["03 · WORLD AND EVENTS"]
    W["World · Culture · Existence"]
    E["Advancements · Events · Ambience"]
  end
  subgraph L4["04 · ENTITIES AND NARRATIVES"]
    N["Characters · Locations · Props · Factions · Narratives"]
  end
  subgraph L5["05 · NARRATIVE DEVELOPMENT"]
    D["Goals · Conflicts · Arcs · Plot"]
    P["Perspective"]
    V["Viewer · audience knowledge"]
    R["Wardrobe · Relationships"]
    P --> V
  end
  subgraph L6["06 · EXPRESSION"]
    X["Color · Media Style · Sound · Progression · Movement · Dialogue"]
  end
  T --> F
  G --> F
  H --> F
  F --> W
  F --> E
  W --> N
  E --> N
  N --> D
  N --> P
  N --> R
  D --> X
  P --> X
  R --> X
  V -.->|"directs disclosure"| X
  T -.->|"temporal anchors across levels"| E
  T -.->|"temporal anchors across levels"| V
  T -.->|"temporal anchors across levels"| X
```

### 2. Time as the graph's navigation spine

```mermaid
flowchart LR
  TIME["TIME · primary navigator"] --> A["Locate moment / interval"]
  A --> EVENT["Events and changes"]
  EVENT --> ENTITY["Relevant entities and narratives"]
  ENTITY --> DEV["Goals · relationships · perspective"]
  DEV --> EXP["Expression and delivery"]
  GENRE["Genre"] -.->|"timeless influence"| ENTITY
  THEME["Theme"] -.->|"timeless influence"| DEV
  EXP -.->|"new context / revisions"| TIME
```

Time does not imply that every story must have a single linear chronology. Genre and Theme alone may be timeless; all other facts must be temporally addressable.

### 3. Conversational search and growth loop

```mermaid
flowchart TD
  Q["Question / story input / authoring goal"] --> ID["Identify target"]
  ID --> T["Locate in Time"]
  T --> S["Search Level 4 entities and narratives"]
  S --> TR["Traverse dependencies across Levels 1–6"]
  TR --> C["Assemble relevant context"]
  C --> DEC{"Understand / decide"}
  DEC -->|"read or deliver"| OUT["Context packet / response"]
  DEC -->|"authorized expansion"| UP["Add or revise traceable graph facts"]
  UP --> T
  OUT --> Q
```

The return arrows represent new requests or authorized iterations, **not** automatic endless processing.

### 4. Perspective and Viewer knowledge

```mermaid
flowchart TD
  CAN["Canonical event at time t"] --> CHAR["Character perspective at t"]
  CAN --> VIEW["Viewer perspective at t"]
  CHAR --> COMP["Compare knowledge states"]
  VIEW --> COMP
  COMP --> DIR["Disclosure direction"]
  DIR --> EX["Level 6 · Expression"]
  EX --> AUD["Audience experience"]
  CAN -.->|"truth remains unchanged"| EX
```

**Example:** The graph can establish a threat before either a character or the audience knows about it. Viewer determines whether the audience discovers it earlier, later, or simultaneously. A reveal changes the viewer's knowledge state, not the canonical event.

## Conceptual Dependency Map

```text
LEVEL 1 — ROOT ATOMS
  TIME [universal spine]     GENRE [timeless]     THEME [timeless]
                       ↓ collective influence
LEVEL 2 — STORY FOUNDATIONS
  Setting · Era · Principles · Tone
                       ↓
LEVEL 3 — WORLD & EVENTS
  World · Culture · Existence (Species, Beings)
  Advancements · Events · Ambience
                       ↓
LEVEL 4 — ENTITIES & NARRATIVES
  Characters · Locations · Props · Factions · Narratives
                       ↓
LEVEL 5 — NARRATIVE DEVELOPMENT
  Goals · Conflicts · Arcs · Plot · Perspective
  └─ Viewer (audience knowledge and delivery direction)
  Wardrobe · Relationships
                       ↓
LEVEL 6 — EXPRESSION
  Color · Media Style · Sound · Progression · Movement · Dialogue
                       ↓
  Delivered experience, directed by Viewer
                       ↺
  Search / understand / expand / update via the Story Atom Loop

TIME anchors and navigates every level except timeless Genre and Theme.
```

The diagram is a **hierarchy of context**. Individual graph edges may connect across levels. Do not assume every item in one level is a mandatory prerequisite for every item in the next.

## Socratic Discovery and Construction Order

Story Atom uses a **top-down Socratic questioning tree**, starting at Level 1 and progressing toward Level 6. This is an ordered method for **identifying, building, searching, and revising context**, not a requirement to fabricate answers or fully populate every tier before proceeding. Each answer should link to existing canonical nodes where possible; missing or uncertain answers remain explicit questions.

### First questioning pass: the three Root Atoms

1. **Time:** What is the span of time? What is the temporal context? How much time elapses, and where does this fact or occurrence sit within it?
2. **Genre:** What is the genre? Which conventions, expectations, and narrative shapes does it establish?
3. **Theme:** What is the underlying meaning? Which ideas or thematic questions guide interpretation?

These three questions are the **initial Socratic step for every new story or unanchored context fragment**. They can often resolve quickly by pointing to existing roots rather than generating new ones. Genre and Theme may be timeless; all other graph facts must be addressable through Time.

### Subsequent questioning passes

- **Level 2, Story Foundations:** What Setting, Era, Principles, and Tone govern the target? Which established foundation nodes apply?
- **Level 3, World and Events:** What World, Culture, Existence, Advancements, Events, and Ambience emerge under those foundations? When are they true?
- **Level 4, Entities and Narratives:** Which Characters, Locations, Props, Factions, and Narratives are involved? What are their established connections?
- **Level 5, Narrative Development:** Which Goals, Conflicts, Arcs, Plot, Perspective, Wardrobe, and Relationships matter? Under Perspective, what do characters and the Viewer know, not know, or experience subjectively at this time?
- **Level 6, Expression:** How do Color, Media Style, Sound, Progression, Movement, and time-anchored Dialogue express the relevant story context?

### Three operations, one ordered reasoning model

**Build:** Ask from Level 1 upward; reuse existing roots and upstream nodes, then create only authorized missing facts with provenance and temporal anchors.

**Search:** First resolve or reuse the three root references, especially Time; narrow to relevant foundations and world context, then search Level 4 entities and narratives and traverse only necessary downstream links. Do not force a full six-level scan for every question.

**Change:** Locate the canonical owner and its temporal scope, inspect upstream constraints and affected downstream references, then apply an authorized revision. Re-evaluate dependent context and viewer knowledge without silently rewriting unrelated canon.

A question may be answered by a pointer to an existing node. Repeated questioning is therefore an **orientation and validation process**, not redundant regeneration.

```mermaid
flowchart TD
  INPUT["New story · search · proposed change"] --> ROOT["Socratic root questions"]
  ROOT --> TIME["1 · Time: span, context, elapsed time?"]
  ROOT --> GENRE["2 · Genre: conventions, expectations, shape?"]
  ROOT --> THEME["3 · Theme: underlying meaning?"]
  TIME --> LINK["Resolve existing roots or mark unknown"]
  GENRE --> LINK
  THEME --> LINK
  LINK --> FOUND["Level 2 · Foundations questions"]
  FOUND --> WORLD["Level 3 · World, Events, Ambience questions"]
  WORLD --> ENT["Level 4 · Entities and Narratives questions"]
  ENT --> DEV["Level 5 · Development and Perspective questions"]
  DEV --> EX["Level 6 · Expression questions"]
  EX --> ACTION{"Read, build, or revise?"}
  ACTION -->|Read| PACK["Deliver minimal grounded context"]
  ACTION -->|Authorized build or revision| WRITE["Validate owner, time, provenance, dependencies"]
  WRITE --> LINK
```

## The Story Atom Loop

Story Atom is designed to **consume an existing story**, **fill gaps**, **grow and expand** its graph, and support authoring and decision-making without requiring an agent to reload the entire story on every operation.

1. **Identify** the requested entity, event, question, change, or creative goal.
2. **Locate in Time** to orient the request along the story's canonical temporal spine.
3. **Traverse** the dependencies and relationships across the six levels, beginning with the relevant shared foundations and Level 4 search surfaces.
4. **Assemble context** in the Story Atom hierarchy, retrieving the relevant upstream constraints, downstream consequences, and viewer/character knowledge states.
5. **Understand and decide** using the assembled context, distinguishing established story facts from proposed expansions.
6. **Fill, grow, or expand** the graph with authorized additions or changes, attaching new material to its temporal position and dependencies.
7. **Repeat** as understanding and the graph evolve. Time remains the common planning path across iterations.

The loop supports **conversational control, organization, graph search, context delivery, and decision support** across all levels. It is not merely a final-stage UI function.

## Graph and Context Contracts (Working)

- **One authoritative owner per fact.** A derived view or adaptation may reference canonical truth but must not silently replace it.
- **Time-first navigation.** Everything except Genre and Theme is temporally related. Events, changes in relationships, dialogue, and audience knowledge must be locatable in time.
- **Distinguish dependency from influence.** A node may require a parent to exist, or merely be shaped by another node; represent these as different relationships.
- **Preserve perspectives.** Canonical events, character knowledge, and Viewer knowledge are distinct; a reveal changes knowledge, not necessarily the underlying event.
- **Context order follows the hierarchy.** Assemble the relevant root/foundation/world context before or alongside entity-specific narrative and expression details, while allowing targeted retrieval rather than always loading the entire graph.
- **Expansion must remain traceable.** New nodes and changes should retain their source or authoring provenance, temporal anchoring, and graph relationships.
- **No silent repair or inference as canon.** Flag unresolved contradictions and missing dependencies for explicit resolution.


## Operational Seeding Contract — Cloud MCP

**Status:** Architecture contract for implementation. This section supersedes any earlier suggestion that a single mutable recursive JSON document, probabilistic JEV result, or fixed token budget can serve as canonical truth. The six-level ontology and Socratic traversal above remain authoritative.

### Purpose, actors and outcomes

**Purpose:** Ground, retrieve, author, revise and deliver story context across Morpheus Wire and other authorized MCP clients while preserving canon and viewer knowledge.

**Actors:** User/editor (authorization), MCP client (request), Story Atom service (canonical graph and validation), lightweight grounding model (classification), JEV decision model (bounded selection/review signals), higher-effort authoring model (creative output and mutation proposals), and storage/archive (durable versions).

**Observable outcomes:** A fresh session can retrieve the right context for a time and task; an authorized creative turn can propose traceable changes; accepted changes survive restart; an archived expression remains fully recoverable; concurrent stale writes are refused.

### Canonical data and ownership

- **Canonical authority:** Story Atom's versioned graph store. JEV, LLMs, prompt caches, recursive JSON projections, and Morpheus Wire are not independent canonical writers.
- **Identity:** Stable project ID, node ID, type, level, owner, revision, provenance and status. A human-readable label is not an identity.
- **Time:** All nodes except timeless Genre and Theme carry a temporal reference to an interval, instant, beat or explicitly unresolved time anchor. Unknown time is represented as unresolved, never invented.
- **Edges:** Typed directed edges distinguish `requires`, `influences`, `participates_in`, `occurs_at`, `causes`, `knows_at`, `revealed_at` and `expresses`. Inverse traversal is indexed, not separately authored truth. Dependencies may cross levels; immediate-parent-only ancestry is not required.
- **Revision:** Writes use expected revision and idempotency key, validate authorization and invariants, commit atomically, and produce immutable audit records. Stale or contradictory proposals are rejected or routed for review, not silently rewritten.
- **Principles:** Protected, versioned constraints; an authorized canon migration may revise them with impact analysis. Neither JEV nor an authoring model may unilaterally change them.
- **Persistence:** Transactional canonical records and immutable expression/media objects. Recursive JSON is a generated delivery/export view, not one mutable master document.
- **State history:** Time-scoped state transitions and provenance are preserved. Current-state views are projections; summarization cannot replace original dialogue, events, or expression.

### Context temperatures (logical projections)

| Tier | Contents | Contract |
| --- | --- | --- |
| Hot | L1 roots, relevant L2/L3 foundation pointers, compact L4 signposts | Small stable prefix when applicable; cache hit is an optimization, not a correctness guarantee |
| Warm | Task-selected L4 entities, L5 development, active time interval, continuity | Hydrated by canonical lookup and dependency traversal |
| Cold | Full L6 expression, historical revisions, archived media | Recoverable by immutable reference; zero active tokens until requested |

Initial planning targets are approximately 1,200 hot, 2,500 warm and 1,500 active-expression tokens. These are **configurable budgets**, never permission to silently omit required canon. If a package cannot fit safely, split the task, escalate, or request clarification.

### JEV: two decision playbooks, not generative system prompts

JEV receives **state plus typed questions** and returns bounded decisions. It cannot itself hydrate, summarize, validate permissions, or commit. The application executes those operations. Pin a tested model/version, record question-set version, confidence and decision evidence, and use explicit uncertainty/escalation policies.

**Playbook A — PACK / Clean In**

- Input: request, project/revision, temporal cursor, candidate signpost IDs, dependency metadata, perspective/disclosure requirements and token costs.
- Questions: Which task class? Is each candidate relevant? Is temporal applicability established? Does missing context require escalation? Which of the permitted context tiers is appropriate?
- Execution: Story Atom resolves root references, searches and traverses typed edges, retrieves selected nodes, and emits an ordered L1→L6 context package plus immediate task. JEV's output is a routing signal, not an authority to hide mandatory prerequisites.
- Viewer handling: Preserve authorized full story knowledge for the authoring model when needed; separately constrain what may be disclosed to the audience at the active viewer knowledge state.

**Playbook B — UNPACK / Clean Out**

- Input: authoring result, structured proposed graph deltas, source revision, temporal references, canon constraints and viewer disclosure plan.
- Questions: Is this a new fact, revision, derived expression or no change? Is review advisable? Does it appear inconsistent with principles or viewer knowledge? Is further evidence needed?
- Execution: Story Atom deterministically checks identity, expected revision, permissions, referential integrity, required time anchors, provenance and applicable hard constraints. Potential semantic contradictions go to review; no probability score alone authorizes a write. Accepted proposals commit atomically; expression is archived by immutable reference.
- Output: accepted/rejected/proposed status, reason codes, new revision if committed, and recoverable artifact references. Uncommitted outputs remain proposals.

**Failure behavior:** On JEV timeout, low confidence, invalid output or provider outage, do not infer approval. Use deterministic retrieval where possible, otherwise ask for review or return an explicit degraded result. Retry idempotently with bounded attempts. Do not loop creative regeneration indefinitely.

### MCP delivery boundary

MCP exposes authenticated operations for project selection, graph lookup/search, time traversal, context packing, proposal submission, explicit commit authorization, archive retrieval and status. The host application retains its own native chat surface. The MCP must not claim control of client prompt caches, model reasoning effort, or host context windows that it cannot enforce.

Each request is scoped by authenticated principal, project, capability, source revision and idempotency key. Each response includes canonical identifiers, revision, provenance, completeness and explicit errors. No silent adaptation between incompatible schema versions.

### GitHub-native operational topology

```mermaid
flowchart TD
  HOST["Morpheus Wire / MCP client"] --> AUTH["Auth + project scope"]
  AUTH --> GROUND["Light grounding: Socratic L1–L4"]
  GROUND --> PACK["JEV PACK: typed selection signals"]
  PACK --> READ["Story Atom: temporal and graph retrieval"]
  STORE[("Versioned canonical graph")] --> READ
  READ --> CONTEXT["Ordered context + disclosure instructions"]
  CONTEXT --> MODEL["Higher-effort authoring model"]
  MODEL --> PROPOSE["Expression + structured delta proposals"]
  PROPOSE --> UNPACK["JEV UNPACK: typed review signals"]
  UNPACK --> GATE{"Story Atom validation + authorization"}
  GATE -->|"accepted"| STORE
  GATE -->|"rejected or review"| REVIEW["Explicit reasons / review"]
  PROPOSE --> ARCHIVE[("Immutable expression archive")]
  ARCHIVE --> READ
```

### Build phases and acceptance tests

1. **Graph contracts:** schema, IDs, temporal representation, edges, provenance, owner, revision and write permissions. Test stale writes, missing references, authorized migrations and restart recovery.
2. **Vault and retrieval:** transactional graph, temporal index, signposts, hot/warm/cold projections, immutable archives. Test exact recovery and no summary-to-canon promotion.
3. **JEV PACK:** bounded typed question sets, deterministic selection/hydration, viewer-aware context package. Test reproducible packages for a pinned graph revision, task and decision response; ambiguous decisions escalate.
4. **JEV UNPACK and agent execution:** structured proposal manifest, canonical commit gate, review policy, idempotent retries. Test contradiction handling, perspective leakage checks, replay and concurrent writes.
5. **MCP and Morpheus Wire delivery:** authenticated discovery and tools, project isolation, context retrieval, proposal/commit/recovery. Test a new chat resuming the same canonical project without prior chat history.

**Definition of done:** All five phases meet contract tests, persistence and recovery tests, authorization boundaries, and representative end-to-end story scenarios. No deployment or implementation is authorized merely by this README.


## JEV + REP Sensitivity Contract (Proposed for Review)

**Design decision:** JEV is the **only REP-inspired decision component**. Creative and reasoning agents do not run REP or negotiate with each other. Story Atom is the sole canonical graph authority. The protocol-inspired sensitivity logic is an experimental application, **not a claim of native REP support by JEV or demonstrated performance**. Implementation remains blocked until Nik approves this README.

### What sensitivity means

- **Dependency** is a typed, canonical graph edge established by evidence or an authorized editor.
- **Sensitivity** is a *noncanonical, conditional assessment* of whether a target node or decision would need reconsideration if a specified upstream fact changed.
- **Impact** is a validated effect of an accepted change. A sensitivity prediction is not impact or canon.
- A sensitivity signal contains `source_node_id`, `target_node_id`, `change_condition`, `affected_decision`, `rationale`, `evidence_refs`, `time_scope`, `decision_revision`, `question_set_version`, and `status` (candidate/needs_review/validated). Optional model scores are advisory, never truth.
- Deterministic edge traversal finds potentially affected candidates first. JEV judges conditional sensitivities on those candidates, not on the whole graph.
- Cross-level and temporal ripple effects are allowed. Cycles in *influence* are possible; a DAG assumption must not silently erase them. Traversal needs visited-node controls and depth/budget limits, with completeness reporting.

### Two operations, shared sensitivity analysis

**PACK (Clean In):** Resolve time, task, roots and relevant L4 signposts mechanically; fetch typed dependencies; ask JEV a bounded set of typed relevance and conditional-sensitivity questions. Hydrate mandatory context regardless of JEV preference. Deliver canonical facts, active temporal state, explicit viewer disclosure policy, sensitive dependencies, and conditional caveats in an ordered package. The authoring agent can use authorized secret knowledge without disclosing it to the viewer.

**UNPACK (Clean Out):** Receive the authored expression and explicit mutation proposals; mechanically compute the affected graph neighborhood; ask JEV about potential contradictions, sensitivity triggers and review needs. Run deterministic validation and authorization **after** JEV; commit only accepted proposals. Cache advisory sensitivity signals separately. Preserve original expression and all earlier revisions. Never convert an inferred ripple into a committed fact.

**REP boundary:** The proposed adaptation represents *what would change an agent's judgment* as a conditional signal. It does not introduce a multi-agent REP mesh, and no JEV decision can become a canonical edge without the normal evidence and write process.

### Sensitivity-aware context envelope (logical fields)

```text
project_id | graph_revision | operation_id | request_scope
time_cursor | time_resolution_status | viewer_knowledge_at_time
canonical_node_refs | mandatory_dependencies | selected_node_payloads
sensitivity_signals[] (advisory, source revision, conditional trigger)
missing_context[] | uncertainty[] | completeness
expression_requirements | authorization_scope | token_budget_policy
```

The package must identify which statements are **canonical**, **derived**, **proposed**, or **advisory**. Selection and sensitivity are cached by project, graph revision, request fingerprint, candidate set, time scope, viewer mode and playbook/model versions. Invalidate on relevant graph changes; never reuse an advisory result across incompatible revisions.

### Decision routing and operational guardrails

- Use indexed deterministic lookups for exact ID/time requests. Do **not** pay for JEV when a direct query suffices.
- Batch independent JEV questions against one compact candidate state where the selected provider's verified API supports it. Include an unknown/abstain path and version the questions.
- Light models may identify L1–L4 candidates. High-impact, ambiguous, contradictory, or creative decisions escalate to a reasoning model. Complexity is task- and impact-dependent, not determined by level alone.
- Pin and test the actual JEV provider, request/response schema, supported decision types, batching limits, timeouts, costs and score interpretation before implementation. Never hard-code unverified limits or treat a probability as a validated fact.
- If JEV is unavailable, deterministic reads may continue with an explicit degraded status; advisory-sensitive writes require review or fail closed. Never silently accept a mutation.
- User-requested changes to Level 2 Principles require an authorized, versioned migration and impact review, not an unconditional immutable gate.
- Retain full source and expression archives. A short event rollup is a derived summary with provenance, never a replacement for the original.

### Example ripple: daylight rule

A proposed revision to the rule "daylight harms vampires" first selects dependents using canonical edges. JEV may flag survival goals, escape conflicts and viewer reveals as conditionally sensitive. Story Atom checks whether each dependency actually applies at the relevant time. The reasoning agent receives the sensitivity guidance and proposes any revisions; **none are automatically made**.

### Review-only acceptance tests for implementation

1. **PACK fidelity:** Required canonical dependencies survive pruning; unrelated nodes are excluded; missing context is reported rather than invented.
2. **Temporal correctness:** Instant, interval, unresolved-time and non-linear narrative queries return valid scopes. Genre/Theme remain the only timeless roots.
3. **Sensitivity precision:** Known conditional changes identify affected nodes and do not falsely claim unrelated nodes changed. Measure precision, recall and calibration on a curated fixture set.
4. **Viewer safety:** The model can know a secret for authoring while the delivered expression obeys the viewer's time-indexed knowledge state.
5. **UNPACK safety:** JEV approval alone never commits; stale revision, unauthorized writer, missing evidence and invalid references are rejected with reason codes.
6. **Recovery:** Replay, retry, duplicate submission, restart, cold archive retrieval and cache invalidation preserve exactly one authoritative fact/version history.
7. **Efficiency:** Compare deterministic-only routing against JEV without sensitivity and JEV with sensitivity on the same requests; report latency, token cost, retrieval fidelity, creative correction rate and contradiction rate. Disable the JEV path where it provides no measurable benefit.
8. **MCP delivery:** Authorized clients can discover tools, select projects, retrieve revision-pinned context, submit proposals and recover archived expressions without relying on prior chat messages.

### Review gate

**Historical gate superseded:** Nik subsequently approved standalone implementation and testing. Current deployment and safety boundaries are specified in **Current Build and Deployment Authority** below. Future Morpheus Wire integration still requires separate approval.

## Current Build and Deployment Authority (2026-10-16)

> **Worker handoff:** Read this section **before making changes**. It supersedes older planning-only restrictions and earlier proposals to embed the engine in Morpheus Wire, to put the Story Atom service in a separate Railway project, or to use Morpheus Wire's production database for Story Atom canon. The six-level ontology and canonical graph invariants above still apply. The user has authorized standalone implementation and testing. **This handoff does not authorize editing Morpheus Wire repositories or exposing an unauthenticated public writer.**

### Finalized target topology

\`\`\`mermaid
flowchart TB
  CLIENT["Development MCP client / ChatGPT (later)"] -->|"isolated authenticated connection"| SA["Railway: storyatom-cloud-mcp"]
  SA --> ENGINE["Stateless Story Atom engine: graph, time, PACK/UNPACK"]
  ENGINE --> DB[("Supabase: Story Atom MCP · canonical SQL graph")]
  ENGINE --> JEV["TypeSafe JEV API · decision/sensitivity signals"]
  MWCLIENT["Future Morpheus Wire homepage / OAuth"] -.->|"future integration only"| MWMCP["Existing Morpheus Cloud MCP + SDK"]
  MWMCP -.->|"future scoped adapter; no dual writes"| SA
\`\`\`

| Surface | Exact target | Ownership / restrictions |
| --- | --- | --- |
| GitHub source | \`House-Epoch/storyatom-cloud-mcp\`, branch \`main\` | Standalone engine, MCP tools, tests, migrations, documentation |
| Railway project | \`morpheuse-wire\` (\`20c05602-a62b-42ce-88a0-dddac63a07a2\`) | Existing production project; **do not move web-home or change sibling services** |
| Railway environment | \`production\` (\`8a9f7113-32e4-427e-b0cb-b4e25b7a6cef\`) | Shared environment, independent service |
| Railway service | \`storyatom-cloud-mcp\` (\`8e4d203b-e7a5-4f39-9a3a-efa2544b1e61\`) | Connected to this repo's \`main\`; latest deployment previously reported SUCCESS, not proof of functional graph integration |
| Supabase organization | \`House Epoch\` (\`ysyxdfipqrnzncvvqqhk\`) | Organization owns the isolated database |
| Supabase project | \`Story Atom MCP\` (\`acnlwzpoxmugdnduwlan\`), \`us-west-1\` | Canonical graph store, separate from Morpheus Wire's database |
| Supabase schema | \`story_atom\` | Initial migration **applied**: projects, time_refs, nodes, edges, node_versions, proposals, sensitivity_cache; RLS enabled and public/anon/authenticated access revoked |
| JEV secret | Railway service variable **\`TYPE_SAFE_API\`** expected | Earlier variable was seen in a now-discarded \`proud-mercy\` project. **Not present in the current Morpheus Wire Story Atom service at last inspection.** Never copy/log the secret; confirm and configure it on the correct service |
| Morpheus Wire database | \`morpheus-wire\` (\`kvxxkubbdhexasypmvil\`) | Owns existing identity and Morpheus records, **not** new Story Atom canon |
| Future integration | \`House-Epoch/morpheus-cloud-mcp\`, \`House-Epoch/morpheuswire-cloud-sdk\`, \`House-Epoch/morpheuswire-homepage\` | Read-only references for now; preserve existing OAuth, SDK and homepage behavior |

**Historical correction:** The earlier Railway project \`proud-mercy\` was removed by the user. Do not recreate or deploy there. The user selected the \`storyatom-cloud-mcp\` service within \`morpheuse-wire\` production.

### Existing Morpheus Wire integration contracts to preserve

- **Homepage:** \`House-Epoch/morpheuswire-homepage\` uses Supabase Auth for login and handles consent in its connector surface. It is not Story Atom's development auth provider yet.
- **Core MCP:** \`House-Epoch/morpheus-cloud-mcp\` owns the existing OAuth 2.1/PKCE entry point, scopes, token gateway, graph operations and host capability router. Existing graph truth is in \`mwcp_story_nodes\`, \`mwcp_story_node_versions\`, and \`mwcp_story_edges\`; do not silently dual-write or overwrite these tables.
- **SDK:** \`House-Epoch/morpheuswire-cloud-sdk\` serves ChatGPT/Claude's inline workspace. Its shared core is copied from \`morpheus-cloud-mcp/src/core\` via \`scripts/sync-core.mjs\`; do not edit the SDK's copied core independently. Its ten-event window contract is \`morpheus.chr_window/v1\` (currently adapted from \`open_workspace\`).
- **Future cutover:** Story Atom must expose an explicit versioned compatibility projection and scoped identity mapping. Morpheus Wire remains the eventual public OAuth and orchestration entry point; no integration until standalone behavior is proven and a separate integration change is approved.
- **No conflicting authorities:** Existing Morpheus projects retain existing graph ownership until explicitly migrated. New Story Atom graph projects are canonical in Story Atom Supabase. Migration must be versioned, reversible, and tested.

### Runtime and security contract

1. **Stateless process:** no canonical graph or chat state in Railway memory; each MCP request carries a verifiable identity, project scope, and revision. The server may use bounded ephemeral caches only when safely keyed and invalidated.
2. **Development auth:** The current scaffold exposes \`POST /mcp\` with a \`DEV_MCP_TOKEN\` bearer-token gate. Without the token, requests must fail closed. This is a temporary, restricted development mechanism, **not OAuth** and not an acceptable anonymous public write endpoint.
3. **Future auth:** After independent testing, federate with Morpheus Wire's existing OAuth and user identity; do not introduce a competing permanent user database or copy Supabase Auth users into Story Atom.
4. **Database access:** Server-only credentials. Keep \`story_atom\` schema private, enable RLS and project-scoped authorization. No client-supplied user ID or project ID is trusted without authenticated mapping. **Initial tables are not yet proof that the application can read/write securely.**
5. **Secrets:** \`TYPE_SAFE_API\`, DB credentials, dev token and any provider secrets are Railway variables only, never committed to GitHub, printed in logs, returned by MCP, or embedded in the SDK.
6. **Public exposure:** Do not generate a public MCP URL or enable external write access until bearer auth, input limits, project isolation, error sanitization and end-to-end tests pass. Health probes may be public if they reveal no secrets.

### Implementation stages and verification

| Stage | Work | Required evidence |
| --- | --- | --- |
| 0. Inventory | Inspect Railway source, env variable **names**, deployment and health; inspect Supabase migrations; check repo against this README | Correct service/project IDs, no secrets disclosed, no changes to sibling services |
| 1. Graph | Canonical time and node/edge schemas; cross-project reference protection; revision-safe writes, immutable history and idempotency | SQL migration tests, time/edge validation, concurrency and restart recovery |
| 2. Retrieval | Temporal indexes, L1–L4 signposts, typed traversals, context package with completeness/provenance | Golden fixtures, multi-hop and unresolved-time cases, stable revision-pinned reads |
| 3. JEV | Verify **TypeSafe** endpoint and request schema with safe test calls; two playbooks PACK/UNPACK; advisory sensitivity and caching | Contract fixtures, deterministic baseline comparison, no model-authorized commits |
| 4. MCP | Stateless Streamable HTTP tools, scoped project operations, proposal/commit separation, health/status and archive recovery | MCP initialize/list/call via real client, unauthorized access rejected, structured errors |
| 5. Deploy | Build/test on repo main; configure only Story Atom Railway service; deploy and inspect logs; connect private test client | Live health, authenticated tool round-trip, Supabase persisted/retrieved record, JEV response verified |
| 6. Future integration | Versioned adapter into Morpheus Cloud MCP, SDK projection and OAuth federation | Separate approval, no regression in Morpheus production, no dual-writer conflict |

**Initial tool targets:** \`storyatom_contract\`, \`list_story_projects\`, \`create_story_project\`, \`query_story_graph\`, \`get_story_context\`, \`propose_story_changes\`, \`commit_story_changes\`, \`get_story_revision\`, \`get_story_archive\`, \`pack_story_context\`, \`unpack_story_output\`. Exact schemas, authorization requirements and pagination must be finalized with tests; a listed tool is not a claim it is already implemented.

**Deployment gates:** Do not treat Railway \`SUCCESS\` as MCP success. Require authenticated MCP handshake and tool calls, database write/read and revision checks, JEV provider response, secret-safe logging, restart recovery, and failure-path tests. If an external plugin connection requires an OAuth flow unsupported by the development server, report that honestly rather than claiming connection.

### Current implementation status (verified vs planned)

- **Verified:** Separate Supabase project created and active; initial \`story_atom\` SQL schema migration applied; Railway target service exists in Morpheus Wire production and tracks the correct GitHub repository; standalone Node/MCP scaffold and initial tests committed.
- **Not yet verified:** Node dependency installation/build/test, live MCP handshake, JEV API request format or successful call, DB connection from Railway, authenticated graph persistence, OAuth/plugin connection, production-ready security.
- **Known blockers:** Missing \`TYPE_SAFE_API\` variable on the selected Railway service at last inspection; database server credential provisioning; real integration tests. Do not claim these are complete.
- **Scope rule:** Work only in \`storyatom-cloud-mcp\`, its dedicated Railway service, and its dedicated Supabase project until a separate Morpheus integration change is approved.

### Implementation checkpoint (2026-10-16, latest)

- Dedicated Railway service `storyatom-cloud-mcp` now has a Railway-generated domain: `https://storyatom-cloud-mcp-production.up.railway.app`. A randomly generated development bearer token was configured in that service's variables; **never log, display or publish its value**. This is not OAuth and is not a public plugin-ready connection.
- The GitHub source now includes stricter typed node/edge validation, bounded bidirectional graph traversal and a read-only `preview_graph_traversal` MCP tool with test fixtures. These are **in-memory preview operations**, not persisted graph APIs.
- Supabase initial migration succeeded, but **database access from the runtime is not yet connected**. No server-side database credential is configured. The selected Railway service also still lacks the `TYPE_SAFE_API` variable. The JEV endpoint and API request contract are unverified.
- Railway logs show the Node process starting on port 8080. Build/deploy completion, external HTTP access, authenticated MCP initialization and test results are **not yet independently verified**. The latest domain probe was inconclusive.
- The MCP is **not yet product-ready**: no durable graph writes, OAuth, provider integration, recovery tests or end-to-end plugin validation. Do not mistake successful process startup for completion.

### Integration checkpoint: JEV PACK/UNPACK (2026-10-16)

- Confirmed the target Railway service's `TYPE_SAFE_API` variable **exists by name**, and its earlier deployment was `SUCCESS`. The current deployment status can change during GitHub auto-deploy.
- Verified the official TypeSafe System One API request contract from public documentation: `POST https://api.typesafe.ai/v1/systemone`, `model`, `state`, typed `questions`, bearer authentication. The repository now implements a bounded-timeout, fail-closed provider client in `src/jev.js` and two advisory MCP tools: `pack_story_context` and `unpack_story_output`.
- Added mocked JEV contract tests and a GitHub Actions workflow to execute `npm test`. At checkpoint, **no GitHub workflow run was returned**, so tests are not yet independently confirmed green.
- A public Railway domain exists, but direct external `/healthz` access from the available test environments failed due to DNS/tool accessibility. **Do not claim an authenticated MCP handshake or JEV round-trip has passed** until a real client confirms it.
- Current MCP PACK/UNPACK operations classify caller-provided text; they **do not yet retrieve canonical SQL graph data**, create sensitivity caches, or validate/commit mutations. Supabase schema exists but no database runtime credential has been wired into the Railway service.
- Next mandatory gates: authenticated MCP initialize/list/call, official TypeSafe live response schema verification, server-side database connectivity with least-privilege credentials, persisted project/node/edge round-trip, revision/idempotency tests, sensitivity fixtures, and plugin connection validation.

### Worker execution checklist

Before modifying code, verify the exact repo, project IDs, environment, service, current schema and secrets **by name only**. Keep each contract change synchronized with the README and tests. Make additive/migrating/breaking classifications explicit. Avoid silent compatibility adapters. Run tests, deploy only the dedicated service, inspect actual tool responses, and record successful checks and remaining blockers in this section. If any assumption conflicts with live infrastructure, update the specification first rather than improvising a different deployment target.


## Core-First Execution Contract (Latest Direction)

**Primary operating mode:** ChatGPT is the reasoning driver. Story Atom MCP is the canonical graph, temporal retrieval, Socratic instruction and persistence interface. **JEV is optional**, not required for a valid read, write, context packet or recovery operation. The earlier JEV PACK/UNPACK proposal remains an optional future optimization; it must not gate basic operations.

### Core pipeline (JEV OFF by default)

1. **Identify:** ChatGPT calls Story Atom tools with a task, project scope, time context and known references. The MCP exposes the six-level ontology and Socratic guidance as discoverable instructions.
2. **Locate:** Resolve Time, Genre and Theme, then Level 2/3 foundations. Unknown temporal coordinates stay explicit. Use indexed time/type/exact-ID lookup before semantic or broad scans.
3. **Retrieve:** Query Level 4 signposts and traverse typed canonical edges to required Level 5/6 context. Include provenance, graph revision, temporal applicability, viewer disclosure rules, completeness and missing references.
4. **Deliver:** Return a bounded, ordered context packet with cursor/pagination and explicit continuation if the relevant set exceeds a budget. Never silently discard mandatory constraints. ChatGPT performs reasoning and creative expression.
5. **Propose:** ChatGPT submits structured proposed changes, not implicit prose-to-canon writes.
6. **Validate and commit:** Story Atom enforces authenticated scope, revision checks, idempotency, temporal references, canonical ownership and hard invariants, then atomically persists accepted changes with recoverable history.
7. **Recover:** A fresh ChatGPT session can reconstruct the same canonical context from graph revision and archive references without relying on conversation memory.

### Optional JEV context profiler (future)

JEV is an **advisory profiler** for candidate relevance, context packing, graph sensitivity, affected-node review, task complexity and cost optimization. It does not own graph truth, independently generate creative content, or approve commits. REP-inspired sensitivity is an experimental profiler feature, not required graph semantics.

- **Feature flag:** \`STORYATOM_JEV_ENABLED=false\` by default. Check server-side entitlements and budgets before any paid call. No caller-provided flag can bypass entitlement enforcement.
- **Core mode:** Deterministic retrieval and validation always work with no TypeSafe key. JEV errors, timeouts, exhausted allowances or disabled status cannot block safe core reads/writes.
- **Profiler mode:** After indexed retrieval, JEV ranks a bounded candidate set and attaches conditional sensitivity advice. Required dependencies remain included even when scored low. A failed or uncertain profile returns an explicit fallback result.
- **No silent accuracy claims:** Benchmark profiler on/off against identical graph fixtures for context completeness, contradiction rate, latency, total tokens, and total provider cost. Gains in speed, price or stability are hypotheses until measured.
- **Premium boundary:** Subscription plans and quotas are future integration concerns. Billing and authorization stay outside JEV. Core must not require premium access.
- **Separation:** The existing \`pack_story_context\` / \`unpack_story_output\` JEV tools are currently experimental. They must not be invoked implicitly by the core request path.

### Core-only acceptance gates

- Start with no \`TYPE_SAFE_API\` configured: MCP initializes and all core read operations still work.
- Resolve and return a valid six-level context packet, including time scope, canonical refs, provenance, viewer state and explicit missing-context markers.
- Persist a project, time reference, node, edge and authorized revision; reject stale writes; replay the same idempotency key without duplicate effects.
- Restart the process and recover identical canonical facts and archived expressions.
- Compare JEV disabled and enabled paths only after the core passes; profiler absence must never change canon correctness.

**Execution priority:** Connect and validate the MCP transport first, then implement and verify PostgreSQL-backed core graph operations. JEV profiling and premium packaging follow afterward.


## Four-Tool Public MCP Contract (Core implementation checkpoint)

**Public surface:** `storyatom_contract`, `storyatom_pack`, `storyatom_unpack_commit`, `storyatom_advance_time`. The earlier granular MCP tools and standalone JEV tools have been removed from the **public registration** in `src/server.js`; the underlying storage actions remain internal. This is a **breaking MCP tool-surface change** for any clients using the older tool names. No existing Morpheus Wire repository was changed.

| Tool | Input | Current Core behavior |
| --- | --- | --- |
| `storyatom_contract` | optional `story_id`; optional `create_story_name` + `idempotency_key` | Returns `storyatom.reasoning/v1` Socratic instructions and six levels; lists projects, loads roots/signposts, or creates a project idempotently |
| `storyatom_pack` | `story_id`, `time_ref`, `task_intent`, `viewer_mode`, optional revision | Loads revision snapshot, returns L1–L3 roots, matching temporal L4–L6 nodes, connecting edges and missing-context markers; deterministic Core only |
| `storyatom_unpack_commit` | `story_id`, `time_ref`, `mode`, `expected_revision`, `idempotency_key`; proposal inputs or `proposal_id` | Two-stage `propose` then `commit` through canonical storage; explicit evidence and revision validation; no JEV approval |
| `storyatom_advance_time` | `story_id`, completed/next time refs, rollup summary, expected revision and key | **Guarded preview only:** validates references and returns `not_committed`. Atomic archive/cursor transition is not implemented; it must not falsely report success |

**Known design limitations:** Core PACK currently uses bounded full snapshots, not indexed per-node SQL hydration, and returns `bounded_snapshot` completeness rather than a fully traversed context proof. The current Viewer mode is returned as delivery metadata, not enforced as a server-side disclosure mask. UNPACK's `time_ref` is not yet validated against every mutation. Time advancement requires a new atomic storage action, immutable source archive, derived event rollup, cursor revision and idempotent retry semantics before activation. Entitlements remain Core-only, and JEV is not invoked by these four tools.

**Verification:** `test/four-tools.test.js` adds mocked contract tests for the four public tools, Core PACK, proposal staging and guarded time advancement. GitHub/Railway auto-deploy may be in progress; successful live MCP discovery, storage round-trip and CI test execution must be checked separately. Do not label this production-complete until those gates pass.

### Local pull and validation handoff (2026-10-16)

- Source branch: `main` at `House-Epoch/storyatom-cloud-mcp`. Four-tool surface and associated contract tests are committed. A subsequent fix prevents graph traversal from returning edges whose endpoint was excluded by the node budget.
- Local worker commands: `git clone https://github.com/House-Epoch/storyatom-cloud-mcp.git`; `cd storyatom-cloud-mcp`; `npm install`; `npm test`; `npm start`. Local server requires `DEV_MCP_TOKEN` for MCP requests; never commit secrets. `/healthz` is a process probe; `/readyz` checks the storage delegation.
- Deployment status is a separate acceptance gate from tests: the newest Railway build must finish and log a successful `storyatom_mcp_probe` and `storyatom_storage_probe` before live connection is called verified. No successful external ChatGPT connection has yet been established in this session.
- LAYA or another custom graph-classification model should be an **optional classifier/profiler adapter**: it can propose level assignments, candidate edges, time scopes, and evidence references, but it cannot own canonical truth or bypass revision-checked commits. Keep the same four MCP signatures. Evaluate it against a deterministic Core baseline with curated six-level story fixtures.

## Incremental Socratic Graph Loop (Core-first, 2026-10-16)

The **reasoning agent** interprets source material; Story Atom validates and persists canonical graph increments. Neither JEV nor Laya is needed for correctness. Repeat: (1) ground time/genre/theme, (2) resolve Level 2–3 foundations, (3) inspect existing Level 4 signposts, (4) propose evidence-backed new details and typed edges, (5) preview against a pinned graph revision, (6) commit through the existing two-stage mutation gate, (7) pack the new revision and repeat. Unknown roots, uncertain temporal anchors, and missing foundation links are explicit questions, not automatically invented facts.

`src/increment.js` implements deterministic preview checks for node classifications, temporal references, edge endpoints, stale node versions, missing root concepts and unresolved Level 1–3 links. The four-tool MCP signature remains stable except for an **additive** optional `preview_only` argument on `storyatom_unpack_commit` in `mode=propose`. Preview does not write. Structural failures block proposal; missing conceptual links return questions for the reasoning agent, rather than generating speculative edges. Server-side SQL validation and authorized commit remain the final authority.

**Still to implement/verify:** indexed time-aware retrieval beyond bounded snapshots; semantic entity resolution; source-span evidence validation; multi-pass story extraction quality; viewer disclosure enforcement; transactional time advancement; a real MCP round-trip and live regression suite. JEV may later compare alternative placements and sensitivity as an optional advisory verifier, not as an approval authority.

## Obsidian-Style Virtual Project Vault (Implementation checkpoint)

Each Story Atom project is a **logical MCP-instructed vault**. PostgreSQL remains the sole canonical writer; generated Markdown-like paths and backlinks are read-only projections. The same four MCP tools remain the public surface. `storyatom_contract(story_id)` and `storyatom_pack(...)` now include a `storyatom.vault-manifest/v1` projection with six level folders, stable note paths based on canonical node IDs, and inbound typed backlinks. The virtual paths are **not filesystem storage** and are not an independent source of truth.

**Stateless fresh-context test:** The runtime's internal MCP self-check has been updated to use the four public tools instead of deleted granular tools. It reads the pre-existing sample project `Verification Sample: The Memory Light` using `storyatom_contract`, `storyatom_pack` and read-only mutation preview, without depending on conversation memory. This is a **same-process fresh MCP request**, not a separately spawned ChatGPT conversation or an independently installed plugin. Confirm the latest Railway deployment's `storyatom_mcp_probe` log before treating the check as passed.

**Current limitations:** The vault manifest does not yet emit Markdown files or handle import/export reconciliation. Core PACK still returns a bounded graph snapshot rather than indexed, dependency-complete retrieval. Viewer disclosure is not yet fully enforced server-side. `storyatom_advance_time` remains guarded/noncommitting. A complete ingestion and graph-accuracy evaluation requires reviewed source material and ground-truth fixtures. Do not claim those capabilities have been verified from the manifest alone.

**Next evaluation:** When source material is provided, run fresh-session-style discovery → PACK → ChatGPT evidence-based extraction → incremental preview → authorized commit → revision-pinned recovery. Score temporal correctness, L1–L3 conceptual grounding, entity resolution, edge precision, evidence provenance, omissions, and viewer leakage. Preserve original source and independent evaluation labels; do not train on unreviewed model guesses.

## Open Design Decisions

The six-level ontology is agreed. The operational seeding contract above now defines the initial implementation boundaries and acceptance tests. Exact storage engine, API schemas, temporal coordinate encoding, thresholds, budgets, and deployment configuration remain implementation decisions to validate against these contracts before coding.

The role of Viewer is settled conceptually: **Viewer is a child of Perspective in Level 5 and directs delivery across the whole graph.**


## Conversation approval

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.

## Local development (dev mode)

`SA_DEV_USER` with no `SERVICE_TOKEN` is dev mode: tool calls without a token (`POST /mcp`, `POST /internal/sdk/mcp`) act as that user. With no Supabase variables the store is in memory; these variables make a local run keep its data and serve the Graph stream:

| Variable | Effect |
| --- | --- |
| `SA_DEV_USER=user_<name>` | Dev mode (never with `SERVICE_TOKEN` set). |
| `PORT` / `SA_PORT` | Listen port, default `3216`. |
| `SA_PUBLIC_URL` | The service's own origin. In dev mode it defaults to `http://localhost:<port>`, so `open_workspace` returns `_meta.stream` (`GET /sdk/graph-stream` with `Authorization: Bearer <token>`, `text/event-stream`). Plain http is accepted only for `localhost` / `127.0.0.1` in dev mode. |
| `SA_DEV_STORE_FILE=<path>` | Keeps the in-memory store in this file across restarts and crashes: an append-only JSONL journal of row changes (written before each write returns), replayed at start, compacted when superseded lines outweigh live ones; `<path>.lock` stops a second process using the same file. Refused when `SUPABASE_URL` + `SUPABASE_SECRET_KEY` or `SERVICE_TOKEN` are set. Keep it under `story-atom-data/` (gitignored): it holds local tokens too. |
| `SA_DEV_INTERNAL_TOKEN=<token>` / `SA_DEV_INTERNAL_TOKEN_FILE=<path>` | The dev internal link to a local Morpheus Wire (`service/sa/dev-link.mjs`): `/internal/*` accept this token, and the press forwards, media reads and native media bridge send it to `MW_INTERNAL_URL`, while dev mode stays on (`SERVICE_TOKEN` unset). Refused with `SERVICE_TOKEN`, without `SA_DEV_USER`, next to Supabase, under `NODE_ENV=production` or on Railway, or when `MW_INTERNAL_URL` is not a loopback origin. At least 32 characters; never logged. |

```powershell
$env:SA_DEV_USER = 'user_ejdev'; $env:SA_PORT = '3216'; $env:SA_DEV_STORE_FILE = 'story-atom-data/dev-store.jsonl'
# optional: link the local Morpheus Wire (scripts/dev-local.mjs started with DEV_SERVICE_TOKEN_FILE=.dev-local/story-atom-link.token)
$env:SA_DEV_INTERNAL_TOKEN_FILE = '..\morpheus-cloud-mcp-main\.dev-local\story-atom-link.token'; $env:MW_INTERNAL_URL = 'http://127.0.0.1:3217'
node service/server.mjs
```

The Graph Navigator widget (`dist/graph-widget.html`) is a build artifact; without it dev mode serves a placeholder page for the widget resource, and `tools/list` still answers. Build it with `npm ci --prefix display/graph-navigator --workspaces=false`, then `cd display/graph-navigator && npx vite build --config vite.sdk.config.ts && node sdk/build-html.mjs`.
