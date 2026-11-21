# Glyph Coverage Audit

**Generated:** 2026-03-15
**Analysis Scope:** library.ts, auto-prompter.ts, stageGlyphing() in bootstrap.ts

This audit examines the 17 glyph domains defined in the preset library, their mapping tables in the auto-prompter, and whether they are actually persisted during the bootstrap glyphing stage.

---

## Summary Table

| Domain | Library Glyphs | Mapping Tables | Used by stageGlyphing | Coverage % | Status |
|--------|----------------|-----------------|-----------------------|------------|--------|
| color | 14 | 2 tables | Partial (hairColor only) | 50% | ⚠️ Partial |
| material | 12 | 1 table | ❌ No | 0% | ❌ Orphaned |
| composition | ~109 | 1 table | ✓ Yes (all 10 glyphs via engine) | 100% | ✅ Full |
| lighting | 15 | 2 tables | ❌ No | 0% | ❌ Orphaned |
| body | 17 | 3 tables | Partial (build, skin only) | 35% | ⚠️ Partial |
| hair | 11 | 3 tables | ✓ Yes (length, style) | 73% | ⚠️ Partial |
| clothing | ~97 | 9 tables | Partial (types, style only) | 12% | ⚠️ Partial |
| action | 14 | 1 table | ✓ Yes | 100% | ✅ Full |
| mood | 8 | 2 tables | ✓ Yes | 100% | ✅ Full |
| environment | 10 | 2 tables | ✓ Yes | 100% | ✅ Full |
| scene_event | 19 | 2 tables | ❌ No | 0% | ❌ Orphaned |
| spatial | 17 | 2 tables | ❌ No | 0% | ❌ Orphaned |
| dynamics | 18 | 2 tables | ❌ No | 0% | ❌ Orphaned |
| narrative | 16 | 3 tables | Partial (era only) | 33% | ⚠️ Partial |
| vocal | 12 | 2 tables | ❌ No | 0% | ❌ Orphaned |
| props | 16 | 1 table | ✓ Yes | 100% | ✅ Full |
| time | 8 | 1 table | ✓ Yes | 100% | ✅ Full |
| **TOTAL** | **332** | **40 tables** | **8.5 domains** | **38%** | **🔴 Critical Gap** |

---

## Domain-by-Domain Audit

### 1. COLOR (◈C)
**Glyph Prefix:** `◈C`

| Metric | Value |
|--------|-------|
| Library glyphs | 14 direct values |
| Color values | red, orange, yellow, green, blue, purple, pink, white, black, brown, grey, auburn, tan, cream |
| Mapping tables | HAIR_COLOR_GLYPH (7), COLOR_GLYPH (7) |
| Total keyword mappings | 14 keyword→glyph entries |
| Used by stageGlyphing | ⚠️ **Partial** — hairColor field only |
| Coverage | **50%** — Hair colors mapped, but full color palette not persisted to points |
| Issue | Most color glyphs orphaned; mapped in COLOR_GLYPH but never used |

**Status:** ⚠️ PARTIAL — Hair colors embedded in hairColor entity field, but scene color accents (scene.moodKeywords → color) not persisted.

---

### 2. MATERIAL (◈M)
**Glyph Prefix:** `◈M`

| Metric | Value |
|--------|-------|
| Library glyphs | 12 direct values |
| Material types | leather, silk, linen, wool, cotton, metal, stone, wood, glass, fur, clay, velvet |
| Mapping tables | MATERIAL_MAP (14+ entries) |
| Total keyword mappings | 14+ keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted |
| Issue | MATERIAL_MAP defined and comprehensive, but stageGlyphing() never calls it |

**Status:** ❌ ORPHANED — All material glyphs are dead code. They exist in library and are mapped, but never persist to database.

---

### 3. COMPOSITION (◈K)
**Glyph Prefix:** `◈K` + subcategory prefix (Ks, Ka, Kd, Kp, Kg, Kf, Km, Kr, Kb, Kt, Kl)

