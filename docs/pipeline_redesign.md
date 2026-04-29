# Morpheus Wire Pipeline Redesign Plan

Status: active reconstruction plan. The first implementation pass is in the
runtime: phases are renumbered to `0-7`, Phase 1/2 are split, REP prose
coordination is wired into Phase 2, Phase 3 graph rehydration is text-first,
position block tokens are emitted into prompts, Morpheus Action tools edit text
documents, and the Supabase migration is present at
`supabase/migrations/20260428000000_pipeline_8_phases.sql`.

This document consolidates the pipeline redesign decisions into one execution
plan. It is intended to be the implementation source for the 8-phase pipeline,
REP-coordinated prose writing, text-first Morpheus Agent actions, Supabase
migration work, test cleanup, and documentation refresh.

## 1. Core Decisions

- [ ] Expand the pipeline from 7 phases (`0-6`) to 8 phases (`0-7`).
- [ ] Split the current narrative phase into:
  - Phase 1: Creative Outline
  - Phase 2: Creative Writer Parallel (REP)
- [ ] Treat the graph as a derived artifact, never as the Morpheus Agent's
  direct mutation target for creative/narrative edits.
- [ ] Make Phase 2 text outputs the creative source of truth:
  - `creative_output/outline_skeleton.md`
  - `creative_output/scenes/scene_NN_draft.md`
  - `creative_output/creative_output.md`
- [ ] Rehydrate the graph by re-running Phase 3 deterministic parsing after
  dirty text documents change.
- [ ] Reuse the existing `MorpheusAgent` two-tier design:
  - QA tier: `intent == "chat"` conversation and explanation path.
  - Action tier: `intent == "execute"` task-plan and tool-execution path.
- [ ] Do not create separate `llm/morpheus_agent_qa.py` or
  `llm/morpheus_agent_action.py` modules.
- [ ] Add deterministic Phase 1 artifacts:
  - Bible artifacts under `{project_dir}/bible/`.
  - Scene Packs under `{project_dir}/scene_packs/`.
- [ ] Add position block tokens during graphing so prompts receive deterministic
  cast, prop, and location composition tokens.
- [ ] Keep architecture workflow requirements: after the implementation lands,
  refresh `docs/Architectural_Report.md` with
  `bash docs/Architecture/run_architecture_reports.sh`.

## 2. New Phase Map

| New Phase | New Name | Old Phase | Old Name | Change |
| --- | --- | --- | --- | --- |
| 0 | Onboard | 0 | Project Scaffold / Verify | Rename only |
| 1 | Creative Outline | 1 first half | Narrative Contracts | Split out |
| 2 | Creative Writer Parallel (REP) | 1 second half | Parallel Prose | Split out and add REP |
| 3 | Graphing | 2 | Graph Construction | Renumber and add position blocks |
| 4 | Reference Image Populate | 3 | Asset Generation | Renumber |
| 5 | Frame Generation | 4 | Frame Composition | Renumber |
| 6 | Video Generation | 5 | Video Generation | Renumber |
| 7 | Video Export | 6 | Final Export | Renumber |

Target phase constants:

```python
PHASE_NAMES = {
    0: "Onboard",
    1: "Creative Outline",
    2: "Creative Writer Parallel (REP)",
    3: "Graphing",
    4: "Reference Image Populate",
    5: "Frame Generation",
    6: "Video Generation",
    7: "Video Export",
}
```

## 3. Target Data Flow

```text
Phase 1 Creative Outline
  outline_skeleton.md
  bible/*.json
  scene_packs/scene_NN/*.json

Phase 2 Creative Writer Parallel (REP)
  scene_NN_draft.md
  creative_output.md
  prose REP decisions and sensitivities

Morpheus Agent QA/Action
  QA tier answers questions about Phase 2 text and derived graph state
  Action tier edits Phase 2 text documents and marks them dirty

Phase 3 Graphing
  cc_parser.parse_cc_output()
  NarrativeGraph rehydrated from text
  writer-authored ///FRAME_CONTRACT blocks populate frame/cast/prop/location state
  deterministic position block token generation
  continuity_validator
  prompt_assembler

Phases 4-7
  references, frame images, video clips, export
```

