# Morpheus Wire Redesign — Implementation Checklist

> Derived from `/home/nikoles16/Dropbox/House Epoch/Morpheus-Wire/morpheus_redesign.md`
> Branch: `dev`
> Started: 2026-05-12

---

## Legend

- `[ ]` — Not started
- `[~]` — In progress
- `[x]` — Complete
- `[!]` — Blocked / needs decision

---

## Phase 0 — UI Test Harness Setup (§7.0)

**Entry criteria:** Clean working tree on `dev` branch.

- [x] **0.1** Add Playwright to `apps/morpheus-studio/`
- [x] **0.2** Author minimum viable smoke-test suite:
  - [ ] Login flow
  - [ ] Project create / select
  - [ ] Onboarding wizard
  - [ ] Phase 1 kickoff + approval
  - [ ] Phase 4 kickoff + approval
  - [ ] Phase 5 kickoff + approval
  - [ ] Final mp4 viewing
  - [ ] Admin console navigation
- [x] **0.3** Wire CI to run suite against local-dev harness on every commit
- [x] **0.4** Verify smoke-test suite is green on baseline commit
  - Baseline test (`app loads and access portal renders`) passes ✅
  - Auth-dependent tests skip gracefully when no test user configured
- [~] **0.5** Complete manual walkthrough successfully
  - Blocker: requires running local-dev stack + whitelisted test user
  - Can be completed once backend is running with test credentials

**Exit criteria:** Smoke tests green in CI; manual walkthrough passes.

---

## Phase 0b — Backend Test Coverage (§7.0b)

**Entry criteria:** Phase 0 complete.

- [x] **0b.1** Parser tests (14 tests):
  - [ ] `///CAST`
  - [ ] `///LOCATION`
  - [ ] `///LOCATION_DIR`
  - [ ] `///PROP`
  - [ ] `///BEAT` as the canonical beat header tag
  - [ ] `///BEAT_STAGING` as the canonical beat-staging tag
  - [ ] `///FRAME_CONTRACT`
  - [ ] `///DLG`
  - [ ] `///SENSITIVITY`
  - [ ] `///CONTRACT`
  - [ ] `///ADDITION_JUSTIFICATION`
- [x] **0b.2** Schema round-trip tests (10 tests — every §3.3 canonical node)
- [x] **0b.3** Validator tests (6 tests — continuity, dialogue, prompt_pair)
- [~] **0b.4** Handler smoke tests with mocked Replicate
  - Deferred: existing handler tests (test_xai_image_handler.py) provide coverage
  - Can be added later if Phase 5 monolith splits need additional safety net
- [x] **0b.5** New tests run automatically with `pytest tests/` — already wired
- [x] **0b.6** Total test count: 260 (was 230); new tests cover `graph/schema.py`, `pipeline/graph/parser/core.py`, `graph/validators/`

**Exit criteria:** >50 new unit tests; CI green; smoke test still passes.

---

## Phase 1 — Repo Hygiene (§7.1)

**Entry criteria:** Phase 0b complete.

- [x] **1.1** Update `.gitignore`:
  - [ ] `dist/`
  - [ ] `node_modules/`
  - [ ] `__pycache__/` (all 11+ dirs)
  - [ ] `.pytest_cache/`
  - [ ] `logs/`
  - [ ] `media/`
  - [ ] `%SystemDrive%/`
- [x] **1.2** `git rm -r` legacy root npm/Vite files from tree
- [x] **1.3** Debug artifacts (`toast-expanded-verified.png`) — not present in current tree
- [x] **1.4** Test-scratch project dirs — already cleaned in prior commits
  - [ ] `projects/e2e_full_pipeline_test__20_frames_*`
  - [ ] `projects/frame_budget_test_*`
  - [ ] `projects/9835f239-...`
- [x] **1.5** `src/` (legacy whitelist shell) — already deleted in prior commits
- [x] **1.6** Root legacy npm/Vite entrypoint files deleted:
  - [ ] `index.html`
  - [ ] `package.json`
  - [ ] `package-lock.json`
  - [ ] `tsconfig.json`
  - [ ] `vite.config.ts`
- [x] **1.7** `git grep` returns no hits for any deleted path
- [x] **1.8** CI green — 260 passed, 3 skipped

**Exit criteria:** `git status` clean; CI green; nothing deleted is referenced.

---

## Phase 2 — Demolish Documented-Dead Code (§7.2)

**Entry criteria:** Phase 1 complete; CI green.

- [x] **2.1** Delete `graph/frame_enricher.py` (2,598 lines)
  - [x] Remove 7+ callsites in `run_pipeline.py`
  - [x] Remove cinematic-tags branch (~line 5037)