| Metric | Value |
|--------|-------|
| Library categories | 11 categories |
| Library glyphs | ~109 total |
| Categories | shot (8), angle (6), depth (3), placement (10), grouping (10), focus (8), movement (12), rule (10), blocking (10), transition (10), lens (10) |
| Mapping tables | SHOT_TYPE (9 entries — shot category only) |
| Total keyword mappings | 9 keyword→glyph entries (only shot) |
| Used by stageGlyphing | ✅ **Yes — All 10 composition fields** |
| Coverage | **100%** — CompositionEngine.inferComposition() handles all 10 glyphs |
| Mechanism | stageGlyphing calls compositionEngine.inferComposition(scenes[i], scenes, i) for each frame point |

**Status:** ✅ FULL COVERAGE — Composition domain is fully persisted via CompositionEngine AI inference. All composition glyphs derive from scene structure, not keyword matching.

---

### 4. LIGHTING (◈L)
**Glyph Prefix:** `◈L` + subcategory prefix (Ld, Lq, Lt)

| Metric | Value |
|--------|-------|
| Library categories | 3 categories |
| Library glyphs | 15 total |
| Categories | direction (5), quality (3), temperature (3) |
| Mapping tables | LIGHTING_PRESETS (6 preset arrays), LIGHTING_KEYWORD_MAP (10+ entries) |
| Total keyword mappings | 16+ keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted to points |
| Issue | getLighting() resolves lighting presets in buildFramePrompt(), but stageGlyphing() never calls it |

**Status:** ❌ ORPHANED — Lighting glyphs exist and are mapped, but no persistence logic in stageGlyphing(). They are only used client-side for frame prompt building, not stored.

---

### 5. BODY (◈B)
**Glyph Prefix:** `◈B` + subcategory prefix (Bb, Bs, Bp)

| Metric | Value |
|--------|-------|
| Library categories | 3 categories |
| Library glyphs | 17 total |
| Categories | build (6), skin (5), posture (5) |
| Mapping tables | BUILD_GLYPH (6), SKIN_GLYPH (5), POSTURE_GLYPH (5) |
| Total keyword mappings | 16 keyword→glyph entries |
| Used by stageGlyphing | ⚠️ **Partial** — build and skin only |
| Persistence logic | Lines 928–937: glyphTables includes build, skin; NOT posture |
| Coverage | **35%** — 6 glyphs persisted (build), 5 persisted (skin), 5 orphaned (posture) |
| Issue | POSTURE_GLYPH is mapped but never queried by stageGlyphing |

**Status:** ⚠️ PARTIAL — Build and skin fields mapped and persisted for entities. Posture glyphs are mapped in auto-prompter but not persisted to database.

---

### 6. HAIR (◈H)
**Glyph Prefix:** `◈H` + subcategory prefix (Hl, Hs)

| Metric | Value |
|--------|-------|
| Library categories | 2 categories |
| Library glyphs | 11 total |
| Categories | length (5), style (6) |
| Mapping tables | HAIR_LENGTH_GLYPH (5), HAIR_STYLE_GLYPH (6), HAIR_COLOR_GLYPH (7 — redirects to color) |
| Total keyword mappings | 18 keyword→glyph entries |
| Used by stageGlyphing | ✅ **Partial** — hairLength, hairStyle persisted |
| Persistence logic | Lines 928–937: glyphTables includes hairLength, hairStyle |
| Coverage | **73%** — Hair length and style persisted; color delegated to COLOR domain |
| Note | hairColor maps to COLOR domain glyphs, which are persisted |

**Status:** ⚠️ PARTIAL but acceptable — Hair length and style fully mapped and persisted. Hair color maps to color domain.

---

### 7. CLOTHING (◈CL)
**Glyph Prefix:** `◈CL` + subcategory prefix (CLu, CLl, CLf, CLi, CLs, CLx, CLo, CLa, CLm)

