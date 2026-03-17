# Graph Extension Proposal — Backing the 7 Empty UI Tabs

**Date:** 2026-03-14
**Scope:** Character tabs (General, Tendencies, Language) + World tabs (Technology, Events, Flora, Clocks)

---

## Context

The UI has two groups of tabs that currently render empty or placeholder content:

- **Character entity detail** (shown when a character entity is selected in World view): `EntityDetail` renders sections from `entity.fields` keyed by name. Currently the only data that arrives is raw mention count — no synthesized prose fields.
- **World panel** (World sidebar view, sub-tabs row): Currently Characters | Locations | Factions | Props. Technology, Events, Flora, Clocks don't exist yet as tabs.

The existing pipeline already extracts or can produce all of this data — the gaps are in (a) what Grok is asked to synthesize, (b) what gets persisted to DB, and (c) missing aggregation passes.

---

## Tab-by-Tab Breakdown

### CHARACTER: General

**What the UI needs:**
- `summary` — 1–2 sentence character overview (who they are, their role)
- `appearance` — prose paragraph: hair, build, skin, clothing combined
- `psychology` — personality, motivations, inner conflict

**What the pipeline already has:**
- `entity-enricher` Stage 4b (Grok synthesis) already produces `hairColor`, `build`, `skin`, `clothing`, `clothingStyle`, `era` as structured fields — but stores them flat in `entityFields`, not as prose paragraphs
- `entity-enricher` produces `dynamics` and `narrativeDevice` keywords that feed psychology
- `worldContext` (era, culture, mood) is available as Grok prompt context

**What's missing:**
- Grok prompt doesn't ask for `summary`, `appearance` (prose), or `psychology` prose fields — only structured discrete values
- `entityFields` has rows for discrete values (hairColor=black) but no synthesis rows (appearance="tall figure in dark clothes...")
- Bootstrap pipeline doesn't persist entity fields to DB at all yet (they exist in the pipeline result but aren't written to `entity_fields` table)

**Required changes:**
1. Extend Grok synthesis prompt to request three prose fields: `summary`, `appearance`, `psychology`
2. Bootstrap job writer: after enrichment, insert all entity fields into `entity_fields` table
3. `GET /entities/:entityId` API: join and return `entityFields` as a keyed record (this is already in the API shape, just needs data)

---

### CHARACTER: Tendencies

**What the UI needs:**
- Behavioral patterns: what the character consistently does
- Recurring props they carry
- Spatial habits (where they tend to operate)
- Scene role (hero, antagonist, mentor, etc.)

**What the pipeline already has:**
- `entity-extractor` already extracts: `dynamics` (authority, tension, intimate, playful), `spatialContext`, `props[]`, `narrativeDevice`
- These are collected from keyword vocabulary scans across all evidence windows

**What's missing:**
- No `tendencies` prose field synthesized by Grok
- Discrete extracted values (dynamics=authority, narrativeDevice=mentor) are not composed into a readable paragraph

**Required changes:**
1. Add `tendencies` to the Grok synthesis request: "Given this character's scene dynamics, props, and spatial habits, write a 2–3 sentence description of their behavioral tendencies"
2. Pass `dynamics`, `spatialContext`, `props`, `narrativeDevice` extracted values into the Grok prompt context for this character
3. Store result in `entity_fields` as `fieldName='tendencies'`

---

### CHARACTER: Language

**What the UI needs:**
- Vocal style description (formal, clipped, verbose, poetic, etc.)
- Representative dialogue samples
- Speech patterns (who they speak to, how often, in what emotional register)

**What the pipeline already has:**
- `entity-extractor` extracts `vocalStyle` keyword (formal, casual, military, verbose, clipped, poetic, archaic, slang)
- `frameComponents` table stores `dialogue` rows with `speaker` and `content` — actual lines from the script
- `entity-evidence` stores context windows around each mention

**What's missing:**
- No `language` prose field synthesized by Grok
- `frameComponents` not populated yet (point-engine not wired into bootstrap)
- Dialogue lines per character are available from `SceneFrame.dialogue_lines` during pipeline run but not passed back to the enricher

