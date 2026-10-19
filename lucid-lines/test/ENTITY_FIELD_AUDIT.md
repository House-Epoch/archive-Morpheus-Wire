# Entity Field Audit — Lucid Lines AI
**Date:** 2026-03-14
**Scope:** UI/concept field demands vs. context engine extraction capability
**Sources:** UI mockups (World-Character.png, World-World-Principles.png), v1-concept-muse.md, technical-concept.md, entity-extractor.ts, entity-enricher.ts, schema.ts, types.ts

---

## Context

The extraction pipeline has two stages:
1. **Stage 1 — Pure TS keyword extractor** (`src/context_engine/extraction/entity-extractor.ts`): pattern-matched glyph fields (hair, build, skin, clothing, era, etc.) stored in `EntityFields`
2. **Stage 2 — Grok LLM synthesizer** (`src/pipeline/entity-enricher.ts`): narrative synthesis via xAI Grok API producing structured prose fields per entity type
3. **Resolve pipeline** (`src/pipeline/resolve-pipeline.ts`): mention counting, alias detection, type scoring, confidence
4. **DB** (`src/db/schema.ts`): flexible `entityFields` KV table stores all field values; `worldContext` is a fixed-column table; `entityRelationships` captures co-occurrence weight

The UI demands **tab-organized prose fields** per entity (not glyph codes). The concept doc specifies these character tabs: `Appearance | Physiology | Tendencies | Relationships | Language | Summary/General`.
World tabs: `Principles | Technology | Customs and Appearance | Events | Flora/Fauna/Creatures | Clocks`.

---

## A) CHARACTER ENTITY FIELDS

| Field | UI Location | Extracted? | Module | Notes / Gap |
|---|---|---|---|---|
| **Name** | Profile heading | YES | resolve-pipeline, entities table | — |
| **Aliases** | (implicit, dedup) | YES | resolve-pipeline → entityAliases table | AliasGroup produced; stored in `entityAliases` |
| **Type = "character"** | Entity routing | YES | resolve-pipeline → entities.entityType | — |
| **Mention count** | (metadata) | YES | resolve-pipeline → entities.mentionCount | — |
| **Confidence score** | (metadata) | YES | resolve-pipeline → entities.confidence | — |
| **Scene appearances** | (metadata) | YES | entity-enricher.extractEntities → sceneIds[] + pointCharacters table | sceneIds list populated |
| **Glyph chain** | (visual chips) | YES | entity-enricher.mapFieldsToGlyphs → entityGlyphs table | Requires glyph tables to be injected via setGlyphTables() |
| **Appearance tab** (prose block) | Appearance tab | PARTIAL | entity-enricher → body + head_face fields | body + head_face synthesized but stored separately in entityFields KV; no single "Appearance" prose field assembled |
| **Body: ethnicity** | Physiology tab / Appearance | YES | entity-enricher.synthesizeCharacterFields → "body" key | Grok synthesizes from script context |
| **Body: age** | Physiology tab | YES | entity-enricher "body" + entity-extractor ageDescriptor | Both engines contribute |
| **Body: gender** | Physiology tab | YES | entity-enricher "body" | Grok synthesizes |
| **Body: build** | Physiology tab | YES | entity-enricher "body" + entity-extractor build | Both engines; keyword-based is coarser |
| **Body: height** | Physiology tab | YES | entity-enricher "body" | Grok synthesizes |
| **Body: skin tone** | Physiology tab | YES | entity-enricher "body" + entity-extractor skin | Both engines |
| **Head/Face: face shape** | Physiology tab | YES | entity-enricher "head_face" | Grok synthesizes |
| **Head/Face: eyes** | Physiology tab | YES | entity-enricher "head_face" | Grok synthesizes |
| **Head/Face: hair (length, style, color)** | Physiology tab | YES | entity-enricher "head_face" + entity-extractor hairLength/Style/Color | Both engines; keyword = glyph canonical |
| **Head/Face: facial hair** | Physiology tab | YES | entity-enricher "head_face" | Grok synthesizes |
| **Head/Face: scars/marks** | Physiology tab | YES | entity-enricher "head_face" | Grok synthesizes |
| **Clothing: garments, fabrics, colors** | Appearance tab | YES | entity-enricher "clothing" + entity-extractor clothing[], materialContext[] | Both engines |
| **Clothing: accessories** | Appearance tab | YES | entity-enricher "clothing" | Grok synthesizes; keyword extractor has partial coverage via PROP_KEYWORDS |
| **Posture: stance, movement, body language** | Appearance tab | YES | entity-enricher "posture" | Grok synthesizes |
| **Summary / General tab** (prose bio) | General tab | **NO** | — | **GAP: No synthesized narrative bio/summary produced. rawDescription is raw text excerpts, not a coherent profile paragraph. No prompt in synthesizeCharacterFields for a "summary" key.** |
| **Personality / traits** | Tendencies tab | **NO** | — | **GAP: Neither engine extracts personality, psychology, motivations, or behavioral tendencies. No prompt, no table, no field.** |
| **Relationships (labeled, described)** | Relationships tab | **PARTIAL** | entity-enricher.extractEntities → relations{} co-occurrence + entityRelationships table | Co-occurrence weights exist (weight field). relationshipType column exists but is never populated. No prose like "rival," "mentor," "ally" — just numeric counts. **GAP: relationship type labels and prose descriptions not synthesized.** |
| **Language / dialogue patterns** | Language tab | **PARTIAL** | entity-extractor vocalStyle (tone keyword), entity-enricher evidence blocks | vocalStyle captures delivery tone (e.g., "gravelly", "whisper") but no dialogue pattern analysis, vocabulary tendencies, speech quirks, or linguistic signature. **GAP: no Language tab content synthesized.** |
| **Faction affiliation** | (via Relationships) | PARTIAL | entity-enricher "faction_affiliation" field | Synthesized as a string name but not linked to faction entity ID. entityRelationships not updated with faction membership. |
| **Image slot** | Appearance tab (top) | NO | — | Expected v2 (media gen). Not a pipeline gap for v1. |