Key rule: all normal-path LLM interpretation happens before graph construction.
Morpheus Agent Action edits text documents and calls dirty-marking tools. It
does not edit graph JSON directly. The graph rebuild is a deterministic
projection from text. Phase 3 must not ask an LLM to infer frame meaning; legacy
frame enrichment is an opt-in repair escape hatch only.

## 4. Execution Checklist

### 4.1 Baseline Audit

- [ ] Audit all phase constants and branch logic before editing:
  - `run_pipeline.py`
  - `workspace_api.py`
  - `server.py`
  - `web_gateway.py`
  - `workers/supabase_pipeline_worker.py`
  - `apps/morpheus-studio/`
- [ ] Record current failing/passing baseline tests before phase renumbering.
- [ ] Identify all UI labels that assume phases `0-6`.
- [ ] Identify all persistence paths that rewind or invalidate phases.
- [ ] Confirm no Supabase integer column currently constrains phase to `0-6`.

### 4.2 Phase Renumbering

- [ ] Update `run_pipeline.py` phase names to `0-7`.
- [ ] Update `advance_phase()` to allow phase `7`.
- [ ] Update `mark_project_complete()` to reference phase `7`.
- [ ] Update `QUALITY_GATES` for the new split:
  - Phase 1 gate: Creative Outline completeness.
  - Phase 2 gate: REP prose assembly completeness.
  - Shift existing downstream gates by one phase.
- [ ] Rename phase functions:
  - `phase_1_narrative` split into `phase_1_creative_outline` and
    `phase_2_creative_writer_rep`.
  - `phase_2_graph_construction` or graph construction entry point to
    `phase_3_graphing`.
  - `phase_3_assets` to `phase_4_reference_image_populate`.
  - `phase_4_production` to `phase_5_frame_generation`.
  - `phase_5_video` to `phase_6_video_generation`.
  - `phase_6_export` to `phase_7_video_export`.
- [ ] Update all `emit_substage()` calls.
- [ ] Update all `block_phase()` calls.
- [ ] Update `_agent_cache_family()` for new numbering.
- [ ] Update worker routing in `workers/supabase_pipeline_worker.py`.
- [ ] Update `_next_pipeline_target()` and `_phase_blocked()` in `server.py`.
- [ ] Update `phase_completion_state` and related range checks in
  `workspace_api.py`.
- [ ] Update `web_gateway.py` phase references.

### 4.3 Phase 1: Creative Outline

- [ ] Create `phase_1_creative_outline(dry_run, phase_timers)`.
- [ ] Keep the scene mapper pre-pass using `graph/scene_mapper.py`.
- [ ] Keep Creative Coordinator skeleton generation as the Phase 1 authoring
  step.
- [ ] Add deterministic Bible extraction.
- [ ] Add deterministic Scene Pack generation.
- [ ] Add Phase 1 quality gate checks:
  - Skeleton completeness.
  - Bible completeness.
  - Scene Pack completeness.

New module: `graph/bible_builder.py`

- [ ] Read `creative_output/outline_skeleton.md`.
- [ ] Reuse or mirror `graph/cc_parser.py` skeleton parsing patterns.
- [ ] Write:
  - `{project_dir}/bible/bible_cast.json`
  - `{project_dir}/bible/bible_locations.json`
  - `{project_dir}/bible/bible_props.json`
  - `{project_dir}/bible/bible_summary.json`
- [ ] Keep the module deterministic and free of LLM calls.

New module: `graph/scene_pack_builder.py`

