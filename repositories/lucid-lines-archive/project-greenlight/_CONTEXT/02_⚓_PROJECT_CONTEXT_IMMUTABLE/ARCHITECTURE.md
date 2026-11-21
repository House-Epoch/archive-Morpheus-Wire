# Architecture — v2/beta

> **System design for the media production platform.**
> **Defines service boundaries, data flow, and deployment.**

---

## SYSTEM OVERVIEW

```
+-------------------------------------------------------------------+
|                    GREENLIGHT PLATFORM (Hub)                        |
|                                                                     |
|  +----------+   +----------+   +----------+   +----------+         |
|  | Next.js  |   | FastAPI  |   | Supabase |   | Railway  |         |
|  | Frontend |<->| Backend  |<->| Database |   | Deploy   |         |
|  +----------+   +----------+   +----------+   +----------+         |
|        |              |                                             |
|        |    +---------+---------+---------+                         |
|        |    |         |         |         |                         |
|        |    v         v         v         v                         |
|        |  +------+ +------+ +------+ +------+                      |
|        |  |MORPH | |CINEP | |LUCID | |QUORA |                      |
|        |  |HEUS  | |RO    | |BOARD | |      |                      |
|        |  |      | |AGENT | |      | |cogn. |                      |
|        |  |write | |prompt| |prod. | |eval. |                      |
|        |  +------+ +------+ +------+ +------+                      |
|        |  Railway   Railway   Railway   Separate                    |
|        |                                                            |
|        +--- Single frontend hosts all workspace views               |
+-------------------------------------------------------------------+
```

---

## SERVICE DEFINITIONS

### Greenlight (Platform Hub)
```
Role: Project management, world-building, orchestration
Port: 8000 (backend)
Repo path: project-greenlight/greenlight/

OWNS:
  - User auth (Supabase JWT)
  - Project CRUD
  - File ingestion + entity extraction
  - Entity confirmation (user checkpoint)
  - World bible generation
  - Reference image generation/management
  - Format selection routing
  - Service orchestration
  - Admin dashboard
  - Cost tracking aggregation
  - Supabase storage

PIPELINES (kept):
  - Ingestion pipeline
  - World builder pipeline
  - References pipeline

PIPELINES (removed — relocated):
  - Outline generator → Morpheus
  - Director → CineProAgent
  - Storyboard → Lucidboard
  - Quick Gen → deprecated (replaced by format picker)
```

### Morpheus Suite (Writing Engine)
```
Role: Story writing and narrative structure
Port: 8003
Repo path: project-greenlight/morpheus/

OWNS:
  - Interactive writing sessions
  - Outline generation (3 narrative variants)
  - Script drafting at user-controlled length
  - Script revision and editing
  - Format awareness (screenplay, prose, comic script)

INPUT: User idea / logline / concept
OUTPUT: Complete script (passed to Greenlight ingestion)
```

### CineProAgent (Prompt Engineering Engine)
```
Role: Format-aware production prompt engineering
Port: 8001
Repo path: project-greenlight/cinepro/

OWNS:
  - Director-level scene analysis
  - Format-specific prompt engineering
  - Multi-modality prompt generation
  - Prompt optimization for target models

FORMAT MODES:
  Comic:
    - Page-based structure (1-5 beats per page)
    - 3:4 aspect ratio panel prompts
    - Dialogue + beat prompts combined per panel
  Video:
    - Scene-based structure
    - 4 modalities: image, video, dialogue, sound
    - Camera coverage + transitions
  Storyboard:
    - Frame-based structure
    - Image prompt + caption per frame
    - Camera notation (WS, MS, CU, ECU, OTS)

INPUT: Confirmed package (script + world_config + references + format)
OUTPUT: Format-specific staged prompt package
```

### Lucidboard (Production + Editing Engine)
```
Role: Asset generation, lightweight editing, final export
Port: 8002
Repo path: project-greenlight/lucidboard/

OWNS:
  - Multi-model asset generation (images, video, audio)
  - Lightweight editor per format:
    - Video: timeline, audio lineup, music/SFX drop-in
    - Comic: page layout, panel arrangement, speech bubbles
    - Storyboard: frame sequence, captions, annotations
  - Export pipeline per format
  - Per-asset regeneration
  - Cost tracking per generation

GENERATION MODELS:
  Images: Flux 2 Pro, Seedream 4.5, Nano Banana Pro
  Video: Veo, Kling, Luma, Wan
  Audio: ElevenLabs (dialogue), music/SFX libraries

INPUT: Format-specific staged prompt package
OUTPUT: Finished deliverable (video, comic, storyboard)
```

