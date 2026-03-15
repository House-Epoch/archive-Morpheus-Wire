# Lucid Lines AI — Pipeline Architecture Map

**Overview**: Two-phase bootstrap pipeline that transforms raw screenplays/scripts into structured narrative databases with glyphs, world context, and visual assets.

---

## Pipeline Stages

### Phase 1: Content Ingestion & Structure

**Purpose**: Parse raw text → extract narrative structure + entities → await user confirmation

#### Stage 1: **Ingest** (src/jobs/bootstrap.ts:148–193)

Reads and normalizes raw script text.

**Inputs**:
- `sourceId` → lookup raw text from `sources.rawText` (src/db/schema.ts)

**Processing**:
1. Normalize script formatting via `normalizeSourceText()` (src/context_engine/extraction/script-linter.ts:29)
2. Auto-detect format (screenplay/markdown/prose/lore) via `parseScriptAuto()` (src/context_engine/extraction/scene-parser.ts:41)
3. Parse into `SceneFrame[]` objects (scene_number, scene_heading, int_ext, location, time_of_day, action_description, characters_present, dialogue_lines)

**Outputs**:
- `scenes: SceneFrame[]` (max ~500 scenes)
- `format: ScriptFormat` ("screenplay" | "markdown_script" | "prose" | "document" | "lore")
- `rawText: string` (full original text)
- Update `sources.format` in DB

**Files**:
- src/context_engine/extraction/scene-parser.ts (parseScriptAuto)
- src/context_engine/extraction/script-linter.ts (normalizeSourceText)

---

#### Stage 2: **Extract Entities** (src/jobs/bootstrap.ts:203–296)

Fast candidate-based entity extraction + relationship graph.

**Inputs**:
- `scenes: SceneFrame[]`
- `rawText: string`
- `projectTitle?: string`

**Processing**:
1. Fast extraction via `fastExtractEntities()` (src/context_engine/extraction/fast-extract.ts:54)
   - Collects character names from `scene.characters_present`
   - Extracts locations from `scene.location`
   - Applies stoplist filters, deduplication
   - Output: `FastEntity[]` with type suggestions (character, location, faction, prop, world)

2. Insert into DB:
   - `entities` table (id, sourceId, name, entityType, mentionCount, confidence)
   - `entityAliases` table (detected alternate names)
   - `entityEvidence` table (per-scene mentions + context)

3. Build co-occurrence graph via `buildGraph()` (src/context_engine/enrichment/graph-builder.ts:28)
   - Edges: character co-occurrence, dialogue pairs, scene transitions
   - Insert into `entityRelationships` table (sourceEntityId, targetEntityId, relationshipType, weight)

**Outputs**:
- `entityRecords: EntityDbRecord[]` ({id, name, entityType})
- ~15–30 entities persisted to DB
- Entity graph edges persisted

**Files**:
- src/context_engine/extraction/fast-extract.ts (fastExtractEntities)
- src/context_engine/enrichment/graph-builder.ts (buildGraph)

---

#### Stage 3: **Extract Points** (src/jobs/bootstrap.ts:311–555)

Builds hierarchical point structure (coarse/grain levels).

**Inputs**:
- `scenes: SceneFrame[]`
- `entityRecords: EntityDbRecord[]`

**Processing**:
1. Create coarse hierarchy:
   - **CP3** (Project Root) — top-level feature node

2. Create grain hierarchy per scene:
   - **G1** (Scene) — one per scene, linked to parent CP3
   - **G2** (Beat) — 1–5 beats per scene, extracted from raw_text paragraphs or dialogue chunks
   - **G3** (Frame) — one per scene for visual composition

3. Link characters to points via `pointCharacters` table (scene + beat level)

4. Create frame components (`frameComponents` table):
   - componentType: "action", "dialogue", "signals" (location | time | mood)

**Outputs**:
- `pointRecords: PointDbRecord[]` ({id, pointClass, pointType, grainLevel, title, ordinal, parentId, prose})
- Persisted: ~(1 + N_scenes + N_beats + N_scenes) total points
- Frame components for visual generation

**Files**:
- src/jobs/bootstrap.ts:311–555 (stageExtractPoints)

---

### Phase 2: Enrichment & Structure

**Purpose**: Add world context, narrative threads, visual glyphs, image generation

#### Stage 4: **World Context** (src/jobs/bootstrap.ts:609–776)

Enriches entities with structured fields via LLM + field-to-glyph mapping.

**Inputs**:
- `scenes: SceneFrame[]`
- `rawText: string`
- `entityRecords: EntityDbRecord[]`