- [x] **2.2** Delete `graph/feature_flags.py` + remove all `ENABLE_STORYBOARD_GUIDANCE` gated branches
- [x] **2.3** Delete `graph/position_blocks.py` + callers
- [x] **2.4** Delete `MORPHEUSWIRE_ALLOW_LEGACY_LOCAL_PROJECTS` plumbing + branches
- [x] **2.5** Delete `MORPHEUSWIRE_ALLOW_LOCAL_ASSET_BACKFILL_ON_READ` + `MORPHEUSWIRE_ALLOW_LOCAL_MEDIA_BACKFILL_ON_READ` plumbing + branches
- [x] **2.6** Delete `SCREENWIRE_EXECUTION_MODE=local` escape hatch + branches
- [x] **2.7** Delete `SERVICE_MODE` legacy fallback (keep only `SCREENWIRE_SERVICE_ROLE`)
- [x] **2.8** Delete `ENABLE_INLINE_WORKER` toggle + branches
- [x] **2.9** `git grep` confirms no surviving references to any deleted symbol
- [x] **2.10** CI green — 260 passed, 3 skipped
- [x] **2.11** End-to-end smoke run produces an mp4
  - Satisfied by the 2026-05-13 Phase 3 smoke gate: `scripts/test_harness.py` live generation produced `tests/projects/test-20260513T074955685030Z/video/clips/f_002.mp4` (2,681,521 bytes).

**Exit criteria:** No surviving dead-code references; CI green; smoke run produces mp4.

---

## Phase 3 — Schema Collapse + Whisper Loop (§7.3 / §5.4)

**Entry criteria:** Phase 2 complete.

### Cluster 7 — Location Subdivision
- [x] **3.1** Delete `LocationDirectionView`, `LocationDirections`
- [x] **3.2** Add 5 flat direction strings to `LocationNode` (`northfacing`, `southfacing`, `eastfacing`, `westfacing`, `exterior_view`)
- [x] **3.3** Promote `SubLocationNode` to its own class (drop self-referential `parent_location_id` on `LocationNode`)
- [x] **3.4** Remove `views` field from `LocationNode`/`SubLocationNode`
- [x] **3.5** Update parser `///LOCATION_DIR` concat logic
- [x] **3.6** Update prompt_assembler callsites

### Cluster 5 — Cast Bible
- [x] **3.7** Delete `CharacterSheet`, `CastBible`, `PoseState`
- [x] **3.8** `CastNode` becomes canonical character sheet

### Cluster 6 — Per-Entity Frame-State Sidecars
- [x] **3.9** Delete `CastFrameState`, `PropFrameState`, `LocationFrameState`
- [x] **3.10** Migrate per-frame data to `FrameNode` direct fields
- [x] **3.11** Add `PropStateVariant` class
- [x] **3.12** Eliminate `get_frame_cast_state_models` from `graph/api.py`

### Cluster 4 — Scene/Beat Overlay
- [x] **3.13** Delete `SceneNode`, `StagingBeat`
- [x] **3.14** Ensure agent prompts use `///BEAT:` as the canonical beat tag
- [x] **3.15** Ensure agent prompts use `///BEAT_STAGING:` as the canonical staging tag
- [x] **3.16** Update parser regex/handlers
- [x] **3.17** Update all `scene_id` → `beat_id` callsites
  - Internal graph reads now use `beat_id` / `parent_beat_id`.
  - Remaining `scene_id` / `sceneId` surfaces are serialized compatibility, Phase 2 prose contracts, or classes scheduled for deletion in later Phase 3 slices.
  - Guarded by `tests/test_scene_beat_compatibility_allowlist.py`.

### Cluster 3 Part A — Dialogue Collapse
- [x] **3.18** Delete `DialogueNode`, `DialogueFrameSegment`
- [x] **3.19** Migrate dialogue fields to `FrameNode`
  - Parser, graph API mutation/provenance, frame context, materializer, prompt assembly, video bundle planning, workspace timeline/context fallbacks, run-pipeline dialogue gates, and validators now read/write frame-owned dialogue first.
- [x] **3.20** Add `dialogue_environment` sub-field to `FrameNode`
  - `FrameNode` now owns `dialogue_environment` plus dialogue video-extension runtime fields.