### Quora (Cognitive Engine)
```
Role: Quality evaluation and narrative analysis
Deployment: Separate (not in monorepo Railway project)
Domain: lucidlines

OWNS:
  - Narrative coherence evaluation
  - Visual consistency checking
  - Pacing analysis
  - Isaac vision integration

INTERACTION: Background evaluation at key pipeline stages
```

---

## COMPLETE PIPELINE FLOW

```
+---------------------------------------------------------------+
|  ENTRY: User creates project                                    |
+---------------------------------------------------------------+
          |
     +----+----+
     |         |
     v         v
+---------+ +---------+
| "I have | | "I have |
| an idea"| |a script"|
+---------+ +---------+
     |         |
     v         |
+---------+    |
|MORPHEUS |    |
|         |    |
| Write & |    |
| outline |    |
| story   |    |
|         |    |
| Output: |    |
| script  |    |
+---------+    |
     |         |
     +----+----+
          |
          v  (script ready)
+---------------------------------------------------------------+
|  GREENLIGHT — Confirm the World                                 |
|                                                                  |
|  [1] Ingest script (from Morpheus or upload)                    |
|  [2] Extract entities (3-way consensus)                         |
|  [3] User confirms entities [PAUSE]                             |
|  [4] Generate world bible (progressive fields)                  |
|  [5] User confirms/edits world bible [PAUSE]                   |
|  [6] Generate reference images (on-demand)                      |
|  [7] User confirms visual direction [PAUSE]                    |
|                                                                  |
|  Output: Confirmed package                                       |
|  { script, world_config, reference_images }                     |
+---------------------------------------------------------------+
          |
          v
+---------------------------------------------------------------+
|  FORMAT SELECTION                                                |
|                                                                  |
|  "What are you making?"                                         |
|   o Video                                                       |
|   o Comic Book                                                  |
|   o Storyboard                                                  |
+---------------------------------------------------------------+
          |
          v  (format chosen)
+---------------------------------------------------------------+
|  CINEPRO AGENT — Engineer Prompts                                |
|                                                                  |
|  Takes: confirmed package + format                               |
|                                                                  |
|  Comic mode:                                                    |
|    - Breaks script into pages (1-5 beats per page)              |
|    - Panel prompts at 3:4 ratio                                 |
|    - Dialogue + beat descriptions combined                      |
|                                                                  |
|  Video mode:                                                    |
|    - Scene-by-scene breakdown                                   |
|    - Per scene: image, video, dialogue, sound prompts           |
|    - Camera coverage + transitions                              |
|                                                                  |
|  Storyboard mode:                                               |
|    - Frame-by-frame breakdown                                   |
|    - Image prompt + caption per frame                           |
|    - Camera notation                                            |
|                                                                  |
|  Output: Format-specific prompt package                          |
+---------------------------------------------------------------+
          |
          v
+---------------------------------------------------------------+
|  LUCIDBOARD — Generate + Edit + Export                           |
|                                                                  |
|  GENERATE:                                                       |
|    - Assets per format (images, video clips, audio)             |
|    - Multi-model selection                                       |
|                                                                  |
|  EDIT (lightweight editor):                                      |
|    Video: timeline + audio lineup + music/SFX                   |
|    Comic: page layout + panels + speech bubbles                 |
|    Storyboard: frame sequence + captions                        |
|                                                                  |
|  EXPORT:                                                         |
|    Video: .mp4 / .mov                                           |
|    Comic: .pdf / .cbz / .png pages                              |
|    Storyboard: .pdf / .png sequence                             |
+---------------------------------------------------------------+
```

---

## MONOREPO STRUCTURE

