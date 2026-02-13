# Changelog

> **All changes to the project. Append only. Newest at TOP.**

---

## FORMAT

```
📅 [DATE]

[priority] [change-type] [file-type] [path] 「[description]」
└─ 🔗 [task-id] │ [trace]
```

---

## CHANGES

```
[DATE] 2026-02-12 - Context Sync (Session: S-20260212-CONTEXT-SYNC)

[P1] [MOD] [DOC] _CONTEXT/03_STATE/STATE_SNAPSHOT.md 「Synced to v3.0: Sprints 0-3 complete, actual architecture documented」
└─ 🔗 CONTEXT-SYNC │ ◆📍

[P1] [MOD] [DOC] _OPERATIONS/TODO.md 「Synced to v3.0: All Sprint 1-3 tasks marked complete, Sprint 4-5 queued」
└─ 🔗 CONTEXT-SYNC │ ◆📍

[P1] [MOD] [DOC] _CONTEXT/03_STATE/ACTIVE_FOCUS.md 「Updated to post-Sprint 3 focus」
└─ 🔗 CONTEXT-SYNC │ ◆📍

[P1] [MOD] [DOC] _SESSIONS/SESSION_HANDOFF.md 「Updated for next session cold start」
└─ 🔗 CONTEXT-SYNC │ ◆📍

[P2] [MOD] [DOC] _SESSIONS/CONVERSATION_LOG.md 「Added context sync session entry」
└─ 🔗 CONTEXT-SYNC │ ◆📍

STATS: 5 context docs updated to match codebase reality
```

```
[DATE] 2026-02-11 to 2026-02-12 - Sprint 1-3 + Refinements (Multiple Sessions)

SPRINT 1: CLEAN GREENLIGHT
[P0] [DEL] [CODE] greenlight/pipelines/outline_generator.py 「Removed — relocating to Morpheus」
[P0] [DEL] [CODE] greenlight/pipelines/director.py 「Removed — relocated to cinepro/」
[P0] [DEL] [CODE] greenlight/pipelines/storyboard.py 「Removed — relocated to cinepro/」
[P0] [DEL] [CODE] greenlight/api/production.py 「Removed old proxy — replaced by orchestration.py」
[P0] [DEL] [CODE] greenlight/core/external_services.py 「Removed — service URLs in config.py」
[P0] [DEL] [CODE] greenlight/core/production_transform.py 「Removed — staging in cinepro/engine.py」
[P0] [MOD] [CODE] greenlight/api/pipelines.py 「Cleaned to world-builder + references only」
[P0] [ADD] [CODE] greenlight/api/orchestration.py 「Production flow: produce, status, prompts, package endpoints」
[P0] [ADD] [SQL]  supabase/migrations/007_project_phase_format.sql 「current_phase + output_format on projects」
[P0] [MOD] [CODE] web/src/components/sidebar.tsx 「Phase-based nav: Write | World | Produce | Edit | Export」
[P0] [MOD] [CODE] web/src/components/workspace.tsx 「Route by workspaceMode」
[P0] [MOD] [CODE] web/src/lib/store.ts 「Phase-based state, removed old workspace modes」
[P0] [MOD] [CODE] web/src/components/header.tsx 「Removed Quick Gen + old Produce button」
[P0] [ADD] [CODE] web/src/components/modals/format-picker-modal.tsx 「Video / Comic / Storyboard picker」
└─ 🔗 SPRINT-1 │ ◉📍

SPRINT 2: CINEPRO AGENT (Internal Module)
[P0] [ADD] [CODE] greenlight/cinepro/engine.py 「stage_project() orchestration」
[P0] [ADD] [CODE] greenlight/cinepro/prompts.py 「Prompt generation templates」
[P0] [ADD] [CODE] greenlight/cinepro/storyboard_engine.py 「Frame-based staging」
[P0] [ADD] [CODE] greenlight/cinepro/comic_engine.py 「Page/panel staging」
[P0] [ADD] [CODE] greenlight/cinepro/video_engine.py 「Scene-based staging」
[P0] [ADD] [SQL]  supabase/migrations/008_staged_prompts.sql 「staged_prompts table」
└─ 🔗 SPRINT-2 │ ◉📍

SPRINT 3: LUCIDBOARD
[P0] [ADD] [CODE] greenlight/api/generation.py 「Image generation API (Flux, z_image_turbo)」
[P0] [ADD] [CODE] web/src/components/lucidboard/*.tsx 「Timeline, image viewer, detail panel, toolbar, prompt editor」
[P0] [ADD] [CODE] web/src/components/views/produce-view.tsx 「Format picker → staging → lucidboard」
[P0] [ADD] [CODE] web/src/components/job-progress-stack.tsx 「Sidebar job notification stack」
└─ 🔗 SPRINT-3 │ ◉📍

POST-SPRINT REFINEMENTS
[P1] [MOD] [CODE] Multiple modals 「Removed all LLM/image model selectors, hardcoded z_image_turbo」
[P0] [FIX] [CODE] greenlight/pipelines/writer.py 「Fixed world builder hallucinated characters — missing source text」
[P1] [ADD] [SQL]  supabase/migrations/009_ingestion_source_text.sql 「Source text preservation」
[P1] [DEL] [CODE] web/src/components/views/progress-view.tsx 「Removed — replaced by sidebar stack」
[P1] [DEL] [CODE] web/src/components/progress-panel.tsx 「Removed — replaced by sidebar stack」
[P1] [MOD] [CODE] greenlight/api/*.py 「Optimized live updates + API performance」
└─ 🔗 REFINEMENTS │ ◉📍

STATS: ~30 commits, 28+ files changed in last 5 commits alone (659+/1257-)
MIGRATIONS: 007, 008, 009 applied
```

