# Feature Specifications — Lucid Lines AI

> **Authoritative spec** for extraction workflow, Chronograph interactions, session and version management, project initialization, collaboration model, and known engine constraints.
> Last updated: 2026-03-16

---

## 1. Extraction Workflow

### 1.1 Overview

The extraction workflow transforms raw prose or an uploaded file into the full Lucid Lines data model. It is implemented as a BullMQ pipeline triggered once at project creation (bootstrap) and on-demand via explicit Re-process actions. Stages execute sequentially; each writes to the database before the next begins. A user-facing confirmation gate pauses the pipeline between extract and enrich.

### 1.2 The Eight Stages

| # | Stage | Handler | Output |
|---|-------|---------|--------|
| 1 | **Upload** | `POST /projects` multipart handler | Raw file bytes stored; `sources.rawText` populated |
| 2 | **Validate** | `normalizeSourceText()` + `lintScript()` | Normalized plain text; format detected (`ScriptFormat`); lint warnings surfaced |
| 3 | **Parse** | `parseScriptAuto()` → `SceneFrame[]` | Structured scene/beat/frame breakdown; `sources.format` written |
| 4 | **Extract** | `stageExtractEntities()` → raw candidate builder | 520+ raw `EntityCandidate[]` with mention counts; pre-scoring |
| 5 | **Resolve** | `runResolve()` — type scoring + alias detection | `ScoredEntity[]` with confidence + `AliasGroup[]`; noise-tagged entries |
| 6 | **Enrich** | `stageEnrich()` → `EntityEnricher` + `GraphBuilder` + `stageWorldContext()` | `entity_fields` rows (LLM); `entity_relationships`; `world_context` row |
| 7 | **Cleanup** | `stageThreading()` + `stageExtractPoints()` + `stageGlyphing()` | `narrative_threads`, `thread_points`, `points` hierarchy, glyph chains |
| 8 | **Review** | `awaiting_confirmation` gate → `EntityConfirmationModal` | User-confirmed entity list submitted via `POST /jobs/{id}/confirm-entities` |

> **Stage ordering note:** Review (Stage 8 in the user-facing label sequence) executes as a gate *between* Extract/Resolve and Enrich internally. The job pauses at `awaiting_confirmation` after Resolve, resumes into Enrich after user confirmation, then proceeds to Cleanup automatically.

---

### 1.3 Stage 1 — Upload

Triggered from the New Project modal. Accepted file types: `.txt`, `.md`, `.fountain`, `.pdf` (max 50 MB enforced by `@fastify/multipart`).

- If a file is provided: `fileContent` (decoded UTF-8 string) is written to `sources.rawText`
- If only a pitch idea is provided: the pitch textarea text becomes `sources.rawText`
- `sources.format` defaults to `'prose'` until Stage 2 overrides it

---

### 1.4 Stage 2 — Validate

Handler: `normalizeSourceText()` + `lintScript()` + `detectFormat()` in `src/context_engine/extraction/scene-parser.ts`.

**Normalize steps:**
1. Strip BOM
2. Normalize line endings to `\n`
3. Trim excess whitespace (collapse runs of 3+ blank lines to 2)
4. Enforce UTF-8 encoding

**Format detection** (`detectFormat()`):

| Signal | Detected Format |
|--------|----------------|
| `INT.` / `EXT.` slug lines | `screenplay` |
| `##` / `###` headers + `:` speaker cues | `markdown_script` |
| `/s/` `/b/` `/f/` grain markers | `prose` |
| Section outline structures (numbered headings) | `document` |
| World-building dumps (lore terminology density) | `lore` |

**Lint warnings** (non-fatal, surfaced in pipeline logs):
- Unmatched speaker cues
- Empty scenes
- Truncated dialogue blocks
- Character name inconsistencies (e.g. "LYRA" vs "Lyra" in same document)

---

### 1.5 Stage 3 — Parse

Handler: `parseScriptAuto()` → `SceneFrame[]`

Auto-routes to one of five extractors based on detected format:

```
screenplay        → extract_pdf_screenplay()   — SLUG_RE + CHAR_CUE_RE
markdown_script   → extract_md_pitch()         — header + speaker parser
prose             → grain marker parser        — /s/ /b/ /f/ splits
document          → extract_txt_outline()      — episode/section markers
lore              → lore structure parser      — world entity blocks
```

`SceneFrame` fields:

```typescript
{
  scene_number:        number
  scene_heading:       string
  int_ext:             'INT' | 'EXT' | 'INT/EXT' | null
  location:            string | null
  time_of_day:         string | null
  characters_present:  string[]
  action_description:  string
  dialogue_lines:      DialogueLine[]   // { character, text, emotion }
  mood_keywords:       string[]
  raw_text:            string
}
```

**Grain point markers** (`/s/` scene, `/b/` beat, `/f/` frame) are the primary fine-grain division signals. Without them, the parser falls back to structural heuristics: paragraph breaks, dialogue block boundaries, and transition lines.

**PDF specifics (pdf-parse):**
- `page: number` and `char_offset: number` (page-relative) are preserved per point for source-location traceability
- False-positive fix: lines before the first slug match are skipped (`first_slug_found` flag) — prevents title cards like spaced lettering from being parsed as scene headings

---

### 1.6 Stage 4 — Extract

Handler: `stageExtractEntities()` — raw candidate builder in `src/context_engine/extraction/resolve-pipeline.ts`.

Produces `EntityCandidate[]` from two signals:
1. **Regex pass** — capitalized proper noun sequences (≥1 occurrence) from raw text
2. **Scene parser signal** — `characters_present[]` from each `SceneFrame`

Pre-scoring pool contains ~520 candidates for a typical TV season document. All true ground-truth entities are present at this stage; false positive rate is high (~85%) until Resolve reduces it.

---

### 1.7 Stage 5 — Resolve

Handler: `runResolve()` — three-pass noise reduction.

**Pass 1 — Type scoring (9+ signals per candidate):**

| Signal | What it detects |
|--------|----------------|
| `dialogue` | Name in speaker cue position |
| `caps_cue` | All-caps character cue format |
| `scene_header` | Name appears in slug line |
| `action_verbs` | Transitive verbs following the name |
| `prepositions` | Prepositions preceding the name (location indicator) |
| `faction_keyword` | Suffix keywords: Industries, Coalition, Corp, Agency |
| `noise` | Common word list membership |
| `min_mentions` | Frequency threshold (≥1 for short documents) |
| `title_prefix` | Dr., Captain, Commander prefix patterns |

Produces `ScoredEntity[]` with `confidence` (0.0–1.0) and `entityType` assignment.

**Pass 2 — Noise filtering:**
- Removes entities with `entityType = 'noise'` and `confidence ≥ 0.85`
- Preserves all ground-truth entities (no GT loss in testing)
- Reduces pool from ~520 to ~158

**Pass 3 — Alias detection:**
- String-similarity + co-occurrence merging → `AliasGroup[]`
- Example confirmed merges: `Suzu` ← `Suzu Li Huan`; `Lyron` ← `Captain Lyron`, `Commander Lyron Alsire`
- Threshold: ≥0.7 similarity for auto-merge; 0.5–0.7 surfaced as candidate merges for user review

---

### 1.8 Stage 6 — Enrich

Handler: `stageEnrich()` composed of `EntityEnricher` + `GraphBuilder` + `stageWorldContext()`.

**Entity enrichment (LLM — xAI Grok):**
- Per-entity LLM call: prose context window → synthesize `entity_fields` rows
- Character fields: appearance (hair, build, skin, clothing, vocal), psychology (motive, morale, introspect, outrospect, association), tendencies, language/speech patterns
- Location fields: type, era, architecture, environment, spatial context, materials
- Faction fields: purpose, alignment, structure, notable members
- Error handling: per-entity try/catch — failed enrichments log warn and leave fields empty; they do not fail the job

**Graph building:**
- Co-occurrence edge weights from shared scene presence
- Dialogue edge weights from direct interaction lines
- Importance scoring: combined mention frequency + scene centrality
- Output: `entity_relationships` rows with `relationshipType` and `weight`