```
project-greenlight/
|
|-- greenlight/                  # Platform hub (FastAPI)
|   |-- api/
|   |   |-- main.py              # App entry, CORS, middleware
|   |   |-- projects.py          # Project CRUD
|   |   |-- ingestion.py         # Upload + entity extraction
|   |   |-- pipelines.py         # World builder + references
|   |   |-- admin.py             # Admin dashboard
|   |   |-- images.py            # Image serving
|   |   +-- orchestration.py     # NEW: Service routing
|   |-- core/
|   |   |-- config.py            # Settings + service URLs
|   |   |-- dal.py               # Data access layer
|   |   |-- auth.py              # Supabase JWT auth
|   |   |-- supabase_client.py   # DB clients
|   |   |-- storage_service.py   # File storage
|   |   |-- pipeline_context.py  # Temp filesystem adapter
|   |   |-- llm.py               # Grok 4.1 Fast client
|   |   |-- image_gen.py         # Image generation
|   |   |-- cost_tracker.py      # Cost tracking
|   |   +-- external_services.py # Service clients
|   +-- pipelines/
|       |-- ingestion.py         # KEEP: Document processing
|       |-- world_builder.py     # KEEP: World bible generation
|       +-- references.py        # KEEP: Reference image generation
|
|-- morpheus/                    # Writing engine (FastAPI)
|   |-- api/
|   |   |-- main.py
|   |   +-- writing.py           # Writing session endpoints
|   |-- core/
|   |   |-- config.py
|   |   +-- llm.py               # LLM client for writing
|   +-- pipelines/
|       |-- outline_generator.py # MOVED from greenlight
|       |-- script_writer.py     # NEW: Full script generation
|       +-- revision.py          # NEW: Script revision
|
|-- cinepro/                     # Prompt engineering (FastAPI)
|   |-- api/
|   |   |-- main.py
|   |   +-- staging.py           # Prompt staging endpoints
|   |-- core/
|   |   |-- config.py
|   |   +-- llm.py               # LLM client for prompt eng.
|   +-- engines/
|       |-- comic_engine.py      # Page/panel/beat structure
|       |-- video_engine.py      # Scene/modality structure
|       |-- storyboard_engine.py # Frame/caption structure
|       +-- base_engine.py       # Shared prompt patterns
|
|-- lucidboard/                  # Production engine (FastAPI)
|   |-- api/
|   |   |-- main.py
|   |   |-- production.py        # Generation endpoints
|   |   |-- editor.py            # Editor state endpoints
|   |   +-- export.py            # Export endpoints
|   |-- core/
|   |   |-- config.py
|   |   |-- generation.py        # Multi-model generation
|   |   +-- cost_tracker.py      # Per-asset cost tracking
|   +-- editors/
|       |-- video_editor.py      # Timeline + audio
|       |-- comic_editor.py      # Page layout + bubbles
|       +-- storyboard_editor.py # Frame sequence
|
|-- web/                         # Single frontend (Next.js)
|   +-- src/
|       |-- app/
|       |   |-- page.tsx         # Landing / project list
|       |   |-- login/page.tsx   # Auth
|       |   +-- admin/page.tsx   # Admin dashboard
|       |-- components/
|       |   |-- header.tsx       # Nav + phase indicator
|       |   |-- sidebar.tsx      # Phase-based navigation
|       |   |-- workspace.tsx    # Phase view router
|       |   |-- auth-provider.tsx
|       |   |-- views/
|       |   |   |-- write-view.tsx       # Morpheus workspace
|       |   |   |-- world-view.tsx       # World bible + refs
|       |   |   |-- produce-view.tsx     # Format picker + staging
|       |   |   |-- edit-view.tsx        # Lucidboard editor
|       |   |   +-- export-view.tsx      # Download center
|       |   +-- modals/
|       |       |-- ingestion-modal.tsx
|       |       |-- entity-confirmation-modal.tsx
|       |       +-- format-picker-modal.tsx  # NEW
|       +-- lib/
|           |-- store.ts         # Zustand (phase-based state)
|           |-- utils.ts
|           +-- supabase.ts
|
|-- supabase/
|   +-- migrations/              # All schema migrations
|
|-- _CONTEXT/                    # Agent context system
|-- _OPERATIONS/                 # Plans, TODOs, handoffs
|-- _SESSIONS/                   # Conversation logs
|-- _LOGS/                       # Changelogs, decisions
|
|-- Dockerfile.backend           # Greenlight backend
|-- Dockerfile.morpheus          # Morpheus service
|-- Dockerfile.cinepro           # CineProAgent service
|-- Dockerfile.lucidboard        # Lucidboard service
|-- web/Dockerfile.frontend      # Frontend
+-- railway.toml                 # Railway config (all services)
```

