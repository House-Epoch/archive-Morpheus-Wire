# Two-Stage Pipeline Architecture (◈OUI-31)

> **Status**: Defined — pending implementation
> **Defined**: 2026-03-17
> **Constraint**: `◈OTC-2` — context_engine is read-only

---

## Overview

The pipeline has two distinct operational modes:

| Stage | Trigger | Source Text | Goal |
|-------|---------|-------------|------|
| **Stage 1 — Initial Intake** | First run (new project) | `sources.raw_text` | Zero-to-one: assemble all possible story details |
| **Stage 2 — Enrichment Rerun** | Any subsequent rerun | `sources.current_text` | Re-enrich using writer's current/edited script |

---

## Stage 1 — Initial Intake

**When**: First pipeline run after a script is uploaded.

**Source**: `sources.raw_text` — the original, pristine uploaded text. Never modified.

**Pipeline flow**:
```
ingest(raw_text)
  → extract_entities      (full extraction, full wipe + insert)
  → [user confirmation gate]
  → extract_points        (heuristic CP2/CP1/GP1/GP2 hierarchy)
  → world_context         (LLM entity enrichment)
  → threading             (narrative arc detection)
  → glyphing              (context-engine glyph mapping)
  → image_generation      (entity portraits + project cover)
  → aftereffects          (Grok summaries — fire-and-forget)
```

**Post-Stage 1 action**: On completion, copy `raw_text` → `current_text` to seed the enriched baseline:
```sql
UPDATE sources SET current_text = raw_text WHERE id = $sourceId AND current_text IS NULL;
```

This establishes the starting point for enrichment reruns without overwriting the original.

---

## Stage 2 — Enrichment Rerun

**When**: User triggers "Update Project" after editing the script in WriterEditor, or after any pipeline enrichment pass.

**Source**: `sources.current_text` — the living, writer-edited version. Falls back to `raw_text` if `current_text` is null (safety net for older records).

**Pipeline flow** (same stages, different source):
```
ingest(current_text)
  → extract_entities      (additive-only — onConflictDoNothing, no wipe)
  → extract_points        (wipe + rebuild from current structure)
  → world_context         (wipe enriched domain only + re-enrich)
  → threading             (re-thread against updated points)
  → glyphing              (re-glyph)
  → image_generation      (skip existing, only regenerate if force=true)
  → aftereffects          (Grok re-summarize)
```

**Key behavioral differences from Stage 1**:
- Entity extraction is **additive-only** — existing entities preserved, new ones inserted
- `current_text` reflects the writer's latest edits — the script is the ground truth
- No user confirmation gate (reruns are non-interactive)

---

## Implementation Plan

### 1. Schema: Add `current_text` column to `sources`

```typescript
// src/db/schema.ts — add to sources table
currentText: text('current_text'),
```

Migration: `0013_two_stage_source_text.sql`
```sql
ALTER TABLE sources ADD COLUMN IF NOT EXISTS current_text TEXT;
```

### 2. WriterEditor: Save to `current_text` instead of `raw_text`

The auto-save endpoint (`PUT /sources/:id`) currently writes to `rawText`. Change it to write to `currentText`:

```typescript
// src/routes/sources.ts
const updateSourceSchema = z.object({
  currentText: z.string(),   // writer edits go here
  // rawText kept as original — never auto-saved over
});
```

### 3. `stageIngest`: Accept `stage` param to select source field

```typescript
export async function stageIngest(
  sourceId: string,
  logger: PipelineLogger,
  pipelineStage: 'initial' | 'enrichment' = 'initial',
): Promise<...> {
  const [source] = await db
    .select({ rawText: sources.rawText, currentText: sources.currentText })
    .from(sources)
    .where(eq(sources.id, sourceId))
    .limit(1);

  // Stage 2 uses current_text; fall back to raw_text if null (safety net)
  const textToIngest =
    pipelineStage === 'enrichment' && source.currentText
      ? source.currentText
      : source.rawText;

  if (!textToIngest) throw new Error(`Source ${sourceId} has no text`);
  // ... rest unchanged
}
```

### 4. `handleBootstrapPhase1/Phase2`: Pass `'initial'` to stageIngest

No change needed — default param `= 'initial'` handles this.

**Post-Stage 1**: After Phase 2 completes successfully, seed `current_text`:
```typescript
// After job status → 'complete' in handleBootstrapPhase2
await db
  .update(sources)
  .set({ currentText: sql`COALESCE(current_text, raw_text)` })
  .where(and(eq(sources.id, sourceId), sql`current_text IS NULL`));
```

### 5. `handleRerun`: Pass `'enrichment'` to stageIngest

```typescript
// In ensureIngest() inside handleRerun:
async function ensureIngest() {
  if (!scenes) {
    const result = await stageIngest(sourceId, logger, 'enrichment');  // ← add param
    scenes = result.scenes;
    rawText = result.rawText;
    cachedBehaviorHints = result.behaviorHints;
  }
  return { scenes: scenes!, rawText: rawText!, behaviorHints: cachedBehaviorHints };
}
```

---

## Source Text Contract

| Column | Written by | Read by | Purpose |
|--------|-----------|---------|---------|
| `raw_text` | Upload only (one-time) | Stage 1 pipeline | Pristine original — never overwritten |
| `current_text` | WriterEditor (auto-save) | Stage 2 pipeline | Living script — writer's working version |

**Invariant**: `raw_text` is immutable after upload. `current_text` evolves with each writer save.

---

## UI Implications

The WriterEditor's auto-save (`PUT /sources/:id`) must change to target `current_text`. The existing `rawText` field on the route schema becomes `currentText`.

The "Update Project" button (Stage 2) always uses `current_text` — so the writer's latest edits are always what gets re-enriched.

---

## Migration Sequence

1. Add `current_text` column (migration 0013)
2. Seed: `UPDATE sources SET current_text = raw_text WHERE current_text IS NULL` (idempotent backfill)
3. Deploy updated `stageIngest` + `handleRerun` + sources PUT route
4. From this point forward: WriterEditor saves to `current_text`, pipeline reruns use `current_text`

---

## Constraint Notes

- `◈OTC-2`: `src/context_engine/` — read-only. `stageIngest` passes text into context engine functions as parameters; no engine code changes needed for this feature.
- `◈OTC-3`: Greenlight — not involved.