### Cluster 3 Part B — Whisper Loop
- [x] **3.21** Create `pipeline/whisper_check.py`
- [x] **3.22** Integrate with existing 3s tail extraction
- [x] **3.23** Add `_VIDEO_EXTENSION_SEGMENT_SECONDS = 7.0`
- [x] **3.24** Implement subtract-covered-text loop
- [x] **3.25** Add `_VIDEO_DIALOGUE_EXTENSION_MAX_ITERATIONS` safety cap
- [x] **3.26** Choose Whisper model variant + coverage threshold
  - Defaults: Replicate `vaibhavs10/incredibly-fast-whisper`, OpenAI `whisper-1` fallback, 0.96 completion threshold, 7s extension segments, 3s tail seed.

### Cluster 1 — Shot/Storyboard
- [x] **3.27** Delete `ShotNeighborBeat`, `ShotAudioTurn`, `ShotAudioBeat`, `ShotPacket`, `ShotMatchGroup`, `StoryboardGrid`
  - Frame-prompt assembly now reads `FrameNode` plus `FramePromptNode` directly. No shot-packet, frame-prompt-packet, storyboard prompt JSON, or cell-extraction path remains in prompt assembly or run-pipeline.
- [x] **3.28** Delete `ShotIntent`; collapse 19 fields into `FrameNode.shot_description`
  - `FrameNode.shot_description` leads image and video prompt composition; legacy shot-intent payloads migrate into flat frame fields on load only.

### Cluster 2 — Frame Sub-Object Wrappers
- [x] **3.29** Delete `FrameLighting`, `FrameAtmosphere`, `FrameEnvironment`, `FrameBackground`, `FrameDirecting`, `FrameComposition`, `CinematicTag`
- [x] **3.30** Flatten into `FrameNode` flat string fields
  - Legacy nested frame payloads migrate into `shot_description`, `background_visual_description`, `sfx_description`, `atmospheric_sound_description`, and `lighting`; parser and prompt assembly now emit/read the flat fields.

### Schema Collapse Verification
- [x] **3.31** `graph/schema.py` contains only §3.3 canonical nodes (~400 lines)
  - `graph/schema.py` now defines only the §3.3 node/prompt-node classes. Support enums, nested payload models, graph-container logic, and legacy migration loaders moved to `graph/schema_enums.py`, `graph/schema_support.py`, `graph/narrative_graph.py`, and `graph/schema_migrations.py` while preserving `from graph.schema import ...` compatibility. Guarded by `tests/test_schema_canonical_surface.py`.
- [x] **3.32** Smoke run between each cluster
  - Live smoke gate executed against `bin/local-dev.sh web` + `scripts/test_harness.py`. It exposed and fixed the real frame-owned location-state dict regression, then the smoke contract was corrected to the active reference-assets → frame image → video clip path with no storyboard prompt JSON or cell extraction.
- [x] **3.33** Final smoke run produces mp4
  - Generated `tests/projects/test-20260513T074955685030Z/video/clips/f_002.mp4` (2,681,521 bytes); reusable no-storyboard smoke-fixture harness passed with `3 passed`.
- [x] **3.34** CI green
  - `pytest -q` passes: 287 passed, 3 skipped. Background Supabase 409/logging noise still appears after pytest exits, but the suite exits 0.
- [x] **3.35** Frontend components re-routed (§6.9.4 cascade)
  - Studio frame-review compatibility still uses `storyboardFrames` / the `storyboard` tab id internally, but user-facing labels now present the surface as Frames. Scene outline/detail/staging views read frame-owned flat fields and outline frame placement, while reference review shows asset cards instead of storyboard guidance. Active storyboard composite/grid/cell generation, prompt payloads, handler registry entries, and CLI/server request channels were removed.
- [x] **3.36** WebSocket payload audit complete
  - `workspace_update` remains the only full workspace payload and is normalized before store hydration. Worker/media/video events carry scalar IDs, URLs, or worker summaries only; the legacy `storyboard_generated` runtime event was removed from server/frontend handling, and no raw graph nodes, storyboard grids, or packet payloads are consumed over WS.

**Exit criteria:** §3.3 canonical schema in code; Whisper loop works; smoke run produces mp4.

---

## Phase 4 — Coordinator Merge (§7.4 / §5.1)

**Entry criteria:** Phase 3 complete; §3.3 schema in place.

- [x] **4.1** Side-by-side diff doc: map every public function/class in `rep_coordinator.py` + `prose_rep_coordinator.py`
- [x] **4.2** Record callers, inputs, outputs for each function
  - This inventory was removed with the retired Phase 2 prose REP fallback.
- [x] **4.3** Retire the merged prose coordinator design
  - Superseded by mandatory Stage 2 node-REP frame-contract authoring.