**Processing** (via `EntityEnricher` in src/context_engine/enrichment/entity-enricher.ts:1–50):

1. **Extract Phase** (pure TS):
   - `extractEntities()` — parse raw text for mentions + evidence context (20-token windows)
   - Build `EntityProfile` map: {entityName → {mentions, evidence, scenes}}

2. **Synthesize Phase** (Grok via xAI):
   - `buildWorldContext(rawText)` — one LLM call → world-level fields
     - Returns: {era, culture, clothing_norms, architecture_style, color_palette, lighting_style, mood, technology_level, biome, climate, flora_desc, natural_mood, ...}
   - `synthesizeFields(entityProfiles, worldContext, rawText, scenes)` — per-entity LLM calls
     - Returns per-entity fields: {appearance, faction_affiliation, role, personality, background, motivation, ...}

3. **Map Phase** (pure TS):
   - `mapGlyphsWithSourceFields()` — match field values to glyph IDs via lookup tables
   - Persist to `entityFields` table (entityId, fieldName, fieldValue)
   - Persist to `entityGlyphs` table (glyphDomain: "enriched")
   - Link characters to factions via `entityFactions` table

4. Persist `worldContext` table (one record per source):
   - era, culture, lighting_style, mood, biome, timeDistribution, colorPalette, ...

**Outputs**:
- Per-entity enriched fields (~8–15 per entity) in `entityFields`
- Per-entity glyph mappings in `entityGlyphs` (glyphDomain: "enriched")
- World-level context in `worldContext`
- Character-faction links in `entityFactions`

**Files**:
- src/context_engine/enrichment/entity-enricher.ts (EntityEnricher class)
- src/jobs/bootstrap.ts:609–776 (stageWorldContext)

---

#### Stage 5: **Threading** (src/jobs/bootstrap.ts:780–909)

Builds character-focused narrative threads across the story.

**Inputs**:
- `scenes: SceneFrame[]`
- `entityRecords: EntityDbRecord[]`
- `pointRecords: PointDbRecord[]`

**Processing**:

1. Identify main characters (top 8 by scene count, character entityType only)

2. For each character, create `narrativeThread`:
   - threadType: "character_arc"
   - color: assigned from 8-color palette

3. Link character to scene points via `threadPoints`:
   - **G1 (scene level)**: intensity = dialogue_ratio + presence_boost + importance_boost
   - **G2 (beat level)**: intensity = mention density / total words, scaled to [0.15, 1.0]
   - position: decimal (scene_index + beat_offset / total_beats)

**Outputs**:
- 1–8 `narrativeThread` records (one per main character)
- `threadPoints` records: 2–8 per thread per scene (scene + beat level)

**Files**:
- src/jobs/bootstrap.ts:780–909 (stageThreading)

---

#### Stage 6: **Glyphing** (src/jobs/bootstrap.ts:913–1141)

Maps entities and scenes to glyph IDs for visual representation.

**Inputs**:
- `entityRecords: EntityDbRecord[]`
- `scenes: SceneFrame[]`
- `pointRecords: PointDbRecord[]`

**Processing**:

1. **Entity Glyphs** (per enriched field):
   - Load `entityFields` for each entity
   - Match field values to glyph lookup tables:
     - hairLength → HAIR_LENGTH_GLYPH
     - hairStyle → HAIR_STYLE_GLYPH
     - hairColor → HAIR_COLOR_GLYPH
     - build → BUILD_GLYPH
     - skin → SKIN_GLYPH
     - clothing → CLOTHING_GLYPH
     - clothingStyle → CLOTHING_STYLE_GLYPH
     - era → ERA_GLYPH
     - props → PROP_GLYPH
   - Persist to `entityGlyphs` table (glyphDomain: field name, sourceField: field name)

2. **Point Glyphs** (scene/frame level):
   - **Composition glyphs** (frames):
     - `CompositionEngine.inferComposition()` → {lighting, shotType, ...}
     - Persist to `pointGlyphs` (glyphDomain: "composition")

   - **Environment glyphs** (scenes):
     - Match `scene.location` against ENV_GLYPH keywords
     - Persist to `pointGlyphs` (glyphDomain: "environment", sourceField: "location")

   - **Time glyphs** (scenes):
     - Match `scene.time_of_day` against TIME_GLYPH lookup
     - Persist to `pointGlyphs` (glyphDomain: "time", sourceField: "time_of_day")

   - **Mood glyphs** (scenes):
     - Match `scene.mood_keywords[0]` against MOOD_GLYPH lookup
     - Persist to `pointGlyphs` (glyphDomain: "mood", sourceField: "mood_keywords")

   - **Action glyphs** (scenes):
     - Match `scene.action_description` against ACTION_KEYWORDS
     - Persist to `pointGlyphs` (glyphDomain: "action", sourceField: "action_description")

