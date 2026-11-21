# Lucid Lines AI — Board Generation & CP/GP Reconciliation Plan

**Date:** 2026-03-18
**Status:** Draft — Findings + Implementation Plan

---

## Part 1: CP/GP Conflicts & Contradictions

### 1.1 Dual Entity Presence Tables — HIGH

**Files:**
- `src/db/schema.ts:283-293` (`pointCharacters`)
- `src/db/schema.ts:336-353` (`pointEntityPresence`)
- `src/jobs/bootstrap.ts:846-859, 973-1025`

**Conflict:** Two tables track entity-point associations with overlapping data:

| Table | Scope | Has `origin` | Has `entityType` | Has `characterName` |
|-------|-------|:---:|:---:|:---:|
| `pointCharacters` | Characters only | No | No | Yes |
| `pointEntityPresence` | All entities | Yes (`pipeline`/`user`) | Yes | No |

**Asymmetric insertion at beat level (GP2):**
- GP1 (scenes): Both tables populated for characters
- GP2 (beats): Characters detected in prose → `pointEntityPresence` only, **NOT** `pointCharacters`
- GP2 (beats): Inherited scene characters → both tables
- GP3 (frames): **Neither table populated**

**Data loss on rerun:** `pointCharacters` is manually deleted before point wipe, but only `pointEntityPresence` records with `origin='user'` are saved/restored. Beat-level prose-detected characters in `pointCharacters` are lost permanently.

**Fix:** Deprecate `pointCharacters`. Migrate all reads to `pointEntityPresence`. Add `characterName` column to `pointEntityPresence` if needed.

---

### 1.2 Location Storage — Dual & Disconnected — MEDIUM

**Files:**
- `src/jobs/bootstrap.ts:863-874` (stores location as entity presence)
- `src/context_engine/structure/point-engine.ts:145-153` (stores location as frame signal)
- `src/context_engine/structure/ancestor-chains.ts:100-108` (reads location from signals only)

**Conflict:** Locations are stored in two incompatible ways:

| Path | Storage | Queryable by entity? | Inherited by ancestors? |
|------|---------|:---:|:---:|
| Bootstrap | `pointEntityPresence` with `entityType='location'` | Yes | No |
| PointEngine | `frameComponents` signal `"location: X"` | No | Yes (via ancestor walk) |

**Result:** Ancestor chain inheritance only finds locations stored as signals (PointEngine path). Bootstrap-created locations stored as entity presence are invisible to ancestor chains. Coarse points (CP1/CP2/CP3) never get location context.

**Fix:** Add a `locationId` column to `points` table. Set it during bootstrap and PointEngine. Ancestor chains read `locationId` directly.

---

### 1.3 Glyph Domain Override — Broken Key Mapping — MEDIUM

**Files:**
- `src/context_engine/structure/ancestor-chains.ts:260-288`
- `src/context_engine/structure/point-engine.ts:486-496`

**Conflict:** `getPointGlyphChainMerged()` merges glyph maps where "child overrides parent for the same domain." But `getOwnGlyphs()` uses `glyphId` as the map key — NOT the domain name (mood, lighting, environment, etc.).

```typescript
// ancestor-chains.ts — BROKEN
for (const glyphId of glyphs) {
  result[glyphId] = glyphId;  // glyphId is key AND value — domain is lost
}
```

**Result:** Child glyphs never override parent glyphs for the same domain. All glyphs accumulate instead of overriding.

**Fix:** `PointDB.getPointGlyphChain()` must return `Record<domain, glyphId>`, not `string[]`.

---

### 1.4 Two Divergent Point Creation Pipelines — MEDIUM

**Files:**
- `src/context_engine/structure/point-engine.ts` (PointEngine)
- `src/jobs/bootstrap.ts:745-1100` (stageExtractPoints)

**Conflict:**

| Feature | Bootstrap | PointEngine |
|---------|-----------|-------------|
| Entity presence | Creates both tables | Creates neither |
| Beat extraction | Heuristic paragraph splitting | `/b/` marker splitting |
| Location storage | Entity presence | Frame signal |
| Breadcrumb format | Dynamic during creation | `db.updateBreadcrumb()` post-hoc |
| CP types | series/feature/season/act/chapter/episode | Hardcoded 'episode' |

**Result:** Points created via PointEngine have no entity presence, different beat boundaries, and incompatible location storage. Threading and routes can't find characters on PointEngine-created points.

**Fix:** Make PointEngine delegate to bootstrap's entity-linking logic, or consolidate into one pipeline.

---

### 1.5 Breadcrumb-Keyed Rerun Restore — Fragile — HIGH

**Files:**
- `src/jobs/bootstrap.ts:2937-3020`