**World context synthesis (LLM):**
- Single aggregate call over all scene frames + extracted entities
- Output: one `world_context` row per source covering era, culture, clothing norms, architecture, color palette, lighting style, mood, technology level/items, infrastructure, biome, climate, flora, time distribution

---

### 1.9 Stage 7 — Cleanup

Handler: `stageThreading()` + `stageExtractPoints()` + `stageGlyphing()`.

**Narrative threading:**
- LLM identifies distinct plot threads (protagonist arc, antagonist arc, subplots)
- Each thread assigned: name, description, threadType, hex color (stored in DB — not assigned by frontend)
- `thread_points` created: one `ThreadPoint` per thread-position pair, with `intensity` (0.0–1.5) and `position` (integer = scene boundary, decimal = beat sub-position)

**Point generation:**
- Produces the full CP3 / CP2 / CP1 / GP1 / GP2 / GP3 hierarchy from `SceneFrame[]`
- Every point stores: `sourceId`, `parentId`, `ordinal`, `breadcrumb`, `title`, `summary`, `prose`
- GP3 frame points store `FrameComponent[]` (dialogue / action / signals) with `speaker` and `ordinal`

**Glyph chaining:**
- Maps entity fields to glyph lookup tables (30+ tables in `auto-prompter.ts`)
- Produces `glyphChain: string[]` and `glyphPromptFragment` per entity
- Used downstream for image generation prompts

---

### 1.10 Stage 8 — Review (Entity Confirmation Gate)

The pipeline pauses at `awaiting_confirmation` after Stage 5 (Resolve). The frontend polls `GET /jobs/{id}` at 1500 ms intervals until this status appears, then opens `EntityConfirmationModal`.

**Modal contents:** Entity list from `GET /jobs/{id}/entities` — each row shows name, type, mention count, confidence score.

**Per-entity actions:**

| Action | Behavior |
|--------|----------|
| **Keep** | Default; entity proceeds to enrichment unchanged |
| **Remove** | Entity excluded from enrichment; soft-deleted |
| **Edit type** | Override the type assigned by resolve pipeline |
| **Merge into…** | Collapse into another entity; merged entity's mentions are attributed to the target |
| **Add** | Manually add an entity the extractor missed |

Submit → `POST /jobs/{id}/confirm-entities` with `EntityEdit[]` payload → pipeline resumes from Stage 6 (Enrich).

**Purpose:** Prevents enriching false-positive entities (~77% FP rate at SP4 pre-confirmation). User review reduces noise to near-zero before expensive LLM enrichment calls.

---

### 1.11 Auto-Save Parse (Writer View)

Distinct from the bootstrap pipeline. Triggered during CP1 prose editing.

```
User types
  → useAutoSave.trigger(content)
    → debounce 10 000 ms
      → PUT /sources/{id}  { rawText }
        → normalizeSourceText()
        → parseScriptAuto()  [scene parser only — no LLM, no entity extraction]
        → returns { sceneCount, entities[], beats[] }
          → frontend: update BeatHighlighter state
          → frontend: create SourceVersion snapshot
```

On component unmount (tab close, navigation away): `forceFlush()` fires immediately, bypassing the debounce — prevents data loss on close.

---

### 1.12 Re-Process (Selective Rerun)

Available in workspace toolbar. Exposes stage-level selection:

| Option | Stages triggered | When to use |
|--------|-----------------|-------------|
| Re-extract entities | extract + resolve | Entity list stale after prose edits |
| Re-enrich | enrich | Entity fields need refresh after confirmation |
| Re-build points | points (cleanup) | Point hierarchy out of sync with prose |
| Re-thread | threads (cleanup) | Narrative threads need recalculation |
| Full re-process | all | Major prose rewrite; rebuild everything |

---

## 2. Chronograph Interaction Model

### 2.1 Rendering Model

The Chronograph is a Recharts `LineChart`. Each narrative thread is one `<Line>` component. Thread colors come from `narrative_threads.color` in the database — deterministically assigned at thread creation, never computed on the frontend.

```
X-axis positions:  [1, 1.1, 1.2, 2, 2.1, 3, 3.1, 3.2 ...]
                    ^  ^--- beats within scene 1      ^-- scene 2
                    scene 1 boundary
```

