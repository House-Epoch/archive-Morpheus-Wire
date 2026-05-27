# Legacy Names Mapping

Audit trail for the 2026-05 cleanup pass. Records the old → new names plus
the reason and (where known) the commit/PR that flipped each.

This file is reference material. Code should use the canonical (right-hand)
names; the legacy left-hand names only exist for env-var backwards
compatibility (`core.env_compat`) and historical Supabase migrations.

## Env vars (`SCREENWIRE_*` → `MORPHEUSWIRE_*`)

| Old | New | Reason | Date Removed |
|---|---|---|---|
| `SCREENWIRE_APP_ROOT` | `MORPHEUSWIRE_APP_ROOT` | Naming standardization (Phase C.1) | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_PROJECTS_ROOT` | `MORPHEUSWIRE_PROJECTS_ROOT` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_LOG_DIR` | `MORPHEUSWIRE_LOG_DIR` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_EXECUTION_MODE` | `MORPHEUSWIRE_EXECUTION_MODE` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_LIVE` | `MORPHEUSWIRE_LIVE` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_SKIP_SERVER_BOOT` | `MORPHEUSWIRE_SKIP_SERVER_BOOT` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_VIDEO_CONCURRENCY` | `MORPHEUSWIRE_VIDEO_CONCURRENCY` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_VIDEO_REFINE_CONCURRENCY` | `MORPHEUSWIRE_VIDEO_REFINE_CONCURRENCY` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_VIDEO_RETRIES` | `MORPHEUSWIRE_VIDEO_RETRIES` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_OWNER_USER_ID` | `MORPHEUSWIRE_OWNER_USER_ID` | Same | dev: 2026-05-26 / prod: pending |
| `SCREENWIRE_LOCAL_DEV` | `MORPHEUSWIRE_LOCAL_DEV` | Same | dev: 2026-05-26 / prod: pending |
| (107 total — see `core/env_compat.py::LEGACY_TO_CANONICAL`) | | | |

**Dual-write exception (`SCREENWIRE_CURRENT_*`):** correlation/context env vars
that cross subprocess boundaries (`_PROJECT_ID`, `_RUN_ID`, `_USER_ID`,
`_TEAM_ID`, `_PHASE`, `_CORRELATION_ID`) are dual-written for the C.1
transition window so child processes on either version can read what they
expect. Dropped once every spawned process is on the new code.

## Supabase tables

| Old | New | Reason | Date Removed |
|---|---|---|---|
| `screenwire_pipeline_jobs` | `morpheuswire_pipeline_jobs` | Naming standardization (Phase C.1 step 4) | pending |
| `screenwire_project_assets` | `morpheuswire_project_assets` | Same | pending |
| `screenwire_pipeline_events` | `morpheuswire_pipeline_events` | Same | pending |
| `screenwire_project_graph_snapshots` | `morpheuswire_project_graph_snapshots` | Same | pending |
| `screenwire_*` (full prefix sweep) | `morpheuswire_*` | Done via ALTER TABLE during a Supabase maintenance window | pending |

Migration script for the cutover: see `docs/CLEANUP_PLAN.md` §C.1 SQL block.

## Frontend identifiers

| Old | New | Reason | Date Removed |
|---|---|---|---|
| `team-console` (UI route) | `adminconsole` | Naming standardization (Phase C.2) | 2026-05-26 |
| `team_console_*` (Python) | `adminconsole_*` | Same | partially — see `web/team_console_api.py` C.2 follow-up |
| `TeamConsoleWorkspace` (React) | `AdminConsoleWorkspace` | Same | 2026-05-26 (PR #122) |
| `teamConsoleApi.ts` | `adminconsoleApi.ts` | Same | 2026-05-26 |
| `*_team_console_crud_policies` (Supabase RLS) | `*_adminconsole_crud_policies` | Same | pending (with Supabase rename) |

## Module retirements (Phase B.2 + Phase D)

| Old module / file | Replacement | Date Removed |
|---|---|---|
| `pipeline/legacy_runner.py` (4,121 lines) | `pipeline/orchestrator.py` + `pipeline/runtime/*` + `pipeline/phases/*` | 2026-05-26 (B.2 slice 21) |
| `run_pipeline.py` (root) | `pipeline/orchestrator.py` | pre-B.2 (deleted in earlier cleanup) |
| `supabase_persistence.py` | `persistence/assets/core.py` + `persistence/runtime.py` | pre-B.2 |
| `pipeline/graph/frame_enricher.py` | `pipeline/graph/phase2_node_rep.py` | pre-B.2 |
| `pipeline/graph/coordinator.py` | retired (Phase 2 node-REP owns this now) | pre-B.2 |
| `pipeline/graph/guiding_agents.py` | retired | pre-B.2 |
| `pipeline/graph/entity_enricher.py` | retired | pre-B.2 |
| `pipeline/graph/qa_agent.py` | retired | pre-B.2 |
| `pipeline/graph/prose_schema_counterwave.py` | retired | pre-B.2 |
| `pipeline/graph/schema_keeper_sensitivities.py` | retired | pre-B.2 |
| `pipeline/phase2_contract_healer.py` | retired (Stage 2 node-REP) | pre-B.2 |
| `pipeline/phase2_graph_healer.py` | retired | pre-B.2 |
| `pipeline/phase2_schema_auto_coerce.py` | retired | pre-B.2 |
| `pipeline/phase2_round_snapshot.py` | retired | pre-B.2 |
| `pipeline/schema_rep_rounds.py` | retired | pre-B.2 |
| `pipeline/ripple_protocol/` (whole package) | retired | pre-B.2 |
| `agent_prompts/creative_writer_rep.md` | retired (Stage 2 node-REP) | pre-B.2 |
| `agent_prompts/creative_coordinator.md` | retired (Hermetic Manifest agent is the live Phase 1 path) | 2026-05-26 (Phase D) |
| `docs/morpheus_redesign.md` | folded into `MORPHEUS_REDESIGN_CHECKLIST.md` | pre-B.2 |

## Retired in-code identifiers

| Old name | New name / Status |
|---|---|
| `CastBible` (Python class) | retired — was a Phase 2 prose-REP artifact |
| `SceneNode` | replaced by `BeatNode` in `pipeline/graph/schema.py` |
| `DialogueNode` | folded into `FrameNode.dialogue` field |
| `prose_rep` (writer family) | retired — single-manifest path is the only Stage 1 |
| "old monolith" (informal in comments) | refers to the pre-B.2 `pipeline/legacy_runner.py` |

## What's intentionally kept

Some legacy-looking strings are **deliberate** external coupling, not
cleanup targets. From `docs/CLEANUP_AUDIT_2026-05-26.md` §10a:

- `~/.morpheuse-local-data` data-dir paths — would orphan existing dev
  project trees if renamed without a migration helper.
- `/home/ubuntu/repos/morpheuse-wire` — literal Devin VM clone path.
- `supabase/config.toml` `project_id = "morpheuse-wire"` — Supabase project
  id stays as-is; only schema identifiers get renamed.
- HTTP `User-Agent: morpheuse-wire-tooling/1.0` typo was fixed under C.3.