**Outputs**:
- Entity glyphs: ~3–8 per entity, ~50–200 total
- Point glyphs: ~3–5 per scene, ~300–1500 total
- All persisted to `pointGlyphs` + `entityGlyphs` tables

**Files**:
- src/context_engine/structure/composition-engine.ts (CompositionEngine)
- src/context_engine/glyphs/auto-prompter.ts (glyph tables + constants)
- src/jobs/bootstrap.ts:913–1141 (stageGlyphing)

---

#### Stage 7: **Image Generation** (src/jobs/bootstrap.ts:1145–1212)

Generates portrait images for entities and project cover.

**Inputs**:
- `entityRecords: EntityDbRecord[]`
- `projectId: string`
- `jobId: string` (for progress updates)

**Processing**:

1. For each entity:
   - Call `generateEntityPortrait(entityId, sourceId, aspectRatio: "2:3")` (src/services/image-generator.ts)
   - Uses glyph chain + enriched fields to build prompt
   - Generate via Replicate API (non-fatal failures)

2. Generate project cover:
   - Call `generateProjectCover(projectId)` (src/services/image-generator.ts)
   - Uses world context + top entities

**Outputs**:
- Entity portrait images (stored in cloud via image-generator)
- Project cover image

**Files**:
- src/services/image-generator.ts (generateEntityPortrait, generateProjectCover)
- src/jobs/bootstrap.ts:1145–1212 (stageImageGeneration)

---

## Data Flow Diagram (ASCII)

### Phase 1 Flow
```
┌─────────────────────────────────────────────────────────────────┐
│  Raw Script Text (sources.rawText)                              │
└────────────────────────┬────────────────────────────────────────┘
                         │
                    ┌────▼─────┐
                    │  INGEST   │ (Stage 1)
                    │ Normalize │
                    └────┬─────┘
                         │
          ┌──────────────┼──────────────┐
          │              │              │
       Format        RawText        SceneFrame[]
          │              │              │
          │              │              ▼
          │              │    ┌──────────────────┐
          │              │    │ EXTRACT ENTITIES │ (Stage 2)
          │              │    │  fastExtractEnt  │
          │              │    │  buildGraph      │
          │              │    └──────┬───────────┘
          │              │           │
          │              │    EntityDbRecord[]
          │              │           │
          │              ▼           ▼
          │    ┌─────────────────────────────────┐
          │    │  EXTRACT POINTS (Stage 3)       │
          │    │  - CP3 (root)                   │
          │    │  - G1 (scenes)                  │
          │    │  - G2 (beats)                   │
          │    │  - G3 (frames)                  │
          │    └──────────┬──────────────────────┘
          │               │
          │          PointDbRecord[]
          │               │
          └───────────────┼──────────────────────┐
                          │                      │
                  PAUSE FOR CONFIRMATION         │
                  (awaiting_confirmation)        │
                          │                      │
      ┌─────────────────────────────────────────┤
      │                                          │
      │ User confirms entity list               │
      │ Phase 1 → Phase 2                       │
      │                                          │
      ▼                                          ▼
```

### Phase 2 Flow
```
┌──────────────────────────────────────────────┐
│  Confirmed Entities + Phase 1 Points + Scene │
└──────────────┬───────────────────────────────┘
               │
       ┌───────▼──────────┐
       │ WORLD CONTEXT    │ (Stage 4)
       │ EntityEnricher:  │
       │ - extract        │
       │ - synthesize     │
       │ - map → glyphs   │
       └───────┬──────────┘
               │
       ┌───────┴──────────┬──────────────────┐
       │                  │                  │
   EntityFields       EntityGlyphs    WorldContext
   (enriched)         (enriched)      (one per source)
       │                  │                  │
       ▼                  │                  │
   ┌───────────────────┐  │                  │
   │ THREADING         │  │                  │
   │ - main chars      │  │                  │
   │ - narrative arcs  │  │                  │
   │ - thread points   │  │                  │
   └───────┬───────────┘  │                  │
           │              │                  │
    NarrativeThread │              │
      ThreadPoints   │              │
           │         │              │
           ▼         ▼              │
       ┌──────────────────────────┐ │
       │  GLYPHING (Stage 6)      │ │
       │  - entity field glyphs   │ │
       │  - point composition     │ │
       │  - point environment     │ │
       │  - point time/mood/action│ │
       └──────────┬───────────────┘ │
                  │                  │
         EntityGlyphs                │
         PointGlyphs                 │
                  │                  │
                  │ ◄────────────────┘
                  │
           ┌──────▼───────────┐
           │ IMAGE GENERATION │ (Stage 7)
           │ - entity portraits│
           │ - project cover   │
           └──────┬────────────┘
                  │
          Images (cloud storage)
                  │
                  ▼
              COMPLETED
```