Intensity (0.0–1.5) on the Y-axis reflects narrative weight at each position.

---

### 2.2 Selection States

| State | Trigger | Visual |
|-------|---------|--------|
| **Idle** | No thread selected (`activeThread = null`) | All lines at 70% opacity, dots `r=4` |
| **Active** | Click thread label or line | Active: full opacity, `strokeWidth=3`, neon dots `r=8`. Inactive: 4% opacity, dots `r=1.5` |
| **Deselect** | Click same thread again | Returns all lines to Idle state |
| **Hover** | Mouse over chart area | `hoveredPosition` updates; custom tooltip shows thread name + point label + intensity |
| **Playhead click** | Click chart position | `playhead` reference line moves; Details Panel updates |
| **Drill-down** | Click x-axis segment | `onDrillDown(position)` — navigates into that scope level |

**Multi-select:** Multiple threads can be active simultaneously. Each selected thread renders at full opacity with its color. Unselected threads remain faded (4% opacity) for context.

**Playhead:** White `<ReferenceLine>` at current position. Dot at playhead on each thread renders with a yellow halo ring (amber `#facc15` at 40% opacity) + neon dot. Drives the Details Panel: shows title + summary of point at that position + thread intensities for active threads.

---

### 2.3 Scope Modes

Controlled by a three-way scope toggle (`scene / beat / full`). Filters which x-axis positions are rendered:

| Mode | Positions shown | Use case |
|------|----------------|----------|
| `scene` | Integer positions only (1, 2, 3…) | High-level arc overview |
| `beat` | Integer + first decimal tier (1, 1.1, 1.2, 2…) | Beat-level narrative rhythm |
| `full` | All positions including sub-beats (1.11, 1.12…) | Dense structural inspection |

Scope mode is a view-only filter — it does not modify the underlying `ThreadPoint` data.

---

### 2.4 View Modes

Toggle between two primary views in the Chronograph panel:

| Mode | Content | Component |
|------|---------|-----------|
| **Chart** | Recharts `LineChart` with thread lines, tooltips, playhead | `ChronographChart` |
| **Document** | Scene/beat prose laid out as alternating-background text blocks | `DocumentView` — fetches `getSceneBeats(sourceId)` |

Document view renders GP1/GP2 content as a readable linear document. Beat boundaries are visually separated with the thread color assigned to threads present in that beat.

---

### 2.5 Thread Colors

Palette: vivid neons against dark background. Default assignment at thread creation:

| Thread type | Default color |
|-------------|--------------|
| protagonist | `#7c3aed` (purple) |
| antagonist | `#ef4444` (red) |
| subplot | `#06b6d4` (cyan) |
| romance | `#ec4899` (pink) |
| world | `#22c55e` (green) |
| faction | `#f97316` (orange) |

Colors are stored in `narrative_threads.color` and served by the API. Frontend never assigns colors.

---

## 3. Auto-Save

### 3.1 Debounce Behavior

Auto-save activates only within the CP1 Writer View (prose editing surface). It is not active in CP3/CP2 summary card views.

```
Keystroke received
  → useAutoSave.trigger(content)
    → reset 10 000 ms debounce timer
      → (if 10s elapses without new input)
        → PUT /sources/{id}  { rawText: currentContent }
```

The 10-second window restarts on every keystroke. A user who types continuously will not trigger save until they pause for 10 seconds.

### 3.2 What Runs on Auto-Save

Only the lightweight parse path — no LLM calls, no entity pipeline:

1. `normalizeSourceText()` — clean whitespace / encoding
2. `parseScriptAuto()` — scene parser only
3. Returns: `{ sceneCount, entities[], beats[] }` to frontend
4. Frontend updates `BeatHighlighter` state (GP2 color regions)
5. Frontend updates inline entity mention tags
6. Backend creates `SourceVersion` snapshot (full text + diff from prior version)

Full pipeline re-extraction (entity re-scoring, LLM enrichment, point generation, narrative threading) only runs on explicit **Re-process** action.

### 3.3 Force Flush on Close

