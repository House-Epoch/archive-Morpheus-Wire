# State Snapshot

> **Current state of the project. Updated frequently.**

---

## CURRENT STATUS

```
UPDATED: 2026-02-10 (Session 6)
PHASE: Admin Dashboard Deployed
ACTIVE TASK: Verification & Production Testing
MODE: DEFAULT
API STATUS: All keys configured [OK]
GITHUB: https://github.com/houseepoch/project-greenlight
RAILWAY BACKEND: https://backend-production-d4cb.up.railway.app
RAILWAY FRONTEND: https://frontend-production-1764.up.railway.app
SUPABASE: https://iqyafyjnchjrfhejwmdd.supabase.co
```

---

## PROJECT HEALTH

```
Goal alignment: OK
Progress: 100% (Full Pipeline + Admin Dashboard + Deployment)
Blockers: 0
Completed: 26 (All phases + Admin Dashboard + Railway Deployment)
Queued: Production verification only
```

---

## RECENT ACTIVITY

### Current Session (Part 6) — Admin Dashboard
```
Date: 2026-02-10
Duration: Full admin dashboard build + deployment

ADMIN DASHBOARD — COMPLETE:
   - Hidden at /admin, whitelist-based access (admin_users table)
   - First admin: thrivingnik@gmail.com (super_admin, auto-bootstrapped)
   - 6 tabs: Overview, Users, Pipeline Runs, Request Logs, Costs, Admins

DATABASE (Supabase migration 003):
   - admin_users: whitelist table (user_id, email, role, added_by)
   - request_logs: API request logging (method, path, status, duration, user)
   - cost_tracking: per-pipeline LLM/image cost estimates

BACKEND (4 new files, 4 modified):
   - admin_auth.py: require_admin / require_super_admin FastAPI dependencies
   - request_logger.py: Starlette middleware, logs all /api/ requests
   - cost_tracker.py: CostTracker dataclass, pricing tables for xAI/Replicate
   - admin.py: 13 admin API endpoints (dashboard, users, runs, logs, costs, admins)
   - main.py: lifespan bootstrap_admin(), RequestLoggingMiddleware, admin router
   - llm.py + image_gen.py: optional cost_tracker param wired through
   - pipelines.py: CostTracker created per pipeline run, saved on completion

FRONTEND (8 new files, 1 modified):
   - admin/page.tsx: auth guard (redirect if not admin)
   - admin-dashboard.tsx: 6-tab container, dark theme
   - overview-tab.tsx: 6 stat cards + recent runs table
   - users-tab.tsx: searchable/paginated users with expandable detail
   - pipeline-runs-tab.tsx: filterable runs with log viewer
   - request-logs-tab.tsx: paginated logs with method/status badges
   - costs-tab.tsx: period selector, LLM vs Image breakdown, bar charts
   - admin-management-tab.tsx: add/remove admins (super_admin only)
   - header.tsx: Shield icon admin link in user menu dropdown

DEPLOYMENT:
   - Pushed to GitHub (7526298 + e57c6ed)
   - INITIAL_ADMIN_EMAIL env var set on Railway backend
   - Both services healthy and serving
```

### Previous Session (Part 5)
```
Date: 2026-01-16
Duration: ICB Feature + CORS Fixes + ICB Removal

CORS FIXES:
   - Added expose_headers=["*"] to CORS middleware (main.py)
   - Added Access-Control-Allow-Origin: * to images.py FileResponse
   - Added explicit CORS headers to SSE StreamingResponse in pipelines.py
   - Images now load correctly from localhost:3000 → localhost:8000

ICB (INTELLIGENT CONTINUITY BLENDING) - REMOVED:
   - Feature was added to fix continuity issues on storyboard frames
   - Used AI image editing to apply targeted fixes per issue
   - Job state persistence for resume/reset capability
   - SSE streaming for real-time progress updates
   - RESULTS WERE BAD - feature removed entirely
   - Removed from: pipelines.py, icb.py (deleted), storyboard-view.tsx
```

### Session 4
```
Date: 2026-01-15
Duration: Ingestion Refactor - Full Context + Consensus

INGESTION PIPELINE REFACTOR:
   - Removed chunking entirely - process full pitch as single unit
   - 3-way consensus extraction (entities must appear in ALL 3 parallel LLM calls)
   - Saves source_text.json for world builder (not chunks.json)
   - Full story context preserved for accurate entity descriptions

WORLD BUILDER UPDATES:
   - Character-specific context extraction (up to 4000 chars per character)
   - Entity-specific context extraction (up to 3000 chars for locations/props)
   - Uses full story context (8000 chars) for world context generation
   - Distinct, accurate character descriptions based on actual story content

TESTING:
   - Tested with multi-chapter script (7 characters, 9 locations, 2 props)
   - Character descriptions now distinct and story-accurate
   - World context properly reflects setting (near-future Hokkaido, Japan)
   - Commit: 87e33ff
```