- [ ] Read `creative_output/outline_skeleton.md`.
- [ ] Write one directory per scene:
  - `{project_dir}/scene_packs/scene_NN/staging_sequence.json`
  - `{project_dir}/scene_packs/scene_NN/scene_contract.json`
  - `{project_dir}/scene_packs/scene_NN/summary.json`
  - `{project_dir}/scene_packs/scene_NN/dialogue_by_speaker.json`
- [ ] Include `frame_budget`, `time_of_day`, cast present, props present, and
  framing tier metadata in `scene_contract.json`.
- [ ] Keep the module deterministic and free of LLM calls.

### 4.4 Phase 2: Creative Writer Parallel (REP)

- [ ] Create `phase_2_creative_writer_rep(dry_run, phase_timers)`.
- [ ] Move the current parallel prose fan-out out of Phase 1.
- [ ] Add `MORPHEUSWIRE_PROSE_REP_ENABLE`, default enabled.
- [ ] Add `MORPHEUSWIRE_PROSE_REP_MAX_ROUNDS`, default `2`.
- [ ] Keep fallback single-round parallel behavior when REP is disabled.
- [ ] Preserve the final assembly pass that builds `creative_output.md` from
  scene drafts.
- [ ] Require one `///FRAME_CONTRACT` block per parser frame marker so Phase 2
  owns frame-level composition, lighting, directing, cast state, prop state, and
  location state before graph construction.

New module: `graph/prose_rep_coordinator.py`

- [ ] Model the implementation after `graph/rep_coordinator.py`.
- [ ] Add data structures:
  - `ProseDecision`
  - `ProseSensitivity`
  - `StoryCoordinationState`
- [ ] Add deterministic extraction functions:
  - `extract_prose_decision(scene_draft_path, scene_id)`
  - `extract_prose_sensitivity(agent_output)`
- [ ] Add coordination functions:
  - `aggregate_neighbor_sensitivities(...)`
  - `inject_prose_coordination_context(...)`
  - `compute_continuity_drift(...)`
  - `rep_prose_loop(...)`
- [ ] Round 1: fan out all prose workers with no coordination context.
- [ ] Round 2: re-run workers with prev/next decisions, sensitivities, and
  aggregate story state.
- [ ] Round 3 and later: re-run only scenes with detected drift or affected
  neighbors.
- [ ] Converge when continuity drift is at or below threshold.
- [ ] Emit a `rep_coordination_stall` alert if max rounds are exhausted with
  unresolved drift.

New prompt: `agent_prompts/creative_writer_rep.md`

- [ ] Base it on the existing prose worker prompt.
- [ ] Require every visual paragraph to have:
  - a parser frame marker line (`/// cast:... | cam:...`)
  - the visual prose paragraph
  - a `///FRAME_CONTRACT` block for that exact frame.
- [ ] Keep the frame contract graph-ready. It must include `action_summary`,
  `video_optimized_prompt_block`, `visual_flow_element`, `emotional_arc`,
  `composition.*`, `environment.lighting.*`, `directing.*`, and per-visible-cast
  `cast.cast_id.*` fields.
- [ ] Require a parsable `///CONTRACT` block:

```text
///CONTRACT: scene_number=NN
| entry_state: cast_mei=standing_calm, cast_jin=seated_anxious
| exit_state: cast_mei=walking_determined, cast_jin=standing_relieved
| dialogue_count: 4
| frame_count: 8
| props_introduced: prop_letter
| props_resolved:
| plot_threads_opened: mei_discovers_truth
| plot_threads_closed:
| emotional_arc_endpoint: tension_rising
```

- [ ] Require a parsable `///SENSITIVITY` block:

```text
///SENSITIVITY: scene_number=NN
| entry_sensitivity: If prev scene exits with Mei injured, open with limping and a pain beat
| exit_sensitivity: If next scene needs Mei calm, soften closing from angry to resigned
| frame_budget_sensitivity: If 2 more frames are available, expand midpoint dialogue
| dialogue_density_sensitivity: If prev scene is dialogue-heavy, lead with visual establishment
| tone_sensitivity: If the overall arc is darker, cut the humor beat
| pacing_sensitivity: If neighbors are fast-paced, tighten transitions
| parser_contract_sensitivity: If the Phase 2 graph-rule counterwave flags missing posture, add cast.cast_mei.posture with a canonical enum
| enum_vocabulary_sensitivity: If a field uses lounging/pacing/standing_hunched, map it to lying/walking/hunched
| id_consistency_sensitivity: If a draft uses Mei instead of cast_mei inside a frame contract, replace with cast_mei
| frame_contract_completeness_sensitivity: If a contract lacks lighting/directing/cast groups, add those before prose changes
| continuity_confidence: 0.85
| budget_confidence: 0.90
```

- [ ] Explain how Round 2+ workers consume coordination context.
- [ ] Treat parser compatibility as a REP coordination variable: sensitivities
  must say how the worker would repair invalid enums, missing contract fields,
  and non-canonical IDs without relying on Phase 3 LLM enrichment.

Phase 2 graph-rule counterwave:

- [ ] Add deterministic schema signals before graphing.
- [ ] Feed those signals back into the affected REP prose workers as hard
  coordination variables in the same scene chunks as creative neighbor REP;
  do not run schema repair as a separate post-writing agent phase.
- [ ] Keep looping until `creative_output.md` is graph-ready, or fail Phase 2.
- [ ] Default `MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS=7` so each wave can
  keep correcting toward the schema without the old 3-round early cap.
- [ ] Support unbounded resolution runs with
  `MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS=unlimited` or `0`; these have no
  fixed round cap, but stop on convergence or the configured unchanged-issue
  stall guard.
- [ ] Do not advance to Phase 3 with unresolved frame contracts, invalid enums,
  non-canonical IDs, or missing visible-cast contract bundles.
- [ ] Require exactly one primary screenplay speaker turn per `| dlg` parser
  frame. If two speakers talk in sequence, Phase 2 must split them into
  adjacent parser frames with one `///FRAME_CONTRACT` each before graphing.

Prompt update: `agent_prompts/creative_coordinator.md`

- [ ] Reframe Phase 1 as skeleton and outline architecture.
- [ ] Reframe prose writing as the separate Phase 2 REP pipeline step.
- [ ] Keep assembly guidance, but invoke it after Phase 2 scene drafts exist.
- [ ] Remove or rewrite text implying prose workers are permanently isolated.

### 4.5 Phase 3: Graphing and Position Blocks

- [ ] Rename graph construction entry points to Phase 3 naming.
- [ ] Rename internal stages:
  - `2a` parser to `3a`.
  - legacy `2b` frame enricher to optional repair-only `3b`.
  - `2b.5` tagger to `3b.5`.
  - `2c` validators to `3c`.
  - `2d` prompt assembly to `3d`.
- [ ] Force parser rebuild when Phase 3 is dirty because Phase 2 text changed.
- [ ] Clear Phase 3 invalidation after successful parser rebuild.

New module: `graph/position_blocks.py`

- [ ] Add `CastPositionBlock.build_token(cast_node, cast_frame_state)`.
- [ ] Add `PropPositionBlock.build_token(prop_node, prop_frame_state)`.
- [ ] Add `LocationPositionBlock.build_token(location_node, location_frame_state, camera_facing)`.
- [ ] Keep tokens deterministic and stable.

Schema updates in `graph/schema.py`

- [ ] Add `FramingTier` enum:
  - `BEGINNING = "beginning"`
  - `MID = "mid"`
  - `END = "end"`
- [ ] Add `FrameNode.framing_tier: Optional[FramingTier] = None`.
- [ ] Add `CastFrameState.position_block_token: str = ""`.
- [ ] Add `PropFrameState.position_block_token: str = ""`.
- [ ] Add `LocationFrameState.position_block_token: str = ""`.