```
[DATE] 2026-02-11 - CineProAgent + Lucidboard Production Integration (Session 8)

[P0] [ADD] [CODE] greenlight/core/external_services.py 「Async httpx clients: CineProClient, LucidboardClient, QuoraClient」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P0] [ADD] [CODE] greenlight/core/production_transform.py 「3 data format converters between Greenlight↔CineProAgent↔Lucidboard」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P0] [ADD] [CODE] greenlight/api/production.py 「10 production API endpoints (produce, status, cancel, estimate, sessions, storyboard, assets, generate, jobs, costs)」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P0] [ADD] [SQL]  supabase/migrations/006_production_tables.sql 「production_runs + production_mappings tables with RLS + append_production_log RPC」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅓

[P1] [MOD] [CODE] greenlight/core/config.py 「Added 6 external service env vars (CINEPRO/LUCIDBOARD/QUORA URL+KEY)」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/core/dal.py 「+99 lines: production_runs + production_mappings CRUD methods」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/api/main.py 「Registered production router」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅑

[P0] [ADD] [CODE] web/src/components/modals/produce-modal.tsx 「Production config modal: model selection, resolution, cost estimate」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P0] [ADD] [CODE] web/src/components/views/production-view.tsx 「Timeline view: status bar, scene cards, asset panel with 5 tabs」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P1] [MOD] [CODE] web/src/lib/store.ts 「Added "production" workspace mode, GenerationJob/ProductionCost state」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P1] [MOD] [CODE] web/src/components/header.tsx 「Produce button (gradient green→teal) + Quick Gen (demoted storyboard)」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P1] [MOD] [CODE] web/src/components/sidebar.tsx 「Production nav item between Storyboard and World Bible」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P1] [MOD] [CODE] web/src/components/workspace.tsx 「ProductionView routing」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P2] [MOD] [CODE] web/src/components/modals/index.ts 「Added ProduceModal export」
└─ 🔗 PRODUCTION-INTEGRATION │ ◆📍🅕

[P1] [FIX] [CODE] greenlight/core/external_services.py 「Replaced aiohttp with httpx (aiohttp not in requirements.txt)」
└─ 🔗 PRODUCTION-INTEGRATION │ 🐛📍🅑

STATS: ~2000 lines, 14 files changed
COMMITS: 5306324, a2fe98a
DEPLOY: Backend SUCCESS (ad5e5364), Frontend SUCCESS
```

