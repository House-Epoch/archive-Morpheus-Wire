# Lucid Lines AI — Technical Concept
**Produced by:** Forge | **Phase:** Concept | **Date:** 2026-03-12
**Task:** task-005 | **Ref:** docs/v1-concept-muse.md

---

## 1. Four-Graph Cascade Architecture

The user confirmed a 4-layer graph cascade replacing the POC's monolithic 7-phase extraction. Each graph is a distinct processing stage with defined inputs, outputs, and failure boundaries. One graph failing does not corrupt the others.

### 1.1 Entity Graph (Layer 1)

**Purpose:** Extract all world entities and their relationships from raw script.

**Inputs:**
- Ingested script segments (from parser/chunker — ported from POC)
- Wash pipeline output: cleaned text, entity roster, merge/block lists, alias groups

**Processing (ported from POC):**
- Wash pipeline: lint → verify merges → build entity roster → CAPS-tag
- Audit pipeline: type scoring (6-dimension), alias detection, scene detection
- Extraction phases 1-5 of the POC's 7-phase cascade:
  - Phase 1: World Parameters (principles, tech, customs, geography, physiology, genre)
  - Phase 2: Locations (bounded by world params)
  - Phase 3: Factions (bounded by world params + locations)
  - Phase 4: Characters (bounded by world params + locations + factions; species must match physiology)
  - Phase 5: Props (bounded by all above)
- These 5 phases remain strictly sequential — each phase's LLM prompt requires all prior phase outputs as bounding context. This is the POC's proven trickle-down architecture and there's no safe way to parallelize it.
- Graph algorithms: PageRank, betweenness centrality, degree centrality, community detection (label propagation)

**Outputs:**
- `entity_registry`: All entities with types, profiles, confidence scores
- `entity_relationships`: Character-to-character, faction-to-faction edges with types (ally, enemy, mentor, etc.)
- `entity_co_occurrences`: Frequency-weighted co-occurrence edges
- `graph_signals`: PageRank, betweenness, degree centrality, community ID, importance composite per entity
- `dialogue_stats` + `dialogue_edges`: Speaking patterns and conversation pairs

**Output Contract (what downstream graphs receive):**
```
EntityGraphOutput {
  entities: Entity[]              // id, name, type, profile, confidence
  relationships: Relationship[]   // source, target, type, weight
  communities: Community[]        // id, members[]
  importanceScores: Map<entityId, composite>
  dialogueEdges: DialogueEdge[]   // speaker, addressee, count
}
```

**Failure mode:** If Entity Graph fails, no downstream graph can run. This is the foundation. Failures here surface as: LLM rate limit (retry with backoff), malformed JSON (repair + retry with 2x tokens), or empty extraction (flag for user review on Bootstrap Review screen).

### 1.2 Point Graph (Layer 2 — parallel start)

**Purpose:** Extract the hierarchical story structure and map entities to story positions.

**Inputs:**
- EntityGraphOutput (entity roster with IDs, types, relationships)
- Ingested script segments
- Cleaned script text

**Processing (partially new, partially ported):**
- POC extraction phase 7 (Structure) provides the base: Series → Season → Episode → Act → Scene hierarchy
- NEW: Map each structure node to the Points tier system:
  - Tier 3: Series / Feature / Book (top-level container)
  - Tier 2: Season / Act / Chapter (grouping container)
  - Tier 1: Episode / Sequence / Panel (primary narrative unit)
  - Grain: Scene → Beat → Frame (finest prose unit with /s/, /b/, /f/ notation)
- NEW: For each Point, record: entity references (which characters/locations/props appear), parent Point ID, sequence index, summary, prose content reference
- Temporal positioning (ported from POC): first/peak/last offsets, presence ratio per entity
- Scene co-presence (ported from POC): entity-to-scene mention matrix

**Outputs:**
- `point_hierarchy`: Tree of Points with tier assignments, parent-child relationships, sequence order
- `point_entity_refs`: Junction table mapping Points to entities present in each Point
- `temporal_positions`: Entity lifecycle data (first appearance, peak activity, last appearance)
- `scene_copresence`: Entity-to-Point mention counts

**Output Contract:**
```
PointGraphOutput {
  points: Point[]                 // id, tier, parentId, title, summary, sequenceIndex
  pointEntityRefs: PointEntityRef[] // pointId, entityId, mentionCount
  temporalPositions: TemporalPosition[] // entityId, firstOffset, peakOffset, lastOffset, presenceRatio
}
```