**Required changes:**
1. During entity enrichment (Stage 4a), collect all `DialogueLine` entries where `speaker` matches the entity name — already accessible from `SceneFrame[]` input
2. Add `language` to Grok synthesis request: "Based on these dialogue lines and vocal style keyword, describe this character's speech patterns in 2–3 sentences." Include up to 5 representative dialogue lines in the prompt
3. Store result in `entity_fields` as `fieldName='language'`
4. (Optional but high value) Store top 3 dialogue samples as additional `entityFields` rows: `fieldName='dialogue_sample_1'`, etc.

---

### WORLD: Technology

**What the UI needs:**
- Tech level label (pre-industrial, modern, near-future, post-apocalyptic, etc.)
- Key technology items mentioned (computers, vehicles, weapons systems, infrastructure)
- Architecture/infrastructure style as it relates to tech

**What the pipeline already has:**
- `worldContext.era` captures broad era (medieval, industrial, future) from entity-enricher Grok synthesis
- `worldContext.architectureStyle` captures construction style
- `entity-extractor` has `ERA_KEYWORDS` vocabulary that catches era signals

**What's missing:**
- No technology-specific keyword vocabulary in `entity-extractor`
- `worldContext` has no tech-specific columns
- No Grok synthesis pass targeting technology as a domain

**Required changes:**

Schema — add to `world_context` table:
```sql
technology_level  varchar(255)   -- 'pre-industrial' | 'modern' | 'near-future' | 'post-apocalyptic' | etc.
technology_items  text           -- prose: "Pulse rifles, hover transports, neural interfaces"
infrastructure    text           -- prose describing built environment tech
```

Pipeline:
1. Add `TECHNOLOGY_KEYWORDS` vocabulary to `entity-extractor`: computers, spacecraft, firearms, vehicles, infrastructure terms, energy sources
2. In entity-enricher Grok world-context synthesis, add: "Describe the technology level and key technological artifacts present in this world"
3. Persist `technologyLevel`, `technologyItems`, `infrastructure` into `world_context` table
4. New API endpoint: `GET /sources/:sourceId/world` returning full `worldContext` record
5. New UI sub-tab `technology` in `WorldView` — renders `worldContext.technologyLevel` + `worldContext.technologyItems`

---

### WORLD: Events

**What the UI needs:**
- Ordered list of key story events (plot beats, turning points)
- Each event: title, scene number, characters involved, location, mood
- Filterable by character or location

**What the pipeline already has:**
- `points` table is fully schema-ready: stores CP/GP hierarchy with title, summary, ordinal, characters
- `point-engine` (`structure/point-engine.ts`) exists and builds point hierarchy from scenes
- `pointCharacters` table links events to entities
- `grok_event_inference_test.py` (reference) shows a Grok prompt that extracts STORY POINTS, SCENES, FRAMES with exact output format needed