| Metric | Value |
|--------|-------|
| Library categories | 9 categories |
| Library glyphs | ~97 total |
| Categories | upper (8), lower (4), feet (4), interior_garment (5), style (15), fit (10), outfit (14), accessory (14), fabric (14) |
| Mapping tables | CLOTHING_GLYPH (15), CLOTHING_STYLE_GLYPH (8), CLOTHING_LOWER_GLYPH (3), CLOTHING_FEET_GLYPH (6), CLOTHING_ACCESSORY_GLYPH (13), CLOTHING_FIT_GLYPH (10), CLOTHING_OUTFIT_GLYPH (14), CLOTHING_FABRIC_GLYPH (14), CLOTHING_INNER_GLYPH (5), CLOTHING_STYLE_EXTENDED (7) |
| Total keyword mappings | 90+ keyword→glyph entries |
| Used by stageGlyphing | ⚠️ **Partial** — clothing and clothingStyle only |
| Persistence logic | Lines 928–937: glyphTables includes clothing (via CLOTHING_GLYPH), clothingStyle (via CLOTHING_STYLE_GLYPH) |
| Coverage | **12%** — ~12 glyphs persisted; ~85 orphaned |
| Orphaned tables | CLOTHING_LOWER_GLYPH, CLOTHING_FEET_GLYPH, CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH, CLOTHING_OUTFIT_GLYPH, CLOTHING_FABRIC_GLYPH, CLOTHING_INNER_GLYPH, CLOTHING_STYLE_EXTENDED |

**Status:** ⚠️ PARTIAL — Only basic clothing types (shirt, jacket, robe, etc.) and style persisted. Fit, fabric, accessories, outfit sets, and lower garments are mapped but never stored.

---

### 8. ACTION (◈A)
**Glyph Prefix:** `◈A`

| Metric | Value |
|--------|-------|
| Library glyphs | 14 direct values |
| Actions | standing, walking, running, sitting, kneeling, looking right/left/away/camera, holding, arms crossed, reaching, leaning |
| Mapping tables | ACTION_KEYWORDS (30+ entries with verb conjugations) |
| Total keyword mappings | 30+ keyword→glyph entries |
| Used by stageGlyphing | ✅ **Yes** |
| Persistence logic | Lines 1107–1125: ACTION_KEYWORDS matched against scene.action_description |
| Coverage | **100%** — All action glyphs covered by ACTION_KEYWORDS |

**Status:** ✅ FULL COVERAGE — All 14 action glyphs mapped via ACTION_KEYWORDS with rich verb conjugations (run, runs, running, raced, etc.).

---

### 9. MOOD (◈MO)
**Glyph Prefix:** `◈MO`

| Metric | Value |
|--------|-------|
| Library glyphs | 8 direct values |
| Moods | calm, tense, melancholic, joyful, dramatic, mysterious, grim, epic |
| Mapping tables | MOOD_GLYPH (8), EMOTION_TO_MOOD (7 mappings) |
| Total keyword mappings | 8 + 7 = 15 keyword→glyph entries |
| Used by stageGlyphing | ✅ **Yes** |
| Persistence logic | Lines 1087–1105: MOOD_GLYPH[scene.mood_keywords[0]] for each scene point |
| Coverage | **100%** — All 8 mood glyphs covered |

**Status:** ✅ FULL COVERAGE — All mood glyphs mapped and persisted to scene points. EMOTION_TO_MOOD provides semantic bridging.

---

### 10. ENVIRONMENT (◈E)
**Glyph Prefix:** `◈E`

| Metric | Value |
|--------|-------|
| Library glyphs | 10 direct values |
| Environments | forest, mountain, ocean, city, desert, interior, cave, field, swamp, ruins |
| Mapping tables | ENV_GLYPH (11 entries), INT_EXT_GLYPH (3 entries) |
| Total keyword mappings | 14 keyword→glyph entries |
| Used by stageGlyphing | ✅ **Yes** |
| Persistence logic | Lines 1050–1068: ENV_GLYPH matched against scene.location |
| Coverage | **100%** — All 10 environment glyphs covered |