**Conflict:** User-curated `origin='user'` presence records are saved before point wipe and restored after re-extraction by matching on `breadcrumb`. If breadcrumbs change (scene reordering, parent restructuring), the restore silently drops records.

**Fix:** Use a stable identifier (e.g., `sourceId + ordinal + grainLevel`) instead of breadcrumb for restore mapping.

---

### 1.6 startOrdinal/endOrdinal Staleness — MEDIUM

**Files:**
- `src/db/schema.ts:274-276`
- `src/jobs/bootstrap.ts:1050-1100`
- `src/routes/chronograph.ts:121-128`

**Conflict:** Coarse point container ordinals are set at creation and never updated. Adding/removing/reordering scenes makes chronograph display stale boundaries.

**Fix:** Recompute `startOrdinal`/`endOrdinal` in aftereffects after any point mutation.

---

### 1.7 Frame Points (GP3) Have No Entity Presence — MEDIUM

**Files:**
- `src/jobs/bootstrap.ts:1031-1100`

**Conflict:** GP3 (frame) points are created without any `pointCharacters` or `pointEntityPresence` records. This is likely intentional for memory efficiency, but it's undocumented and means frame-level queries return empty entity lists.

**Fix:** Document as intentional. Add a note in types.ts and schema.ts. For board generation, inherit from parent GP2/GP1.

---

### 1.8 pointType Varchar vs Enum — LOW

**Files:**
- `src/db/schema.ts:266`
- `src/context_engine/structure/point-engine.ts:39-50`

**Conflict:** `pointType` is `varchar(255)` with no DB constraint. Valid values (`scene`, `beat`, `frame`, `episode`, `sequence`, `panel`, `season`, `act`, `chapter`, `series`, `feature`, `book`) are only enforced in TypeScript constants.

**Fix:** Add `pgEnum('point_type', [...])` or at least a CHECK constraint.

---

### 1.9 Summary Bubble — Two Implementations — MEDIUM

**Files:**
- `src/jobs/aftereffects.ts:1-150`
- `src/context_engine/structure/point-engine.ts:344-392`

**Conflict:** Both aftereffects and PointEngine have summary bubbling logic. Bootstrap calls aftereffects; PointEngine's version is standalone. If both run, they overwrite each other.

**Fix:** Remove PointEngine.bubbleSummaries(). Aftereffects is the canonical path.

---

## Part 2: Entity Tagging — Greenlight Model for Lucid Lines

### 2.1 Greenlight's Tag System (Reference)

Greenlight uses **prefix-based canonical tags**:

```
CHAR_MEI, LOC_PALACE, PROP_SWORD, CONCEPT_HONOR, EVENT_BATTLE
```

**Implementation:** `greenlight/utils/tags.py`
- `extract_tags(text)` — regex extraction from prompts/descriptions
- `create_tag(prefix, name)` — canonical creation (`"John Doe"` → `CHAR_JOHN_DOE`)
- `get_tag_display_name(tag)` — display conversion (`CHAR_MEI` → `"Mei"`)

Tags are used **everywhere**: world config, reference filenames, prompt subjects, frame metadata, image storage paths.

### 2.2 Current Lucid Lines Entity Identification

Lucid Lines uses **UUIDs** for entities with `name` and `entityType` fields in the `entities` table. No canonical tag system exists. Entity references in prompts use natural language names, which are fuzzy-matched during bootstrap.

### 2.3 Adaptation Plan: Add Tags to Lucid Lines

**Schema change:**
```sql
ALTER TABLE entities ADD COLUMN tag VARCHAR(255) UNIQUE;
-- Example: CHAR_MEI, LOC_THRONE_ROOM, PROP_ANCIENT_SWORD
```

**Tag generation (in bootstrap entity creation):**
```typescript
function createTag(entityType: string, name: string): string {
  const prefix = { character: 'CHAR', location: 'LOC', prop: 'PROP', faction: 'FACTION' }[entityType] ?? 'ENT';
  const clean = name.toUpperCase().replace(/[^A-Z0-9\s]/g, '').replace(/\s+/g, '_');
  return `${prefix}_${clean}`;
}
```

**Usage points:**
1. Entity creation in bootstrap → auto-generate tag
2. Entity enrichment → embed tag in glyph prompts
3. Reference image filenames → `{TAG}.png`
4. Frame prompts → subjects list uses tags
5. Board generation → tags map to reference images
6. Point entity presence → store tag alongside entityId

---

## Part 3: Board Generation Pipeline — Adapted from Greenlight

### 3.1 Architecture Overview

Adapt Greenlight's export/production pipeline to Lucid Lines' TypeScript stack. The board generation system creates storyboard images from Lucid Lines' point hierarchy using:

- **Flux 2 Pro** — High-quality board frames (8 reference images, Replicate)
- **Nano Banana 2** — Fast draft frames (3 reference images, Gemini Flash)

### 3.2 Generation Flow

```
Point (GP1 scene / GP2 beat / GP3 frame)
    ↓
Collect entity tags from pointEntityPresence
    ↓
Resolve reference images for each tag (character portraits, location shots, prop refs)
    ↓
Build generation prompt:
  - Frame composition from frameComponents
  - Entity descriptions from entityFields
  - Location context from ancestor chain
  - Glyph prompt from auto-prompter
  - Style suffix from project media type
    ↓
Call image model (Flux 2 Pro or Nano Banana 2)
  - Pass reference images as image inputs
  - Pass draft/existing image as scene reference (img2img)
    ↓
Store result → Supabase Storage (storyboard/{projectId}/{sourceId}/board_{pointId}.png)
    ↓
Update point with board_image_url
```

### 3.3 Three Generation Modes

#### Mode A: Draft Board (Nano Banana 2)
- Fast iteration, low cost
- Max 3 reference images
- Used during pipeline bootstrap (Phase 2 aftereffects)
- Stores as `draft_image_url` on the point

#### Mode B: Final Board (Flux 2 Pro)
- High quality, slower
- Up to 8 reference images (character refs + location ref + prop refs)
- Uses draft image as **scene reference** (img2img seed)
- Stores as `board_image_url` on the point

#### Mode C: Regeneration
- User-triggered via API
- Can switch models
- Uses existing board as reference for consistency

### 3.4 Reference Image System

#### 3.4.1 Entity Reference Images (Already Exists)

Lucid Lines already has `entityImages` and `referenceImages` tables. Adapt to use tags:

```
Storage path: references/{projectId}/{TAG}.png
Example: references/abc123/CHAR_MEI.png
```

**Reference resolution priority** (adapted from Greenlight `dal.py:351-393`):
1. User-uploaded keyReference (explicit selection)
2. First image matching `{TAG}.png` pattern
3. Auto-generated portrait/establishing shot/product shot

#### 3.4.2 Reference Image Tagger

New service that labels ALL reference images with their entity tag. Adapted from Greenlight's `add_label_to_image()` in `pipelines/references.py`.

**Implementation:** `src/services/reference-tagger.ts`

```typescript
interface TagLabelOptions {
  position: 'top' | 'bottom';
  color: string;      // default: '#39FF14' (neon green)
  fontSizePct: number; // default: 0.042 (6% * 0.7)
  pillOpacity: number; // default: 0.63
}

async function tagReferenceImage(
  imagePath: string,
  tag: string,
  options?: Partial<TagLabelOptions>
): Promise<boolean>;

async function tagAllReferences(
  projectId: string
): Promise<{ tagged: number; failed: number; skipped: number }>;
```

Uses Sharp (already a dependency) for image compositing:
1. Load image
2. Create SVG overlay with pill background + neon green text
3. Composite onto image
4. Save

#### 3.4.3 Draft Image as Scene Reference

When generating a final board (Mode B), the existing draft image serves as a **scene composition reference**:

```typescript
async function generateFinalBoard(pointId: string, model: 'flux_2_pro' | 'nano_banana_2') {
  const point = await getPointWithContext(pointId);

  // Collect entity reference images
  const entityRefs = await resolveEntityReferences(point);

  // Use draft as scene reference (img2img)
  const draftUrl = point.draftImageUrl;
  const sceneRef = draftUrl ? await loadImageAsDataUri(draftUrl) : null;

  // Build prompt from glyph auto-prompter + composition
  const prompt = buildBoardPrompt(point);

  // Generate
  const result = await callModel(model, {
    prompt,
    reference_images: entityRefs,    // character/location/prop refs
    image_input: sceneRef,           // draft as scene seed
    aspect_ratio: '16:9',
  });

  return result;
}
```

### 3.5 New Files Required

```
src/services/
├── board-generator.ts          # Main board generation orchestrator
├── reference-tagger.ts         # Label reference images with entity tags
├── reference-resolver.ts       # Resolve entity → reference image URL
└── board-prompt-builder.ts     # Build generation prompts from point context

src/routes/
├── boards.ts                   # Board generation HTTP endpoints

src/jobs/
└── board-worker.ts             # BullMQ worker for async board generation
```

### 3.6 Database Schema Additions