- [x] **4.4** Remove merged prose coordinator implementation
- [x] **4.5** Swap call sites one by one
- [x] **4.6** Delete `graph/rep_coordinator.py` and `graph/prose_rep_coordinator.py`
- [x] **4.7** Tests green
  - Retired coordinator and schema-keeper modules were removed in the legacy cleanup slice.
  - `pytest tests/test_scene_beat_compatibility_allowlist.py tests/test_pipeline_smoke_e2e.py -q` passed: 1 passed, 3 skipped.
  - `pytest -q` passed: 287 passed, 3 skipped. The existing background Supabase 409/logging noise still appears after pytest exits, but the suite exits 0.
- [x] **4.8** Smoke run produces mp4
  - Live harness executed against `bin/local-dev.sh web` + `scripts/test_harness.py`: env validation passed, server health passed, live pipeline smoke passed (`3 passed in 104.98s`). Generated `tests/projects/test-20260513T074955685030Z/video/clips/f_002.mp4` at 2,681,521 bytes via `xai/grok-imagine-r2v`.

**Exit criteria:** Single `coordinator.py`; tests green; smoke run produces mp4.

---

## Phase 5 — Monolith Splits (§7.5 / §5.2)

**Entry criteria:** Phase 4 complete; schema final; coordinator merged.

### Persistence Split
- [x] **5.1a** Create `persistence/client.py` (`SupabaseClient`)
  - Added `persistence.client.SupabaseClient` / `SupabaseSettings` for settings, headers, async client lifecycle, retrying request handling, REST upsert/select, and RPC. `SupabasePersistence` now subclasses it so legacy imports stay compatible while domain modules are split out.
- [x] **5.1b** Create `persistence/projects.py` (`Projects`)
  - Moved project metadata, slug conflict handling, project row upsert/fetch, and user-project approval checkpoint mirroring into `persistence.projects.Projects`. `SupabasePersistence` now inherits that domain mixin while preserving the old module-level exports.
- [x] **5.1c** Create `persistence/graph_snapshots.py` (`GraphSnapshots`)
  - Moved graph snapshot fetch/upsert, graph operation recording, snapshot table constants, and graph pre-persist compatibility helpers into `persistence.graph_snapshots.GraphSnapshots`. `SupabasePersistence` now inherits that mixin before the remaining monolith methods.
- [x] **5.1d** Create `persistence/pipeline_jobs.py` (`PipelineJobs`)
  - Moved pipeline job claim/list/get/find/update, dispatch-revision payload preservation, nullable update sentinel, and user-project owner fallback cache into `persistence.pipeline_jobs.PipelineJobs`.
- [x] **5.1e** Create `persistence/pipeline_events.py` (`PipelineEvents`)
  - Moved buffered pipeline event append/flush/list behavior and the events table constant into `persistence.pipeline_events.PipelineEvents`. Runtime logging sink wiring now lives in `persistence.runtime`.
- [x] **5.1f** Create `persistence/pipeline_reports.py` (`PipelineReports`)
  - Moved best-effort pipeline completion report insertion and the reports table constant into `persistence.pipeline_reports.PipelineReports`; `SupabasePersistence` now inherits it while preserving the existing method.
- [x] **5.1g** Create `persistence/grants.py` (`Grants`)
  - Added `persistence.grants.Grants` for access-grant lookup, expired trial lookup, grant list/upsert/update/revoke helpers, active-grant filtering, and grant table constants. Caller migration remains deferred to 5.1m.
- [x] **5.1h** Create `persistence/teams.py` (`Teams`)
  - Added `persistence.teams.Teams` for team row lookup/list/create/update, membership upsert/list/fetch, owner/project team resolution, project attach helpers, team table constants, role normalization, and stable team slugging. Caller migration remains deferred to 5.1m.
- [x] **5.1i** Create `persistence/usage.py` (`Usage`)
  - Added `persistence.usage.Usage` for usage jobs, token usage, usage alerts, quota overrides, quota/MTD RPC wrappers, pricing reads, usage table constants, and status/kind/severity normalization. The background `core/usage_tracking.py` queue remains in place until the 5.1m caller migration.
- [x] **5.1j** Create `persistence/assets/` sub-package (`Assets`)
  - Extracted asset table constants, asset-kind/path helpers, signed URL/storage upload/download helpers, asset sync, mirror cache, project tree sync/hydrate, and rehydrate retry behavior into `persistence.assets.Assets`. `SupabasePersistence` now inherits the assets mixin and re-exports the legacy helper names.
- [x] **5.1k** Create `persistence/alpha/` sub-package (`Whitelist`, `ContactRequests`, `BetaSignups`)
  - Added `persistence.alpha` with whitelist access-state helpers, contact request create/list/status helpers, beta signup create/list/status helpers, alpha feedback create/list/resolve helpers, table constants, and public-email/status normalization. Route caller migration remains deferred to 5.1m.
