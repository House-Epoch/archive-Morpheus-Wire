# Blueprint: Backend Services & Integration
**Agent:** 0kode | **Arch ID:** arch-005 | **Phase:** Blueprint | **Date:** 2026-03-16

---

## 1. Overview

The Lucid Lines AI backend is a **Fastify v5 TypeScript** service deployed to Railway. It is not FastAPI — this document corrects any prior spec confusion and documents the actual stack: Fastify, Drizzle ORM, BullMQ, PostgreSQL, Supabase Storage, and the `pdf-parse` npm package for PDF text extraction in production.

The extraction approach was validated by the Python POC (`point-graph-poc.py`) using `pdfplumber`, achieving **100% Tier 2 source-location coverage** across 2,430 narrative points from a 130-page screenplay. The TypeScript `context_engine/` module ports that logic exactly, substituting `pdf-parse` for `pdfplumber`.

---

## 2. Service Structure

### Entry Point

`src/index.ts` — registers all plugins and route modules, starts BullMQ workers, ensures Supabase buckets, and binds on `PORT` (default 3000).

### Plugin Stack

| Plugin | Purpose |
|--------|---------|
| `@fastify/cors` | CORS (origin: true, credentials: true) |
| `@fastify/jwt` | JWT auth (7-day expiry, `JWT_SECRET` env) |
| `@fastify/multipart` | File uploads (50 MB hard limit) |
| `@fastify/websocket` | WebSocket for pipeline progress streaming |
| `@fastify/static` | Serve `/public/` static assets |

### Route Modules (14 total)

| # | Module | File | Responsibility |
|---|--------|------|---------------|
| 1 | Auth | `src/routes/auth.ts` | Register, login, JWT issue/refresh |
| 2 | Projects | `src/routes/projects.ts` | CRUD, project type switch, bootstrap trigger |
| 3 | Sources | `src/routes/sources.ts` | Source upload, format detection, rawText storage, version history |
| 4 | Pipeline | `src/routes/pipeline.ts` | Bootstrap Phase 1/2 trigger (`pipelineRoutes`), debug introspection (`pipelineDebugRoutes`), job status, entity confirm gate |
| 5 | Entities | `src/routes/entities.ts` | Entity CRUD, field updates, alias management, graph queries |
| 6 | Points | `src/routes/points.ts` | Point hierarchy reads, prose saves, scope-filtered views |
| 7 | Chronograph | `src/routes/chronograph.ts` | Narrative thread reads, thread-point intensity |
| 8 | World | `src/routes/world.ts` | World context reads/writes |
| 9 | Images | `src/routes/images.ts` | Entity/project image URL queries |
| 10 | Image Storage | `src/routes/image-storage.ts` | Supabase bucket proxy, upload/delete |
| 11 | Image Gen | `src/routes/image-gen.ts` | On-demand Replicate portrait/cover generation |
| 12 | Coverage Stats | `src/routes/coverage-stats.ts` | Glyph coverage diagnostics per project |
| 13 | News | `src/routes/news.ts` | News posts, read-state tracking |
| 14 | Agent Test | `src/routes/agent-test.ts` | Dev/test-only routes — dynamically imported, skipped in `NODE_ENV=production` |

All routes (except `GET /health` and `POST /auth/*`) require JWT authentication via the `authenticate` decorator in `src/middleware/auth.ts`.

`pipeline.ts` is notable: it registers **two** Fastify plugin groups (`pipelineRoutes` and `pipelineDebugRoutes`) from one file, both wired in `src/index.ts`.

---

## 3. Extraction Pipeline Integration

### POC Validation Baseline

The Python POC used `pdfplumber` to parse a 130-page screenplay (batman-begins). Results:

| Metric | Value |
|--------|-------|
| Pages processed | 130 |
| Points extracted | 2,430 |
| Source location coverage | **100%** (every point carries `page` + `char_offset`) |
| Tier 2 accuracy | **100%** (slug-line + character cue regex vs. manual spot check) |
| Known false positive | Batman Begins title card on p.1 — mitigated by `first_slug_found` gate |

The TypeScript port is a line-for-line algorithmic translation of the Python regex/detection logic. `pdf-parse` (npm) replaces `pdfplumber` as the PDF reader; extraction rules are identical.

### File Type Router

```
Uploaded file
├── .pdf  (application/pdf)   → extract_pdf_screenplay()   — pdf-parse + SLUG_RE + CHAR_CUE_RE
├── .txt  (text/plain)        → extract_txt_outline()      — line regex, episode markers
└── .md   (text/markdown)     → extract_md_pitch()         — header parser, entity lists
```

Implemented in `src/context_engine/extraction/scene-parser.ts` as `parseScriptAuto()` with `detectFormat()` routing. Format is persisted to `sources.format` at ingest time.

### Stage 1 — Ingest (`src/jobs/bootstrap.ts`)