```sql
-- Add to points table
ALTER TABLE points ADD COLUMN draft_image_url TEXT;
ALTER TABLE points ADD COLUMN board_image_url TEXT;
ALTER TABLE points ADD COLUMN board_model VARCHAR(50);
ALTER TABLE points ADD COLUMN board_generated_at TIMESTAMPTZ;

-- Add to entities table
ALTER TABLE entities ADD COLUMN tag VARCHAR(255) UNIQUE;

-- Board generation runs (adapted from Greenlight's production_runs)
CREATE TABLE board_runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  source_id UUID NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  status VARCHAR(50) NOT NULL DEFAULT 'pending',
  model VARCHAR(50) NOT NULL,
  mode VARCHAR(20) NOT NULL,          -- 'draft' | 'final' | 'regen'
  total_frames INTEGER DEFAULT 0,
  completed_frames INTEGER DEFAULT 0,
  failed_frames INTEGER DEFAULT 0,
  config JSONB DEFAULT '{}',
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Reference image metadata
ALTER TABLE reference_images ADD COLUMN is_tagged BOOLEAN DEFAULT FALSE;
ALTER TABLE reference_images ADD COLUMN tagged_at TIMESTAMPTZ;
```

### 3.7 API Endpoints

```
POST   /api/projects/:id/boards/generate
         body: { sourceId, model, mode, pointFilter?, aspectRatio? }
         → starts board_run, returns runId

GET    /api/projects/:id/boards/runs/:runId
         → run status + progress

POST   /api/projects/:id/boards/points/:pointId/regenerate
         body: { model }
         → regenerate single board frame

POST   /api/projects/:id/references/tag-all
         → tag all reference images with entity labels

POST   /api/projects/:id/references/:entityId/tag
         → tag single reference image

GET    /api/projects/:id/boards/export
         query: { format, resolution, quality }
         → export boards as webp/png_zip/pdf/mp4
```

### 3.8 Export Suite (Adapted from Greenlight)

Port Greenlight's `core/export_service.py` to TypeScript:

```typescript
type ExportFormat = 'webp' | 'png_zip' | 'jpeg_zip' | 'pdf' | 'mp4';
type Resolution = '480p' | '720p' | '1080p' | '4k';
type Quality = 'low' | 'medium' | 'high';

interface ExportConfig {
  format: ExportFormat;
  resolution: Resolution;
  quality: Quality;
  aspectRatio: '16:9' | '9:16' | '1:1' | '4:5';
}

// Video encoding: ffmpeg with H.264, CRF quality
// Image packaging: Sharp for resize/pad + archiver for zip
// PDF: pdfkit or jspdf
```

**New file:** `src/services/board-export.ts`

---

## Part 4: Implementation Priority

### Phase A — Fix CP/GP Conflicts (prerequisite)
1. Deprecate `pointCharacters` → migrate reads to `pointEntityPresence`
2. Add `tag` column to `entities` table, backfill existing entities
3. Add `locationId` column to `points` table
4. Fix glyph domain key mapping in ancestor-chains
5. Fix breadcrumb-keyed restore to use stable identifiers

### Phase B — Reference Image Infrastructure
1. Implement `reference-resolver.ts` — entity tag → reference image URL
2. Implement `reference-tagger.ts` — Sharp-based label overlay
3. Add `is_tagged` / `tagged_at` to reference_images
4. API endpoint: tag-all and tag-single
5. Auto-tag on reference image upload/generation

### Phase C — Board Generation
1. Implement `board-prompt-builder.ts` — compose prompt from point context + glyphs + entity fields
2. Implement `board-generator.ts` — orchestrate Flux 2 Pro / Nano Banana 2 calls
3. Add `draft_image_url` / `board_image_url` columns to points
4. Add `board_runs` table
5. Implement `board-worker.ts` — BullMQ async processing
6. Wire up routes in `boards.ts`
7. Draft mode (Nano Banana 2) → Final mode (Flux 2 Pro with draft as scene ref)

### Phase D — Export Suite
1. Port Greenlight export formats (webp, png_zip, pdf, mp4)
2. Implement resolution/quality/aspect ratio handling
3. ffmpeg integration for video export
4. Supabase Storage upload + signed URL delivery

---

## Appendix: Greenlight Reference Files

| System | Greenlight File | Adaptation Target |
|--------|----------------|-------------------|
| Tags | `greenlight/utils/tags.py` | `src/lib/tags.ts` |
| Reference pipeline | `greenlight/pipelines/references.py` | `src/services/reference-tagger.ts` |
| Image generation | `greenlight/core/image_gen.py` | `src/services/replicate.ts` (extend) |
| Export | `greenlight/core/export_service.py` | `src/services/board-export.ts` |
| Frame generation | `greenlight/api/generation.py` | `src/services/board-generator.ts` |
| Storyboard engine | `greenlight/cinepro/storyboard_engine.py` | `src/services/board-prompt-builder.ts` |
| Entity models | `greenlight/core/models.py` | `src/context_engine/types.ts` (extend) |
| Reference resolution | `greenlight/core/dal.py:351-393` | `src/services/reference-resolver.ts` |