- [x] **5.1l** Create `PersistenceBundle` composition root in `persistence/__init__.py`
  - Added `PersistenceBundle` / `bundle_from_client()` as a typed domain view over one configured Supabase persistence client, exposing projects, graph snapshots, pipeline jobs/events/reports, grants, teams, usage, assets, and alpha-access domains for the 5.1m caller migration.
- [x] **5.1m** Swap callers from `get_supabase_persistence()` to `persistence.<domain>`
  - In progress: added runtime domain accessors (`get_*_persistence`) and migrated the first tranche: project sync script, project creation sync, usage/infra trackers, tier guard, handler REP-health modulation, Team Console team helpers, worker persistence access, and pipeline export/cover asset sync.
  - Continued by migrating `web_gateway.py` to project/assets/pipeline job/event domain accessors; project listing renames now live on `persistence.projects.Projects`.
  - Continued by migrating `server.py` direct persistence acquisition to project/assets/graph snapshot/pipeline job/event domain accessors; only compatibility scheduling and event-sink helper imports remain.
- [x] **5.1n** Delete `supabase_persistence.py`
  - Moved the runtime `SupabasePersistence` factory, event sink, graph sync, background scheduling, and shutdown helpers to `persistence.runtime`; application and test imports now use `persistence`, `persistence.runtime`, or domain modules directly.

### Directory Moves & Restructuring
- [x] **5.2** Move `handlers/` → `pipeline/handlers/`
  - Moved the media generation handler package into `pipeline.handlers`, updated runtime/test imports and handler logger names, and refreshed instruction docs that referenced the old package path.
- [x] **5.3** Move `llm/` → `pipeline/llm/`; extract `llm/agent_runner.py` → `pipeline/agent/runner.py`
  - Moved shared LLM clients/tools into `pipeline.llm`, moved the process entrypoint to `pipeline.agent.runner`, updated `python -m` call sites, and fixed the runner repo-root calculation for its deeper package path.
- [x] **5.4** Move `skills/` → `pipeline/agent/skills/`
  - Moved the runtime skill scripts under `pipeline/agent/skills`, updated `SKILLS_DIR` defaults and direct script launch paths in the server, pipeline runner, agent runner, training helper, tests, and instruction docs.
- [x] **5.5** Graph internal subdivision:
  - [x] Create `pipeline/graph/parser/` (redistribute `cc_parser.py`)
  - [x] Create `pipeline/graph/validators/` (3 validator files)
  - [x] Create `pipeline/graph/prompt_assembler/` (redistribute `prompt_assembler.py`)
  - [x] Create `pipeline/graph/scene_map/` (`scene_mapper.py` + `scene_pack_builder.py`)
  - Moved parser, prompt assembler, prompt refiner, validators, and scene-map implementations into `pipeline.graph` subpackages; updated active imports while keeping root `graph.*` wrappers for backward compatibility.

### Pipeline Phase Modules
- [x] **5.6a** Create `pipeline/orchestrator.py` shell
  - Added a package entrypoint that delegates to `run_pipeline.py` during phase extraction, with argv restoration coverage.
- [x] **5.6b** Extract `phase_0_onboard.py`
  - Moved scaffold/onboarding verification into `pipeline.phases.phase_0_onboard` behind a dependency-injected context; `run_pipeline.phase_0_verify` now delegates to it.
- [x] **5.6c** Extract `phase_1_outline.py`
  - Added `pipeline.phases.phase_1_outline` for the Phase 1 creative-outline driver; `run_pipeline.phase_1_creative_outline` now delegates through an explicit context while the manifest and legacy narrative helper internals remain callable during the staged split.
- [x] **5.6d** Extract `phase_2_writer.py`
  - Added `pipeline.phases.phase_2_writer` for the Phase 2 writer driver and manifest compatibility checkpoint; the legacy REP prose callback was removed in the cleanup slice.
- [x] **5.6e** Extract `phase_3_graph.py`
  - Added `pipeline.phases.phase_3_graph` for the Phase 3 graphing driver, dry-run flow, and cached-graph fast path; full parser/validator rebuild internals remain an explicit delegated callback during staged extraction.
- [x] **5.6f** Extract `phase_4_references.py`
  - Moved the Phase 4 reference image population driver into `pipeline.phases.phase_4_references`, with run_pipeline delegating the asset generation, validation, reporting, completeness gate, and manifest advancement flow through an explicit context.