---

## File Map: Implementation Details

### Extraction Layer
| Stage | Functions | File | Key Classes |
|-------|-----------|------|-------------|
| Ingest | `normalizeSourceText()`, `parseScriptAuto()`, `detectFormat()` | src/context_engine/extraction/script-linter.ts (29), scene-parser.ts (41) | — |
| Entities | `fastExtractEntities()`, `buildGraph()` | fast-extract.ts (54), graph-builder.ts (28) | `FastEntity` |
| Points | `stageExtractPoints()` — hierarchy builder | bootstrap.ts:311 | `PointDbRecord` |

### Enrichment Layer
| Stage | Functions | File | Key Classes |
|-------|-----------|------|-------------|
| World | `EntityEnricher.extractEntities()`, `.buildWorldContext()`, `.synthesizeFields()`, `.mapGlyphsWithSourceFields()` | entity-enricher.ts:1 | `EntityEnricher` |
| Threading | `stageThreading()` — thread builder | bootstrap.ts:780 | — |
| Glyphing | `CompositionEngine.inferComposition()` + glyph mappings | composition-engine.ts, auto-prompter.ts | `CompositionEngine` |
| Images | `generateEntityPortrait()`, `generateProjectCover()` | image-generator.ts | — |

### Type Definitions (src/context_engine/types.ts)
- `SceneFrame`: {scene_number, scene_heading, int_ext, location, time_of_day, action_description, characters_present, dialogue_lines, mood_keywords, raw_text}
- `EntityDbRecord`: {id, name, entityType}
- `PointDbRecord`: {id, pointClass, pointType, grainLevel, title, ordinal, parentId, prose}
- `EnrichedEntity`: {name, fields: {...}}
- `WorldContext`: {era, culture, clothing_norms, ...}

---

## Phase Orchestration

### Single-Pass (Legacy)
**Entry**: `handleBootstrap()` (bootstrap.ts:1216)
- Runs all 6 stages sequentially
- Used for backward compatibility

### Two-Phase (Recommended)

**Phase 1**: `handleBootstrapPhase1()` (bootstrap.ts:1315)
1. Ingest → Extract Entities → Extract Points
2. Pauses at `awaiting_confirmation` status
3. Stores `entityIds` for Phase 2 resumption

**Phase 2**: `handleBootstrapPhase2()` (bootstrap.ts:1437)
1. Loads confirmed entities from Phase 1
2. Re-reads source (ingest again)
3. Runs World Context → Threading → Glyphing → Image Generation
4. Marks `completed`

---

## Database Schema References

| Table | Key Fields | Populated By |
|-------|-----------|--------------|
| `sources` | id, rawText, format | Ingest |
| `entities` | id, sourceId, name, entityType, mentionCount, confidence, isNoise | Extract Entities |
| `entityAliases` | entityId, aliasName | Extract Entities |
| `entityEvidence` | entityId, sceneNumber, mentionText, contextWindow | Extract Entities |
| `entityRelationships` | sourceEntityId, targetEntityId, relationshipType, weight | Extract Entities |
| `entityFields` | entityId, fieldName, fieldValue | World Context |
| `entityGlyphs` | entityId, glyphId, glyphDomain, sourceField | Glyphing + World Context |
| `entityFactions` | entityId, factionId, role | World Context |
| `points` | id, sourceId, pointClass, pointType, grainLevel, title, ordinal, parentId, breadcrumb, prose | Extract Points |
| `pointCharacters` | pointId, entityId, characterName | Extract Points + Threading |
| `frameComponents` | framePointId, componentType, content, speaker, ordinal | Extract Points |
| `pointGlyphs` | pointId, glyphId, glyphDomain, sourceField | Glyphing |
| `narrativeThreads` | id, sourceId, name, description, threadType, color | Threading |
| `threadPoints` | threadId, pointId, intensity, position | Threading |
| `worldContext` | sourceId, era, culture, mood, biome, ... | World Context |

---

## Progress Tracking

Both handlers update `jobs` table with:
- `status`: "running" → "awaiting_confirmation" (Phase 1) / "completed" (Phase 2) / "failed"
- `stage`: current stage name
- `progress`: cumulative % (0–100)
- `result`: {stage, message, log entries, entity IDs, errors}

See `PipelineLogger` in src/lib/pipeline-logger.ts for structured logging.