1. `normalizeSourceText()` — strip BOM, normalize line endings, collapse excess whitespace
2. `parseScriptAuto()` — auto-detect format, route to extractor
3. Produce `SceneFrame[]` → write `scenes` count to job logs

**SceneFrame fields:** `scene_number`, `scene_heading`, `int_ext`, `location`, `time_of_day`, `action_description`, `characters_present`, `dialogue_lines`, `mood_keywords`, `raw_text`

### PDF Extraction Details (pdf-parse)

```typescript
// Production equivalent of POC's SLUG_RE + CHAR_CUE_RE
const SLUG_RE = /^(INT\.|EXT\.|INT\/EXT\.|I\/E\.)\s*(.+?)(?:\s*--\s*(.+))?$/i;
const CHAR_CUE_RE = /^([A-Z][A-Z\s'\-\.]{1,40})(?:\s*\([^)]+\))?$/;
```

Source location fields preserved per point:
- `page: number` — PDF page number (1-indexed)
- `char_offset: number` — character offset within page (page-relative, not global)

Title-card false positive fix: lines are skipped until the first valid slug match (`first_slug_found` flag) — prevents "B A T M A N B E G I N S" from registering as a scene heading.

### Point Hierarchy Builder

Produces the `PointDbRecord[]` tree:

```
CP3  (project root — pointClass: 'coarse', coarseLevel: 3)
└── GP1 / Scene  (pointClass: 'grain', grainLevel: 1 — one per SceneFrame)
    ├── GP2 / Beat  (grainLevel: 2 — 1–5 per scene, prose paragraphs or dialogue chunks)
    └── GP3 / Frame  (grainLevel: 3 — one per scene for visual composition)
```

Every point stores: `sourceId`, `parentId`, `ordinal`, `breadcrumb`, `title`, `summary`, `prose`.

Source location is stored via the `frameComponents` table for GP3 points (component types: dialogue, action, signals).

---

## 4. Source Location Tracking — 100% Coverage

Every extraction path assigns location at construction time. Coverage is guaranteed by architecture: `parseScriptAuto()` returns a `SceneFrame` only if a valid slug is found; slug detection captures `page` and `char_offset` before yielding the frame. No frame is produced without a location.

| File Type | Primary Locator | Secondary Locator |
|-----------|----------------|-------------------|
| PDF | `page` (integer, 1-indexed) | `char_offset` (page-relative) |
| TXT | `line_number` (integer) | `char_offset` |
| MD | `line_number` (integer) | `char_offset` |

### Storage Locations

| Location | What's Stored |
|----------|--------------|
| `points.breadcrumb` | Human-readable path: `"Scene 12 / Page 45"` |
| `frameComponents` | Per-component (dialogue speaker, action text, signals) with `page` + `char_offset` |
| `entityEvidence` | Per-entity scene mention with `sceneNumber` and `contextWindow` |

---

## 5. Error Handling Per Stage

The bootstrap pipeline has 8 stages. Each stage has its own error posture — fatal errors abort the job; non-fatal errors log and continue.

### Stage Error Matrix

| Stage | Stage Name | Error Type | Posture | Job Outcome |
|-------|-----------|-----------|---------|-------------|
| 1 | Ingest | Corrupt PDF (`PDFSyntaxError`, pdf-parse parse fail) | **Fatal** | `status = 'failed'`, `error = 'file_corrupt'` |
| 1 | Ingest | Empty extraction (0 scenes) | **Fatal** | `status = 'failed'`, `error = 'no_scenes_extracted'` |
| 1 | Ingest | Unknown file type | **Fatal** | `status = 'failed'`, `error = 'unsupported_format'` |
| 2 | Extract Entities | Resolve pipeline crash (unhandled exception) | **Fatal** | Job fails, full stack trace in `jobs.result` |
| 2 | Extract Entities | Zero entities resolved | **Non-fatal** | Continues to confirmation gate with empty list; user sees warning in UI |
| — | Confirmation Gate | User takes no action (timeout) | **Non-fatal** | Job stays in `awaiting_confirmation` indefinitely; no auto-fail |
| 3 | Enrich | LLM timeout / rate limit (per entity) | **Non-fatal** | Per-entity `try/catch`; entity fields left empty; job continues |
| 3 | Enrich | LLM returns malformed JSON | **Non-fatal** | Parse error caught; raw LLM text logged to `jobs.result`; entity skipped |
| 4 | Build Graph | Co-occurrence calculation error | **Non-fatal** | Graph built with available data; partial edges logged |
| 5 | World Context | LLM timeout / malformed response | **Non-fatal** | `world_context` row written with empty fields; enrichment proceeds |
| 6 | Threading | Thread extraction error | **Non-fatal** | Zero threads written; chronograph will be empty |
| 7 | Extract Points | Point engine crash | **Fatal** | `status = 'failed'`; stage 8 skipped |
| 8 | Images | Replicate API failure (per scene) | **Non-fatal** | Scene marked as `image_failed`; job completes with `completed` status |
| 8 | Images | Stage skipped (images disabled) | **Non-fatal** | No-op; `completed` status unaffected |