### Character Gap Summary
- **3 tabs with NO extracted content:** Summary/General, Tendencies, Language
- **1 tab with PARTIAL content:** Relationships (counts only, no prose/labels)
- **1 structural gap:** No assembly step merges Grok fields into tab-mapped prose blocks for DB storage

---

## B) LOCATION ENTITY FIELDS

| Field | UI Location | Extracted? | Module | Notes / Gap |
|---|---|---|---|---|
| **Name** | Profile heading | YES | scene-parser location field | — |
| **INT/EXT type** | (metadata) | YES | scene-parser int_ext + entity-extractor locationType | — |
| **Scene associations** | (metadata) | YES | entity-enricher.extractEntities → sceneIds[] | — |
| **Atmosphere: mood, light quality, sensory** | Location profile | YES | entity-enricher "atmosphere" | Grok synthesizes: lighting, mood, sounds |
| **Architecture: style, materials, scale** | Location profile | YES | entity-enricher "architecture" | Grok synthesizes |
| **Props: featured objects** | Location profile | YES | entity-enricher "props" + entity-extractor props[] for locations | Both engines |
| **Spatial density / scale** | Location profile | **NO** | — | **GAP: No dedicated field for "scale" (vast vs intimate). Partially in architecture prose but not structured.** |
| **Named scene list** | (metadata) | PARTIAL | sceneIds[] (integers only) | Scene titles/summaries not linked to location profile display |

---

## C) WORLD CONTEXT FIELDS

| Field | UI Location | Extracted? | Module | Notes / Gap |
|---|---|---|---|---|
| **Era** | World → Principles | YES | entity-enricher.buildWorldContext + worldContext.era | Grok synthesizes |
| **Culture** | World → Principles | YES | entity-enricher.buildWorldContext + worldContext.culture | Grok synthesizes |
| **Clothing norms** | World → Customs and Appearance | YES | worldContext.clothingNorms | Grok synthesizes |
| **Architecture style** | World → Principles | YES | worldContext.architectureStyle | Grok synthesizes |
| **Color palette** | World → Principles | YES | worldContext.colorPalette | Grok synthesizes |
| **Lighting style** | World → Principles | YES | worldContext.lightingStyle | Grok synthesizes |
| **Mood / tone** | World → Principles | YES | worldContext.mood | Grok synthesizes |
| **Technology** | World → Technology tab | **NO** | — | **GAP: No technology field in WorldContext type or worldContext DB table. No Grok prompt for tech.** |
| **Events** | World → Events tab | **NO** | — | **GAP: Major world events / historical lore not extracted. No field, no prompt.** |
| **Flora / Fauna** | World → Flora tab | **NO** | — | **GAP: Plant and creature world-building not extracted. Separate "Creatures" tab also empty.** |
| **Clocks / Systems** | World → Clocks tab | **NO** | — | **GAP: Magic systems, time mechanics, rule systems not extracted. No concept of "clocks" in engine.** |
| **Principles (governing rules)** | World → Principles tab | PARTIAL | worldContext covers era/culture/mood | Principles as a narrative concept (laws, social rules, moral framework) not directly synthesized. worldContext is factual, not philosophical. |

### World Gap Summary
- The `worldContext` DB table has 7 fixed columns covering the 7 Grok-synthesized fields
- **4 full tabs in the World section have zero backing data:** Technology, Events, Flora, Clocks
- The schema needs new columns or a separate `worldSections` KV table to hold these

