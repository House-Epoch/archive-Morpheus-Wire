# Lucid Lines — Clarifications (Single Source of Truth)

**Authority:** This document OVERRIDES conflicting logic in all other project documents including the operations flowchart, UI specs, and prior review notes. When any document contradicts a definition here, this document wins.

**Last Updated:** 2026-03-10

---

## CLR-001: Save / Warning / Continuity Pipeline

### Issue
The operations flowchart duplicates the save pipeline four times (base, `_1`, `_2`, `_3`) with identical node sequences. This creates the false impression of four separate operations.

### Decision
**This is ONE operation with FOUR entry points.** The save pipeline is a single reusable function.

```
ENTRY POINTS (4):
┌─────────────────────────────────────────────────────┐
│ 1. World Bible Edit    — user edits entity fields   │
│ 2. Chronograph Edit    — user edits point details   │
│ 3. Script Type/Edit    — user types in script view   │
│ 4. Point Rearrange     — user reorders points        │
└──────────────────┬──────────────────────────────────┘
                   │
                   ▼
        ┌─── SAVE PIPELINE (single operation) ───┐
        │                                         │
        │  1. Branch dirty graph state            │
        │     ├─ Field type = Story fields?       │
        │     │   → dirty Story Graph             │
        │     └─ Field type = World/Entity fields? │
        │         → dirty World Graph             │
        │                                         │
        │  2. Stage potential state                │
        │     (preview of what WILL change)        │
        │                                         │
        │  3. User triggers save                  │
        │                                         │
        │  4. Warning modal                       │
        │     "These changes may affect:           │
        │      Seasons, Scenes, Episodes,          │
        │      Entities — continue?"               │
        │                                         │
        │  5. User confirms → continue             │
        │                                         │
        │  6. Commit dirty fields                 │
        │     Write affected fields to active      │
        │     graph + continuity report            │
        │                                         │
        │  7. Display saved notification           │
        │                                         │
        │  8. Stage continuity fix suggestions     │
        │     (Haiku reviews conflicts/warnings,   │
        │      queues potential fixes)             │
        │                                         │
        │  9. Feed to Input Judge for indexing     │
        │     (updated context available for       │
        │      future Morpheus queries)            │
        └─────────────────────────────────────────┘
```

**Implementation rule:** One function/service, accepts `triggerContext` parameter. Pipeline logic does not branch on trigger — only the dirty graph classification (Story vs. World) matters internally.

**Continuity loop closure (CLR-008):** Approved fix suggestions from the Continuity Report input their changes back into this pipeline. The user edits or approves a suggestion → those changes enter step 1 as new dirty fields → full save pipeline runs again. The loop is: Save → Continuity Staging → User Reviews → Approved Fix → Save.

---

## CLR-002: Input Judge — Two-Phase Context Resolution

### Issue
The flowchart shows `inputJudgeAction` as a single opaque node. No visibility into HOW it selects context or WHY. Entity context and event chain context run as independent parallel paths that can't inform each other's relevance.

### Decision
**The Input Judge operates in two sequential phases using an LLM-driven index-then-pull pattern.** Phase 1 presents a names-only index to the LLM, which selects what to pull. Phase 2 extracts those specific fields into a context cache and submits the actual request.