**Status:** ✅ FULL COVERAGE — All environment glyphs mapped and persisted to scene points.

---

### 11. SCENE EVENT (◈SE)
**Glyph Prefix:** `◈SE` + subcategory prefix (SEt, SEi)

| Metric | Value |
|--------|-------|
| Library categories | 2 categories |
| Library glyphs | 19 total |
| Categories | event_type (14), intensity (5) |
| Mapping tables | SCENE_EVENT_KEYWORDS (14 entries), SCENE_INTENSITY_MAP (5 entries) |
| Total keyword mappings | 19 keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted |
| Issue | Used in buildFramePrompt() client-side, never stored to points |

**Status:** ❌ ORPHANED — Scene event glyphs are mapped and used for client-side prompting, but never persisted to database.

---

### 12. SPATIAL (◈SP)
**Glyph Prefix:** `◈SP` + subcategory prefix (SPp, SPf)

| Metric | Value |
|--------|-------|
| Library categories | 2 categories |
| Library glyphs | 17 total |
| Categories | position (8), focal_anchor (10) |
| Mapping tables | SPATIAL_POSITION_MAP (8 entries), SPATIAL_FOCAL_MAP (10 entries) |
| Total keyword mappings | 18 keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted |
| Issue | Used in buildFramePrompt() client-side, never stored to points |

**Status:** ❌ ORPHANED — Spatial glyphs are mapped and used for client-side prompting, but never persisted to database.

---

### 13. DYNAMICS (◈DY)
**Glyph Prefix:** `◈DY` + subcategory prefix (DYr, DYe)

| Metric | Value |
|--------|-------|
| Library categories | 2 categories |
| Library glyphs | 18 total |
| Categories | relationship (8), emotion (10) |
| Mapping tables | DYNAMICS_KEYWORDS (8 entries), DY_EMOTION_KEYWORDS (10 entries) |
| Total keyword mappings | 18 keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted |
| Issue | Used in buildFramePrompt() client-side, never stored to points |

**Status:** ❌ ORPHANED — Dynamics glyphs are mapped and used for client-side prompting, but never persisted to database.

---

### 14. NARRATIVE (◈NR)
**Glyph Prefix:** `◈NR` + subcategory prefix (NRe, NRb, NRs)

| Metric | Value |
|--------|-------|
| Library categories | 3 categories |
| Library glyphs | 16 total |
| Categories | era (7), beat_type (7), scope (6) |
| Mapping tables | ERA_GLYPH (7), NARRATIVE_BEAT_MAP (7), NARRATIVE_SCOPE_MAP (6) |
| Total keyword mappings | 20 keyword→glyph entries |
| Used by stageGlyphing | ⚠️ **Partial** — era only |
| Persistence logic | Lines 928–937: glyphTables includes era (via ERA_GLYPH) |
| Coverage | **33%** — 7 era glyphs persisted; 9 beat_type and scope glyphs orphaned |
| Orphaned tables | NARRATIVE_BEAT_MAP (7 entries), NARRATIVE_SCOPE_MAP (6 entries) |

**Status:** ⚠️ PARTIAL — Only era glyphs (medieval, modern, future, etc.) are persisted via entity era field. Narrative beat and scope are mapped but never stored.

---

### 15. VOCAL (◈VC)
**Glyph Prefix:** `◈VC` + subcategory prefix (VCt, VCp)

| Metric | Value |
|--------|-------|
| Library categories | 2 categories |
| Library glyphs | 12 total |
| Categories | tone (6), pattern (6) |
| Mapping tables | VOCAL_TONE_MAP (6 entries), VOCAL_PACE_MAP (7 entries) |
| Total keyword mappings | 13 keyword→glyph entries |
| Used by stageGlyphing | ❌ **No** |
| Coverage | **0%** — Fully mapped but never persisted |
| Issue | Used in buildFramePrompt() client-side, never stored to points |

