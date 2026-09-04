---
aliases: [deletion ledger, what was removed, cutover ledger]
tags: [type/ledger, project/morpheus-wire]
updated: 2026-09-04
---
# Deletion Ledger

Everything removed on 2026-09-03, why, and what replaced it. Numbers are from
`git status` against `main @ 6693da38` at the end of the session.

| Measure | Before | After |
|---|---|---|
| Python lines in live packages (`pipeline web workers core persistence observability media access alpha_gating`) | 317 813 | 172 975 |
| Files deleted (tracked) | — | 773 |
| Files modified / renamed / added | — | 232 / 19 / 42 |
| `docs/` on disk | 313 files, 1.2 GB (283 untracked) | 38 vault notes |
| Untracked local junk | `.artifacts` 273 MB, `.dev-logs` 140 MB, `docs/Architecture/0_archived` 1.2 GB | removed (10 log files stayed locked by a running local dev process) |
| npm dependencies | 50 | 19 |
| Railway services, Dockerfile, Supabase schema | unchanged | unchanged (migration added) |

## Python: retired engines and models

| Removed | Lines | Why | Replaced by |
|---|---|---|---|
| `pipeline/orchestrator.py`, `pipeline/phases/*`, `phase1_blueprints.py`, `phase3_*.py`, `phase5_frame_worker.py`, seven of the thirteen `phase6_*.py` (the six dialogue/stitching/transcription helpers `phase6_video_{clips,extension,media,stitching,transcription}.py` and `phase6_dialogue_extension.py` are LIVE through `pipeline/ensemble/clip_dialogue.py` and stay), `frame_{compose,continuity,director,grid,qc}.py`, `manifest_runtime.py`, `manifest_language_assembly.py`, `manifest_language.py`, `project_report.py`, `quality_gates.py`, `phase_reuse.py`, `kernel/{completed_items,transactional_stage}.py`, `runtime/{agent_invoker,phase_reports,server,timer}.py`, `compilers/`, `contracts/stage2_bundle.py` | ~17 k | Stage 0–7 text pipeline; no live importer ("never invoked" per its own bridge) | Story Atom stages via `pipeline/ensemble/worker_bridge.py` |
| `pipeline/ensemble/{runner,cli,media_runtime,continuity,spatial_slices}.py` | ~12 k | v5 authoring + render engine alive only through two dataclass imports | `pipeline/media/*` + `pipeline/storyatom/packages/*`; `AgentCall` → `storyatom/observability.py`; `SpendGrant` in `media/workflow.py` |
| `pipeline/graph/*` except `progress_markers.py` (store, schema, schema_support, api, runtime_state, reference_collector, frame_dialogue, directional*, parser/, scene_map/, validators/, v4/, v5/, prompt_assembler/, phase2_node_rep 9 190 lines, …) | ~45 k | v3/v5 narrative graphs retired with no fallback | `pipeline/storyatom/graph_handle.py`; correlation helpers → `core/correlation.py`; small pydantic models → `pipeline/storyatom/models.py`; media style table → `pipeline/media_style.py` |
| `pipeline/storyatom/{translate,legacy_v5,import_v5,entity_hydrate}.py` | ~7 k | v5 bridge, choke point, importer | none — Story Atom package is read directly |
| `pipeline/agent/{render_v5,graph_read_v5,edit_cost,graph_sdk}.py`, `pipeline/agent/skills/media_tools` graph splices, `mass_edit/commit.py` GraphStore stamping | ~2 k | agent's v5 render/edit bridge | new `pipeline/llm/project_tools.py`; `StoryAtomGraph.stamp_image` |
| `pipeline/spatial/*` except `location_contract`, `spectrum_grid`, `orbit_grid`, `runtime_defaults`; `pipeline/directional/`; `vendors/spatial_lang` | ~40 k | optional previz lane, default-off in image and CI | descriptive multi-view grids ([[ADR-007 SpatialLang lane removed from Morpheus]]) |
| `pipeline/testbed/`, `pipeline/video_clip_plan.py`, `pipeline/video_prompt_projection.py`, `pipeline/node_declaration_checks.py`, `pipeline/project_template/scripts/` | ~3.5 k | terminal-only harness and v5 helpers | — |
| `web/workspace_graph_v5.py`, `web/workspace_progress_v5.py` | 3.1 k | v5 workspace projections | `web/workspace_graph.py`, `web/workspace_phase_status.py`, `web/workspace_progress_storyatom.py` |
| Sidecar v5 branches: video preflight repair lane, review finalization graph lane, asset-overlay graph writer, dirty markers, `/internal/refine-video-prompts`, legacy takeover job | ~2 k | only meaningful on a v5 graph; the overlay writer was the "never converges" re-upload loop | production state is the only carrier |
| `agent_prompts/` (105 files) | — | role/phase/stage prompts for retired agents | `pipeline/prompts/R_templates/` (16 media templates), `pipeline/llm/prompts/m_core.md` |
| `open/`, 34 one-off scripts (`_debug_*`, `_heal_*`, `backfill_*`, `audit_*`, `live_*_canary`, `force_location_render_dual`, `morpheus_agent_local`, `pipeline_testbed`, `sync_spatial_vendor`, `import_legacy_v5`, `train_agent`, …), `bin/launch.sh`, `.agents/`, `agent-gateway-here..bat` | — | zero references | — |