Graph deterministic projection updates

- [ ] In `graph/frame_enricher.py`, keep LLM enrichment disabled by default and
  preserve it only as an explicit repair escape hatch.
- [ ] Generate position block tokens from writer-provided frame states and store
  them on frame state objects.
- [ ] In `graph/prompt_assembler.py`, include position block tokens in image and
  video prompts.

### 4.6 Phases 4-7

- [ ] Phase 4: rename current assets/reference phase to
  `phase_4_reference_image_populate`.
- [ ] Phase 5: rename current frame image generation to
  `phase_5_frame_generation`.
- [ ] Phase 6: rename current clip generation to
  `phase_6_video_generation`.
- [ ] Phase 7: rename current export to `phase_7_video_export`.
- [ ] Do not introduce functional changes in these phases during the first
  renumbering pass beyond shifted phase numbers and labels.

### 4.7 Morpheus Agent QA/Action

The existing `MorpheusAgent` class remains the single implementation. The
pipeline diagram labels map to tiers:

| Diagram Name | Existing Tier | Intent | Responsibility |
| --- | --- | --- | --- |
| Morpheus_Agent_QA | Conversate tier | `chat` | Answer questions, inspect project, explain issues, gather user decisions |
| Morpheus_Agent_Action | Execute tier | `execute` | Formulate a task plan, edit Phase 2 text, mark dirty, trigger graph rehydration |

`server.py`

- [ ] In `_run_morpheus_chat`, rewrite apply-mode guidance to be
  text-document-first.
- [ ] State that the authoritative sources are:
  - `creative_output/outline_skeleton.md`
  - `creative_output/scenes/scene_NN_draft.md`
  - `creative_output/creative_output.md`
- [ ] Instruct Action tier to:
  - Edit text sections with project tools.
  - Reassemble `creative_output.md`.
  - Mark changed text dirty.
  - Let Phase 3 rehydrate the graph.
- [ ] Explicitly instruct it not to edit graph JSON for creative/narrative
  changes.
- [ ] Keep graph query tools available for inspection and QA.

`llm/morpheus_agent.py`

- [ ] Add `task_steps: list[str] | None = None` to `MorpheusIntent`.
- [ ] Add optional `task_steps` to `INTENT_SCHEMA`.
- [ ] Include task steps in execute prompts when present.
- [ ] In execute prompts, route creative/narrative mutations through text
  document tools and dirty marking.

`llm/project_tools.py`

- [ ] Add `edit_skeleton_section`.
- [ ] Add `edit_scene_draft`.
- [ ] Add `reassemble_creative_output`.
- [ ] Add `mark_text_dirty`.
- [ ] Register the tools in `build_project_tools()`.
- [ ] Add executors in `make_project_tool_executor()`.

Tool contracts:

```text
edit_skeleton_section(section_type, entity_id, new_content)
  Edits a specific section of creative_output/outline_skeleton.md.

edit_scene_draft(scene_number, edit_instructions, target_section=None)
  Applies targeted edits to creative_output/scenes/scene_NN_draft.md.

reassemble_creative_output()
  Rebuilds creative_output/creative_output.md from scene drafts.

mark_text_dirty(rel_path)
  Calls mark_project_file_change(project_dir, rel_path, source="morpheus_action").
```

- [x] Keep Morpheus QA/Action in the existing `llm/morpheus_agent.py` two-tier agent.
- [x] Reorient apply/action mode to edit Phase 2 text outputs instead of graph JSON.
- [x] Remove unused review prompt file; the QA tier uses the live server/agent system prompt.
- [ ] Instruct the agent to inspect Phase 2 text outputs.
- [ ] Check for continuity breaks, missing tags, missing dialogue coverage,
  frame budget violations, and staging gaps.
- [ ] Present actionable findings the user can approve.
- [ ] Make approved fixes through the execute tier and text tools.