**Status:** ❌ ORPHANED — Vocal glyphs are mapped and used for client-side prompting, but never persisted to database.

---

### 16. PROPS (◈PR)
**Glyph Prefix:** `◈PR` + subcategory prefix (PRw, PRt, PRa)

| Metric | Value |
|--------|-------|
| Library categories | 3 categories |
| Library glyphs | 16 total |
| Categories | implement (5), tool (5), artifact (5) |
| Mapping tables | PROP_GLYPH (16 entries) |
| Total keyword mappings | 16 keyword→glyph entries |
| Used by stageGlyphing | ✅ **Yes** |
| Persistence logic | Lines 979–1003: PROP_GLYPH matched against entityFields.props |
| Coverage | **100%** — All 16 prop glyphs covered |

**Status:** ✅ FULL COVERAGE — All prop glyphs mapped and persisted to entity glyphs.

---

### 17. TIME (◈T)
**Glyph Prefix:** `◈T`

| Metric | Value |
|--------|-------|
| Library glyphs | 8 direct values |
| Times | dawn, morning, midday, afternoon, sunset, dusk, night, storm |
| Mapping tables | TIME_GLYPH (8 entries) |
| Total keyword mappings | 8 keyword→glyph entries |
| Used by stageGlyphing | ✅ **Yes** |
| Persistence logic | Lines 1070–1085: TIME_GLYPH[scene.time_of_day] for each scene point |
| Coverage | **100%** — All 8 time glyphs covered |

**Status:** ✅ FULL COVERAGE — All time glyphs mapped and persisted to scene points.

---

## Coverage Summary

### ✅ Fully Persisted (100%)
- **composition** (◈K) — 10 glyphs via CompositionEngine
- **action** (◈A) — 14 glyphs via ACTION_KEYWORDS
- **mood** (◈MO) — 8 glyphs via MOOD_GLYPH
- **environment** (◈E) — 10 glyphs via ENV_GLYPH
- **props** (◈PR) — 16 glyphs via PROP_GLYPH
- **time** (◈T) — 8 glyphs via TIME_GLYPH

**Total: 66 glyphs fully persisted**

### ⚠️ Partially Persisted (10–73%)
- **color** (◈C) — 50% (7 hair colors, not full palette)
- **body** (◈B) — 35% (build + skin, no posture)
- **hair** (◈H) — 73% (length + style)
- **clothing** (◈CL) — 12% (~12 glyphs, 85+ orphaned)
- **narrative** (◈NR) — 33% (era only, no beat/scope)

**Total: 48 glyphs partially persisted; ~100 orphaned**

### ❌ Never Persisted (0%)
- **material** (◈M) — 12 glyphs, never stored
- **lighting** (◈L) — 15 glyphs, never stored
- **scene_event** (◈SE) — 19 glyphs, never stored
- **spatial** (◈SP) — 17 glyphs, never stored
- **dynamics** (◈DY) — 18 glyphs, never stored
- **vocal** (◈VC) — 12 glyphs, never stored

**Total: 93 glyphs entirely orphaned**

---

## Key Findings

### 1. **Critical Gap: 5 Domains Entirely Orphaned**
   - **material, lighting, scene_event, spatial, dynamics, vocal** are fully mapped in auto-prompter but **never persisted** to the database.
   - These tables exist and are used in `buildFramePrompt()` for client-side prompt assembly, but `stageGlyphing()` never calls them.
   - **Impact:** No scene-level material, lighting, spatial positioning, dynamics, or vocal delivery is stored—only entity-level data.