## Tests

`tests/` lost about 200 files and roughly 130 more were pruned of functions that
pinned removed code (an AST-based prune script; it must never touch `conftest.py`, see the cleanup report). Baseline on
`main` was 42 failed / 5 054 passed / 13 skipped. The suite after the cutover
is recorded in [[2026-09-03 Cleanup Report]]. Rebuilding Story Atom-native
coverage is WP-8.

## Frontend (design unchanged)

Removed: `MainStage`, `IdeaContextReview`, `StagingBlockMap` (+ utils),
`WorkflowDiagnostics`, `WorkerOverlay`, `TimelinePanel`, `DiagnosticLinkModal`,
`OutlineSectionBlocks`, `CustomCursor`, `BrandBackdrop`, `hooks/useTime`,
`hooks/useBackend`, `hooks/index`, `lib/scriptFormatter`, `config.ts`; 42 shadcn
primitives under `components/ui/`; the v5 takeover banner and its CSS; 31 npm
dependencies (52 packages). Fixed one `react-hooks/set-state-in-effect` error in
`TimelineBar.tsx` by deriving readiness from state instead of resetting it.

## Docs and repo hygiene

Old `docs/` tree (AGENT_READ_HERE_FIRST, Architecture, PROJECT_STATUS, archive,
reviews, tests PDFs, V5 retirement docs, VENDORS, storyatom notes, video v2
notes), `Morpheuswire.io.md` (now `docs/00-overview/Product Outline.md`),
`docs/morpheus_wire_v0.2.1.md` (now `Product Spec v0.2.1.md`), `AGENTS.md`
rewritten, `README.md` documentation section rewritten, `.gitignore` docs
allowlist replaced, `.dockerignore` and `.gitmodules` cleaned, CI Python 3.11 →
3.12, 80 code citations of old doc paths rewritten to vault paths.

## Still present, scheduled

`pipeline/phase6_video_*.py`, `pipeline/phase6_dialogue_extension.py` and `pipeline/whisper_check.py` are the live clip dialogue lane (Whisper advisory checks, tail extension, stitching); they belong under `pipeline/media/` and are renamed there in WP-2.

`web/sidecar_*` and `web/proxy.py` (WP-3), `morpheuswire_project_graph_snapshots`
and its no-op writers (WP-5), the orphan ledger tables (WP-5), `pipeline/spatial`
grid vocabulary (kept; it is the location prompt contract).

## Follow-up sweep (2026-09-03, same PR)

The last readers and writers of `graph/narrative_graph*.json` outside comments:

- `media/image_tagger.py`: reference-image overlay labels now come from the Story Atom graph (`StoryAtomGraph` cast / age / state / prop / location nodes) and the production-state artifact paths; the v5 and legacy label builders are gone. `resolve_entity_name` reads `StoryAtomGraph.node`.
- `web/admin_console_mechanics.py`: admin graph metrics from `StoryAtomGraph.counts()` and its pictures.
- `web/demo_manifest_service.py`, `web/routes/schema.py`, `web/sidecar_chat_coordination.py`: no graph file is loaded, persisted or watched; chat coordination watches the Story Atom graph path and `graph/production_state.json` instead.
- `persistence/runtime.py`: the narrative-mirror sync loops, `prefer_remote_graph_source`, `sync_graph_snapshot_to_local`; `core/storage_policy.prefer_remote_graph_source` and the `MORPHEUSWIRE_GRAPH_SOURCE` reader; the sidecar's bootstrap pull-before-push; the `.env.example` line.
- `pipeline/llm/agent_local.py::_patch_v5_nested_state`, `media/paths.graph_collection_for_asset_kind`, `observability/workflow_report._native_audit` (it imported a script deleted in WP-0).