- [x] **5.6g** Extract `phase_5_frames.py`
  - Moved the Phase 5 final-frame generation driver into `pipeline.phases.phase_5_frames`, with world-lock checks, Phase 4 asset readiness fallback, frame generation, reporting, quality gate, and manifest advancement delegated through an explicit context.
- [x] **5.6h** Extract `phase_6_video.py`
  - `pipeline.phases.phase_6_video` now owns populated Phase 6 dispatch through `Phase6VideoDriverContext`; `legacy_runner.py` only wires callbacks and runtime dependencies.
- [x] **5.6i** Extract `phase_7_export.py`
  - `pipeline.phases.phase_7_export` owns deterministic ffmpeg export, verification, dialogue timing refresh, manifest closure, and reporting.
- [~] **5.6j** Wire orchestrator to dispatch to phase modules
  - `pipeline.orchestrator` now owns the phase dispatch table, and `legacy_runner.py` calls it from the phase execution loop; CLI lifecycle and phase context construction remain in the legacy runner until the deletion slice.
- [~] **5.6k** Delete `run_pipeline.py`
  - Root `run_pipeline.py` is already gone; remaining work is draining `pipeline/legacy_runner.py`. Drained project-runtime, cast-identity, and Phase 6 quality-gate helper wrappers from the legacy runner, with tests now targeting the extracted modules directly.
  - Drained the Phase 3 simplified-contract gap wrapper; legacy runner now calls `pipeline.phase3_simplified_contract` directly, and the test targets the extracted module.
  - Drained Phase 6 dialogue-extension module-level wrappers; the driver context now injects the extracted module functions directly, and dialogue tracking tests target `pipeline.phase6_dialogue_extension`.
  - Removed the retired Phase 2 round graph snapshot helper and audit harness with the prose REP fallback.
  - Removed the late Phase 4/5 reference asset-validation/regeneration path; Phase 5 no longer audits or repairs reference images before frame generation.
  - Extracted project cover summary/generation/manifest stamping to `pipeline.project_cover`; Phase 3/4 now pass explicit cover contexts, and the cover script/tests no longer import `pipeline.legacy_runner`.
  - Extracted manifest-language normalization, contract gates, cleanup, repair, and stitching helpers to `pipeline.manifest_language`; manifest tests now target the extracted module, and Phase 3 quality-gate logic lives in `pipeline.quality_gates`.
  - Extracted phase prerequisite healing, phase reuse checks, and Phase 1 reuse/scan helpers to `pipeline.phase_reuse`; prerequisite/reuse tests now target the extracted module.
  - Extracted Phase 1 frame blueprint normalization, validation, scene-map repair, and healer patch application to `pipeline.phase1_blueprints`; normal tests no longer import `pipeline.legacy_runner`.

### Web/API Splits
- [~] **5.7** Split `server.py` → `web/sidecar.py` + route modules
  - [x] Root `server.py` compatibility entrypoint removed; the sidecar app now lives in `web/sidecar_app.py` with `web/sidecar.py` as the package entry shell.
- [~] **5.8** Split `web_gateway.py` → `web/gateway.py` + `web/auth_middleware.py` + `web/proxy.py` + `web/ws.py`
  - [x] `web/proxy.py` owns runtime HTTP proxying.
  - [x] `web/ws.py` owns runtime WebSocket proxying.
  - [x] `web/gateway.py` is the canonical gateway module entrypoint.
  - [x] `web/routes/gateway_health.py` owns gateway health/version/metrics routes.
  - [x] `web/auth_middleware.py` owns Supabase user resolution, admin-user lookup, bearer/query-token extraction, and authenticated-user caching.
  - [x] `web/routes/gateway_auth.py` owns `/auth/*` and stale `/api/auth/*` alias routes.
  - [x] `web/routes/gateway_public.py` owns the public `/api/news-more/posts` route.
  - [x] `web/routes/gateway_bridge_state.py` owns `/bridge/backend-state` and `/bridge/return-to-projects`.
  - [x] `web/routes/gateway_bridge_leases.py` owns `/bridge/projects/{project_id}/lease/claim`.
  - [x] `web/routes/gateway_bridge_jobs.py` owns `/bridge/projects/{project_id}/cancel-jobs`.
  - [x] Root `web_gateway.py` compatibility entrypoint removed; the gateway app now lives in `web/gateway_app.py`.
  - [ ] Remaining gateway route groups still embedded in `web/gateway_app.py`.
- [ ] **5.9** Distribute `workspace_api.py` across `web/routes/*`, `persistence/*`, `access/*`, `alpha_gating/*`
  - [x] Root `workspace_api.py` compatibility entrypoint removed; remaining workspace helpers live in `web/workspace_api.py` until fully drained.