---

## D) FACTION ENTITY FIELDS

| Field | UI Location | Extracted? | Module | Notes / Gap |
|---|---|---|---|---|
| **Name** | Faction profile | YES | entities.name | — |
| **Scene associations** | (metadata) | YES | entity-enricher → sceneIds[] | — |
| **Uniform / dress code** | Faction profile | YES | entity-enricher "uniform" | Grok synthesizes: colors, materials, insignia, headwear, footwear |
| **Insignia** | Faction profile | YES | entity-enricher "insignia" | Grok synthesizes |
| **Equipment** | Faction profile | YES | entity-enricher "equipment" | Grok synthesizes |
| **Hierarchy look** | Faction profile | YES | entity-enricher "hierarchy_look" | Grok synthesizes: officer vs enlisted differences |
| **Color scheme** | Faction profile | YES | entity-enricher "color_scheme" | Grok synthesizes |
| **Glyph chain** | (visual chips) | YES | entity-enricher.mapFieldsToGlyphs → entityGlyphs | Mapping tables must be injected |
| **Members list** | Faction profile | **PARTIAL** | entityRelationships (co-occurrence weight) | Co-occurrence exists. No "member_of" relationship type labeled. No roster. **GAP: faction membership not explicitly linked.** |
| **Description / bio** | Faction profile | **NO** | — | **GAP: No synthesized narrative summary of what the faction is, its goals, or ideology.** |

---

## E) PROP ENTITY FIELDS

| Field | UI Location | Extracted? | Module | Notes / Gap |
|---|---|---|---|---|
| **Name** | Prop profile | YES | entities.name | — |
| **Appearance** | Prop profile | YES | entity-enricher "appearance" | Grok synthesizes: shape, size, color, features |
| **Material** | Prop profile | YES | entity-enricher "material" + entity-extractor materialContext[] | Both engines |
| **Function** | Prop profile | YES | entity-enricher "function" | Grok synthesizes |
| **Type / category** | (metadata) | PARTIAL | entity-extractor PROP_KEYWORDS → glyph canonical (e.g., "long_blade", "key") | Glyph domain used as type |
| **Associated characters** | Prop profile | PARTIAL | entityRelationships (co-occurrence weight) | No labeled "carried_by" or "owned_by" relationship type |
| **Associated locations** | Prop profile | PARTIAL | Mention context windows contain location context | Not explicitly linked via entityRelationships |

---

## F) SUMMARY TABLE

| Field | UI Demands | Engine Extracts | Gap | Priority |
|---|---|---|---|---|
| Character: Summary/bio (General tab) | YES | NO | No synthesized narrative bio. rawDescription is raw excerpts. | **P0** |
| Character: Personality/traits (Tendencies tab) | YES | NO | No extraction prompt, no field, no table. | **P0** |
| Character: Language patterns (Language tab) | YES | PARTIAL | vocalStyle tone only; no dialogue pattern synthesis | **P0** |
| World: Technology tab | YES | NO | No field in WorldContext type or DB schema | **P0** |
| World: Events tab | YES | NO | No field in WorldContext type or DB schema | **P0** |
| World: Flora/Creatures tabs | YES | NO | No field in WorldContext type or DB schema | **P0** |
| World: Clocks/Systems tab | YES | NO | No field in WorldContext type or DB schema | **P0** |
| Character: Relationship labels/prose (Relationships tab) | YES | PARTIAL | relationshipType column exists but never populated; no prose descriptions | **P1** |
| Character: Faction affiliation linked | YES | PARTIAL | "faction_affiliation" string name synthesized; not linked to faction entity ID or entityRelationships | **P1** |
| Faction: Description/summary | YES | NO | No narrative summary for faction goals/ideology | **P1** |
| Faction: Member roster | YES | PARTIAL | Co-occurrence counts exist; no "member_of" relationship label | **P1** |
| Character: Appearance tab assembly | YES | PARTIAL | body + head_face + clothing + posture exist as separate fields; no assembly step merges them into a single "Appearance" prose block for the tab | **P1** |
| Prop: character/location associations | YES | PARTIAL | Co-occurrence evidence exists; no labeled relationship types | **P2** |
| Location: spatial density/scale | YES | NO | Partial coverage in architecture prose; not a structured field | **P2** |
| World: Principles (governing rules/laws) | YES | PARTIAL | worldContext covers era/culture/mood; philosophical rules not synthesized | **P2** |
| Character: Name | YES | YES | — | — |
| Character: Aliases | YES | YES | — | — |
| Character: Body (ethnicity, age, gender, build, height, skin) | YES | YES | — | — |
| Character: Head/Face (face shape, eyes, hair, scars) | YES | YES | — | — |
| Character: Clothing (garments, fabrics, colors, accessories) | YES | YES | — | — |
| Character: Posture | YES | YES | — | — |
| Character: Glyph chain | YES | YES | Requires glyph tables injected at runtime | — |
| Character: Mention count | YES | YES | — | — |
| Character: Confidence score | YES | YES | — | — |
| Character: Scene appearances | YES | YES | — | — |
| Location: Atmosphere | YES | YES | — | — |
| Location: Architecture | YES | YES | — | — |
| Location: Props | YES | YES | — | — |
| Location: INT/EXT type | YES | YES | — | — |
| World: Era | YES | YES | — | — |
| World: Culture | YES | YES | — | — |
| World: Clothing norms | YES | YES | — | — |
| World: Architecture style | YES | YES | — | — |
| World: Color palette | YES | YES | — | — |
| World: Lighting style | YES | YES | — | — |
| World: Mood | YES | YES | — | — |
| Faction: Uniform | YES | YES | — | — |
| Faction: Insignia | YES | YES | — | — |
| Faction: Equipment | YES | YES | — | — |
| Faction: Hierarchy look | YES | YES | — | — |
| Faction: Color scheme | YES | YES | — | — |
| Prop: Appearance | YES | YES | — | — |
| Prop: Material | YES | YES | — | — |
| Prop: Function | YES | YES | — | — |