### Session 3
```
Date: 2026-01-15
Duration: Storyboard Reference Image Integration

STORYBOARD REFERENCE INTEGRATION:
   - Fixed Replicate API parameters:
     * Flux 2 Pro: reference_images → input_images
     * Seedream 4.5: uses image_input parameter
     * Model IDs updated to latest versions
   - Safety tolerance set to 5 (most permissive) for Flux models
   - Reference image labeling: yellow text with black outline overlay
   - Entity lookup enhanced with spelling variations (partial matching)

MODEL SELECTION UI:
   - Added /api/settings/storyboard-models endpoint
   - Storyboard modal dropdown: Flux 2 Pro (default), Seedream 4.5, Nano Banana Pro
   - Removed deprecated Flux 1.1 Pro and Z Image models

TESTING:
   - Generated 8 frames across 3 scenes with reference images
   - Verified character consistency with reference images
   - Compared Flux 2 Pro vs Seedream 4.5 (Seedream better likeness)
```

### Session 2
```
Date: 2026-01-15
Duration: Image Generation Fixes + UI Polish

IMAGE GENERATION FIXES:
   - Removed reference modal → Simple "Generate" button on entity cards
   - Default model changed: p_image_edit → flux_2_pro
   - Added media type style templates (MEDIA_TYPE_STYLES dict)
   - Fixed Replicate auth: pydantic settings → os.environ export
   - Fixed FileOutput handling (replicate library update)
   - Downgraded Tailwind 4 → Tailwind 3 (compatibility)

GIT:
   - Initialized repo, pushed to GitHub
   - https://github.com/houseepoch/project-greenlight
```

### Session 1
```
Date: 2026-01-15
Duration: Director Rewrite + Gap Analysis + API Fixes

DIRECTOR PIPELINE REWRITE:
   - Rewrote director.py to read from confirmed_outline.json
   - Frame prompts now 250-350 words (cinematic, self-contained)
   - Camera coverage rules: dialogue needs speaker + listener reaction
   - Frame ID format: {scene}.{frame}.c{camera} (e.g., "1.1.cA")
   - Tags are metadata only (prompts use character names)
   - Test PASSED: 10 frames across 3 scenes, 227-295 words each

REFERENCES PIPELINE SIMPLIFIED:
   - Single image per entity (not multi-angle sheets)
   - Templates: CHARACTER_REF_PROMPT, LOCATION_REF_PROMPT, PROP_REF_PROMPT
   - Reference naming: {TAG}.png (e.g., CHAR_MEI.png)

STORYBOARD PIPELINE UPDATED:
   - Reference image ordering: Location → Characters → Props → Prior frame
   - Scene-by-scene generation option (scene_filter parameter)
   - Single frame regeneration (generate_single_frame())
   - Convenience functions: generate_storyboard(), generate_scene(), generate_frame()

GAP ANALYSIS + FIXES (12 tests passed):
   - Added scene-by-scene storyboard endpoint: POST /storyboard/scene/{n}
   - Added frame regeneration endpoint: POST /storyboard/frame/{id}
   - Added prompt editing endpoints: GET/PUT /prompts/{path}
   - Added reference management: GET/POST/DELETE /references/{path}
   - Added pipeline validation: GET /validate/{path}
   - Updated PipelineRequest with scene_filter, entity_filter
   - Updated pipelines __init__.py with all exports
   - All 12 API endpoint tests PASSED
```

---

## NEW ARCHITECTURE

```
Documents/Images Upload
(.zip, .png, .jpg, .txt, .md, .pdf, .docx)
    │
    ▼
┌─────────────────────────────────────────────┐
|           INGESTION PIPELINE                | [OK] COMPLETE
├─────────────────────────────────────────────┤
│ [1] Process pitch/synopsis text             │
│ [2] Full context processing (no chunking)   │
│ [3] 3-way consensus entity extraction       │
│     - 3 parallel LLM calls                  │
│     - Only entities in ALL 3 are kept       │
│ [4] Save source_text.json for world builder │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
|       ENTITY CONFIRMATION MODAL [PAUSE]     | [OK] COMPLETE
│  - Review extracted entity names            │
│  - User assigns type (CHAR_/LOC_/PROP_)     │
│  - Add/remove entities                      │
│  - Confirm launches world builder           │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
|         WORLD BIBLE BUILDER                 | [OK] COMPLETE
├─────────────────────────────────────────────┤
│ [1] Initialize fields (all pending)         │
│ [2] Generate core fields (parallel)         │
│     - setting, time_period, tone, style     │
│ [3] Generate entity descriptions            │
│     - Characters: appearance, clothing...   │
│     - Locations: description, N/E/S/W       │
│     - Props: description, significance      │
│ [4] Fields populate progressively           │
│     (10-24 words each)                      │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
|         WORLD BIBLE PAGE [PAUSE]            | [OK] EXISTS
│  - View/edit fields as they complete        │
│  - Reference images: on-demand generation   │
│  - Upload replaces AI-generated reference   │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
|         WRITER PIPELINE                     | [OK] EXISTS
│         (Fast Outline Only)                 │
├─────────────────────────────────────────────┤
│ - Input: world_config.json                  │
│ - Output: story_outline.json                │
│ - Events/beats for user to confirm/edit     │
└─────────────────────────────────────────────┘
    │
    ▼
USER CONFIRMS OUTLINE [PAUSE]
    │
    ▼
┌─────────────────────────────────────────────┐
|         DIRECTOR PIPELINE                   | [OK] EXISTS
│         (Full Prose + Frames)               │
├─────────────────────────────────────────────┤
│ [1] Full prose scene writing                │
│     - Dialogue, action, emotion             │
│ [2] Frame-by-frame breakdown                │
│ [3] Image prompt per frame                  │
│     - Detailed, cinematic prompts           │
└─────────────────────────────────────────────┘
    │
    ▼
OUTPUT: visual_script.json + prompts.json
```