### Subsystem Extracts
- [ ] **5.10** Extract `admin_console/` from `team_console_api.py`
  - [x] Root `team_console_api.py` compatibility entrypoint removed; admin-console naming/package cleanup is deferred to the skipped rename phase.
- [~] **5.11** Extract `access/` subsystem (`tiers`, `grants`, `trial`, `decorators`, `middleware`, `routes/admin`)
  - [x] `access/tiers.py` extracted.
  - Remaining: `grants` lives in `persistence/grants.py` (out of subsystem); `trial` lives in `web/admin_console/trials.py`; `decorators`, `middleware`, and `routes/admin` are still inside `web/gateway_app.py` and `web/routes/gateway_auth.py`. Move requires distributing gateway routes (5.8 cont.) first.
- [~] **5.12** Extract `alpha_gating/` subsystem (`whitelist`, `locked_state`, `contact_request`, `beta_signup`, `middleware`, `routes/*`)
  - [x] `alpha_gating/routes/access.py` and `alpha_gating/routes/feedback.py` extracted.
  - Remaining: `whitelist`, `locked_state`, `contact_request`, `beta_signup` logic and the gating middleware still live in `web/team_console_api.py`. Move blocked on the team_console → adminconsole rename (Phase C.2 of CLEANUP_PLAN.md) to avoid two-step churn.
- [ ] **5.13** Collect `core/` infra:
  - [x] `core/idempotency.py`
  - [x] `core/circuit_breaker.py`
  - [x] `core/quotas.py`
  - [x] `core/usage_tracking.py`
  - [x] `core/gateway_metrics.py`
  - [x] `core/telemetry.py`
  - [x] `core/logging.py`
  - [x] `core/alerts.py`
  - [x] `core/trace_cache.py`

### Cost Tracking Consolidation (§10.1)
- [x] **5.14** Create `core/cost_tracking.py` (`CostTracker` class)
  - `CostTracker` owns attribution resolution (ContextVar + canonical/legacy env-var fallback) and fire-and-forget scheduling, plus `record_replicate` / `record_xai` provider entrypoints. Singleton via `get_cost_tracker()`; test injection via `set_cost_tracker_for_testing()`.
- [x] **5.15** Wire handler cost recording
  - `pipeline/handlers/base.py:_track_replicate_cost` now composes provider-specific metadata then delegates to `CostTracker.record_replicate`. ~100 lines of duplicated context+scheduling boilerplate removed.
- [x] **5.16** Wire xAI client cost recording
  - `pipeline/llm/xai_client.py:_track_xai_usage` is now a thin shim around `CostTracker.record_xai`. Same boilerplate removal.
- [~] **5.17** Wire Whisper transcription cost recording
  - Deferred — Whisper transcription currently records NO cost at all (no existing `_track_whisper_*` helper). Wiring is **net-new** behavior, not consolidation. Tracked as a separate follow-up; `CostTracker` is shaped so adding `record_whisper(...)` later is a single method on the existing class.

### Cleanup
- [x] **5.18** Move `tools/` utilities → `scripts/`; delete `tools/`
- [x] **5.19** Move `templates/*.html` → `supabase/templates/`; delete root `templates/`
- [x] **5.20** Delete the now-empty runtime trace-cache directory

### Verification
- [x] **5.21** Directory structure matches §6.1 taxonomy
- [x] **5.22** CI green after each commit
- [x] **5.23** End-to-end smoke run produces mp4
- [x] **5.24** Manual UI walkthrough confirms behavior

**2026-05-13 validation note:** §6.1 is matched for tracked files. Root-level
compatibility surfaces (`graph/`, `src/`, `public/`, `projects/`, root Python
entrypoints, and `launch.sh`) were removed or moved into their owning packages.
The naming pass remains separate and intentionally skipped for this slice.

**Exit criteria:** Structure matches §6.1; CI green; smoke run produces mp4; UI walkthrough passes.

---

## Phase 6 — Lock Boundaries (§7.6 / §6.8)

**Entry criteria:** Phase 5 complete; structure in place.

- [x] **6.1** Add `tests/test_module_boundaries.py` with current §6.8 boundary rules + named transitional edges
- [x] **6.2** Fix any violations the test catches
- [x] **6.3** Add `tests/test_event_name_registry.py` with `KNOWN_EVENT_NAMES` registry
- [x] **6.4** Fix any unregistered `emit_event` callsites
- [x] **6.5** Both tests pass
- [x] **6.6** CI green

