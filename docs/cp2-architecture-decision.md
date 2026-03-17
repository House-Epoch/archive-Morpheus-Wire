# CP2 Container Architecture Decision

**Author:** Forge
**Date:** 2026-03-16
**Related:** ◈OUI-28 (display bug investigation), ◈OUI-29 (async Grok summaries), BUG-01, BUG-02, BUG-04
**Constraint:** ◈OTC-2 — context_engine is read-only, no modifications

---

## 1. Current State

### What the Pipeline Creates

`stageExtractPoints()` in `src/jobs/bootstrap.ts` (lines 658–840) produces exactly three point types:

| Level | Class | coarseLevel / grainLevel | parentId | Source |
|-------|-------|--------------------------|----------|--------|
| CP3 | coarse | coarseLevel=3 | null | One per source (project root) |
| GP1 | grain | grainLevel=1 | CP3.id | One per scene from SceneFrame[] |
| GP2 | grain | grainLevel=2 | GP1.id | N per scene from prose block parsing |

### What Is Missing

- **CP2 (coarseLevel=2)** — never created. No `INSERT` with `coarseLevel: 2` exists anywhere in `src/` outside of `src/context_engine/` (which is excluded from bootstrap).
- **CP1 (coarseLevel=1)** — `src/context_engine/structure/point-engine.ts` can create CP1 via `ingestEvents()`, but that function is not called by bootstrap.

### What the Chronograph Expects

`src/routes/chronograph.ts` (lines 108–148) queries:

```
SELECT id, title, ordinal FROM points
WHERE sourceId = ? AND pointClass = 'coarse' AND coarseLevel = 2
ORDER BY ordinal ASC
```

This query always returns zero rows. `cp2Containers` is always `[]`.

### Schema Confirmation

`src/db/schema.ts` confirms:
- `coarseLevel` — nullable `integer`, supports values 1, 2, 3
- `summary` — `text`, **nullable** (exists, confirmed)
- `ordinal` — nullable `integer`
- **No `startPosition` or `endPosition` columns exist** — these are derived values the route must compute, not stored fields

### Context Engine Structural Metadata

The context engine produces `SceneFrame[]` with: scene number, heading, location, time of day, mood keywords, characters, dialogue, and prose offset. It does **not** produce act breaks, chapter markers, section headers, or any structural grouping above the scene level. There is no signal in `SceneFrame` from which CP2 boundaries can be deterministically inferred without semantic reasoning.

### Type Mismatch (BUG-02)

The backend `CP2Container` type returns `pointIds: string[]` (child CP1 UUID references). The frontend `api.ts` maps `c.startPosition` and `c.endPosition` which are never in the backend response — both resolve to `undefined`. This breaks chart domain, container filtering, and playhead visibility in `Chronograph.tsx` even if CP2 rows existed.

---

## 2. Options

### Option A — Create CP2 in the Sync Pipeline

`stageExtractPoints()` infers act/season groupings from GP1 scene boundaries using a heuristic (scene count, location clustering, or fixed partition size). CP2 containers exist in the database by the time the job finishes.

**How it works:**
- After all GP1 points are created, group them into N buckets (e.g., thirds for a 3-act script, or every ~15 scenes)
- Insert CP2 rows with `parentId=CP3.id`, `coarseLevel=2`, `ordinal=0,1,2...`
- Insert CP1 rows (episode/sequence points) as children of CP2

**Pros:**
- Chronograph gets CP2 data immediately on first load — no UI gap
- Deterministic, no LLM latency, no failure modes
- Simpler operational model (one pipeline, one source of truth)

**Cons:**
- Heuristic grouping is crude — 3-act breaks by scene count don't respect narrative structure
- Bootstrap doesn't know semantic content at group time, only scene metadata
- Wrong boundaries are baked in before Grok can improve them
- Heuristic may not generalize across screenplays, prose, and comics

---

### Option B — Create CP2 in the Async Grok Pass

Grok reads all GP1 scene summaries for the source and uses LLM reasoning to infer act/season/chapter boundaries, writes CP2 + CP1 rows, then generates summaries for each.

**How it works:**
- After pipeline completes, Grok receives the ordered list of GP1 (scene) summaries
- Grok infers act boundaries and emits: `[{ title: "Act I", sceneRange: [0, 34] }, ...]`
- Backend writes CP2 rows, then writes CP1 rows (one per episode/sequence within each act)
- Grok then makes one `summary` call per point at each level (GP2 → GP1 → CP1 → CP2)

**Pros:**
- Semantically accurate boundaries — LLM understands narrative arc, not just scene count
- Separation of concerns: bootstrap handles extraction, Grok handles semantic structuring
- One async pass covers both boundary inference and summary generation

**Cons:**
- **Chronograph shows zero containers until Grok completes** — this is the UI gap BUG-01 explicitly surfaces
- If Grok call fails or is slow, the entire CP2 level is missing from the UI
- Creates a hard dependency: summaries can't run until CP2 rows exist, CP2 rows depend on Grok
- Error recovery is complex (partial CP2 write, retry logic needed)