When the Writer View component unmounts (user navigates away, closes tab, switches to a different view), `forceFlush()` fires immediately:

```typescript
useEffect(() => {
  return () => {
    if (isDirty) forceFlush()   // saves synchronously, bypasses debounce
  }
}, [])
```

This prevents losing the user's last < 10 seconds of edits when they leave the view.

### 3.4 Save States

| State | Indicator |
|-------|-----------|
| `idle` | No unsaved changes |
| `pending` | Debounce timer counting down |
| `saving` | PUT request in flight |
| `saved` | Last save succeeded (timestamp shown) |
| `error` | Save failed; retry queued |

---

## 4. Session Management

### 4.1 Authentication

- JWT-based, issued on successful login or register
- Token stored in `localStorage` under key `'token'`; user object under `'user'`
- All API calls attach `Authorization: Bearer <token>` header
- Token expiry: 7 days (`JWT_SECRET` env var, min 32 chars)
- On 401 response: frontend clears localStorage + AuthContext, redirects to `/login`

### 4.2 Session Lifecycle

```
App load
  → AuthProvider reads localStorage token
    → valid token → restore user context → redirect to Dashboard
    → missing / expired → show /login

Login (POST /auth/login) or Register (POST /auth/register)
  → server issues { token, user }
    → store token + user in localStorage + AuthContext
    → redirect to Dashboard

Logout
  → clear localStorage ('token', 'user')
  → clear AuthContext
  → redirect to /login
```

### 4.3 Protected Routes

All workspace routes require authentication. `<ProtectedRoute>` wraps them, redirecting to `/login` if `AuthContext.user` is null:

```typescript
// Route structure
/login              — public
/register           — public
/                   → ProtectedRoute → Dashboard
/projects/:id       → ProtectedRoute → Workspace
/projects/:id/init  → ProtectedRoute → ProjectInit (pipeline progress)
```

### 4.4 Version History

Every successful `PUT /sources/{id}` auto-save creates a `SourceVersion` snapshot:

```typescript
interface ScriptVersion {
  id: string
  sourceId: string
  versionNumber: number   // auto-increment per source
  content: string          // full text snapshot
  diff: string | null      // unified diff from prior version
  createdAt: string
}
```

**Browsing versions:** Writer View toolbar exposes a version history panel. `GET /sources/{id}/versions` returns `SourceVersionPreview[]` (id, versionNumber, first ~200 chars preview, createdAt).

**Revert:** `POST /sources/{id}/revert/{versionId}`
1. `sources.rawText` replaced with version's content
2. New `SourceVersion` created recording the revert event
3. Scene parser runs to update beat highlights
4. Full pipeline re-extraction is **not** triggered automatically — user can initiate Re-process manually

---

## 5. Project Initialization Flow

### 5.1 New Project Modal

Opened via **+ New Project** button on Dashboard. Fields:

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| Project name | Text input | Yes | — |
| Project type | Radio group | No (defaults to `series`) | series / feature / short\_film / comic\_book / novel / book |
| Pitch idea | Textarea | No | Seeds source content if no file |
| File upload | File input | No | `.txt`, `.md`, `.fountain`, `.pdf` |

On submit → `POST /projects` with:
```json
{
  "name": "...",
  "projectType": "series",
  "pitchText": "...",
  "fileContent": "...",
  "fileName": "inter-knotted-s1.txt"
}
```

Response: `{ project, source, job }` — `job.id` used for polling.

### 5.2 Initialization Loading Screen

After creation, redirect to `/projects/{id}/init`. `ProjectInit` page renders `PipelineProgress`:

```
Polls GET /jobs/{jobId} every 1500ms
  → renders PipelineStageRow per stage with status icon
  → status = 'awaiting_confirmation' → open EntityConfirmationModal (pauses poll)
  → status = 'completed'             → redirect to /projects/{id} (Workspace)
  → status = 'failed'                → show error message + Retry button
```

**Pipeline stage display labels:**