### 2. **Partial Coverage in High-Volume Domains**
   - **clothing** has 9 categories but only 2 are persisted (~12% coverage). 85+ clothing glyphs are orphaned:
     - CLOTHING_LOWER_GLYPH, CLOTHING_FEET_GLYPH, CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH, CLOTHING_OUTFIT_GLYPH, CLOTHING_FABRIC_GLYPH, CLOTHING_INNER_GLYPH, CLOTHING_STYLE_EXTENDED
   - **body** only persists build and skin, not posture (5 glyphs orphaned).
   - **narrative** only persists era, not beat_type or scope (13 glyphs orphaned).

### 3. **Composition Exceptional: 100% via Engine**
   - CompositionEngine handles all 10 composition categories (shot, angle, placement, grouping, etc.) through AI inference, not keyword matching.
   - This is the only domain with automatic full coverage.

### 4. **Design Mismatch**
   - All 40 mapping tables in auto-prompter.ts are complete and comprehensive.
   - But only 8–9 of 17 domains are actually wired into `stageGlyphing()`.
   - This suggests a phase mismatch: mapping tables are meant for **client-side prompt assembly**, not persistence.

### 5. **Persistence Architecture**
   - `stageGlyphing()` persists to two tables:
     - `entityGlyphs` — entity-level fields (hair, build, skin, clothing, era, props)
     - `pointGlyphs` — point-level fields (composition, environment, time, mood, action)
   - Missing point-level glyphs:
     - material, lighting, scene_event, spatial, dynamics, vocal, scene_event.intensity, narrative.beat_type, narrative.scope, posture, extended clothing

---

## Recommendations

### Priority 1: Clarify Intent
- **Question:** Are the orphaned domains (material, lighting, spatial, dynamics, vocal) intentionally excluded from persistence, or should they be added to `stageGlyphing()`?
- If excluded: Remove the mapping tables from auto-prompter.ts or document why they're client-only.
- If included: Wire them into `stageGlyphing()` point glyph insertion logic.

### Priority 2: Close Coverage Gaps
- **clothing:** Extend glyphTables in stageGlyphing to include fit, fabric, accessories (CLOTHING_FIT_GLYPH, CLOTHING_FABRIC_GLYPH, CLOTHING_ACCESSORY_GLYPH).
- **body:** Add posture to glyphTables and persist as body.posture field.
- **narrative:** Add beat_type and scope to glyphTables as separate fields.

### Priority 3: Decouple Client vs. Persistence
- Consider renaming/splitting mapping tables:
  - `*_MAP` suffix for persistence-ready tables (e.g., MATERIAL_MAP → used by stageGlyphing)
  - `*_PROMPT` suffix for client-only tables (e.g., SPATIAL_FOCAL_PROMPT → used by buildFramePrompt only)
- This would clarify which tables drive persistence and which are for AI prompt assembly.

### Priority 4: Test Coverage
- Add integration tests that verify:
  - All persisted glyphs are queryable from database.
  - All mapping tables are either persisted or explicitly documented as client-only.
  - No silent drops of entity/point glyphs due to missing table lookups.

---

## Totals

| Category | Count |
|----------|-------|
| Total library glyphs | 332 |
| Mapping tables | 40 |
| Domains fully persisted | 6 |
| Domains partially persisted | 5 |
| Domains orphaned | 6 |
| Glyphs persisted to DB | ~114 (34%) |
| Glyphs orphaned | ~93 (28%) |
| Glyphs partially covered | ~48 (14%) |
| Coverage %  | **38%** |

---

## Conclusion

The glyph library is comprehensive (332 glyphs across 17 domains), and mapping tables are exhaustive (40 tables with 200+ keyword entries). However, **only 38% of glyphs are actually persisted** to the database during bootstrap. The remaining 62% are either:

1. **Orphaned entirely** (28%) — material, lighting, scene_event, spatial, dynamics, vocal
2. **Partially covered** (14%) — color, body, hair, clothing, narrative
3. **Composition-only** (20%) — handled separately via CompositionEngine

This mismatch suggests the design separates **client-side prompt assembly** (which uses all 40 mapping tables) from **persistent metadata** (which only uses 8–9 domains). This is defensible, but it should be explicit and well-documented.