Still naming the file, deliberately: the `persistence/assets/core.py` skip-set (a stray legacy file is never synced), `pipeline/contracts/registry.py` retired stage artifacts (declarative; WP-2), `observability/pipeline_intake.py` and `scripts/generate_test_report.py` (WP-2), `scripts/live_pipeline_probe.py`, `scripts/export_featured_demo.py` and `scripts/validation/repair_location_cast_mapping.py` (operator tools to rebuild on Story Atom fixtures in WP-8), `scripts/inventory_story_sources.py` (its job is to classify v5-only projects), and the `tests/conftest.py` stray-tree guard.

## WP-2 D.2 (2026-09-03, [PR #629](https://github.com/houseepoch/morpheuse-wire/pull/629)): dead report generators

The worker spawned three PDF generators after every completed job. Two were dead:

| Removed | Why | Replaced by |
|---|---|---|
| Worker `phase_translation_audit` spawn of `scripts/generate_phase_comparison_report.py` (~100 lines) and its five `worker_pdf_report_*` registry events | The script was deleted in the cutover; every completed job logged `worker_pdf_report_failed` ("can't open file") and wrote a `pdf_status=failed` row | nothing — the `Test_report` covers the run |
| Worker `full_pipeline_outputs_log` block (~140 lines), the `MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS` reader, `_improvement_capture_still_allowed`, `scripts/generate_full_pipeline_outputs_log_report.py`, `tests/test_full_pipeline_outputs_log_report.py`, five `worker_full_pipeline_outputs_report_*` events | Behind a flag pinned to `0` in the Dockerfile; never ran in production | the `Test_report` reads the same intake |
| `APP_DIR / "docs" / "tests"` fallback in the `Test_report` block | Local runs wrote into the repo tree and skipped registration | every worker run writes to the project's `reports/` (synced to Storage) and registers a `test_report` row; the CLI default of `generate_test_report.py` is unchanged |

The Dockerfile `ENV` line, the `.env.example` entry and the Railway variable for
`MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS` are now unread; they go with the
retired-flags box of [[WP-2 Configuration and Schema Hygiene]].

## Audit 2026-09-04: what is still dead ([[2026-09-04 Production Audit]] § Cleanup; [[WP-12 Production Readiness]] Part K)

Import analysis over 434 production modules (185,957 lines) and the Studio's
238 files. Reachability from `web.gateway`, `web.sidecar_app`,
`workers/supabase_pipeline_worker.py`, `bin/`, CI and the Dockerfile.

**Tier 1, safe to delete (no production importer):**

| Lines | Path | Only importer |
|---|---|---|
| 751 | `scripts/validation/repair_location_cast_mapping.py` | none; reads `narrative_graph.json` |
| 484 | `scripts/export_featured_demo.py` | none; reads `narrative_graph.json` |
| 110 | `pipeline/contracts/__main__.py` | none |
| 92 | `scripts/workflow_observability.py` | none |
| 67 | `scripts/generate_project_cover.py` | none |
| 248 | `pipeline/storyatom/__main__.py` + `cli.py` | none |
| 1,926 | `scripts/live_pipeline_probe.py` | its tests; reads `narrative_graph.json` |
| 669 | `pipeline/storyatom/sa_video_prompt.py` | its test |
| 829 | `scripts/reconcile_provider_billing.py` + `core/provider_billing.py` | `tests/test_stripe_gateway.py` (keep only if WP-12 Part D schedules it) |
| 508 | `core/event_registry.py` | lint-as-test only (keep both or drop both) |
| 365 | `pipeline/ensemble/contracts.py` | its test |
| 262 | `pipeline/media/frame_edit.py` | two tests |
| 228 | `pipeline/storyatom/frame_prompt.py` | four tests |
| 223 | `core/credit_stops.py` | its test |
| 161 | `scripts/retry_proof_jobs.py` | its test |
| 139 | `pipeline/reporting.py` | its test |
| 121 | `pipeline/cast_identity_quality.py` | its test |
| 85 | `scripts/sync_projects_to_supabase.py` | its test |
| 75 | `pipeline/storyatom/reuse.py` | its test |
| 31 | `pipeline/agent/operations/_envelope.py` | one test |