```
[DATE] 2026-02-10 to 2026-02-11 - QoL Audit + Bugfixes + DB Migrations (Session 7)

[P1] [FIX] [CODE] greenlight/api/pipelines.py 「Fixed dual progress callbacks in 3 pipelines」
└─ 🔗 QOL-AUDIT │ 🐛📍🅑

[P1] [FIX] [CODE] web/src/lib/store.ts 「Fixed log duplication on refresh (initialize lastLogIndex)」
└─ 🔗 QOL-AUDIT │ 🐛📍🅕

[P1] [FIX] [CODE] web/src/components/modals/ingestion-modal.tsx 「Fixed FormData→JSON (backend expects JSON)」
└─ 🔗 QOL-AUDIT │ 🐛📍🅕

[P1] [FIX] [CODE] greenlight/api/main.py 「Fixed CORS: added http/https variant of FRONTEND_URL」
└─ 🔗 QOL-AUDIT │ 🐛📍🅑

[P2] [FIX] [CODE] web/src/components/views/storyboard-view.tsx 「Fixed TypeScript auth headers type」
└─ 🔗 QOL-AUDIT │ 🐛📍🅕

[P1] [ADD] [SQL]  supabase/migrations/004_pipeline_log_rpc.sql 「RPC function for atomic log append」
└─ 🔗 QOL-AUDIT │ ◆📍🅓

[P1] [ADD] [SQL]  supabase/migrations/005_pipeline_runs_columns.sql 「9 missing columns added to pipeline_runs」
└─ 🔗 QOL-AUDIT │ ◆📍🅓

[P2] [MOD] [DOC]  MEMORY.md 「Updated with Railway/CLI deployment info」
└─ 🔗 QOL-AUDIT │ ◆📍

STATS: 97 issues audited, critical fixes applied
COMMITS: ba5c899, b455409, a03104e, 2023588
```

```
[DATE] 2026-02-10 - Admin Dashboard + Cost Tracking + Deployment (Session 6)

[P0] [ADD] [SQL]  supabase/migrations/003_admin_tables.sql 「3 new tables: admin_users, request_logs, cost_tracking」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅓

[P0] [ADD] [CODE] greenlight/core/admin_auth.py 「Admin whitelist auth: require_admin, require_super_admin」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P0] [ADD] [CODE] greenlight/core/request_logger.py 「Starlette middleware: log all /api/ requests to DB」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P0] [ADD] [CODE] greenlight/core/cost_tracker.py 「CostTracker dataclass with xAI/Replicate pricing tables」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P0] [ADD] [CODE] greenlight/api/admin.py 「13 admin API endpoints (751 lines)」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/api/main.py 「Added lifespan bootstrap_admin(), RequestLoggingMiddleware, admin router」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/core/llm.py 「Added optional cost_tracker param to generate()」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/core/image_gen.py 「Added optional cost_tracker param to generate()」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/api/pipelines.py 「CostTracker wired into all 7 pipeline executors」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P1] [MOD] [CODE] greenlight/core/config.py 「Added initial_admin_email setting」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅑

[P0] [ADD] [CODE] web/src/app/admin/page.tsx 「Admin page with auth guard」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅕

[P0] [ADD] [CODE] web/src/components/admin/*.tsx 「7 admin dashboard components」
├─ admin-dashboard.tsx (6-tab container)
├─ overview-tab.tsx (stat cards + recent runs)
├─ users-tab.tsx (searchable user list)
├─ pipeline-runs-tab.tsx (filterable run logs)
├─ request-logs-tab.tsx (API request logs)
├─ costs-tab.tsx (cost breakdown + charts)
└─ admin-management-tab.tsx (add/remove admins)
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅕

[P1] [ADD] [CODE] web/src/lib/admin.ts 「checkAdminStatus() helper」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅕

[P1] [MOD] [CODE] web/src/components/header.tsx 「Shield icon admin link in user menu」
└─ 🔗 ADMIN-DASHBOARD │ ◆📍🅕

[P1] [DEPLOY] Railway: INITIAL_ADMIN_EMAIL=thrivingnik@gmail.com env var set
└─ 🔗 ADMIN-DASHBOARD │ ◆📍

STATS: +3638 lines, -3 lines, 20 files changed
COMMITS: 7526298, e57c6ed
```