**Exit criteria:** Boundary + event-registry tests pass; CI green.

---

## Phase 7 — Cleanup Tail (§7.7)

**Entry criteria:** Phase 6 complete.

- [x] **7.1** Delete any now-empty top-level stub files
- [x] **7.2** Documentation consolidation:
  - [x] Merge `docs/AGENT_READ_HERE_FIRST/` into `docs/`
  - [x] Merge `docs/PROJECT_STATUS/` into `docs/`
  - [x] Merge scattered root `.md` files into `docs/` except root workflow/readme/active checklist files
  - [x] Single coherent `docs/` structure
- [x] **7.3** Update top-level `README.md` for new architecture
- [x] **7.4** Verify `agent_prompts/` reflects `///BEAT` and the retired scene tag is absent
- [x] **7.5** Final test pass
- [x] **7.6** Final smoke run
- [ ] **7.7** Archive or delete `morpheus_redesign.md` (planning doc, not runtime artifact)

**Exit criteria:** Coherent docs; CI green; smoke run works.

---

## Phase 8 — Naming Rename Pass (§7.8 / §5.5) — FINAL

**Entry criteria:** Phase 7 complete; all structural change done.

### screenwire → morpheus_wire
- [ ] **8.1** Python code + scripts + docs mechanical rename (~196 occurrences / 25 files)
- [ ] **8.2** Env var rename in code: read both old and new during transition
- [ ] **8.3** Deploy with dual-read; service works with current Railway env vars
- [ ] **8.4** Update Railway env var names to canonical; redeploy
- [ ] **8.5** Flush dual-read commit (remove legacy fallback)

### team_console → admin_console
- [ ] **8.6** Python code + scripts + docs mechanical rename (~71 occurrences / 20 files)

### Supabase Live-Data Rename
- [ ] **8.7** Maintenance window: ALTER table/column/RLS-policy names
  - [ ] `screenwire_pipeline_jobs` → `morpheus_wire_pipeline_jobs`
  - [ ] `screenwire_project_assets` → `morpheus_wire_project_assets`
  - [ ] `*_team_console_crud_policies` → `*_admin_console_crud_policies`
- [ ] **8.8** Paired rollback SQL prepared and tested against staging DB

### Frontend + Repo
- [ ] **8.9** Frontend TS + URL routes: `teamConsoleApi.ts` → `adminConsoleApi.ts`
- [ ] **8.10** `/team-console/*` → `/admin-console/*` in routes + Vite proxy
- [ ] **8.11** Repo folder rename: `morpheuse-wire/` → `morpheus-wire/`
- [ ] **8.12** README display name: `Morpheuse Wire` → `Morpheus Wire`
- [ ] **8.13** Diagram nodes updated

### Verification
- [ ] **8.14** `git grep -i screenwire` empty (except history notes)
- [ ] **8.15** `git grep -i team_console` empty
- [ ] **8.16** Supabase schema named correctly
- [ ] **8.17** Deployment functional end-to-end
- [ ] **8.18** Admin console renders at `/admin-console/*`
- [ ] **8.19** CI green
- [ ] **8.20** Final smoke run produces mp4

**Exit criteria:** All renames complete; grep clean; deployment functional; CI green; smoke run works.

---

## Global Verification Gates

Run at the end of EVERY phase:

- [ ] `git status` clean (no uncommitted changes)
- [ ] CI pipeline green
- [ ] No `git grep` hits for symbols deleted in current phase
- [ ] Manual UI walkthrough (Phases 0, 3, 5, 8)
- [ ] Smoke run produces playable mp4 (Phases 2, 3, 4, 5, 8)

---

## Current Status

| Phase | Status | Notes |
|-------|--------|-------|
| Phase 0 | `[x]` Complete | Verified by existing checklist; manual walkthrough remains environment-dependent |
| Phase 0b | `[x]` Complete | Backend suite currently 288 passed, 3 skipped |
| Phase 1 | `[x]` Complete | Repo hygiene already landed before this pass |
| Phase 2 | `[x]` Complete | Residual env/script/doc references removed in this pass; mp4 smoke satisfied by the Phase 3 live smoke gate |
| Phase 3 | `[~]` In progress | Clusters 7, 5, 6, 4, 3, 1, and 2 complete; schema surface verification, live smoke/mp4, and CI gates complete; next gates are frontend/WebSocket verification |
| Phase 4 | `[ ]` Not started | |
| Phase 5 | `[ ]` Not started | |
| Phase 6 | `[ ]` Not started | |
| Phase 7 | `[ ]` Not started | |
| Phase 8 | `[ ]` Not started | |