**Failure mode:** If Point Graph fails, Narrative Graph can still partially run (it has entity data), but Chronograph will lack point positions. Bootstrap Review shows entity data without timeline.

### 1.3 Narrative Graph (Layer 2/3 — partial parallel, completes after Point)

**Purpose:** Extract story threads, character arcs, conflict pairs, and thematic connections.

**Inputs:**
- EntityGraphOutput (entities, relationships, communities, importance scores, dialogue edges)
- PointGraphOutput (point hierarchy, entity-to-point mapping, temporal positions) — waits for Point Graph
- Ingested script segments

**Processing (partially ported from POC):**
- POC extraction phase 6 (Narratives) provides: narrative thread definitions, plot points per thread, thread status (open/resolved/abandoned)
- Ported from POC graph layer: community-based cluster analysis identifies faction groupings
- NEW: Character arc classification — using entity importance composite + temporal positioning + dialogue patterns to classify arc types (rise, fall, flat, transformation)
- NEW: Conflict pair detection — entities in different communities with high co-occurrence + dialogue edges = conflict pair
- NEW: Tension curve computation — map narrative thread density across Point sequence to identify pacing (buildup, climax, resolution)
- NEW: Thread-to-Point assignment — which narrative threads are active in which Points (this feeds the Chronograph's track system)

**Outputs:**
- `narrative_threads`: Named story threads with type (main/subplot/thematic), status, description
- `thread_point_assignments`: Which threads are active in which Points (the Chronograph tracks)
- `character_arcs`: Arc classification per character (type, start state, end state, key transformations)
- `conflict_pairs`: Entity pairs in opposition with evidence
- `tension_curve`: Pacing data across the Point sequence

**Output Contract:**
```
NarrativeGraphOutput {
  threads: NarrativeThread[]      // id, name, type, status, description
  threadPointAssignments: ThreadPointAssignment[] // threadId, pointId, intensity
  characterArcs: CharacterArc[]   // entityId, arcType, startState, endState
  conflictPairs: ConflictPair[]   // entityA, entityB, type, evidence
  tensionCurve: TensionDataPoint[] // pointId, tensionScore
}
```

**Failure mode:** If Narrative Graph fails, the Chronograph still renders Points and entities (from Point Graph) but without narrative thread tracks. This is a degraded but usable state.

### 1.4 Project Graph (Layer 4 — Dual Structure: Unified Aggregation + Summary Index)

**Purpose:** Materialized unified aggregation layer for Chronograph performance, complemented by a lightweight summary index for source-graph traceability.

**User decision (revised): BOTH.** Forge recommended unified aggregation for Chronograph render performance. The user initially chose summary index, then revised to adopt both: unified aggregation as the primary structure (powers Chronograph reads via materialized views — 1-2 queries instead of 4+ joins), plus a summary index layer for lightweight source-graph cross-references and debugging. No conflict — complementary structures. Materialized views ARE the unified aggregation; the source tables remain authoritative; the index traces provenance.

**Inputs:**
- EntityGraphOutput (queried from source tables)
- PointGraphOutput (queried from source tables)
- NarrativeGraphOutput (queried from source tables)

**Processing (all new):**
- Create materialized view `chronograph_index`: pre-joins points + point_entity_refs + thread_point_assignments + tension_curve. Each row = one story unit with entity references and thread intensity values for the Chronograph line graph.
- Create materialized view `entity_timeline`: pre-joins entities + graph_signals + temporal_positions + character_arcs + point_entity_refs for entity lifeline queries in the World sidebar.
- Create materialized view `thread_tracks`: pre-joins narrative_threads + thread_point_assignments + points for thread track rendering.
- Create materialized view `world_overview`: aggregates entity counts by type, thread counts, point counts by tier for Bootstrap Review.

**Output contract (materialized views — NOT tables):**
```sql
-- chronograph_index: point_id, tier, type, title, sequence_index, parent_id,
--   entity_ids[], thread_ids[], tension_score
-- entity_timeline: entity_id, name, entity_type, importance_composite,
--   first_offset, peak_offset, last_offset, presence_ratio, arc_type, point_sequence[]
-- thread_tracks: thread_id, name, type, point_sequence[], intensity_curve[]
-- world_overview: project_id, character_count, location_count, faction_count,
--   prop_count, thread_count, point_counts_by_tier
```

**Refresh strategy:**
- `REFRESH MATERIALIZED VIEW CONCURRENTLY` — reads continue during refresh (no downtime)
- Triggered by: entity edit, point reorder, re-extraction
- NOT triggered by: page load, navigation, read-only queries
- Debounced: batch multiple edits before refreshing (500ms window)
- Rebuild time: sub-second for typical project sizes (hundreds of points)

**Failure mode:** If view refresh fails, stale view data serves reads (last successful state). If views don't exist yet, fall back to direct queries against source tables — 3-5 joins instead of 1, slower but functional.

### 1.5 Graph Engine: No Neo4j

Lex flagged Neo4j as AGPL (P0 watchlist). Confirmed — Neo4j Community Edition is AGPL-3.0, which is incompatible with a commercial SaaS deployment. We will NOT use Neo4j or any graph database engine. All graph data lives in PostgreSQL as relational tables with foreign keys. The POC already proves this works — its graph algorithms (PageRank, betweenness, community detection) operate on in-memory adjacency maps built from SQL query results, not on a graph database. This pattern ports directly to Postgres.

---

## 2. Parallel Execution Topology

User confirmed: parallel where possible. Here's the exact DAG.

### 2.1 Dependency Graph

```
[Ingest] ─────────────────────────────────────────────────┐
    ↓                                                      │
[Wash Pipeline] (sequential: lint → verify → roster)       │
    ↓                                                      │
[Audit Pipeline] (sequential: type-score → alias → scene)  │
    ↓                                                      │
[Entity Graph]                                             │
    ↓ (SYNC BARRIER — Entity output must complete)         │
    ├──────────────────┐                                   │
    ↓                  ↓                                   │
[Point Graph]    [Narrative Graph — partial]                │
    ↓                  ↓ (waits for Point Graph)           │
    ├──────────────────┘                                   │
    ↓ (SYNC BARRIER — both must complete)                  │
[Narrative Graph — completes]                              │
    ↓                                                      │
[Project Graph — aggregation]                              │
    ↓                                                      │
[Bootstrap Review]                                         │
```

### 2.2 Sync Barriers

**Barrier 1: Entity Graph completion.** Point Graph and partial Narrative Graph both need the full entity roster before they can start. This is a hard dependency — no entity data, no downstream work.

**Barrier 2: Point Graph completion.** Narrative Graph's thread-to-Point assignment and tension curve computation require the Point hierarchy. Narrative Graph starts partial work (extracting thread definitions, arc classifications from entity data alone) but blocks on tension curve and thread assignment until Points are ready.

**Barrier 3: All three graphs complete.** Project Graph aggregation cannot start until Entity, Point, and Narrative data are all finalized.

### 2.3 Parallel Window

The parallel window is between Barrier 1 and Barrier 2. During this window:
- Point Graph runs its structure extraction + tier mapping + entity-to-point refs
- Narrative Graph runs thread extraction + arc classification (using entity data only)

Both consume Entity Graph output independently. Neither needs the other's output to start.

After Point Graph completes, Narrative Graph receives Point data and completes its thread-to-Point assignment and tension curve. This is the sequential fallback within the parallel design.

### 2.4 Implementation: BullMQ Job Queue

Railway supports Redis (required for BullMQ). The cascade runs as a job flow:

- Job: `cascade.entity` — runs Entity Graph pipeline. On complete, enqueues `cascade.point` + `cascade.narrative-partial`
- Job: `cascade.point` — runs Point Graph. On complete, enqueues `cascade.narrative-complete`
- Job: `cascade.narrative-partial` — runs partial Narrative extraction (threads, arcs). Stores partial results. Waits.
- Job: `cascade.narrative-complete` — triggered by Point Graph completion. Loads partial results + Point data, completes thread assignments + tension curve.
- Job: `cascade.project` — triggered when both `cascade.point` and `cascade.narrative-complete` finish. Runs aggregation.

BullMQ FlowProducer handles the DAG natively — it supports parent/child job dependencies. No custom orchestration code needed.

### 2.5 Progress Streaming

The Bootstrap Progress screen (Muse's screen #2) shows four graph stages lighting up. SSE (Server-Sent Events) stream from the API server to the frontend:

```
event: cascade.progress
data: { "stage": "entity", "status": "running", "progress": 0.4, "detail": "Phase 3/5: Factions" }

event: cascade.progress
data: { "stage": "point", "status": "running", "progress": 0.2, "detail": "Building structure hierarchy" }

event: cascade.progress
data: { "stage": "narrative", "status": "waiting", "progress": 0, "detail": "Waiting for Point Graph" }

event: cascade.progress
data: { "stage": "project", "status": "pending", "progress": 0 }
```

BullMQ job progress events feed directly into the SSE stream. Each job updates its progress percentage, the API server relays to connected clients.

---

## 3. POC-to-Web Migration Assessment

### 3.1 What Survives (port directly)

| POC Component | Files | Migration Path |
|---------------|-------|----------------|
| Script parser (MD/TXT/PDF) | `src/ingestion/parser.ts`, `chunker.ts` | Direct port — add file upload wrapper |
| Wash pipeline (lint, verify, roster) | `src/wash/*` | Direct port — change file I/O to buffer I/O |
| Audit pipeline (type scorer, alias detector, scene detector) | `src/audit/*` | Direct port — pure computation, no I/O dependency |
| Extraction phases 1-5 (entities) | `src/extraction/pipeline.ts`, `prompts.ts` | Port extraction logic — change from sequential CLI to BullMQ job |
| Extraction phase 6 (narratives) | Same files | Port — becomes part of Narrative Graph job |
| Extraction phase 7 (structure) | Same files | Port — becomes part of Point Graph job |
| Context grabber | `src/extraction/context-grabber.ts` | Direct port |
| Graph algorithms | `src/graph/*` | Direct port — algorithms operate on in-memory Maps, database-agnostic |
| Zod schemas | `src/types/entities.ts` | Direct port — add new Point and Thread schemas |
| Patterns module | `src/patterns.ts` | Direct port — no changes needed |
| Dialogue parser | `src/wash/dialogue-parser.ts` | Direct port |
| LLM integration | `src/api/grok.ts` | Port — keep OpenAI SDK pattern, make model configurable |
| Dedup logic | `src/extraction/dedup.ts` | Direct port |

**Survival rate: ~85% of POC logic ports directly.** The core extraction pipeline, graph algorithms, wash/audit pipelines, and type schemas are all reusable. The POC was well-architected for this.

### 3.2 What Gets Rebuilt

| Component | Reason | New Implementation |
|-----------|--------|-------------------|
| CLI entry point (`index.ts`) | CLI → web API | Express/Fastify REST API + BullMQ workers |
| SQLite database layer (`context/db.ts`) | SQLite → PostgreSQL | Prisma ORM or Drizzle ORM with Postgres adapter |
| File I/O (read script from disk) | Disk → upload | Multer file upload → S3/Railway Volume storage |
| Sequential pipeline runner | Sequential → parallel DAG | BullMQ FlowProducer with job dependencies |
| Graph builder (reads from SQLite) | SQLite queries → Postgres queries | Rewrite DB queries, keep algorithm logic |

### 3.3 What's New (not in POC)

| Component | Purpose |
|-----------|---------|
| Point Graph layer | Maps POC structure to Points tier system — new schema, new extraction prompts |
| Project Graph aggregation | Materializes unified Chronograph data — new computation |
| Thread-to-Point assignment | Maps narrative threads to Point positions — new |
| Tension curve computation | Pacing analysis across Point sequence — new |
| Character arc classification | Categorizes arcs from importance + temporal data — new |
| User/auth system | Login, register, project ownership — new |
| Project management | Create/list/delete projects, multi-project support — new |
| File upload handling | Script upload with type detection — new |
| SSE progress streaming | Real-time cascade progress to frontend — new |
| Chronograph data API | Query endpoints for timeline rendering — new |
| Entity CRUD API | Read/update entities from frontend — new |
| Point CRUD API | Read/update/reorder Points — new |

---

## 4. Railway Deployment Architecture

### 4.1 Service Topology

Railway deploys as 3 services:

**Service 1: API Server (Express/Fastify)**
- Handles HTTP requests: auth, project CRUD, entity CRUD, Point CRUD, file upload
- Serves SSE stream for cascade progress
- Enqueues cascade jobs to BullMQ
- Serves static frontend (React SPA built at deploy time)

**Service 2: Worker (BullMQ processor)**
- Processes cascade jobs: entity, point, narrative, project graph
- Heavy LLM calls happen here (isolated from API server)
- Scales independently — can run multiple workers if needed
- Shares Postgres and Redis with API server

**Service 3: Redis**
- BullMQ job queue backend
- SSE pub/sub for progress streaming
- Railway provides managed Redis

**Shared: PostgreSQL**
- Railway provides managed Postgres
- All entity data, graph signals, project data, user accounts

### 4.2 PostgreSQL Schema (Migration from SQLite)

The POC's 17-table SQLite schema maps to Postgres with these changes:

**Structural changes:**
- `INTEGER PRIMARY KEY` → `SERIAL PRIMARY KEY` or `UUID`
- `TEXT DEFAULT (datetime('now'))` → `TIMESTAMPTZ DEFAULT NOW()`
- Add `project_id` foreign key to ALL entity tables (multi-project support)
- Add `user_id` to `project` table (ownership)
- JSON array fields (`aliases TEXT`, `motivations TEXT`) → `JSONB` columns (Postgres native JSON queries)

**New tables (not in POC):**

```sql
-- User management
CREATE TABLE users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Points hierarchy (new — the Point Graph output)
CREATE TABLE points (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  parent_id UUID REFERENCES points(id),
  tier INTEGER NOT NULL,          -- 3=Series, 2=Season, 1=Episode, 0=Grain
  title TEXT NOT NULL,
  summary TEXT,
  prose_content TEXT,             -- Grain-level prose with /f/, /b/, /s/ notation
  sequence_index INTEGER NOT NULL,
  grain_type TEXT,                -- 'scene' | 'beat' | 'frame' (only for tier 0)
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Point-entity references (junction)
CREATE TABLE point_entity_refs (
  point_id UUID NOT NULL REFERENCES points(id) ON DELETE CASCADE,
  entity_id TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  mention_count INTEGER DEFAULT 1,
  PRIMARY KEY (point_id, entity_id)
);

-- Narrative threads
CREATE TABLE narrative_threads (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  description TEXT,
  type TEXT NOT NULL,              -- 'main' | 'subplot' | 'thematic'
  status TEXT DEFAULT 'open'       -- 'open' | 'resolved' | 'abandoned'
);

-- Thread-to-Point assignments (Chronograph tracks)
CREATE TABLE thread_point_assignments (
  thread_id UUID NOT NULL REFERENCES narrative_threads(id) ON DELETE CASCADE,
  point_id UUID NOT NULL REFERENCES points(id) ON DELETE CASCADE,
  intensity REAL DEFAULT 1.0,      -- thread activity level at this point
  PRIMARY KEY (thread_id, point_id)
);

-- Character arcs
CREATE TABLE character_arcs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  entity_id TEXT NOT NULL,
  arc_type TEXT NOT NULL,          -- 'rise' | 'fall' | 'flat' | 'transformation'
  start_state TEXT,
  end_state TEXT,
  key_transformations JSONB
);

-- Conflict pairs
CREATE TABLE conflict_pairs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  entity_a TEXT NOT NULL,
  entity_b TEXT NOT NULL,
  conflict_type TEXT,
  evidence TEXT
);

-- Tension curve data
CREATE TABLE tension_curve (
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  point_id UUID NOT NULL REFERENCES points(id) ON DELETE CASCADE,
  tension_score REAL NOT NULL,
  PRIMARY KEY (project_id, point_id)
);

-- Project Graph: Materialized Views (dual structure)
-- Summary index semantics (no data duplication) + unified query surface for Chronograph

CREATE MATERIALIZED VIEW chronograph_data AS
SELECT
  p.id AS point_id, p.project_id, p.tier, p.type, p.title, p.sort_order, p.parent_id,
  COALESCE(array_agg(DISTINCT e.name) FILTER (WHERE e.id IS NOT NULL), '{}') AS entity_names,
  COALESCE(array_agg(DISTINCT e.type) FILTER (WHERE e.id IS NOT NULL), '{}') AS entity_types,
  COALESCE(array_agg(DISTINCT nt.id) FILTER (WHERE nt.id IS NOT NULL), '{}') AS thread_ids,
  COALESCE(array_agg(DISTINCT nt.name) FILTER (WHERE nt.name IS NOT NULL), '{}') AS thread_names,
  tc.tension_score,
  p.sort_order AS x_position
FROM points p
LEFT JOIN point_entity_refs per ON per.point_id = p.id
LEFT JOIN entities e ON e.id = per.entity_id
LEFT JOIN thread_point_assignments tpa ON tpa.point_id = p.id
LEFT JOIN narrative_threads nt ON nt.id = tpa.thread_id
LEFT JOIN tension_curve tc ON tc.point_id = p.id AND tc.project_id = p.project_id
GROUP BY p.id, tc.tension_score;

CREATE UNIQUE INDEX idx_chrono_point ON chronograph_data(point_id);
CREATE INDEX idx_chrono_project ON chronograph_data(project_id);
CREATE INDEX idx_chrono_tier ON chronograph_data(project_id, tier);

CREATE MATERIALIZED VIEW entity_summary AS
SELECT
  e.id AS entity_id, e.project_id, e.name, e.type, e.aliases, e.confidence, e.profile,
  gs.pagerank, gs.betweenness, gs.degree_centrality, gs.community_id, gs.importance_composite,
  ca.arc_type, ca.start_state, ca.end_state,
  ds.line_count AS dialogue_lines, ds.word_count AS dialogue_words,
  tp.first_offset, tp.peak_offset, tp.last_offset, tp.presence_ratio,
  (SELECT COUNT(*) FROM point_entity_refs per WHERE per.entity_id = e.id) AS point_count
FROM entities e
LEFT JOIN graph_signals gs ON gs.entity_id = e.id AND gs.project_id = e.project_id
LEFT JOIN character_arcs ca ON ca.entity_id = e.id AND ca.project_id = e.project_id
LEFT JOIN dialogue_stats ds ON ds.entity_id = e.id AND ds.project_id = e.project_id
LEFT JOIN temporal_positions tp ON tp.entity_id = e.id AND tp.project_id = e.project_id;

CREATE UNIQUE INDEX idx_entity_summary_id ON entity_summary(entity_id);
CREATE INDEX idx_entity_summary_project ON entity_summary(project_id);

CREATE MATERIALIZED VIEW world_overview AS
SELECT p.id AS project_id,
  (SELECT COUNT(*) FROM entities e WHERE e.project_id = p.id AND e.type = 'character') AS character_count,
  (SELECT COUNT(*) FROM entities e WHERE e.project_id = p.id AND e.type = 'location') AS location_count,
  (SELECT COUNT(*) FROM entities e WHERE e.project_id = p.id AND e.type = 'faction') AS faction_count,
  (SELECT COUNT(*) FROM entities e WHERE e.project_id = p.id AND e.type = 'prop') AS prop_count,
  (SELECT COUNT(*) FROM narrative_threads nt WHERE nt.project_id = p.id) AS thread_count,
  (SELECT COUNT(*) FROM points pt WHERE pt.project_id = p.id AND pt.tier = 3) AS tier3_count,
  (SELECT COUNT(*) FROM points pt WHERE pt.project_id = p.id AND pt.tier = 2) AS tier2_count,
  (SELECT COUNT(*) FROM points pt WHERE pt.project_id = p.id AND pt.tier = 1) AS tier1_count,
  (SELECT COUNT(*) FROM points pt WHERE pt.project_id = p.id AND pt.tier = 0) AS grain_count,
  p.bootstrap_status
FROM projects p;

-- Refresh after extraction or entity edit:
-- REFRESH MATERIALIZED VIEW CONCURRENTLY chronograph_data;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY entity_summary;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY world_overview;

-- Thread tracks (rendering config — lightweight table)
CREATE TABLE thread_tracks (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  thread_id UUID NOT NULL REFERENCES narrative_threads(id) ON DELETE CASCADE,
  track_order INTEGER NOT NULL,
  color TEXT
);

-- Cascade job tracking
CREATE TABLE cascade_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  stage TEXT NOT NULL,             -- 'entity' | 'point' | 'narrative' | 'project'
  status TEXT DEFAULT 'pending',   -- 'pending' | 'running' | 'completed' | 'failed'
  progress REAL DEFAULT 0,
  detail TEXT,
  started_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  error TEXT
);
```

**Ported tables (from POC, with project_id added):**
- `projects` (was `project`)
- `world_params`
- `characters` + `character_relationships`
- `locations`
- `factions` + `faction_relationships`
- `props`
- `narratives` + `plot_points`
- `structure`
- `entity_mentions`
- `entity_co_occurrences`
- `graph_signals`
- `temporal_positions`
- `scene_copresence`
- `dialogue_stats` + `dialogue_edges`
- `extraction_log`

### 4.3 API Route Map

**Auth:**
- `POST /api/auth/register` — create account
- `POST /api/auth/login` — get JWT
- `POST /api/auth/logout` — invalidate token

**Projects:**
- `GET /api/projects` — list user's projects
- `POST /api/projects` — create project (name, optional script upload)
- `GET /api/projects/:id` — get project with cascade status
- `DELETE /api/projects/:id` — delete project + all data

**Bootstrap:**
- `POST /api/projects/:id/bootstrap` — upload script + start cascade (multipart form)
- `POST /api/projects/:id/bootstrap/pitch` — text pitch + start cascade
- `GET /api/projects/:id/bootstrap/progress` — SSE stream of cascade progress
- `GET /api/projects/:id/bootstrap/review` — get Bootstrap Review data (entity counts, Chronograph preview)
- `POST /api/projects/:id/bootstrap/confirm` — user confirms, enters workspace

**Entities:**
- `GET /api/projects/:id/entities` — list all entities (filterable by type)
- `GET /api/projects/:id/entities/:entityId` — get full entity profile
- `PUT /api/projects/:id/entities/:entityId` — update entity (triggers Project Graph rebuild)

**Points:**
- `GET /api/projects/:id/points` — get point hierarchy (tree)
- `GET /api/projects/:id/points/:pointId` — get single point with prose
- `PUT /api/projects/:id/points/:pointId` — update point (title, summary, prose)
- `POST /api/projects/:id/points` — create new point
- `PATCH /api/projects/:id/points/reorder` — reorder points (triggers Chronograph rebuild)

**Chronograph:**
- `GET /api/projects/:id/chronograph` — get Chronograph line graph data (from chronograph_index materialized view)
- `GET /api/projects/:id/chronograph/threads` — get narrative thread line definitions (from thread_tracks view)
- `GET /api/projects/:id/chronograph/entity-lifelines` — get entity temporal data (from entity_timeline view)

**AI Copilot:**
- `POST /api/projects/:id/copilot/generate` — generate prose for a point (streaming response)
- `POST /api/projects/:id/copilot/summarize` — summarize up from grain to tier

### 4.4 Tech Stack

- **Runtime:** Node.js 20 LTS (matches POC)
- **API Framework:** Fastify (faster than Express, built-in schema validation, native TypeScript)
- **ORM:** Drizzle ORM (lightweight, SQL-first, excellent Postgres support, no code generation step)
- **Auth:** JWT with bcrypt password hashing (simple, stateless, Railway-friendly)
- **Job Queue:** BullMQ + Redis (DAG job flows, progress tracking, retry logic)
- **File Upload:** Multer → Railway Volume (persistent storage) or S3 if scaling beyond single instance
- **LLM:** xAI Grok via OpenAI-compatible SDK (ported from POC) — model configurable for future swaps
- **Frontend:** React + Vite (deployed as static build served by Fastify)
- **Chronograph Rendering:** Narrative intensity line graph — Visx (SVG) or Konva.js (Canvas). See Section 5. Decision deferred to Validation phase POC.
- **SSE:** Native Fastify SSE plugin for cascade progress

---

## 5. Project Graph Implementation — Materialized View Query Patterns

### 5.1 What the Chronograph Needs to Render

Based on Muse's corrected concept doc, the Chronograph is a **narrative intensity line graph** (colored lines connecting dot nodes, not a Gantt chart). It renders:

1. **Thread lines** — colored lines connecting dot nodes at each story unit, one per narrative thread
2. **Intensity axis** — color spectrum (orange = high, cyan = low) showing narrative importance
3. **Dot nodes** — clickable points at each story unit showing thread intensity
4. **Scope zoom** — Series scope shows Seasons, Season scope shows Episodes, Episode scope shows Beats
5. **Details panel** — below graph, shows point content + board image slot on dot click
6. **Position markers** — current read/write position cursor

### 5.2 Query Patterns (all 1-query against materialized views)

**Pattern A: Load Chronograph for current scope**
```sql
SELECT cd.point_id, cd.tier, cd.title, cd.x_position, cd.entity_names,
       cd.thread_ids, cd.thread_names, cd.tension_score
FROM chronograph_data cd
WHERE cd.project_id = $1 AND cd.tier = $2
ORDER BY cd.x_position;
```
**1 query against materialized view.** No runtime joins.

**Pattern B: Filter by narrative thread**
```sql
SELECT cd.* FROM chronograph_data cd
WHERE cd.project_id = $1 AND $2 = ANY(cd.thread_ids);
```
**1 query with array containment.**

**Pattern C: Entity summary for sidebar**
```sql
SELECT es.* FROM entity_summary es
WHERE es.project_id = $1 ORDER BY es.importance_composite DESC;
```
**1 query.** Full profile + all computed signals in one row.

**Pattern D: Entity lifeline**
```sql
SELECT es.name, es.first_offset, es.peak_offset, es.last_offset,
       es.presence_ratio, es.importance_composite, es.arc_type
FROM entity_summary es
WHERE es.project_id = $1 AND es.entity_id = $2;
```
**1 query.**

**Pattern E: Bootstrap Review**
```sql
SELECT * FROM world_overview WHERE project_id = $1;
```
**1 query.** All counts and status in one row.

**Pattern F: Reorder point**
```sql
UPDATE points SET sort_order = $2 WHERE id = $1;
REFRESH MATERIALIZED VIEW CONCURRENTLY chronograph_data;
```
Write to source table, then concurrent refresh (reads continue during rebuild).

### 5.3 Performance Guarantee

All Chronograph reads are 1 query against an indexed materialized view — same performance as dedicated aggregation tables but with no data duplication. The dual structure works: materialized views serve as the unified aggregation read surface (fast queries) while being defined as SQL joins across source graph tables (summary index semantics). Refresh is sub-second for typical project sizes. Writes are rare (edits), reads are constant (every zoom, scroll, filter).

---

## 6. Risk Assessment

### 6.1 Resolved Risks

| Risk | Resolution |
|------|-----------|
| Neo4j AGPL license | Confirmed no graph DB — Postgres relational tables with in-memory algorithms |
| Parallel cascade complexity | BullMQ FlowProducer handles DAG natively — no custom orchestration |
| Project Graph semantics | Dual structure (user revised): unified aggregation via materialized views (primary — Chronograph reads) + summary index for provenance tracing (secondary). Source graphs remain authoritative. |

### 6.2 Active Risks (carry to Validation phase)

| Risk | Severity | Mitigation |
|------|----------|-----------|
| Chronograph rendering library choice | MEDIUM (downgraded from HIGH) | Muse's corrected spec: narrative intensity line graph (not Gantt). Line graphs are a solved charting problem — SVG-based (Visx, D3, Recharts) handles this natively. The remaining risk is the custom interactivity: click dot → Details panel, scope-based X-axis switching, thread pill toggle. Validation POC needed: Visx (SVG, React-native) vs D3 (lower-level control). Canvas (Konva) likely unnecessary. Previous builds failed on Gantt complexity — the line graph correction removes the core failure mode. |
| Point Graph extraction accuracy | MEDIUM | The POC's structure extraction (phase 7) is proven, but mapping to the Points tier system is new. Validation POC needed with real script data. |
| LLM cost at scale | LOW | POC benchmarks: ~$0.25 per script. Acceptable for v1. Monitor and add cost controls in v1.1. |
| Bootstrap time UX | LOW | Parallel cascade reduces wall-clock time vs sequential. SSE progress stream manages user expectations. Target: < 2 minutes for 50K-token script. |

---

## 7. Feasibility Verdict

Every feature in Muse's v1 concept is buildable with this architecture. No feature is infeasible. The POC provides ~85% of the extraction and graph logic — the web migration is primarily wrapping proven logic in an API layer and adding the new Point/Narrative/Project graph layers.

The Chronograph rendering risk has been significantly reduced by Muse's UI correction — a narrative intensity line graph is a solved charting problem, not the unsolved Gantt-with-drag that killed previous builds. Validation POC should confirm Visx handles the custom interactivity at expected data density.

---

## 8. Workspace Navigation (Corrected from UI Mockups)

The workspace uses left sidebar + tab navigation (NOT split panel):
- **Left Sidebar:** World | Writer | Boards (v2)
- **World section:** Entity management sub-tabs (World/Characters/Locations/Factions/Props)
- **Writer section:** Three tabs — Scripts | Chronograph | Prompts
- Script Writer and Chronograph are never rendered simultaneously — independent tab loads, no synchronized state

---

## 9. Lex Carry-Forward (Blueprint Gate)

- LEX-001 (P1): Remove copyrighted test PDFs before Railway deployment
- LEX-002 (P2): GDPR disclosure for xAI API sub-processing
- LEX-003 (P0 — CLOSED): No Neo4j, Postgres-only confirmed
- LEX-004: ToS must include user content responsibility clause