```
[DATE] 2026-01-15 - Image Generation + UI Fixes (Session 2)

[P1] [MOD] [CODE] greenlight/core/image_gen.py - Image generation improvements
|- Fixed Replicate auth: export token to os.environ
|- Fixed FileOutput handling for newer replicate library
|- Added MEDIA_TYPE_STYLES dict for style reinforcement
|- Changed default model: p_image_edit → flux_2_pro

[P1] [MOD] [CODE] greenlight/core/config.py - Default model change
|- default_image_model: "flux_2_pro"

[P1] [MOD] [CODE] greenlight/pipelines/references.py - Style templates
|- Added MEDIA_TYPE_STYLES and get_media_style_prompt()
|- Updated prompt templates with {media_style_prompt}
|- Changed default model to flux_2_pro

[P1] [MOD] [CODE] greenlight/pipelines/storyboard.py - Style integration
|- Import get_media_style_prompt from image_gen
|- Updated _build_style_suffix() to use media templates

[P2] [MOD] [UI] web/src/components/views/world-view.tsx - Reference generation
|- Removed ReferenceModal usage from EntityCard
|- Added simple "Generate Reference" button
|- Added isGenerating state and handleGenerateReference()

[P2] [MOD] [CONFIG] web/package.json - Tailwind downgrade
|- Downgraded Tailwind 4 → Tailwind 3 (compatibility issues)

[P3] [ADD] [GIT] Initial commit pushed to GitHub
|- https://github.com/houseepoch/project-greenlight

---

[DATE] 2026-01-15 - Outline Generator Feature

[P1] [ADD] [CODE] greenlight/pipelines/outline_generator.py - 3-variant story outline generator
|- OUTLINE-001 | COMPLETE
|- Dramatic Arc: Classic three-act structure
|- Mystery Unfolding: Revelation-based progression
|- Character Journey: Internal transformation focus

[P1] [ADD] [API] greenlight/api/pipelines.py - Outline generator endpoints
|- /outline-generator - Generate 3 variants
|- /outlines/{path} - Get variants
|- /outlines/select - Select variant for editing
|- /outlines/update-beats - Save edited beats
|- /outlines/confirm - Confirm and save for Director

[P1] [ADD] [UI] web/src/components/modals/outline-modal.tsx - Outline selection/editing modal
|- Tabbed variant display
|- Beat editing (add/remove/reorder)
|- Confirm flow to Director

[P2] [MOD] [UI] web/src/components/header.tsx - Added Outline button, wired modal flow
|- Ingest -> Entity Confirm -> World Builder -> Outline -> Director

[P2] [ADD] [TEST] test_outline_generator.py - Outline generator test script
|- TEST PASSED: 14/14/13 beats generated

---

[DATE] 2026-01-14 - Integration Testing Complete

[P2] [ADD] [TEST] test_ingestion.py - Ingestion pipeline test script
|- TEST-001 | PASS

[P2] [ADD] [TEST] test_world_builder.py - World builder pipeline test script
|- TEST-001 | PASS

[P2] [ADD] [DATA] test_project/pitch.md - Test pitch: The Flower and the Courtesan
|- TEST-001 | PASS

[P2] [ADD] [DATA] test_project/ingestion/confirmed_entities.json - Confirmed entities with canonical tags
|- TEST-001 | PASS

[P3] [MOD] [CODE] greenlight/pipelines/world_builder.py - Removed Unicode warning symbol
|- TEST-001 | PASS

[P3] [MOD] [DOC] _CONTEXT/03_STATE/STATE_SNAPSHOT.md - Removed Unicode, updated test status
|- TEST-001 | PASS

TEST RESULTS:
- Ingestion: PASSED (6 chars, 5 locations, 13 props extracted)
- World Builder: PASSED (10 world context fields, all entities described)
- World Config saved: test_project/world_bible/world_config.json

---

[DATE] 2026-01-14 - API Configuration & Model Registry

🔴 ➕🔧 🔧 .env 「API keys configured (xAI, Google, Replicate)」
└─ 🔗 CONFIG │ ◉🅐

🟠 📝✨ 📜 greenlight/core/config.py 「Added LLMModels, ImageModels classes, model aliases」
└─ 🔗 CONFIG │ ◉🅑

🟠 📝 📜 greenlight/core/isaac.py 「Updated to use ImageModels.ISAAC_01」
└─ 🔗 CONFIG │ ◉🅑

🟢 ➕📄 _CONTEXT/02_⚓_PROJECT_CONTEXT_IMMUTABLE/MODEL_REGISTRY.md 「Canonical model reference」
└─ 🔗 CONFIG │ ◉📍

🟢 📝📄 _CONTEXT/02_⚓_PROJECT_CONTEXT_IMMUTABLE/PROJECT_CONSTANTS.md 「Added API provider details」
└─ 🔗 CONFIG │ ◉📍

🟢 📝📄 _CONTEXT/02_⚓_PROJECT_CONTEXT_IMMUTABLE/TECH_STACK.md 「Updated with verified model identifiers」
└─ 🔗 CONFIG │ ◉📍

---

📅 2026-01-14 - Phase 2 Frontend Implementation

🔴 ➕✨ 🎨 web/src/components/modals/ingestion-modal.tsx 「File upload modal with drag & drop」
└─ 🔗 INGEST-002 │ ◉🅕

🔴 ➕✨ 🎨 web/src/components/modals/entity-confirmation-modal.tsx 「Entity review and confirmation UI」
└─ 🔗 INGEST-002 │ ◉🅕

🟠 📝✨ 🎨 web/src/components/modals/index.ts 「Added new modal exports」
└─ 🔗 INGEST-002 │ ◉🅕

🟠 📝✨ 🎨 web/src/components/header.tsx 「Added Ingest button and modal state」
└─ 🔗 INGEST-002 │ ◉🅕

---

📅 2026-01-14 - Phase 1 Implementation Session

🔴 ➕✨ 📜 greenlight/core/isaac.py 「Isaac 0.1 Replicate client for image analysis」
└─ 🔗 INGEST-001 │ ◉🅑

🔴 ➕✨ 📜 greenlight/core/ingestion.py 「Document/image ingestion pipeline with chunking」
└─ 🔗 INGEST-001 │ ◉🅑

🔴 ➕✨ 📡 greenlight/api/ingestion.py 「Ingestion API endpoints」
└─ 🔗 INGEST-001 │ ◉🅑

🔴 ➕✨ 📜 greenlight/pipelines/world_builder.py 「World bible builder with progressive fields」
└─ 🔗 INGEST-001 │ ◉🅑

🟠 📝✨ 📜 greenlight/core/models.py 「Added ingestion + world builder models」
└─ 🔗 INGEST-001 │ ◉🅑

🟠 📝✨ 📡 greenlight/api/main.py 「Added ingestion router」
└─ 🔗 INGEST-001 │ ◉🅑

🟠 📝✨ 📡 greenlight/api/pipelines.py 「Added world builder endpoint」
└─ 🔗 INGEST-001 │ ◉🅑

🟢 📝 📄 _CONTEXT/03_◆_CURRENT_STATE/STATE_SNAPSHOT.md 「Updated with Phase 1 completion」
└─ 🔗 INGEST-001 │ ◉📍

🟢 📝 📄 _OPERATIONS/TODO.md 「Updated task status」
└─ 🔗 INGEST-001 │ ◉📍

---

Example entries:

📅 2024-01-15

🟠 ➕✨ 📜 src/auth/login.js 「User login handler」
└─ 🔗 T-001 │ ◆🅑

🟡 📝🐛 🔧 src/utils/validate.js 「email regex fix」
└─ 🔗 T-002 │ ◉🅑

🟢 ➕📄 _CONTEXT/01_🎯_PRIMARY_GOAL/BOUNDARIES.md 「scope doc」
└─ 🔗 setup │ ◉🅐
```

---

## CHANGE TYPE REFERENCE

```
➕ ADDED       New content
➖ REMOVED     Deleted content
📝 MODIFIED    Changed content
♻️ REFACTORED  Restructured
🐛 BUGFIX      Fixed issue
✨ FEATURE     New capability
🔒 SECURITY    Security-related
⬆️ UPGRADE     Version up
```

## FILE TYPE REFERENCE

```
📄 DOC         Document/text
📊 DATA        Data/spreadsheet
🧪 TEST        Test file
📜 SCRIPT      Script/code
📡 API         API-related
🔧 CONFIG      Configuration
🔐 AUTH        Security file
🎨 STYLE       Style/CSS
```

---

## STATISTICS

```
TOTAL CHANGES: 42

By Type:
➕ Added: 18
📝 Modified: 18
➖ Removed: 0
🐛 Bugfixes: 6
✨ Features: 22

By Priority:
🔴 Critical: 11
🟠 High: 18
🟡 Medium: 5
🟢 Low: 8
```

---

DOCUMENT_STATUS: ◆_LIVE
TRACE: ◆📍
APPEND_ONLY: true