---

## Engine-Level Structural Gaps

### 1. No Field Assembly Step
The Grok synthesizer produces separate `body`, `head_face`, `clothing`, `posture` fields stored as individual KV rows in `entityFields`. The UI renders **prose tab content** — no code currently assembles these four fields into a single "Appearance" text block or populates the `Physiology` vs `Appearance` split the mockup shows.

**What needs to happen:** A post-synthesis assembly step maps `{ body, head_face } → Physiology tab content` and `{ clothing, posture } → Appearance tab content`.

### 2. No Character Personality/Tendencies Synthesis
The Grok character prompt (`synthesizeCharacterFields`) only asks for 5 keys: `body`, `head_face`, `clothing`, `posture`, `faction_affiliation`. It does not ask for:
- Personality traits / psychological profile (`Tendencies` tab)
- Narrative summary / backstory bio (`General` tab)
- Dialogue patterns / speech style (`Language` tab)

Three complete Grok prompt keys are missing from `synthesizeCharacterFields`.

### 3. WorldContext Type & Table Too Narrow
`WorldContext` interface has 7 fields. The `worldContext` DB table has 7 corresponding columns. The UI World section has **7+ tabs** — Technology, Events, Flora, Creatures, Clocks are entirely unrepresented in both the type definition and the DB schema.

**What needs to happen:**
- Add `technology`, `events`, `floraFauna`, `creatures`, `clocks` fields to `WorldContext` interface
- Add corresponding columns to `worldContext` table (migration required)
- Extend the `buildWorldContext` Grok prompt to synthesize these fields

### 4. Relationship Types Never Populated
`entityRelationships.relationshipType` column exists in the DB schema but is never written. The `extractEntities` method builds `relations{}` as a co-occurrence count map. The `entityRelationships` insert (wherever it happens in the bootstrap pipeline) sets weight but leaves `relationshipType` null.

**What needs to happen:** Post-synthesis step (or Grok prompt) that labels relationship types: "ally", "rival", "mentor", "family", "member_of", "owned_by", etc.

### 5. Faction Detection Is Implicit
Factions are in the `entityTypeEnum` but the `extractEntities` method in `entity-enricher.ts` only explicitly collects `allChars` (characters) and `allLocations`. Faction detection relies on `NON_CHARACTER_KEYWORDS` reclassification or downstream scoring — not a first-class extraction pass. This means factions may be missed or misclassified as props.

---

## Files to Modify (When Implementation Begins)

| File | Change Needed |
|---|---|
| `src/pipeline/entity-enricher.ts` | Add `personality`, `summary`, `language_patterns` keys to `synthesizeCharacterFields` prompt |
| `src/context_engine/types.ts` | Extend `WorldContext` with technology, events, floraFauna, creatures, clocks |
| `src/pipeline/entity-enricher.ts` | Extend `buildWorldContext` prompt with new WorldContext fields |
| `src/db/schema.ts` | Add 5 columns to `worldContext` table; add a migration |
| `src/pipeline/entity-enricher.ts` | Add faction entity first-class extraction pass |
| `src/pipeline/entity-enricher.ts` | Add relationship label synthesis step (post co-occurrence) |
| New: `src/pipeline/field-assembler.ts` | Assemble Grok fields into tab-mapped prose blocks before DB write |