```
REQUEST ARRIVES
(user question via Morpheus OR system trigger)
        │
        ▼
┌─── PHASE 1: INDEX ANALYSIS ("What do I need?") ─────────┐
│                                                           │
│  PRE-CONDITION: A Table Index exists for the project.     │
│  This is a names-only manifest of all available tables    │
│  and fields — NO values, just the schema structure.       │
│  Built once at project creation, updated on schema        │
│  changes (new entity, new point chain, etc.)              │
│                                                           │
│  Example Table Index (5 categories):                      │
│  ┌────────────────────────────────────────────────┐       │
│  │ ENTITY SCAFFOLD                                │       │
│  │  ├─ characters                                 │       │
│  │  │   ├─ characters.MeiLin.appearance.physiology│       │
│  │  │   ├─ characters.MeiLin.appearance.clothing  │       │
│  │  │   ├─ characters.MeiLin.psychology.motives   │       │
│  │  │   ├─ characters.MeiLin.psychology.behavior  │       │
│  │  │   ├─ characters.MeiLin.psychology.desires   │       │
│  │  │   ├─ characters.MeiLin.psychology.introspect│       │
│  │  │   ├─ characters.MeiLin.association.relations│       │
│  │  │   ├─ characters.MasterWen.psychology.motives│       │
│  │  │   └─ ...                                    │       │
│  │  ├─ world                                      │       │
│  │  │   ├─ world.principles                       │       │
│  │  │   ├─ world.era                              │       │
│  │  │   ├─ world.cultures                         │       │
│  │  │   └─ ...                                    │       │
│  │  ├─ locations                                  │       │
│  │  │   ├─ locations.JadeQuarter.cardinals        │       │
│  │  │   ├─ locations.JadeQuarter.structures       │       │
│  │  │   └─ ...                                    │       │
│  │  └─ props                                      │       │
│  │      ├─ props.nephritePendant.appearance       │       │
│  │      ├─ props.nephritePendant.action           │       │
│  │      └─ props.nephritePendant.purpose          │       │
│  │                                                │       │
│  │ NARRATIVE THREADS                              │       │
│  │  ├─ narratives.MainPlot (main, open)           │       │
│  │  ├─ narratives.MeisBetrayal (subplot, open)    │       │
│  │  ├─ narratives.JadeBureauCorruption (subplot)  │       │
│  │  ├─ narratives.FreedomTheme (thematic, open)   │       │
│  │  └─ ...                                        │       │
│  │                                                │       │
│  │ EVENT POINT CHAINS                             │       │
│  │  ├─ events.s1.ep1.scene1                       │       │
│  │  ├─ events.s1.ep1.scene2                       │       │
│  │  ├─ events.s1.ep2.scene1                       │       │
│  │  ├─ events.s1.ep3.scene2.beat3 ★SIGNALED      │       │
│  │  ├─ events.s1.ep3.scene2.beat7 ★SIGNALED      │       │
│  │  └─ ...                                        │       │
│  │                                                │       │
│  │ DIRTY FIELDS (only present for SUGGEST intent) │       │
│  │  └─ (list of fields that changed in this save) │       │
│  │                                                │       │
│  │ ACTIVE SCOPE                                   │       │
│  │  └─ (current point reference + parent chain)   │       │
│  └────────────────────────────────────────────────┘       │
│                                                           │
│  Inputs to LLM (Haiku):                                   │
│   • The Table Index (names only — lightweight)            │
│   • The user's request text                               │
│   • Current scope pointer                                 │
│   • Intent tag: ANSWER | SUGGEST | GENERATE               │
│                                                           │
│  LLM analyzes the index and returns a FIELD REQUEST:      │
│  a structured list of which tables/fields to pull.        │
│                                                           │
│  Example LLM output (Field Request Form):                 │
│  {                                                        │
│    "pull": [                                              │
│      "characters.MeiLin.psychology.motives",              │
│      "characters.MeiLin.association.relationships",       │
│      "characters.MasterWen.psychology.behavior",          │
│      "narratives.MeisBetrayal",                           │
│      "events.s1.ep3.scene2.beat1-4",                      │
│      "events.s1.ep3.scene2.beat3 ★SIGNALED",             │
│      "scope.current"                                      │
│    ]                                                      │
│  }                                                        │
│                                                           │
│  Phase 1 rules:                                           │
│  • ★SIGNALED points in scope are ALWAYS included          │
│    (Phase 1 must pull them regardless of relevance score)  │
│  • DIRTY FIELDS (for SUGGEST) are always included         │
│  • NARRATIVE THREADS are available for any pacing,         │
│    plot, or structure query                                │
│                                                           │
│  Cache check: Before calling LLM, check if identical      │
│  request+scope exists in cache with valid TTL.            │
│  If hit → skip both phases → return cached response.      │
└────────────────────────┬──────────────────────────────────┘
                         │
                         ▼
┌─── PHASE 2: FIELD EXTRACTION & LLM CALL ────────────────┐
│                                                           │
│  The Field Request Form from Phase 1 drives extraction:   │
│                                                           │
│  1. PULL: For each entry in the Field Request Form:       │
│     → Query DB for the actual field VALUES                │
│     → Load into a context cache / form                    │
│                                                           │
│  2. DEDUPLICATE: If the same entity data appears in       │
│     both an entity pull and an event chain pull,          │
│     keep the richer version, discard the duplicate        │
│                                                           │
│  3. ASSEMBLE: Build the context bundle:                   │
│     → Field values ordered by the LLM's pull priority     │
│     → Scope metadata (where the user is)                  │
│     → Intent tag (ANSWER / SUGGEST / GENERATE)            │
│     → Original request text                               │
│                                                           │
│  4. SUBMIT: Send assembled context + request to LLM:      │
│     → Model selected per intent (see CLR-004B)            │
│     → ANSWER → Sonnet (conversational)                    │
│     → SUGGEST → Haiku (pattern match) or Sonnet (creative)│
│     → GENERATE → Sonnet (prompt generation)               │
│                                                           │
│  5. CACHE: Store response keyed on request+scope+pulls    │
│                                                           │
│  6. RETURN: Response text + source citations               │
│     (which fields from the cache informed the answer)     │
└───────────────────────────────────────────────────────────┘
```

### CLR-002a: Phase 1 — LLM Index Analysis (DECIDED)

**Decision: LLM pre-call using a names-only Table Index.**