| Stage key | User-facing label |
|-----------|------------------|
| `ingest` | Parsing script |
| `extract` | Extracting entities |
| `awaiting_confirmation` | Awaiting your review |
| `enrich` | Enriching entities |
| `world` | Building world context |
| `threads` | Threading narratives |
| `points` | Generating point hierarchy |
| `glyphs` | Mapping glyph chains |
| `images` | Generating portraits |

### 5.3 Entity Confirmation Modal (Gate)

Appears when `job.status = 'awaiting_confirmation'`. Workflow:

1. `GET /jobs/{jobId}/entities` → render entity list
2. Each entity row: name, type badge, mention count, confidence bar
3. User applies actions: Keep / Remove / Edit type / Merge into… / Add manual
4. Submit → `POST /jobs/{jobId}/confirm-entities` with `EntityEdit[]`
5. Modal closes; pipeline resumes; polling restarts

This gate is the single biggest quality lever in the pipeline — it filters the ~77% false positive rate from raw entity extraction down to near-zero before expensive LLM enrichment.

### 5.4 Workspace Entry

On pipeline completion the user lands in the Workspace at CP3 scope (project root). The Chronograph shows all narrative threads. Script view shows CP2 summary cards (seasons / acts / chapters). The user drills down by clicking cards or Chronograph x-axis segments.

---

## 6. Collaboration Model

### 6.1 Current Model — Single User (Phase 1)

Projects are owned by a single user via `projects.user_id FK → users.id`. All project data is scoped to that user's JWT. There is no sharing, no guest access, and no public URLs in Phase 1.

Conflict resolution at the auto-save granularity: last-write-wins per 10-second window. Acceptable for single-user because concurrent edits cannot occur.

Morpheus (AI copilot) conversation history is stored in component state only — `MorpheusMessage[]` in the `MorpheusPanel` component. No server-side chat persistence. Each workspace session starts a fresh Morpheus context. Context passed per request: `{ projectId, sourceId, activePointId, recentMessages }`.

### 6.2 Phase 2 Extension Points

The database schema includes forward-compatible structures for multi-user collaboration:

**Project sharing table (to be added):**
```sql
project_collaborators (
  project_id  uuid  REFERENCES projects(id),
  user_id     uuid  REFERENCES users(id),
  role        text  -- 'viewer' | 'editor' | 'owner'
)
```

**Conflict resolution upgrade path:**
- Phase 1: last-write-wins at 10s granularity
- Phase 2: Operational Transform or CRDT (Yjs) for real-time co-editing in Writer View
- The `SourceVersion` diff chain is already structured to support OT merge operations

**Presence (Phase 2):**
- WebSocket-based cursor presence in Writer View via Fastify's `@fastify/websocket` plugin (already installed in the plugin stack)
- Cursor broadcast: `{ userId, userName, position: { line, char } }`

**Morpheus history persistence (Phase 2):**
```sql
morpheus_sessions (
  id          uuid  PRIMARY KEY,
  source_id   uuid  REFERENCES sources(id),
  user_id     uuid  REFERENCES users(id),
  messages    jsonb,  -- MorpheusMessage[]
  created_at  timestamptz,
  updated_at  timestamptz
)
```

### 6.3 Scope of Phase 1 Authorization

JWT authorizes the authenticated user as sole owner. No role system is evaluated in Phase 1. All `authenticate` middleware checks: token valid + `userId` matches resource owner. Phase 2 middleware will add collaborator role lookup before the ownership check.

---

## 7. Known Constraints from Entity Discovery

Derived from the entity discovery diagnostic report (source: `inter-knotted-s1.linted.txt`, ground truth: 10 characters, 6 locations, 2 factions).

### 7.1 False Positive Rate

| Pipeline Point | Total Entities | False Positives | FP Rate |
|---------------|---------------|-----------------|---------|
| SP3 — pre-scoring (raw candidates) | 520 | 445 | 85.6% |
| SP4 — after type scoring | 168 | 131 | 78.0% |
| SP5 — after noise filter | 158 | 121 | 76.6% |
| SP6 — after alias detection | 158 | 121 | 76.6% |
| SP2 — seeded extraction (ground truth names given) | 16 | 0 | 0.0% |

**Implication:** The entity confirmation gate (Stage 8) is not optional — it is the mechanism that brings effective FP rate to near-zero before enrichment.