---

## KEY FILES

### Backend — Core
| File | Purpose | Status |
|------|---------|--------|
| `greenlight/core/config.py` | Settings + Model Registry + initial_admin_email | [OK] Done |
| `greenlight/core/llm.py` | Grok 4.1 Fast client (+ cost_tracker) | [OK] Done |
| `greenlight/core/models.py` | Data models + ingestion models | [OK] Done |
| `greenlight/core/isaac.py` | Isaac 0.1 client (Replicate) | [OK] Done |
| `greenlight/core/ingestion.py` | Doc processing, chunking, extraction | [OK] Done |
| `greenlight/core/image_gen.py` | Image generation (+ cost_tracker) | [OK] Done |
| `greenlight/core/admin_auth.py` | Admin whitelist auth dependencies | [OK] Done |
| `greenlight/core/request_logger.py` | Request logging middleware | [OK] Done |
| `greenlight/core/cost_tracker.py` | LLM/image cost tracking | [OK] Done |

### Backend — API
| File | Purpose | Status |
|------|---------|--------|
| `greenlight/api/main.py` | FastAPI app + bootstrap + middleware | [OK] Done |
| `greenlight/api/ingestion.py` | Ingestion API endpoints | [OK] Done |
| `greenlight/api/pipelines.py` | Pipeline endpoints + cost tracking | [OK] Done |
| `greenlight/api/admin.py` | Admin dashboard API (13 endpoints) | [OK] Done |
| `greenlight/api/images.py` | Image serving endpoints | [OK] Done |
| `greenlight/api/projects.py` | Project CRUD endpoints | [OK] Done |

### Frontend
| File | Purpose | Status |
|------|---------|--------|
| `web/src/components/modals/ingestion-modal.tsx` | File upload UI | [OK] Done |
| `web/src/components/modals/entity-confirmation-modal.tsx` | Entity review UI | [OK] Done |
| `web/src/components/header.tsx` | Header + admin link | [OK] Done |
| `web/src/components/views/world-view.tsx` | World bible display | [OK] Exists |
| `web/src/app/admin/page.tsx` | Admin dashboard page | [OK] Done |
| `web/src/components/admin/*.tsx` | 7 admin dashboard components | [OK] Done |
| `web/src/lib/admin.ts` | Admin status helper | [OK] Done |

---

## API ENDPOINTS

### Ingestion API (`/api/ingestion`)
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/upload` | POST | Upload files to project |
| `/start` | POST | Start ingestion pipeline |
| `/status/{id}` | GET | Get pipeline status |
| `/entities/{path}` | GET | Get extracted entities |
| `/confirm-entities` | POST | Confirm entity selections |
| `/add-entity` | POST | Manually add entity |
| `/remove-entity` | DELETE | Remove entity |
| `/chunks/{path}` | GET | Get processed chunks |

### Pipelines API (`/api/pipelines`)
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/world-builder` | POST | Start world builder pipeline |
| `/writer` | POST | Start writer pipeline |
| `/director` | POST | Start director pipeline |
| `/references` | POST | Start references pipeline |
| `/storyboard` | POST | Start storyboard pipeline |
| `/storyboard/scene/{n}` | POST | Generate single scene |
| `/storyboard/frame/{id}` | POST | Regenerate single frame |
| `/prompts/{path}` | GET/PUT | Get/save frame prompts |
| `/references/{path}` | GET | List reference images |
| `/references/{path}/regenerate/{tag}` | POST | Regenerate single reference |
| `/references/{path}/{tag}` | DELETE | Delete reference image |
| `/validate/{path}` | GET | Check pipeline readiness |