The system maintains a pre-built Table Index — a lightweight manifest of all available tables and field names with NO values. This index is cheap to include in a prompt (it's just a schema tree). The LLM (Haiku) reads the index + the user's request and returns a structured Field Request Form specifying exactly which fields to pull.

**Why this approach:**
- The Table Index is small (names only, no content) so the Phase 1 LLM call is fast and cheap
- The LLM understands natural language intent better than keyword matching — "What would Mei do if she found out about the betrayal?" correctly maps to `characters.MeiLin.psychology.motives` + `characters.MeiLin.psychology.behavior` + the relevant event chain, without needing hand-coded keyword rules
- The Field Request Form is structured (JSON), so the extraction in Phase 2 is deterministic — no ambiguity in what to pull
- As the schema grows (new entity types, new point chains), the Table Index updates automatically and the LLM adapts without code changes
- The same pattern works for all three intents (ANSWER, SUGGEST, GENERATE) — only the request text and intent tag change

**Table Index maintenance:**
- Built automatically at project creation from the schema
- Updated whenever:
  - Entity added/deleted (characters, locations, props, world fields)
  - Narrative thread added/resolved/abandoned (CLR-020)
  - Point chain created or restructured
  - User signals or unsignals a point (CLR-022) — ★SIGNALED flag toggles
  - Scope structure changes (new episode, new scene)
  - Save pipeline completes with dirty fields (DIRTY FIELDS section refreshes)
- Stored as a lightweight JSON/text file per project
- Versioned — if the index changes between a cache write and cache read, the cache entry is invalidated

**Table Index categories (5):**

| Category | What it contains | When Phase 1 uses it |
|----------|-----------------|---------------------|
| **Entity Scaffold** | Character, world, location, prop field paths (with instance names) | Every request — core world context |
| **Narrative Threads** | Thread names with type and status annotations | Pacing, plot, chronograph, and prompt-gen queries |
| **Event Point Chains** | Point paths with ★SIGNALED annotations on committed points | Story continuity, event-scoped queries |
| **Dirty Fields** | Fields changed in current save (SUGGEST intent only) | Continuity checking after save |
| **Active Scope** | Current point reference + parent chain | Every request — grounds the query location |

---

## CLR-003: Lowest Point Hierarchy — Parental, Top-Down

### Issue
The flowchart shows three hierarchy tiers mapped through confusing path-dependent routing. Different scene/panel nodes route to different tier setters based on which parent chain they came through.

### Decision
**The hierarchy is parental.** Different levels are shown fully in the flowchart because each level IS treated differently — context and changes propagate top-down from parent to children. The flowchart is correct in showing the full expansion; the tiers are NOT path-dependent bugs, they reflect that a Scene reached via `Series → Season → Episodes` has different parental context than a Scene reached via `Episode` directly.

**The lowest point hierarchy ALWAYS resolves to grain-level point groups:**

```
POINT HIERARCHY (parental, top → down):

  Series / Journey / Books       ── TOP TIER (structural)
       │                             Context: project-wide
  Season / Acts                      Changes: cascade down
       │
  Episode                        ── MID TIER (narrative)
       │                             Context: episode-scoped
  Scene                              Changes: cascade down
       │
  ┌────┴────────────────────────────────────────────┐
  │         LOWEST POINT HIERARCHY                   │
  │         (always open, always grain-level)         │
  │                                                   │
  │   Groups: Entry, Beat, Frame                      │
  │   → group INTO Panels (board view)                │
  │   → group INTO Scenes (script view)               │
  │                                                   │
  │   Frame contains (atomic fields):                 │
  │    ├─ Dialogue                                    │
  │    ├─ Visual                                      │
  │    ├─ Action                                      │
  │    └─ State                                       │
  └───────────────────────────────────────────────────┘

  CONTEXT INHERITANCE (top-down):
  A Beat at Series>Season1>Ep3>Scene2 carries the full
  parental context chain. Changes at Season level cascade
  down to all Episodes, Scenes, and grain points below.
  Changes at grain level flag upward for continuity review
  but do NOT auto-modify parents.
```

| Tier | Point Types | Context Scope |
|------|-------------|---------------|
| **Top** | Series, Journey, Books, Season, Acts | Project-wide. Changes here cascade to all children. |
| **Mid** | Episode, Scene | Episode-scoped. Scene is the pivot — everything below is grain. |
| **Low (Grain)** | Panel, Entry, Beat, Frame + fields | Always open. Editable workspace. Changes flag upward for continuity. |

**Panel and Scene are views of the same grain data,** not separate hierarchies. Editing a frame's dialogue in Script view updates the same data the Board view's panel references.

---

## CLR-004: Architecture Recommendations

### 4A: Unify Context Engine Entry Points

Collapse all Input Judge instances (`inputJudgeAction`, `inputJudgeAction_1`, `instanceInputJudgeAction`, `instanceInputJudgeAction_1`) to a **single Context Engine service** with typed request intents:

```
ContextEngine.resolve({
  intent: "ANSWER" | "SUGGEST" | "GENERATE",
  source: "morpheus_script" | "morpheus_chronograph" | "save_continuity" | "prompt_gen",
  scope: PointReference,
  request: string,
  chainPointer?: PointChain,
})
```

### 4B: Model Selection Table

| Intent | Task | Model | Reasoning |
|--------|------|-------|-----------|
| Phase 1 context selection | Analyze Table Index, return Field Request Form | **Haiku** | Fast, cheap — reading a names-only index and returning structured JSON |
| ANSWER (user question) | Conversational response with context | **Sonnet** | Quality + speed for chat |
| SUGGEST (continuity fix) | Pattern-match conflicts, propose edits | **Haiku** | Structured comparison, fast |
| SUGGEST (prompt generation) | Creative image/video/dialogue prompts | **Sonnet** | Needs creative quality |
| Ingestion (project init) | Infer story architecture from materials | **Opus** | Highest quality, one-time |

### 4C: Event Point Signals — Consolidate

One `setEventPoint` node, one signal type, three listeners (save pipeline, continuity checker, prompt scheduler).

### 4D: Prompt Feeds — Distinct Use Cases

Each prompt feed path is a **separate use case**, not duplication:
- **Visual → imagesprompt / videoprompt**: Data binding (schema) — defines which grain field maps to which prompt type
- **Dialogue → dialogueprompt**: Data binding (schema)
- **Panel → pageprompt**: Data binding (schema)
- **Agent pipeline → setPrompts → all prompt types**: Generation flow — runs through Input Judge when user triggers "Generate Prompts" or system auto-generates after save

These are different operations that happen to write to the same output slots.

---

## CLR-005: Auth Flow — Check Loop

### Issue
Line 247: `claudecliauthorizationth ==> claudecliauthorizationth` — self-referencing auth node.

### Decision
**This is an auth CHECK, not a bug.** The self-loop represents the authorization verification cycle: attempt auth → check result → if not resolved, re-check. The flow is:

```
Backend starts
  → Claude CLI auth check ←──┐
       │           │          │
       │      (re-check)──────┘
       │
       ├─ Success → Landing Page
       │
       └─ Failure → Browser redirect → User confirms → Landing Page
```

---

## CLR-006: Initial List Check — False Branch

### Issue
`rawStoryGraph → initialListCheck → True → setPoints` exists, but no False branch. What happens on non-first-time loads?

### Decision
**Add the False branch.** When the graph has already been populated (not first time):

```
initialListCheck
  ├─ True (first time)  → setPoints (populate from raw)
  │                      → setWorld  (populate from raw)
  │
  └─ False (existing)   → Load active graph state from DB
                         → Hydrate into current session
                         → Skip raw ingestion pipeline
                         → Go directly to project ready state
```

The False path is a fast load — no LLM inference, no ingestion. Just DB read → hydrate → render.

---

## CLR-007: Error Handling Paths

### Issue
The ingestion pipeline (upload → normalize → lint → LLM inference → populate) is happy-path only. No failure branches.

### Decision (suggested)
**Add error states at each pipeline stage with user-facing feedback:**

```
INGESTION ERROR HANDLING:

  uploadFiles
    └─ ERROR: unsupported format / corrupt file
       → Spinner shows "Upload failed: [reason]"
       → User returns to Idea Modal to re-upload

  normalizeMaterials (Replicate Isaac 0.1)
    └─ ERROR: image-to-text translation failure
       → Spinner shows "Could not process [filename]"
       → Skip failed file, continue with remaining
       → Flag skipped files in project notes

  lintSpellcheck
    └─ ERROR: critical formatting issues
       → Non-blocking: auto-fix where possible
       → Log fixes in project init report

  organizeAndRefine (Claude Opus inference)
    └─ ERROR: LLM timeout / API failure
       → Spinner shows "Inference taking longer than expected..."
       → Retry up to 2 times with backoff
       → After 2 retries: "Project created with partial structure.
         You can refine manually in World Bible."
       → Populate what was inferred, mark gaps

  worldBiblePopulate
    └─ ERROR: schema validation failure
       → Non-blocking: populate valid fields
       → Mark invalid fields as "needs review"
```

**Principle:** Never block project creation entirely. Degrade gracefully — partial population with flagged gaps is better than a dead spinner.

---

## CLR-008: Continuity Loop Closure

### Issue
After `handleContinuityFlags → displaysContinuityReport → editsOrApprovesSuggestion`, the flow stops. No edge showing where approved fixes go.

### Decision
**Approved fixes input changes and save changes.** The approved fix enters the save pipeline (CLR-001) as new field changes:

```
Continuity Report displayed
  → User reviews flagged conflicts/warnings
  → User edits suggestion text OR approves as-is
  → Approved changes become new field inputs
  → Enter Save Pipeline at step 1 (branch dirty graph)
  → Full save cycle runs
  → New continuity check runs on the save
  → If clean → done
  → If new conflicts → Continuity Report updates
```

This is a recursive loop that converges: each save-and-check cycle resolves conflicts until the graph is clean.

---

## CLR-009: Terminology Fix — Psychology

### Issue
"Phycology" (study of algae) used throughout flowchart where "Psychology" is intended.

### Decision
**Fix to "Psychology" everywhere.** This affects: node labels, entity schema, database field names, API endpoints, and UI labels. Must be corrected before any of these are implemented.

Affected flowchart nodes: `phycology` (line 84), all edges referencing it (lines 435-451).

---

## CLR-010: Naming Convention Normalization

### Issue
Flowchart node IDs use inconsistent conventions: truncated names, missing camelCase, typos embedded in IDs.

### Decision
**Normalize all node IDs to camelCase `verbNounContext` pattern.** Apply consistently across all flowchart nodes, and carry this convention into code (component names, function names, database fields).

Examples of normalization:
| Current | Normalized |
|---------|-----------|
| `editsentityfiels` | `editEntityFields` |
| `claudecliauthorizationth` | `checkCliAuthorization` |
| `thesechangesmayeffectsea` | `displayChangeWarning` |
| `displaysavednotification` | `displaySaveNotification` |
| `editpointdetailspoint` | `editPointDetails` |
| `branchesnewgraphstateuns` | `branchDirtyGraphState` |
| `claudehaikustagepotentia` | `stageContinuityFixes` |
| `fromtheentitiesscaffoldw` | `queryEntityScaffold` |
| `whateventspointchainsare` | `queryEventPointChains` |
| `outputcontextrequestlist` | `outputContextRequestList` |
| `returnextractedfiledscha` | `returnExtractedFieldChains` |

---

## CLR-011: Typo Corrections

### Issue
Multiple typos in flowchart node labels.

### Decision
**Correct all typos:**

| Location | Current | Corrected |
|----------|---------|-----------|
| Node label (line 15) | `Edits Entity Fiels` | `Edits Entity Fields` |
| Node label (line 157) | `Repsonse` | `Response` |
| Node label (line 56) | `Cynlinder= DB` | `Cylinder = DB` |
| Node label (line 218) | `reate as you go` | `create as you go` |
| Node label (line 188) | `Fileds chains` | `Fields chains` |
| Node label (line 141) | `Tendenacies` | `Tendencies` |
| Node label (line 170) | `stroy card` | `story card` |
| Node label (line 84) | `Phycology` | `Psychology` |
| Node label (line 216) | `Actioni Shape` | `Action Shape` |
| Chronograph headers | `Chonograph` | `Chronograph` |

---

## CLR-012: Morpheus — Same Flow, Different Entries

### Issue
Two Morpheus paths exist: Script View inline goes direct-to-Claude, Chronograph chatbox goes through Input Judge. Appears inconsistent.

### Decision
**Same underlying flow, different entry points and UI presentation.** Both use the Input Judge (CLR-002) pipeline. The difference is the UI behavior:

**Script View Morpheus (inline):**
- Restricted to the inline section of the script
- Operates in an isolated modal
- User highlights text → invokes Morpheus → modal opens
- LLM call scoped to the highlighted section + immediate context
- Response injects suggested text directly into the highlighted section
- The user accepts, revises, or dismisses within the modal
- Isolated: changes are staged in the modal, not live-written

**Chronograph Morpheus (chatbox):**
- Full conversational chatbox
- Scope = current chronograph zoom level + selected data point
- Broader context window (can reference entire episode/season)
- Response is conversational — user reads, then manually applies insights
- Not inline — no direct text injection

**Both feed into the same Context Engine** (CLR-004A). The `source` parameter distinguishes them:
- `morpheus_script`: scope locked to highlighted section, response = injectable text
- `morpheus_chronograph`: scope = zoom level, response = conversational

---

## CLR-013: Point Hierarchy — Parental Top-Down Context

### Issue
Flowchart shows hierarchy tiers that appear path-dependent.

### Decision
**The hierarchies are parental.** The flowchart shows them fully because different levels ARE treated differently. Context and changes propagate top-down:

- **Top tier change** (e.g., Season renamed) → cascades to all Episodes, Scenes, grain points below
- **Mid tier change** (e.g., Scene restructured) → cascades to all grain points below
- **Grain tier change** (e.g., Dialogue edited) → flags UPWARD for continuity review but does NOT auto-modify parents

The full expansion in the flowchart is intentional — it documents that `Series → Season → Episodes → Scene` carries different parental context than `Episode → Scene` directly, which affects what the Input Judge includes in its context bundle.

---

## CLR-014: Project Scope — Defines Point Architecture

### Issue
The New Project modal shows a "Scope" dropdown (Series, etc.) whose role in the system isn't documented in the flowchart.

### Decision
**Scope defines the architecture of the project's points and signals.** When the user selects a scope during project creation, it determines:

- Which hierarchy tiers exist for this project
- What the top-level structural container is
- How the point tree is organized

| Scope Selection | Top Container | Hierarchy |
|----------------|---------------|-----------|
| Series | Series → Season → Episode → Scene → grain | Full television-style hierarchy |
| Film | Film → Act → Scene → grain | Condensed film hierarchy |
| Book | Book → Chapter → Scene → grain | Literary hierarchy |
| Comic | Volume → Issue → Page → Panel → grain | Visual hierarchy |

The scope is set ONCE at project creation and defines the point tree schema for the entire project.

---

## CLR-015: Scope Zoom — Hierarchy Tier View

### Issue
Chronograph and Script views show different zoom levels (Series, Season, Episode) but the transitions aren't modeled in the flowchart.

### Decision
**Scope zoom for both Scripts and Chronograph shows the tier of hierarchy.** The breadcrumb navigation (visible in UI as `Series > Season > Episode`) IS the scope zoom. Each zoom level:

- **Chronograph:** X-axis changes to show children of current tier (Seasons at Series zoom, Episodes at Season zoom, Beats at Episode zoom)
- **Scripts:** Content block changes to show the script at current tier granularity (outlines at Series zoom, episode scripts at Episode zoom, full beat-level prose at Scene zoom)

Navigation between tiers: user clicks a data point on Chronograph or a card in Script view to drill down. Breadcrumb allows drilling back up.

---

## CLR-016: Board Panel Numbering

### Issue
Comic board screenshot shows panels numbered 1.1, 1.3, 1.4, 1.5 — gap at 1.2.

### Decision
**Mockup only, not set.** The numbering in screenshots is placeholder. Final implementation will use sequential numbering based on panel order within the episode. Deleted panels renumber automatically.

---

## CLR-017: Journeys Tab

### Issue
"Journeys" appears as active nav tab but has no implemented flow.

### Decision
**Leads to Coming Soon page.** The tab is intentionally visible and clickable. It navigates to a Coming Soon landing page. This is correct behavior — the feature is planned but not yet built.

---

## CLR-018: Writer Prompts — Hierarchy-Scoped

### Issue
The Writer Prompts view has no frontend flow in the flowchart.

### Decision
**All prompt notation and scopes are defined by the points hierarchy, scoped down to use.** The Prompts tab renders prompt cards at the grain level, organized by the hierarchy: `Series > Season > Episode > Beat`. Each prompt card corresponds to a grain-level point and its associated prompt type (image, video, dialogue, page). The "Generate Prompts" button triggers the agent pipeline (CLR-004D) which runs through the Input Judge.

---

## CLR-019: Writer View = Script View

### Issue
The Writer sidebar with entity avatars and tags has no interaction paths modeled.

### Decision
**Writer IS the Script view.** The entity sidebar in Writer/Script view matches the UI as shown — it displays entities referenced in the current scope for quick reference. Match implementation to the UI screenshots. The sidebar is read-only context, not an interactive entity editor. To edit an entity, the user navigates to World Bible.

---

## CLR-020: Narrative Threads — First-Class Entities

### Issue
The Chronograph Narratives sidebar shows colored named threads but the data model relationship between narratives, the Entity Scaffold, and the Chronograph wasn't explicitly defined in the operations flowchart.

### Decision
**Narrative threads ARE first-class entities.** This is confirmed by the existing codebase:

- Extraction pipeline discovers narratives from scripts (`db-pipeline.ts`)
- Database has `insertNarrative` function
- Entity cache includes `narratives` alongside characters, locations, props
- IPC handlers wired: `entity:narratives`, `engine:narrative`
- Right sidebar has Narratives tab
- Narrative Engine computes 10 analysis dimensions

**Narrative data model (from extraction pipeline):**

| Field | Description |
|-------|-------------|
| **description** | What this story thread is about, referencing specific characters and locations |
| **type** | `main` (primary arc), `subplot` (secondary arc), or `thematic` (recurring theme) |
| **status** | `open` (active), `resolved` (concluded), or `abandoned` (dropped) |

**Narratives in the Chronograph:**
Each narrative thread renders as a colored swimlane line. The Narratives sidebar (right panel) lists all threads with their colors. The Chronograph is the planning surface where these threads are visualized, scheduled, and balanced.

**Relationship to Entity Scaffold:**
Narratives reference characters, locations, and factions from the Entity Scaffold. They are cross-cutting — a single narrative thread can involve multiple characters across multiple episodes. This is what makes them distinct from the parental hierarchy: narratives are horizontal (across time), while the point hierarchy is vertical (structural depth).

---

## CLR-021: Tension Y-Axis — Inferred, Not Manual

### Issue
The Chronograph Y-axis represents some form of intensity/tension but what drives the value wasn't documented.

### Decision
**Tension is inferred from ranking in the graph, relative from the last point's judgment.** The Narrative Engine computes tension — it is NOT manually set by the user dragging points up/down.

**How tension is calculated:**

```
For each point on a narrative thread:
  1. Analyze the grain-level content (beat/frame fields)
  2. Score dramatic intensity based on:
     → Content analysis (dialogue conflict, action stakes,
        emotional weight, revelation impact)
     → Relative positioning from the PREVIOUS point's score
        (tension changes are relative, not absolute)
     → Ranking within the graph (where this moment sits
        in the overall narrative structure)
  3. The score determines Y-position on the Chronograph
```

**The Narrative Engine already handles this** via its 10-step analysis: tension curves, narrative anchors, emotional throughline, pacing rhythm, conflict pairs. These feed the Y-axis values.

**Auto-recalculation:** When a user drags a plot point to a different X-position (rescheduling), or when grain content changes (via the save pipeline), tension auto-recalculates. The curve reshapes based on the new narrative ordering. This is documented in `decisions.json`: "drag-and-drop plot points between episodes; tension auto-recalculates."

---

## CLR-022: Signal Points — User-Committed Narrative Anchors

### Issue
The flowchart references `pointsSignals` and has a sticky note asking "what are signal points?" but doesn't define them.

### Decision
**Signal Points are user opted-in context commitments.** When a user "signals" a point, they are cementing that narrative event as a directed decision — it WILL happen.

**What signaling does:**

```
Regular point:
  → Exists in the graph
  → Can be rearranged, modified, or removed freely
  → Input Judge treats it as available context (normal weight)

Signaled point:
  → User has explicitly committed to this narrative event
  → It is CEMENTED — the story depends on this happening
  → Input Judge MUST detect signaled points in pulled context
  → Signaled points are treated as DIRECTED PRIORITY
     (higher weight in context assembly, Phase 2 of CLR-002)
  → Continuity checks treat signaled points as fixed anchors
     (changes that contradict a signaled point flag as conflicts)
```

**How the Input Judge handles signals:**
During Phase 2 field extraction (CLR-002), when the pulled context contains signaled points, they are:
1. Flagged in the context bundle as `{ signaled: true }`
2. Given priority ordering (appear first in the assembled context)
3. Included in the LLM prompt with a directive: "The following story events are confirmed by the author and must be treated as fixed narrative anchors"

**Use case:** The writer decides "Mei WILL discover Master Wen's betrayal in Episode 3." They signal this point. Now every Morpheus query, continuity check, and prompt generation that touches Episode 3's context treats that event as immovable truth. If the writer later edits something that conflicts with this signal, the continuity system flags it immediately.

---

## CLR-023: Chronograph Beat-Level Scheduling — Exclusive Bounce

### Issue
The scheduling constraint for narrative threads across the Chronograph needed definition — specifically, what "cannot happen at once" means and at which hierarchy level it applies.

### Decision
**Only at beat level is scheduling exclusive.** The beat-level Chronograph enforces that narrative events bounce — each beat carries one primary narrative moment. Above beat level, multiple narrative threads CAN touch the same point.

```
SCHEDULING RULES BY TIER:

  Series level (x-axis = Seasons):
    → Multiple narratives per season ✓
    → Each season can have all threads active
    → The lines show aggregate tension per thread per season

  Season level (x-axis = Episodes):
    → Multiple narratives per episode ✓
    → Each episode can have multiple thread touches
    → The lines show aggregate tension per thread per episode

  Episode level (x-axis = Beats):
    → ONE primary narrative event per beat ✗ (exclusive)
    → This creates the BOUNCE pattern:
      Beat 1: Main Plot
      Beat 2: Subplot A
      Beat 3: Main Plot
      Beat 4: Subplot B
      Beat 5: Thematic Thread
    → The bounce IS the pacing schedule
    → Narrative threads take turns at the beat level
    → This is what prevents "everything happening at once"
```

**The bounce pattern is the core Chronograph mechanic.** At beat level, you can see which narrative thread owns each beat. Rearranging points (`rearrangePoints → setPointSchedule`) changes which thread occupies which beat position, reshaping the pacing. The colored lines bouncing up and down across the beat x-axis IS the schedule — each peak on a thread's line is a beat where that thread is the primary narrative driver.

**Why this works:** In actual storytelling, a scene beat focuses on one thing at a time — you're either advancing the main plot, developing a subplot, or landing a thematic moment. The Chronograph makes this visible and plannable. Higher tiers (episodes, seasons) naturally contain multiple thread touches because they're containers holding many beats.

**Structural validation** (from `decisions.json`): The system detects open-ended plot lines, conflicting timing, and non-linear state changes. At beat level, if two threads both claim the same beat as primary, the Chronograph flags a scheduling conflict.

---

## CLR-024: Socket Scheduling — Beat Queue to Prompt Pipeline

### Issue
The flowchart shows `pointBoards → schedulePointsToSockets → lowestPointSwimlane → agentImagePrompt → InputJudge → processInParallel → setPrompts` but the purpose and trigger of the socket scheduling wasn't defined.

### Decision
**Socket scheduling pushes finalized beat-level content into the prompt generation pipeline in narrative order.**

```
TRIGGER: User finalizes point schedule (save pipeline completes)
    │
    ▼
schedulePointsToSockets
    │  Collects all grain-level points (beats) from the
    │  current scope in their scheduled order
    │  Pushes to WebSocket for real-time processing
    │
    ▼
lowestPointSwimlane
    │  Organizes beats by their narrative thread assignment
    │  Creates an ordered queue: beat-by-beat, thread-by-thread
    │
    ▼
agentImagePrompt
    │  For each beat in the queue:
    │  → Compile the grain fields (Visual, Dialogue, Action, State)
    │  → Generate an image prompt request (.md format)
    │
    ▼
InputJudge (CLR-002 two-phase)
    │  Phase 1: Analyze Table Index for context needed per prompt
    │  Phase 2: Pull fields, assemble, submit to LLM (Sonnet)
    │
    ▼
processRequestInParallel
    │  Multiple prompts can generate simultaneously
    │  (parallel LLM calls for independent beats)
    │
    ▼
setPrompts
    │  Write generated prompts to output slots:
    │  → imagesPrompt, videoPrompt, dialoguePrompt, pagePrompt
    │
    ▼
Board Image area (Chronograph UI)
    │  When user selects a beat on the Chronograph,
    │  the generated image for that beat displays
    │  in the Board Image panel (bottom-right)
```

**Why WebSocket:** Real-time feedback. As prompts generate for each beat in the queue, the Chronograph UI updates live — the Board Image area populates as results arrive, and prompt cards in the Prompts tab fill in progressively. The user doesn't wait for all prompts to complete before seeing results.

---

## CLR-025: Signal Point Notifications

### Issue
Signal point status (CLR-022) was not visible in the Table Index and had no notification mechanism. When a change conflicts with a signaled point, the user needs to know immediately — not just through the Continuity Report, but as an active notification.

### Decision
**Signal status is surfaced through notifications.** When any operation touches or conflicts with a signaled point, the system fires a notification.

```
SIGNAL NOTIFICATION TRIGGERS:

  1. CONFLICT DETECTED
     Save pipeline commits a change that contradicts a signaled point
     → Notification: "⚠ Change conflicts with signaled point:
        [Mei discovers betrayal — Ep3 Beat3]"
     → Severity: Warning (blocks auto-save, requires user decision)

  2. SIGNAL SET
     User signals a point
     → Notification: "★ Signaled: [point description]
        This is now a fixed narrative anchor."
     → Table Index updates: ★SIGNALED flag added
     → Cache invalidated for affected scope

  3. SIGNAL REMOVED
     User unsignals a point
     → Notification: "★ Unsignaled: [point description]
        This point is no longer a fixed anchor."
     → Table Index updates: ★SIGNALED flag removed
     → Cache invalidated for affected scope

  4. CASCADE IMPACT
     A top/mid tier change cascades down to a scope
     containing signaled points
     → Notification: "⚠ Cascade from [Season 1 rename]
        affects scope with signaled points:
        [Ep3 Beat3 ★, Ep3 Beat7 ★]"
     → Severity: Warning (user must review before committing)
```

**Notification delivery:** These feed into the existing notification system. The Continuity Report shows the detailed conflict analysis; the notifications are the immediate alert layer that ensures the user doesn't miss signal conflicts.

**Narratives ARE the lines.** The colored lines on the Chronograph are the narrative threads (CLR-020). Each line = one narrative. The bounce pattern at beat level (CLR-023) is how those lines interleave. The tension Y-axis (CLR-021) is how those lines rise and fall. The rest — entity context, event chains, prompt generation — all resolve from the existing Table Index categories and the two-phase Input Judge (CLR-002).

---

## Index (25 Clarifications — All Decided)

| ID | Topic | Status |
|----|-------|--------|
| CLR-001 | Save Pipeline = 1 operation, 4 entry points | **DECIDED** |
| CLR-002 | Input Judge = Two-phase: index-then-pull via LLM | **DECIDED** |
| CLR-002a | Phase 1: LLM analyzes names-only Table Index, returns Field Request Form | **DECIDED** |
| CLR-003 | Lowest Point Hierarchy = parental, top-down, always-open grain | **DECIDED** |
| CLR-004 | Architecture: unified engine, model table, signals, prompt feeds | **DECIDED** |
| CLR-005 | Auth Flow = intentional check loop | **DECIDED** |
| CLR-006 | Initial List Check: False branch = fast DB load | **DECIDED** |
| CLR-007 | Error Handling: graceful degradation at each pipeline stage | **DECIDED** |
| CLR-008 | Continuity Loop: approved fixes re-enter save pipeline | **DECIDED** |
| CLR-009 | Terminology: "Phycology" → "Psychology" | **DECIDED** |
| CLR-010 | Naming: normalize all IDs to camelCase verbNounContext | **DECIDED** |
| CLR-011 | Typos: 10 corrections listed | **DECIDED** |
| CLR-012 | Morpheus: same flow, script=isolated inline modal, chrono=chatbox | **DECIDED** |
| CLR-013 | Hierarchy: parental top-down, full expansion is intentional | **DECIDED** |
| CLR-014 | Project Scope: defines point architecture at creation | **DECIDED** |
| CLR-015 | Scope Zoom: hierarchy tier view for both Scripts and Chronograph | **DECIDED** |
| CLR-016 | Board Numbering: mockup only, not final | **DECIDED** |
| CLR-017 | Journeys: Coming Soon page, intentionally visible | **DECIDED** |
| CLR-018 | Writer Prompts: hierarchy-scoped, grain-level prompt cards | **DECIDED** |
| CLR-019 | Writer View = Script View, entity sidebar is read-only context | **DECIDED** |
| CLR-020 | Narrative Threads = first-class entities, typed (main/subplot/thematic) | **DECIDED** |
| CLR-021 | Tension Y-axis = inferred from content + relative ranking, not manual | **DECIDED** |
| CLR-022 | Signal Points = user-committed anchors, directed priority in Input Judge | **DECIDED** |
| CLR-023 | Beat-level scheduling = exclusive bounce, higher tiers allow multiple touches | **DECIDED** |
| CLR-024 | Socket scheduling = beat queue to prompt pipeline via WebSocket, real-time | **DECIDED** |
| CLR-025 | Signal Point Notifications = immediate alerts on signal conflicts/changes | **DECIDED** |