### 4.8 Workspace Invalidation

`workspace_api.py`

- [ ] Update phase range caps from `6` to `7`.
- [ ] Update loops over phase IDs from `range(..., 7)` to `range(..., 8)`.
- [ ] Update `mark_project_file_change()` for `creative_output/` changes:

```python
if normalized.startswith("creative_output/"):
    reason = "creative_output_updated"
    mark_pipeline_invalidation(
        project_dir,
        3,
        reason,
        source=source,
        subject_type="file",
        subject_id=normalized,
        clear_approvals=(
            "skeletonApprovedAt",
            "preAssetsApprovedAt",
            "referencesApprovedAt",
            "timelineApprovedAt",
            "videoApprovedAt",
        ),
    )
    rewind_manifest_phases(project_dir, 3, reason, source=source)
    return {"startPhase": 3, "reason": reason}
```

- [ ] Shift downstream invalidations:
  - `graph/` changes invalidate Phase 5+ if frame generation must rebuild.
  - `cast/`, `locations/`, `props/` reference changes invalidate Phase 5+.
  - `frames/` or prompt changes invalidate the appropriate Phase 5+ or Phase
    6+ boundary based on current behavior.
- [ ] Update `phase_completion_state` for phases `0-7`.

`run_pipeline.py`

- [ ] In the renamed Phase 3 graphing function, check dirty phases before graph
  resume:

```python
from workspace_api import dirty_pipeline_phases

dirty = dirty_pipeline_phases(project_dir)
if 3 in dirty:
    rebuild_forced = True
```

- [ ] After a successful parser rebuild, clear Phase 3 invalidation:

```python
from workspace_api import clear_pipeline_invalidations

clear_pipeline_invalidations(project_dir, 3)
```

### 4.9 Frontend

`apps/morpheus-studio/`

- [ ] Update phase labels and progress indicators to the 8-phase map.
- [ ] Update timeline/progress components to handle phase `7`.
- [ ] Keep Agent Chat mode pills as `suggest`, `apply`, and `regenerate` unless
  product design requests a visible review mode.
- [ ] Update helper text so `apply` indicates text document edits and graph
  rehydration for creative changes.
- [ ] Update any Staging Block Map or frame inspection UI to show position block
  tokens when available.

### 4.10 Supabase Migration

New migration target:

`supabase/migrations/20260428000000_pipeline_8_phases.sql`

Expected schema findings:

- [ ] `screenwire_pipeline_jobs.target_phase` and `active_phase` are integers
  and do not need a phase-range constraint change if still unconstrained.
- [ ] `screenwire_pipeline_events.phase` is text and does not need a phase-range
  constraint change if still unconstrained.
- [ ] `screenwire_usage_jobs.phase` is text and does not need a phase-range
  constraint change if still unconstrained.
- [ ] `claim_screenwire_pipeline_job` should not need phase-specific changes
  unless current code has gained phase-specific filtering.
- [ ] Approval columns can mostly remain as-is, but Phase 1 now has a richer
  outline artifact set that may need a dedicated approval timestamp.

Migration SQL draft:

```sql
-- Migration: Pipeline 8-phase reconstruction
--
-- Expands runtime behavior from phases 0-6 to 0-7 in application code.
-- Adds a Creative Outline approval timestamp and REP coordination alert kind.
-- Existing phase columns are intentionally left unchanged if unconstrained.

ALTER TABLE public.user_projects
    ADD COLUMN IF NOT EXISTS creative_outline_approved_at timestamptz;

COMMENT ON COLUMN public.user_projects.creative_outline_approved_at IS
    'Set when the user approves the Phase 1 Creative Outline artifacts before Phase 2 REP prose writing.';

DO $$
DECLARE
    existing_check text;
BEGIN
    SELECT conname INTO existing_check
    FROM pg_constraint
    WHERE conrelid = 'public.screenwire_usage_alerts'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) ILIKE '%alert_kind%in%';

    IF existing_check IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.screenwire_usage_alerts DROP CONSTRAINT %I', existing_check);
    END IF;
END$$;

ALTER TABLE public.screenwire_usage_alerts
    ADD CONSTRAINT screenwire_usage_alerts_alert_kind_check
    CHECK (alert_kind IN (
        'quota_warning',
        'quota_exceeded',
        'cost_spike',
        'failed_jobs_spike',
        'continuity_halt',
        'continuity_score_below_threshold',
        'preflight_estimate',
        'pipeline_stall',
        'checkpoint_timeout',
        'review_gate_stalled',
        'rep_coordination_stall'
    ));

CREATE INDEX IF NOT EXISTS user_projects_creative_outline_gate_idx
    ON public.user_projects (owner_user_id, updated_at DESC)
    WHERE creative_outline_approved_at IS NULL
      AND current_gate = 'creative_outline';

COMMENT ON COLUMN public.user_projects.current_gate IS
    'The active approval gate (creative_outline, skeleton, pre_assets, references, timeline, video) or NULL while the pipeline is running.';
```

Optional data cleanup for in-progress projects:

```sql
UPDATE public.user_projects
SET manifest_summary = '{}'::jsonb
WHERE status NOT IN ('complete', 'archived');
```

Run this cleanup only as an operator-approved transition step. It is not
required for the code migration because manifests are re-derived during pipeline
runs.

### 4.11 Test Plan

Update existing phase-number tests:

- [ ] `tests/test_server_pipeline_jobs.py`
- [ ] `tests/test_workspace_api.py`
- [ ] `tests/test_alignment_contracts.py`
- [ ] `tests/test_status_derivation_parity.py`
- [ ] `tests/test_pipeline_resume.py`
- [ ] `tests/test_phase_2_resume.py` rename or supersede with
  `tests/test_phase_3_resume.py`.
- [ ] `tests/test_web_gateway_resilience.py`
- [ ] `tests/test_corrective_fixes.py`
- [ ] `tests/live_smoke_graph.py`
- [ ] `tests/test_pipeline_smoke_e2e.py`
- [ ] `tests/test_supabase_persistence.py`
- [ ] `tests/test_worker_service.py`
- [ ] `tests/harness/project_factory.py`
- [ ] `tests/test_server_stage_context.py`
- [ ] `tests/test_project_tools.py`

Add new tests:

- [ ] `tests/test_bible_builder.py`
  - Bible extraction from representative skeleton text.
  - Cast, location, prop, and summary artifact writes.
- [ ] `tests/test_scene_pack_builder.py`
  - Scene Pack generation from representative skeleton text.
  - Frame budget, cast, prop, staging, and dialogue extraction.
- [ ] `tests/test_prose_rep_coordinator.py`
  - `ProseDecision` extraction.
  - `ProseSensitivity` extraction.
  - Story state aggregation.
  - Continuity drift computation.
  - REP loop fallback and convergence behavior.
- [ ] `tests/test_position_blocks.py`
  - Cast position token generation.
  - Prop position token generation.
  - Location position token generation.
- [ ] Quality gate tests for Phase 1 and Phase 2.

Suggested verification sequence:

```bash
pytest tests/test_bible_builder.py
pytest tests/test_scene_pack_builder.py
pytest tests/test_prose_rep_coordinator.py
pytest tests/test_position_blocks.py
pytest tests/test_workspace_api.py
pytest tests/test_pipeline_resume.py
pytest
```

### 4.12 Documentation

- [ ] Update `AGENT_READ_HERE_FIRST/README.md` after implementation to make the
  8-phase model the active pipeline.
- [ ] Update `AGENT_READ_HERE_FIRST/REMEMBER.md` with an architectural decision
  entry for:
  - 8-phase reconstruction.
  - REP prose coordination.
  - Text-first Morpheus Agent Action.
  - Graph rehydration from dirty Phase 2 text.