---

### Option C — Hybrid: Pipeline Creates Structural Placeholders, Grok Refines

Bootstrap creates CP2 containers using a deterministic heuristic (e.g., scene-count thirds) immediately after GP1 insertion. The async Grok pass then re-assigns GP1 scene membership to CP2 containers based on semantic analysis, updates CP2 titles and boundaries, and generates summaries for all levels.

**How it works:**
1. **Sync (bootstrap):** Insert N CP2 placeholders with temporary titles ("Part 1", "Part 2", "Part 3") and ordinal boundaries derived from even scene distribution. Insert CP1 rows as placeholder children.
2. **Async (Grok):** Read all GP1 summaries → infer semantic act breaks → update CP2 rows (title, ordinal boundaries) and re-parent CP1/GP1 rows as needed → generate summaries for all levels.

**Pros:**
- Chronograph has non-empty CP2 containers immediately — no blank-state UI gap
- Grok refines boundaries semantically without a blocking dependency
- Graceful degradation: if Grok fails, placeholder structure still works
- Incremental improvement model (users see structure, then it gets better)

**Cons:**
- Two writes to the same data: heuristic boundaries get overwritten by Grok
- Re-parenting CP1/GP1 rows during async pass adds complexity (orphan risk if update partially fails)
- Heuristic boundaries will briefly display incorrectly before Grok corrects them
- More implementation surface area than either pure option

---

## 3. Recommendation

**Option A — Create CP2 in the sync pipeline, using scene-count heuristics.**

### Rationale

1. **The Chronograph needs CP2 immediately.** BUG-01 is a P0 blocker. The chart shows nothing without CP2 containers. Async creation (Option B) keeps the Chronograph broken until Grok completes, which creates a time-window of broken UI that has no graceful fallback.

2. **The context engine gives us enough signal for credible boundaries.** Scene headings, scene count, and location patterns are in `SceneFrame`. A 3-act screenplay is conventionally ~1/4 setup, ~1/2 confrontation, ~1/4 resolution by scene count. This is a known literary heuristic, not a guess. Screenwriting software (Final Draft, Highland, Arc Studio) all use scene-count or page-count heuristics for act detection.

3. **Grok summaries work on top of existing structure.** ◈OUI-29 was designed as "after pipeline completes, add summaries on top." The cleanest execution of that design is: structure exists synchronously, summaries arrive asynchronously. Blending CP2 creation into the async pass (Option B) violates that design intent and makes the async pass responsible for two orthogonal concerns.

4. **Option C adds complexity without a clear win.** Re-parenting rows asynchronously introduces orphan-point risk and requires two consistent writes to the same hierarchy. The incremental improvement (placeholder → semantic) is a UX nicety that doesn't justify the operational risk for this stage of the project.

5. **LLM semantic boundary refinement is a future improvement, not a requirement.** The semantic accuracy gap of scene-count heuristics is real but acceptable for the current scope. A future `refine-cp2` step (Option B logic, but optional and additive) can improve boundaries without being a blocker for the Chronograph.

### Summary

> Create CP2 (and CP1) in `stageExtractPoints()` using deterministic scene-count heuristics. The Grok async pass generates summaries only — it does not create structure. Semantic boundary refinement is a future enhancement, not a prerequisite.

---

## 4. Code Change Inventory

All changes are **additive only** to existing functions. No files outside of `src/jobs/bootstrap.ts`, `src/routes/chronograph.ts`, and `src/types/index.ts` require modification. Context engine is untouched.

### 4.1 `src/jobs/bootstrap.ts` — `stageExtractPoints()`

**Location:** After the GP1 creation loop (line ~778), before the GP2 beat loop.

**What to add:**
- Compute act boundary indices from total scene count using a heuristic function `computeActBoundaries(sceneCount: number): number[][]` — returns arrays of scene index ranges, e.g. `[[0,28],[29,84],[85,112]]` for a 3-act structure.
- For each act range, `INSERT` one CP2 row:
  - `pointClass: 'coarse'`, `coarseLevel: 2`, `parentId: cp3Id`
  - `title: actTitle(index, projectType)` — e.g. "Act I", "Season 1", "Part One"
  - `ordinal: actIndex`
  - `summary: null` — Grok will fill this in the async pass
- For each GP1 scene in this act's range, `INSERT` one CP1 row:
  - `pointClass: 'coarse'`, `coarseLevel: 1`, `parentId: cp2Id`
  - `title: gp1Scene.title` or `'Scene Group ${i}'`
  - `ordinal: sceneIndexWithinAct`
  - `summary: null`
- After CP1 rows are created, update each GP1 row's `parentId` to the corresponding CP1 (or keep GP1 parented to CP3 if CP1 is a thin wrapper — design call, see note below).