### Admin API (`/api/admin`)
| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/check` | GET | Check if current user is admin |
| `/dashboard` | GET | Aggregate stats (users, projects, cost, errors) |
| `/users` | GET | Paginated user list with stats |
| `/users/{user_id}` | GET | User detail + projects + costs |
| `/pipeline-runs` | GET | All pipeline runs (filterable) |
| `/pipeline-runs/{run_id}` | GET | Single run detail with logs |
| `/request-logs` | GET | Paginated request logs |
| `/costs/summary` | GET | Cost aggregates by period |
| `/costs/by-user` | GET | Cost per user |
| `/costs/by-pipeline` | GET | Cost per pipeline type |
| `/admins` | GET | List admins (super_admin only) |
| `/admins` | POST | Add admin (super_admin only) |
| `/admins/{admin_id}` | DELETE | Remove admin (super_admin only) |

---

## IMPLEMENTATION PHASES

| Phase | Description | Status |
|-------|-------------|--------|
| 1 | Core Ingestion Infrastructure (Backend) | [OK] Complete |
| 2 | Entity Confirmation (Frontend Modal) | [OK] Complete |
| 3 | World Bible View (Already Exists) | [OK] Complete |
| 4 | Integration Testing | [OK] Complete |
| 5 | Director Pipeline Rewrite | [OK] Complete |
| 6 | References Pipeline Simplified | [OK] Complete |
| 7 | Storyboard Pipeline Updated | [OK] Complete |
| 8 | API Gap Fixes | [OK] Complete |
| 9 | Storyboard Reference Integration | [OK] Complete |
| 10 | Model Selection UI | [OK] Complete |
| 11 | Admin Dashboard + Cost Tracking + Deployment | [OK] Complete |

---

## USER FLOW

```
1. User clicks "Ingest" button in header
2. Ingestion Modal opens
   - Drag & drop files (PDF, DOCX, TXT, MD, images, ZIP)
   - Click "Start Ingestion"
   - Watch progress as files are processed
3. On completion, Entity Confirmation Modal opens
   - Review extracted characters, locations, props
   - Assign/edit canonical tags (CHAR_*, LOC_*, PROP_*)
   - Add missing entities manually
   - Remove false positives
4. Click "Build World Bible"
   - World Builder pipeline runs
   - Progress shown in Progress view
5. World Bible page shows results
   - Edit fields as needed
   - Generate reference images on-demand
```

---

## USER PREFERENCES ⚓

```
Ingestion:       Full context (no chunking), 3-way consensus extraction
Entity types:    User assigns type in modal (with suggestions)
Reference timing: On-demand generation
Upload behavior:  Replace (upload replaces AI generation)
```

---

## CANONICAL TAGS

```
CHAR_   Characters (CHAR_MEI, CHAR_WANG)
LOC_    Locations  (LOC_PALACE, LOC_BEDROOM)
PROP_   Props      (PROP_SWORD, PROP_SCROLL)

Format: PREFIX_UPPER_SNAKE_CASE
```

---

## STORYBOARD IMAGE MODELS

| Model | Provider | Max Refs | Best For |
|-------|----------|----------|----------|
| Flux 2 Pro (default) | Replicate | 8 | High quality, character consistency |
| Seedream 4.5 | Replicate | 14 | Fast, excellent likeness preservation |
| Nano Banana Pro | Gemini | 4 | Fast generation, good quality |

### API Parameters
```
Flux 2 Pro:
   - Parameter: input_images (not reference_images)
   - safety_tolerance: 5 (most permissive)
   - output_format: png

Seedream 4.5:
   - Parameter: image_input
   - Up to 14 reference images

Nano Banana Pro:
   - Uses Gemini API with inline_data
   - Up to 4 reference images
```

---

## DEPLOYMENT

```
Backend:  Railway (https://backend-production-d4cb.up.railway.app)
Frontend: Railway (https://frontend-production-1764.up.railway.app)
Database: Supabase (https://iqyafyjnchjrfhejwmdd.supabase.co)

Supabase Tables:
  - projects, pitches, world_configs, outlines, visual_scripts
  - storyboard_prompts, ingestion_data, checkpoints, frame_versions
  - pipeline_runs (with progress tracking)
  - admin_users (whitelist, RLS service-role only)
  - request_logs (API logging, RLS service-role only)
  - cost_tracking (per-pipeline costs, RLS service-role only)

Storage Buckets:
  - reference-images, storyboard-frames, uploads, checkpoint-images

Environment Variables (Railway Backend):
  - SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_ANON_KEY
  - XAI_API_KEY, REPLICATE_API_TOKEN
  - FRONTEND_URL, INITIAL_ADMIN_EMAIL
```

---

DOCUMENT_STATUS: ◆_LIVE
TRACE: ◆📍🅑🅕
AUTO_UPDATED: true