### 7.2 Specific Known Gaps

**Lowercase location names:**
- `tailor shop`, `remote island`, `yacht` — all missed at SP4/SP5/SP6
- Root cause: capitalization heuristic in the candidate builder requires proper noun casing
- Resolution path: context-window location detection (preposition + noun phrase NER); supplement with LLM pass in enrichment stage

**Character type misclassification:**
- `Lyra` typed as `location` (conf=0.85) — scene header bleed (name appears in slug line context)
- `Petey` typed as `location` (conf=0.60) — preposition signal triggering false location score
- Root cause: `scene_header` signal weight is too aggressive when character names appear near location fields
- Resolution path: add dialogue presence as a blocking character signal; lower scene_header weight for names with strong dialogue evidence

**Faction fragmentation:**
- `Saber Industries` / `Magla Coalition` detected correctly but as type `faction` (conf=0.90)
- `Hitoshi Industries` incorrectly detected as a faction (Hitoshi is a character, not an org)
- Root cause: `faction_keyword` suffix (`Industries`) triggers regardless of whether the base name is a person
- Resolution path: cross-reference faction candidates against confirmed character names; suppress faction score when base name is a known character

**Alias detection gaps:**
- `Hitoshi` / `Saber` not merged — co-occurrence evidence insufficient (different scene contexts)
- `Dr. Wanatabe` / `Dr. Watanabe` — spelling variant not merged (Levenshtein distance triggers candidate but fails threshold)
- Resolution path: fuzzy phonetic matching (Soundex/Metaphone) for the title-prefix name case; explicit co-reference window for same-scene different-spelling matches

**Minimum mentions threshold:**
- `minMentions = 2` causes loss for characters with sparse mentions in short documents
- Resolution path: use `minMentions = 1` for candidate pool; apply stricter confidence scoring at SP4 rather than filtering at extraction

### 7.3 Pipeline Port Gaps (TS vs Python POC)

| Gap | Status | MVP Impact |
|-----|--------|-----------|
| `glyph_renderer.py` — PNG legend rendering | Not ported | Low — visual output only; core logic unaffected |
| `renderLibraryLegend()` / `renderJobLegend()` in `library.ts` | Not ported | Low — visual legends only |
| `run_basic_pipeline` CLI demo runner | Partial | Medium — no standalone test without job queue |
| `compare_entity()` / `get_world_xml()` DB helpers | Missing | Low — diagnostic utilities, not user-facing |
| Extended clothing glyph tables (`CLOTHING_ACCESSORY_GLYPH` etc.) | Unverified | Medium — glyph chain completeness |
| `SCENE_INTENSITY_MAP` / `NARRATIVE_BEAT_MAP` | Not in TS exports | Medium — Chronograph intensity accuracy |

**MVP blocker status:** None of the above gaps block core functionality (extraction → enrichment → point hierarchy → Chronograph). The missing items affect visual legend output and diagnostic tooling only.

### 7.4 Entity System Design Constraints

- **One active source per workspace:** The workspace operates on a single `sourceId` at a time. Multi-source comparison is a future feature (data model supports it via `sources.projectId` FK).
- **Glyph chains are static post-enrichment:** Glyphs are assigned during Stage 7 and stored in `entity_glyphs`. They are not recalculated on every prose edit — only on explicit Re-enrich.
- **World context is a single aggregated row:** One `world_context` per `sourceId`. Multiple conflicting world signals in the prose produce a synthesized average; granular per-scene world state is not tracked in v1.
- **Thread intensity is LLM-assigned:** `thread_points.intensity` values come from the LLM narrative threading call. There is no user-facing intensity editor in v1.
- **Image generation is portrait-only in v1:** `entity_images` stores character/location portrait images generated via Replicate. Scene image generation (frame-level) is deferred to the Lucidboard media pipeline (Prompts → Board views).

---

*Spec synthesized from: `product-spec.md`, `blueprint-feature-specifications.md`, `blueprint-data-models.md`, `blueprint-backend-services.md`, `entity-discovery-report.md`, `gap-report.md`.*