- [ ] Update `docs/Architecture/00_architecture_summary.md`.
- [ ] Update `docs/Architecture/README.md` only if architecture workflow rules
  change.
- [ ] Update `build_specs/cc_first_deterministic_spec.md`.
- [ ] Add `build_specs/rep_prose_coordination_spec.md`.
- [ ] Refresh `docs/Architectural_Report.md` after substantial code/doc
  implementation with:

```bash
bash docs/Architecture/run_architecture_reports.sh
```

## 5. Cleanup Needed

- [ ] Remove stale references that call the current graphing phase "Phase 2"
  after renumbering.
- [ ] Remove stale references that call asset/reference population "Phase 3"
  after renumbering.
- [ ] Update comments, log messages, event labels, and substage names that embed
  old phase numbers.
- [ ] Rename or replace tests whose filenames encode old phase numbers.
- [ ] Retire prompt text that says parallel prose workers never see neighbor
  output once REP is implemented.
- [ ] Deprioritize direct graph mutation tools in creative/narrative Action-tier
  prompts. Keep graph query tools for inspection.
- [ ] Audit all approval-gate names for product copy consistency:
  - `creative_outline`
  - `skeleton`
  - `pre_assets`
  - `references`
  - `timeline`
  - `video`
- [ ] Audit all phase-specific environment variables and queue payload fields
  for assumptions that final phase is `6`.
- [ ] Audit Supabase RLS, RPCs, and workers for phase-specific literals.
- [ ] Audit generated docs after implementation and refresh architecture reports.
- [ ] Leave existing completed/archived project manifests untouched unless an
  operator explicitly approves transition cleanup.

## 6. Implementation Order

1. [ ] Phase renumbering and no-op function renames.
2. [ ] Workspace invalidation and graph rehydration boundary updates.
3. [ ] Phase 1 split with Bible and Scene Pack deterministic builders.
4. [ ] Phase 2 REP prose coordinator and prompt contract.
5. [ ] Morpheus Agent text-first Action tools and task-step planning.
6. [ ] Phase 3 position blocks and prompt assembly integration.
7. [ ] Frontend phase labels and Agent Chat helper text.
8. [ ] Supabase migration and optional operator cleanup script.
9. [ ] Test suite updates and new deterministic module tests.
10. [ ] Documentation updates and architecture report refresh.

## 7. Rollout Notes

- [ ] Keep `MORPHEUSWIRE_PROSE_REP_ENABLE=0` as a rollback switch for prose REP.
- [ ] Keep old single-round prose fan-out available until REP tests and live
  smoke runs pass.
- [ ] Introduce Phase 1/2 split before removing any old Phase 1 code paths.
- [ ] Do not ship direct graph mutation from Morpheus Agent Action as the default
  creative-edit path.
- [ ] Validate one in-progress project transition in a non-production
  environment before applying optional manifest cleanup.
- [ ] For production, deploy DB migration before application code that references
  `creative_outline_approved_at` or `rep_coordination_stall`.

## 8. Done Criteria

- [ ] Pipeline runs through phases `0-7` locally or in the deployment-parity
  harness.
- [ ] Phase 1 produces skeleton, Bible, and Scene Packs.
- [ ] Phase 2 produces scene drafts and assembled `creative_output.md` through
  REP or the fallback path.
- [ ] Morpheus Action edits Phase 2 text documents and invalidates Phase 3+.
- [ ] Phase 3 rehydrates the graph from dirty text without direct graph edits.
- [ ] Position block tokens appear in graph frame state and prompt output.
- [ ] Frontend shows the 8-phase model.
- [ ] Supabase migration applies cleanly.
- [ ] New and updated tests pass.
- [ ] `AGENT_READ_HERE_FIRST/README.md`, `REMEMBER.md`, build specs, and
  architecture reports are current.