**What's missing:**
- Bootstrap job doesn't call point-engine or persist results to `points` table
- No `GET /sources/:sourceId/events` API endpoint
- The `jobs` table has no `stage` field (it's referenced in Workspace.tsx but not in schema — minor gap)

**Required changes:**

Pipeline:
1. In bootstrap job (`src/jobs/bootstrap.ts`), after enrichment: call point-engine with `SceneFrame[]`, generate GP1 (scene-level) points
2. For each GP1 point, insert into `points` table with `pointClass='grain'`, `grainLevel=1`, characters from `charactersPresent`
3. Insert into `pointCharacters` for each character in the scene
4. For coarse structure (CP1 acts), optionally run a Grok pass to identify act breaks

API:
1. `GET /sources/:sourceId/events` — return `points` where `grainLevel=1` ordered by `ordinal`, joined with `pointCharacters → entities`

UI:
1. New `events` sub-tab in `WorldView` — renders a scrollable timeline list
2. Each event card: scene number, title/summary, character tags, location

---

### WORLD: Flora

**What the UI needs:**
- Natural world description: biome, climate, plant life
- Specific flora mentioned (trees, vines, crops, etc.)
- Environmental mood (lush, barren, overgrown, pristine, etc.)

**What the pipeline already has:**
- `scene-parser` captures `action_description` and `mood_keywords` per scene — these often contain environmental cues
- `LOCATION_TYPE` vocabulary has: 'forest', 'mountain', 'desert', 'ocean', 'field' — catches biome at a coarse level
- `worldContext.mood` and `worldContext.colorPalette` partially touch environmental feel

**What's missing:**
- No flora/biome-specific keyword vocabulary
- No `worldContext` fields for natural world data
- No Grok synthesis targeting the natural world

**Required changes:**

Schema — add to `world_context` table:
```sql
biome           varchar(255)   -- 'temperate_forest' | 'arid_desert' | 'tropical' | 'tundra' | etc.
climate         varchar(255)   -- 'wet' | 'dry' | 'cold' | 'temperate' | 'extreme'
flora_desc      text           -- prose: "Dense canopy of ancient oaks, undergrowth thick with fern"
natural_mood    varchar(255)   -- 'lush' | 'barren' | 'overgrown' | 'pristine' | 'blighted'
```

Pipeline:
1. Add `FLORA_KEYWORDS` vocabulary: forest, jungle, canopy, undergrowth, fern, oak, vine, meadow, grassland, savanna, tundra, swamp, marsh, reef, etc.
2. Add `CLIMATE_KEYWORDS`: tropical, arid, temperate, arctic, humid, dry
3. In entity-enricher Grok world-context synthesis, add: "Describe the natural environment: biome, climate, and notable plant life"
4. Scan `action_description` fields from all scenes for flora keyword hits before Grok call (same pattern as entity-extractor vocabularies)
5. Persist to new `world_context` columns

---

### WORLD: Clocks

**What the UI needs:**
- Time-of-day distribution across all scenes (bar chart or pie)
- Scene count per time slot: day, night, morning, dusk, afternoon, unspecified
- Potentially: time-of-day per character (when does each character appear)

**What the pipeline already has:**
- `scene-parser` extracts `time_of_day` for every `SceneFrame` — values: 'night', 'day', 'morning', 'dusk', 'afternoon', or empty string
- This data is 100% available during bootstrap — it's pure regex extraction, no LLM needed

**What's missing:**
- Parsed `SceneFrame[]` is not persisted — scenes are processed in memory and discarded after enrichment
- No aggregation of time-of-day counts
- No API endpoint or DB storage for time distribution

**Required changes:**

Option A (minimal — no new table): Store aggregated stats in `worldContext`:
```sql
-- add to world_context:
time_distribution  jsonb  -- {"day": 12, "night": 8, "morning": 3, "dusk": 2, "afternoon": 5, "unspecified": 1}
```

Option B (richer — store raw scenes): New `scene_frames` table:
```sql
CREATE TABLE scene_frames (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id    uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  scene_number integer,
  location     varchar(512),
  int_ext      varchar(16),     -- 'INT' | 'EXT' | 'INT/EXT'
  time_of_day  varchar(64),
  characters_present  text[],   -- array of character names
  mood_keywords       text[],
  ordinal      integer,
  created_at   timestamp DEFAULT now()
);
```

**Recommendation:** Start with Option A (aggregated jsonb). Option B is needed if we want per-scene character filtering but is a larger lift.

Pipeline:
1. After scene-parse, count `time_of_day` values across all `SceneFrame[]`
2. Store JSON tally in `worldContext.timeDistribution`
3. API: include `timeDistribution` in `GET /sources/:sourceId/world` response

UI:
1. New `clocks` sub-tab in `WorldView`
2. Recharts `BarChart` with time slots on x-axis, scene count on y-axis (reuse Recharts already used in Chronograph)

---

## DB Schema Additions Summary

### Extend `world_context` table

```typescript
// Add to worldContext in schema.ts:
technologyLevel:  varchar('technology_level', { length: 255 }),
technologyItems:  text('technology_items'),
infrastructure:   text('infrastructure'),
biome:            varchar('biome', { length: 255 }),
climate:          varchar('climate', { length: 255 }),
floraDesc:        text('flora_desc'),
naturalMood:      varchar('natural_mood', { length: 255 }),
timeDistribution: jsonb('time_distribution'),  // {day: N, night: N, ...}
```

### New `scene_frames` table (Phase 2, optional)

```typescript
export const sceneFrames = pgTable('scene_frames', {
  id:                 uuid('id').primaryKey().defaultRandom(),
  sourceId:           uuid('source_id').notNull().references(() => sources.id, { onDelete: 'cascade' }),
  sceneNumber:        integer('scene_number'),
  location:           varchar('location', { length: 512 }),
  intExt:             varchar('int_ext', { length: 16 }),
  timeOfDay:          varchar('time_of_day', { length: 64 }),
  charactersPresent:  text('characters_present').array(),
  moodKeywords:       text('mood_keywords').array(),
  ordinal:            integer('ordinal'),
  createdAt:          timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
});
```

### Entity fields (no schema change)
`entity_fields` table already handles all character tab data via key-value rows. New fieldNames needed:
- `summary`, `appearance`, `psychology`, `tendencies`, `language` — just need Grok to produce and bootstrap to persist them.

### `jobs` table — minor fix
Add `stage` column (referenced in Workspace.tsx but missing from schema):
```typescript
stage: varchar('stage', { length: 255 }),
```

---

## Implementation Priority

### Phase 1 — Unblock Character Tabs (highest ROI, existing data)

| Step | Task | Effort | Tab(s) Unblocked |
|------|------|--------|-----------------|
| 1 | Fix bootstrap to persist entity fields to `entity_fields` table | S | All character tabs |
| 2 | Extend Grok synthesis prompt: add `summary`, `appearance`, `psychology`, `tendencies`, `language` prose fields | S | General, Tendencies, Language |
| 3 | Pass dialogue lines per character into Grok prompt for Language synthesis | S | Language |
| 4 | Update `GET /entities/:entityId` to return fields as keyed record (likely already wired) | XS | All character tabs |

### Phase 2 — Clocks (zero new extraction needed)

| Step | Task | Effort | Tab(s) Unblocked |
|------|------|--------|-----------------|
| 5 | Add `timeDistribution` jsonb to `world_context` schema + migration | XS | Clocks |
| 6 | Aggregate `time_of_day` counts in bootstrap pipeline, persist to worldContext | S | Clocks |
| 7 | `GET /sources/:sourceId/world` endpoint returning worldContext | S | Clocks, Technology, Flora |
| 8 | Clocks sub-tab UI: BarChart using Recharts | S | Clocks |

### Phase 3 — Events (point-engine wiring)

| Step | Task | Effort | Tab(s) Unblocked |
|------|------|--------|-----------------|
| 9 | Wire point-engine into bootstrap: generate GP1 scene points from SceneFrame[] | M | Events |
| 10 | Persist points + pointCharacters to DB in bootstrap job | M | Events |
| 11 | `GET /sources/:sourceId/events` API endpoint | S | Events |
| 12 | Events sub-tab UI: scrollable timeline list with character tags | M | Events |

### Phase 4 — Technology + Flora (new extraction + schema)

| Step | Task | Effort | Tab(s) Unblocked |
|------|------|--------|-----------------|
| 13 | Add `TECHNOLOGY_KEYWORDS` + `FLORA_KEYWORDS` + `CLIMATE_KEYWORDS` vocabularies to entity-extractor | M | Technology, Flora |
| 14 | Extend Grok world-context prompt to synthesize tech + flora descriptions | S | Technology, Flora |
| 15 | Add schema columns to `world_context` + migration | S | Technology, Flora |
| 16 | Persist new worldContext fields in bootstrap | S | Technology, Flora |
| 17 | Technology + Flora sub-tab UIs | M | Technology, Flora |

### Phase 5 — Scene Frames table (optional, enables richer filtering)

| Step | Task | Effort | What it enables |
|------|------|--------|-----------------|
| 18 | `scene_frames` table schema + migration | S | Per-scene queries |
| 19 | Persist SceneFrame[] to DB during bootstrap | S | Clocks per character, scene browsing |
| 20 | Expose scene frames in events/clocks APIs | S | Richer filters |

---

## Key Invariants to Preserve

- **No LLM in extraction stages** — vocabulary changes (Technology, Flora keywords) go into `entity-extractor.ts` using the existing `searchKeywords`/`searchAllKeywords` pattern. Only Grok synthesis prompt changes touch the LLM.
- **`entityFields` is the right home for character prose fields** — no new character-specific table needed. Grok produces named prose fields; bootstrap writes them as `(entityId, fieldName, fieldValue)` rows.
- **`worldContext` is the right home for source-level world data** — extend it with new columns rather than creating parallel tables for Technology and Flora.
- **Glyph mappings are downstream of prose synthesis** — the glyph library doesn't need changes. Once `technology_level` and `biome` are known, they map to existing ERA and ENV glyph domains.