### Job Status Flow

```
pending
  └── running
        ├── awaiting_confirmation  (Phase 1 done — user entity review)
        │     └── running          (Phase 2 start — user confirmed)
        │           └── completed
        └── failed                 (any fatal error in any stage)
```

`jobs.result` (JSONB) accumulates structured log entries per stage:

```json
{ "stage": "enrich", "progress": 60, "message": "entity 'Joker' LLM timeout — skipped", "ts": "..." }
```

---

## 6. Caching Strategy

### Design Principle: No Dedicated Cache Layer in v1

Redis is present but used **exclusively for BullMQ job queues** — it is not a response cache. No dedicated cache layer (Redis cache, in-memory LRU, etc.) is required in v1 because:

1. **Bootstrap jobs** are long-running background tasks, not repeated queries.
2. **Read routes** (points, entities, world context) are PostgreSQL-read-bound; indexes cover all hot read paths.
3. **LLM enrichment** runs once per entity per bootstrap — never repeated within the same job.

### What Is Cached and Where

| Resource | Cache Location | Mechanism |
|----------|---------------|-----------|
| **Glyph lookup tables** | In-process constants | `auto-prompter.ts` exports compiled maps (hair, build, env, time, etc.) — allocated once at module load, zero DB reads per prompt |
| **Glyph library (400+ assignments)** | In-process constants | `library.ts` exports `LIBRARY` dict as a TypeScript `Record<string, string[]>` |
| **World context** | PostgreSQL (`world_context` table) | Written once by Stage 5; read by Stage 3 (enrichment) for every entity — single `SELECT` per job, not per entity |
| **Entity enrichment prompts** | Deduplication by name hash | Before calling LLM, check existing `entity_fields` row — skip enrichment if fields already populated (avoids re-running on partial retries) |

### v2 Caching Considerations

- **Entity prompt dedup** by name hash across project versions (currently per-project only)
- **pdf-parse result caching** for re-run scenarios where rawText hasn't changed
- **Selective stage rerun** (`POST /sources/:id/rerun`) already avoids re-running all stages — partial invalidation handled at the job level, not cache layer

---

## 7. Railway Deployment

### Configuration (`railway.json`)

```json
{
  "build": { "builder": "NIXPACKS", "buildCommand": "npm run build" },
  "deploy": {
    "startCommand": "npm run start",
    "healthcheckPath": "/health",
    "restartPolicyType": "ON_FAILURE",
    "restartPolicyMaxRetries": 3
  }
}
```

`npm run build` = `tsc` (compiles `src/` → `dist/`)
`npm run start` = `node dist/index.js`

### Required Environment Variables (8)

| Variable | Purpose | Notes |
|----------|---------|-------|
| `DATABASE_URL` | PostgreSQL connection string | Railway Postgres plugin |
| `REDIS_URL` | Redis connection (BullMQ + ioredis) | Railway Redis plugin |
| `JWT_SECRET` | JWT signing secret | Min 32 chars; no default in production |
| `XAI_API_KEY` | xAI Grok API key (OpenAI-compatible) | `https://api.x.ai/v1` base URL |
| `SUPABASE_URL` | Supabase project URL | External — not a Railway plugin |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase service key | Required for Storage bucket access |
| `REPLICATE_API_TOKEN` | Replicate API token | Image generation; Stage 8 only |
| `PORT` | Server bind port | Default `3000`; Railway sets this automatically |

`NODE_ENV` is set by Railway automatically from the deployment environment — not a manually required variable.

### Service Dependencies

```
lucid-lines-api   (Fastify/Node — this service)
    ├── PostgreSQL   (Railway Postgres plugin — DATABASE_URL)
    ├── Redis        (Railway Redis plugin — REDIS_URL, BullMQ queues only)
    └── Supabase     (external — Storage buckets for generated images)
```

---

## 8. Performance Notes

**PDF extraction** (pdf-parse): ~130 pages in 2–3s. For large TV packages (600+ pages), bootstrap runs as a BullMQ background job — clients poll `GET /jobs/:id` or receive WebSocket progress. No request timeout risk.

**pdf-parse is synchronous.** For v2 parallel extraction on large files, wrap page iteration in `Promise.all` with a worker pool (4 threads → ~4× speedup on feature films). Not required for v1 given observed throughput.

**Max file size**: 50 MB (`@fastify/multipart` hard limit). A 130-page screenplay PDF is ~237 KB — well within limit. A 600-page TV package is ~1.1 MB. Limit is intentionally generous for future formats.