---

## DATABASE SCHEMA (Supabase)

```sql
-- Projects (Greenlight owns)
projects
  id uuid PK
  user_id uuid FK auth.users
  title text
  current_phase: writing | world | staging | production | complete
  output_format: video | comic | storyboard | null
  created_at, updated_at

-- Scripts (from Morpheus or upload)
scripts
  id uuid PK
  project_id uuid FK projects
  source: morpheus | upload
  content text
  format: screenplay | prose | comic_script
  status: draft | final

-- Entities (Greenlight extracts + user confirms)
entities
  id uuid PK
  project_id uuid FK projects
  name text
  type: character | location | prop
  tag text (CHAR_/LOC_/PROP_ prefix)
  description jsonb
  status: extracted | confirmed

-- World Config (Greenlight generates + user confirms)
world_configs
  id uuid PK
  project_id uuid FK projects
  config jsonb
  status: generating | generated | confirmed

-- Reference Images
reference_images
  id uuid PK
  entity_id uuid FK entities
  project_id uuid FK projects
  image_url text
  source: generated | uploaded
  status: active | archived

-- Writing Sessions (Morpheus)
writing_sessions
  id uuid PK
  project_id uuid FK projects
  outline jsonb
  preferences jsonb
  status: outlining | writing | revising | complete

-- Prompt Packages (CineProAgent)
prompt_packages
  id uuid PK
  project_id uuid FK projects
  format: video | comic | storyboard
  status: staging | staged | approved

prompt_items
  id uuid PK
  package_id uuid FK prompt_packages
  sequence integer
  page_number integer (comic)
  panel_number integer (comic)
  scene_number integer (video)
  frame_number integer (storyboard)
  image_prompt text
  video_prompt text
  dialogue_prompt text
  sound_prompt text
  aspect_ratio text

-- Production Runs (Lucidboard)
production_runs
  id uuid PK
  project_id uuid FK projects
  prompt_package_id uuid FK prompt_packages
  format text
  status: generating | editing | exporting | complete | failed
  cost_total numeric
  logs jsonb[]

assets
  id uuid PK
  production_run_id uuid FK production_runs
  prompt_item_id uuid FK prompt_items
  type: image | video | audio | dialogue | sfx | music
  url text
  model_used text
  cost numeric
  status: generating | complete | failed

exports
  id uuid PK
  production_run_id uuid FK production_runs
  format: mp4 | mov | pdf | cbz | png_sequence
  url text
  file_size bigint
  created_at

-- Existing tables (kept from v1)
pipeline_runs, ingestion_data, checkpoints, frame_versions
admin_users, request_logs, cost_tracking
```

---

## DEPLOYMENT (Railway — Monorepo)

```
Railway Project: greenlight

Services:
  greenlight-backend   port 8000  (Dockerfile.backend)
  greenlight-frontend  port 3000  (web/Dockerfile.frontend)
  morpheus             port 8003  (Dockerfile.morpheus)
  cinepro-agent        port 8001  (Dockerfile.cinepro)
  lucidboard           port 8002  (Dockerfile.lucidboard)

Separate:
  quora                port 8100  (own infrastructure)

Shared Environment Variables:
  SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_ANON_KEY
  XAI_API_KEY, REPLICATE_API_TOKEN
  FRONTEND_URL

Per-Service Variables:
  Greenlight: MORPHEUS_URL, CINEPRO_URL, LUCIDBOARD_URL, QUORA_URL
  Morpheus: GREENLIGHT_URL
  CinePro: GREENLIGHT_URL
  Lucidboard: GREENLIGHT_URL
```

---

## KEY DECISIONS

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Monorepo | All services in project-greenlight/ | Easier dev, shared types, single deploy |
| Service split | 4 engines + 1 hub | Clean separation, each domain distinct |
| CineProAgent | Universal staging (all formats) | One prompt brain adapts to any output |
| Lucidboard | All final outputs | One engine: video, comic, storyboard |
| Morpheus last | Beta works without it | Core value is world→prompts→output |
| Format picker | Replaces Quick Gen | User picks format, routes CinePro→Lucidboard |
| Single frontend | All views in one app | User never leaves the platform |

---

DOCUMENT_STATUS: ⚓_FOUNDATIONAL
TRACE: ●⚓_v2
VERSION: 2.0 (v2/beta restructure)