Studio: `WorkerActivity.tsx` (774), `LeftPanel.tsx` (565),
`FrameAtomDetails.tsx` (246), ten shadcn leftovers under `components/ui/`
plus `useMousePosition`, `useInView`, `use-mobile` and `lib/utils.ts` (676);
with them nine dependencies (`@radix-ui/react-{dialog,label,separator,slot,toggle,tooltip}`,
`class-variance-authority`, `clsx`, `tailwind-merge`), `tw-animate-css`,
`@testing-library/dom`, `components.json`. `requirements.txt`: `aiofiles`,
`cairosvg` (and the Dockerfile's `libcairo2`), `reportlab`, `xai-sdk`;
missing: `playwright`, `matplotlib`, `json_repair`. `CONTRIBUTING.md`
lines 6–22 and 45 describe the retired engine.

**Deleted 2026-09-04 (WP-12 Part K, first pass, verified importer-free by a
git-tracked text scan before removal):** `scripts/validation/repair_location_cast_mapping.py`,
`pipeline/contracts/__main__.py`, `scripts/live_pipeline_probe.py`,
`pipeline/ensemble/contracts.py`, `pipeline/media/frame_edit.py`,
`pipeline/storyatom/reuse.py`, `core/credit_stops.py`, `scripts/retry_proof_jobs.py`,
`pipeline/reporting.py`, `pipeline/cast_identity_quality.py`,
`scripts/sync_projects_to_supabase.py` and the ten tests that existed only for
them; Studio `FrameAtomDetails.tsx`, the three unused hooks, `lib/utils.ts`,
ten shadcn leftovers under `components/ui/` (`sonner.tsx` stays: `main.tsx`
mounts it), `components.json`, and the ten dependencies only they pulled
(`@testing-library/dom` stays: it is `@testing-library/react`'s peer);
`requirements.txt` lost `aiofiles`, `xai-sdk`, `cairosvg` (`reportlab` stays for
the Story Atom wiki PDF). **Kept, contrary to the table above, because a
production importer exists:** `scripts/export_featured_demo.py` (the featured
demo manifest records it), `scripts/workflow_observability.py`
(`observability/workflow_report.py`), `scripts/generate_project_cover.py`
(`pipeline/project_cover.py`), `pipeline/storyatom/__main__.py` + `cli.py`
(CI and `scripts/create_project.py`), `pipeline/storyatom/sa_video_prompt.py`
(`v15_graph.py`), `pipeline/agent/operations/_envelope.py` (five readers),
`WorkerActivity.tsx` and `LeftPanel.tsx` (typed by `types/index.ts`,
`pipelineDisplay.ts`, `projectTabs.ts`). Still open from Tier 1:
`pipeline/storyatom/frame_prompt.py` (four tests, one shared with live
handler coverage), `scripts/reconcile_provider_billing.py` + `core/provider_billing.py`
(waits on the M-9 schedule decision), `core/event_registry.py` (kept as the
lint-as-test).

**Tier 2, consolidate:** 204 delegation shims (71 of 147 functions in
`gateway_app.py`, 81 of 159 in `sidecar_app.py`; `sidecar_replicate_runtime.py`
is 16 shims and nothing else); `sidecar_chat_context.PHASE_NAMES` is
byte-identical to the v5 ladder in `phase_schedule.py` and
`core/economy.STAGE_LABELS` is a third vocabulary; 27 `_utc_now`, 23 JSON
readers, 6 atomic writers, 8 env-truthy parsers; six pricing tables; holds,
post-paid and the dead `credit_stops.py` side by side; four Supabase REST
clients.

**Tier 3, needs a decision:** the legacy narrative-graph upload branch in
`persistence/assets/core.py:1966-1975, 2188-2196` (this ledger called it a
skip-set; it is a dual-write when Story Atom is not ready, which
`AGENTS.md` rule 1 forbids); `pipeline/ensemble/` (3,746 live lines) and the
six `phase6_*` modules under retired names; the shadow workflow ledger
(~3,700 lines, still recording the retired spatial and graph-schema vars);
`pipeline/contracts/` (512 lines declaring `narrative_graph.v5.json`); ten
Dockerfile ENV lines, four CI lines and `scripts/cloud-install.sh` for
retired lanes, all forwarded by the worker into the Story Atom child env;
21.7 MB of fixtures (19 MB one package-smoke graph); tracked `.cursor/`,
`.vscode/tasks.json`, `.claude/launch.json`. Env vars: 152 read but
undocumented; `MORPHEUSWIRE_ALERTS_DEDUPE_TTL_SEC` in `.env.example` vs
`…_DEDUP_TTL_SECONDS` in code; `MORPHEUSWIRE_SERVICE_ROLE` defaults to `web`
in four modules and `worker` in the sidecar. Tests: the `e2e` marker is used
by zero tests; fourteen test files exist only to cover Tier 1.

Related: [[2026-09-03 Cleanup Report]] · [[Execution Plan]] · [[ADR-006 Retire v5 authoring and the prompt library]]
