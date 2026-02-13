# State Snapshot — v2/beta

> **Current state of the project. Updated frequently.**

---

## CURRENT STATUS

```
UPDATED: 2026-02-12
BRANCH: v2/beta
PHASE: Sprints 1-3 complete, refinement in progress
ACTIVE SPRINT: Post-Sprint 3 — Polish + Uncommitted Work
MODE: DEFAULT
GITHUB: https://github.com/houseepoch/project-greenlight
RAILWAY BACKEND: https://backend-production-d4cb.up.railway.app
RAILWAY FRONTEND: https://frontend-production-1764.up.railway.app
SUPABASE: https://iqyafyjnchjrfhejwmdd.supabase.co
```

---

## PROJECT HEALTH

```
Goal alignment: OK (media production platform)
Progress: Sprints 0-3 complete, Sprint 4+5 remaining
Blockers: 0
Architecture: Monorepo — CineProAgent is internal module (greenlight/cinepro/)
Data contracts: Implemented in code
Migrations: 9 applied (001-009)
Uncommitted: Image preload pattern in 4 files
```

---

## ARCHITECTURE (Actual Implementation)

```
GREENLIGHT (Monorepo Backend)
    ├── greenlight/api/
    │   ├── main.py           — FastAPI app, all routers
    │   ├── projects.py       — Project CRUD
    │   ├── pipelines.py      — World-builder + references endpoints
    │   ├── orchestration.py  — Production: produce, status, prompts, package
    │   ├── generation.py     — Lucidboard image generation (Flux, z_image_turbo)
    │   ├── ingestion.py      — Document upload + entity extraction
    │   ├── images.py         — Image management
    │   └── admin.py          — Admin dashboard endpoints
    ├── greenlight/core/
    │   ├── config.py, auth.py, dal.py, supabase_client.py
    │   ├── storage_service.py, pipeline_context.py, models.py
    │   ├── llm.py, image_gen.py, cost_tracker.py
    │   ├── ingestion.py, checkpoints.py, isaac.py
    │   ├── admin_auth.py, request_logger.py
    │   └── (external_services.py REMOVED, production_transform.py REMOVED)
    ├── greenlight/pipelines/
    │   ├── world_builder.py  — World bible generation
    │   ├── references.py     — Reference image generation
    │   ├── writer.py         — World-first extraction (5-agent consensus)
    │   └── prompts/staging.py
    ├── greenlight/cinepro/   — CineProAgent (INTERNAL module, not separate service)
    │   ├── engine.py         — stage_project() orchestration
    │   ├── prompts.py        — Prompt generation templates
    │   ├── storyboard_engine.py
    │   ├── comic_engine.py
    │   └── video_engine.py
    └── web/                  — Next.js 16 frontend
        ├── Sidebar: Write | World | Produce | Edit | Export (phase-based)
        ├── Views: WorldView, ProduceView, ScriptView, StoryboardView
        ├── Lucidboard: Timeline + Image viewer + Detail panel
        ├── Modals: FormatPicker, Ingestion, EntityConfirmation, Writer,
        │           Director, Outline, Storyboard, Reference, Settings, Project
        └── Job progress stack in sidebar (replaced Progress tab)

Output Formats: Video | Comic Book | Storyboard
Deployment: Railway monorepo (single backend + single frontend)
```

---

## SPRINT STATUS

```
Sprint 0: Context Restructure  ◉ COMPLETE
Sprint 1: Clean Greenlight     ◉ COMPLETE
  ├─ ✅ Removed outline_generator.py, director.py, storyboard.py
  ├─ ✅ Removed production.py, external_services.py, production_transform.py
  ├─ ✅ Cleaned pipelines.py (world-builder + references only)
  ├─ ✅ Added orchestration.py (POST /produce, status, prompts, package)
  ├─ ✅ Migration 007: current_phase + output_format on projects
  ├─ ✅ Phase-based sidebar (Write | World | Produce | Edit | Export)
  ├─ ✅ Phase-based workspace routing
  ├─ ✅ Format picker modal (comic / video / storyboard)
  ├─ ✅ Removed Quick Gen + old Produce button from header
  └─ ✅ Updated store.ts with phase-based state

Sprint 2: CineProAgent         ◉ COMPLETE
  ├─ ✅ greenlight/cinepro/ module created (internal, not separate service)
  ├─ ✅ engine.py — stage_project() orchestration
  ├─ ✅ storyboard_engine.py, comic_engine.py, video_engine.py
  ├─ ✅ prompts.py — prompt generation templates
  ├─ ✅ Migration 008: staged_prompts table
  └─ ✅ Integrated into orchestration.py produce flow

Sprint 3: Lucidboard           ◉ COMPLETE
  ├─ ✅ generation.py API — image generation endpoints
  ├─ ✅ Lucidboard UI — timeline, image viewer, detail panel, toolbar
  ├─ ✅ ProduceView — format picker → staging → lucidboard
  ├─ ✅ Image preload pattern (preload + onLoad fade-in)
  └─ ✅ Job progress stack (sidebar notifications, replaced Progress tab)

Sprint 4: Morpheus             ◇ QUEUED (beta works with script upload)
Sprint 5: Integration          ◇ QUEUED
```

---

## RECENT REFINEMENTS (Post-Sprint 3)

```
✅ Removed all LLM/image model selectors — hardcoded z_image_turbo
✅ Fixed world builder hallucinated characters (missing source text root cause)
✅ Migration 009: ingestion_source_text
✅ Replaced Progress tab with sidebar job notification stack
✅ Image preload pattern in image-viewer, timeline-card, world-view, reference-modal
✅ Optimized live updates + API performance for deployed environment
```

---

## UNCOMMITTED CHANGES

```
Modified (unstaged):
  - web/src/components/lucidboard/image-viewer.tsx    (image preload pattern)
  - web/src/components/lucidboard/timeline-card.tsx    (image preload pattern)
  - web/src/components/modals/reference-modal.tsx      (image preload pattern)
  - web/src/components/views/world-view.tsx            (image preload pattern)
  - web/tsconfig.tsbuildinfo                           (auto-generated)

Modified (staged):
  - _SESSIONS/CONVERSATION_LOG.md                      (trimmed)
```

---

## KEY FILES (v2/beta)

| Document | Purpose |
|----------|---------|
| `_OPERATIONS/BETA_PLAN.md` | Master sprint plan |
| `_OPERATIONS/TODO.md` | Active sprint tasks |
| `_SESSIONS/SESSION_HANDOFF.md` | Cold-start context (read first) |
| `_CONTEXT/01_PRIMARY_GOAL/GOAL_DEFINITION.md` | Updated vision |
| `_CONTEXT/02_PROJECT_CONTEXT/ARCHITECTURE.md` | Service architecture |
| `_CONTEXT/02_PROJECT_CONTEXT/DATA_CONTRACTS.md` | JSON contracts |
| `_OPERATIONS/COMPLETED_V1.md` | v1 task archive |

---

DOCUMENT_STATUS: ◆_LIVE
TRACE: ◆📍_v2
VERSION: 3.0