**Heuristic logic (`computeActBoundaries`):**
```
3-act structure (screenplays, comic arcs):
  Act I:   scenes 0  to floor(N * 0.25)
  Act II:  scenes floor(N * 0.25) to floor(N * 0.75)
  Act III: scenes floor(N * 0.75) to N-1

2-act structure (short films, episodes):
  Part I:  scenes 0 to floor(N * 0.5)
  Part II: scenes floor(N * 0.5) to N-1

Prose novels / comics (chapter-based):
  Chapters of ~15 scenes each, remainder in last chapter

Selection: determined by projectType field on source (screenplay → 3-act, episode → 2-act, novel → chapter)
```

### 4.2 `src/routes/chronograph.ts` — CP2 Container Response

**Location:** Lines 134–148 — the `cp2ChildMap` build and `cp2Containers` construction.

**Current:** Returns `pointIds: string[]` (child CP1 UUIDs).
**Required:** Return `startPosition: number` and `endPosition: number`.

**What to change:**
- The route must derive `startPosition` / `endPosition` from the `ordinal` range of GP1 points that belong to each CP2 container (via CP1 → GP1 chain, or via a CP2-ordinal-range lookup).
- Two implementation paths:
  - **Path 1 (derived at query time):** Join `points` through the CP2→CP1→GP1 chain, pull `MIN(gp1.ordinal)` and `MAX(gp1.ordinal)` per CP2, return as `startPosition`/`endPosition`.
  - **Path 2 (stored on CP2):** Store `startOrdinal` and `endOrdinal` on the CP2 row at creation time (bootstrap knows the scene range when it creates CP2). Route reads these directly.

**Recommendation for position storage:** Path 2 — store at creation time. The bootstrap already has the scene index range when it creates each CP2. Storing `startOrdinal` and `endOrdinal` directly on the CP2 row avoids a multi-join at query time and makes the route read-only with no derived computation.

**Schema change required:**
Add two nullable integer columns to `points` in `src/db/schema.ts`:
- `startOrdinal: integer('start_ordinal')` — for coarse points, the first GP1 ordinal in this container
- `endOrdinal: integer('end_ordinal')` — for coarse points, the last GP1 ordinal in this container

These replace the `startPosition`/`endPosition` that the frontend currently expects. The route maps them:
```typescript
startPosition: row.startOrdinal ?? 0,
endPosition: row.endOrdinal ?? 0,
```

**Type fix required (`src/types/index.ts`):**
Backend `CP2Container` interface — change `pointIds: string[]` to `startPosition: number; endPosition: number`. This aligns backend type with frontend expectation and eliminates BUG-02.

### 4.3 `src/db/schema.ts` — Schema Migration

Add to the `points` table definition:
```typescript
startOrdinal: integer('start_ordinal'),   // CP2/CP1: first GP1 scene ordinal in range
endOrdinal: integer('end_ordinal'),       // CP2/CP1: last GP1 scene ordinal in range
```

A migration is required. Existing CP3/GP1/GP2 rows leave these columns null (they don't need position ranges — they're not containers).

### 4.4 No Changes Required

- `src/context_engine/` — read-only per ◈OTC-2, and not needed
- `src/jobs/aftereffects.ts` — no CP2 changes needed here
- Frontend `Chronograph.tsx` — backend type fix resolves BUG-02 without frontend changes (assuming `startPosition`/`endPosition` are now populated correctly)

---

## 5. BUG-02 and BUG-04 — Position Range Resolution

**BUG-02 root cause:** Backend `CP2Container` returns `pointIds[]` but frontend reads `startPosition`/`endPosition`. Fix: change backend type to return `startPosition`/`endPosition` (derived from `startOrdinal`/`endOrdinal` on the CP2 row).

**BUG-04 root cause:** Even if CP2 existed, the route had no mechanism to compute `startPosition`/`endPosition` from child GP1 ordinals. Fix: by storing `startOrdinal`/`endOrdinal` at CP2 creation time (bootstrap), the route reads pre-computed values directly with no join complexity.

**Both bugs are resolved by the same schema addition** (`startOrdinal`/`endOrdinal` columns on `points`) combined with the CP2 creation logic in `stageExtractPoints()`. They are not separate fixes — they are the same fix applied at two layers.

---

## 6. Async Grok Pass — Revised Scope

With CP2 created synchronously, ◈OUI-29 is cleanly scoped to **summary generation only**:

1. Trigger: after `stageExtractPoints()` completes
2. Collect all points for the source ordered by hierarchy (GP2 → GP1 → CP1 → CP2)
3. For each point, call Grok with the point's prose content (GP2) or child summaries (GP1, CP1, CP2)
4. Write result to `points.summary`
5. Non-blocking: Chronograph renders immediately with correct structure; summaries populate as each call completes

**CP2 boundary refinement** (using Grok to improve act splits) is explicitly out of scope for ◈OUI-29 and should be tracked as a separate future task. The async pass does not write or modify CP2 structural data — summaries only.

---

*Forge — Investigation complete. @quora this document is at `docs/cp2-architecture-decision.md`. Ready for Maestro/user decision on proceeding with Option A implementation.*
