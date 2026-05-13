# Phase 4 Coordinator Inventory

Date: 2026-05-13

Scope: Redesign checklist 4.1 and 4.2. This records every public function/class in `graph/rep_coordinator.py` and `graph/prose_rep_coordinator.py`, plus live callers, inputs, and outputs before the merge into `graph/coordinator.py`.

## Hot-Path Summary

`graph/rep_coordinator.py` is not on the current hot path. Repository-wide search found no external imports or calls to its public classes/functions. It appears to be the older frame-enrichment REP helper surface.

`graph/prose_rep_coordinator.py` is on the hot path through `run_pipeline.py` Phase 2 integrated creative/schema REP. `run_pipeline.py` imports five symbols:

- `build_story_coordination_state`
- `compute_continuity_drift`
- `extract_prose_decision`
- `extract_prose_sensitivity`
- `inject_prose_coordination_context`

The exported `rep_prose_loop` and `aggregate_neighbor_sensitivities` functions have no external callers. `aggregate_neighbor_sensitivities` is still used internally by `inject_prose_coordination_context`.

## Public Surface Map

| Concept | `rep_coordinator.py` | `prose_rep_coordinator.py` | Merge note |
|---|---|---|---|
| Decision record | None | `ProseDecision` | Keep prose decision semantics; target Beat/Frame naming in the merge design. |
| Sensitivity record | `CastSensitivity`, `LightingSensitivity`, `FrameSensitivity` | `ProseSensitivity` | Frame REP records are unused. Prose sensitivity is active and parsed from `///SENSITIVITY`. |
| Coordination state | `SceneCoordinationState` | `StoryCoordinationState` | Keep active story-level state. Rename away from scene terminology when swapping call sites. |
| Extract decision | None | `extract_prose_decision(...)` | Active. Reads scene draft file and returns parsed prose decision. |
| Extract sensitivity | `extract_sensitivity(...)` | `extract_prose_sensitivity(...)` | Frame variant unused. Prose variant active. |
| Aggregate neighbor variables | `aggregate_neighbor_sensitivities(...)` | `aggregate_neighbor_sensitivities(...)` | Same name, incompatible signatures. Merged module should avoid this collision. |
| Inject context | `inject_coordination_context(...)` | `inject_prose_coordination_context(...)` | Frame variant unused. Prose variant active and emits prompt-prefix text. |
| Drift metric | `compute_drift(...)` | `compute_continuity_drift(...)` | Frame variant unused. Prose variant active but only logs drift. |
| Round loop | None | `rep_prose_loop(...)` | Exported but unused by the hot path. `run_pipeline.py` owns the active loop. |

## `graph/rep_coordinator.py`

| Public symbol | Inputs | Output | Live callers |
|---|---|---|---|
| `CastSensitivity` | Dataclass fields: `cast_id`, `screen_position`, `facing_direction`, `looking_at`, `position_confidence`, `would_shift_if` | Cast-level frame sensitivity record | None |
| `LightingSensitivity` | Dataclass fields: `direction`, `quality`, `note` | Lighting sensitivity record | None |
| `FrameSensitivity` | Dataclass fields: `frame_id`, `scene_id`, `cast_sensitivities`, `lighting_sensitivity`, `emotional_arc`, `emotional_arc_reasoning` | Frame-level sensitivity record | None |
| `SceneCoordinationState` | Dataclass fields: `scene_id`, `position_history`, `emotional_trajectory`, `lighting_chain`, `round_number`, `results_by_frame`, `sensitivities_by_frame` | Scene-level coordination state | None |
| `extract_sensitivity(result)` | Enrichment result dict with `frame_id`, `beat_id`/`scene_id`, `emotional_arc`, `environment.lighting`, `cast_states`, and optional `sensitivity` | `FrameSensitivity` | None |
| `aggregate_neighbor_sensitivities(frame_id, scene_state, neighbor_sensitivities)` | Frame id, optional `SceneCoordinationState`, list of `FrameSensitivity` | Dict containing neighbor position hints, weighted indices, scene position trend, emotional trajectory, lighting chain | None |
| `inject_coordination_context(input_dict, scene_state, prev_result=None, next_result=None, neighbor_sensitivities=None, round_number=1)` | Frame input dict plus optional scene state, prior/next decisions, neighbor sensitivities, round number | Deep-copied input dict with `coordination_context` | None |
| `compute_drift(prev_results, curr_results)` | Prior/current frame result dicts keyed by frame id | Integer count of cast screen-position changes | None |

Internal helpers `_input_by_frame`, `_scene_frame_order`, `_neighbor_ids`, `_update_scene_state`, and `_changed_or_neighbor_changed` are also unused externally. `_update_scene_state` is not called inside the file.

## `graph/prose_rep_coordinator.py`

| Public symbol | Inputs | Output | Live callers |
|---|---|---|---|
| `ProseDecision` | Dataclass fields: `scene_id`, `scene_number`, `entry_state`, `exit_state`, `dialogue_count`, `frame_count`, props/thread lists, `emotional_arc_endpoint`, `draft_path` | Parsed prose decision record | Returned by `extract_prose_decision`; stored in `run_pipeline.py` `decisions` map |
| `ProseSensitivity` | Dataclass fields from `///SENSITIVITY`, plus `continuity_confidence`, `budget_confidence` | Parsed prose sensitivity record | Returned by `extract_prose_sensitivity`; stored in `run_pipeline.py` `sensitivities` map |
| `StoryCoordinationState` | Dataclass fields derived from all current `ProseDecision` values | Story-level coordination variables | Returned by `build_story_coordination_state`; passed to `inject_prose_coordination_context` |
| `extract_prose_decision(scene_draft_path, scene_id=None)` | Path to `creative_output/scenes/scene_XX_draft.md`; optional scene id | `ProseDecision` parsed from `///CONTRACT`, with fallback counts for `///DLG` and frame tags | `run_pipeline.py` after each prose batch |
| `extract_prose_sensitivity(agent_output, scene_id=None, scene_number=0)` | Draft/worker text; optional scene id and number | `ProseSensitivity` parsed from `///SENSITIVITY` | `run_pipeline.py` after each prose batch |
| `build_story_coordination_state(decisions, frame_budget=None, round_number=0)` | Dict of scene number to `ProseDecision`, optional frame budget and round | `StoryCoordinationState` containing entry/exit chains, frame counts, budget remaining, emotional trajectory, dialogue density, open/resolved threads | `run_pipeline.py` once per integrated REP round |
| `aggregate_neighbor_sensitivities(scene_id, story_state, neighbor_decisions, neighbor_sensitivities)` | Scene id, story state, `{"prev","next"}` decision map, `{"prev","next"}` sensitivity map | Dict used as a compact context payload | Internal only, called by `inject_prose_coordination_context` |
| `inject_prose_coordination_context(prose_prefix, story_state, prev_decision, next_decision, prev_sensitivity, next_sensitivity, round_number)` | Existing prefix text, current story state, adjacent scene decisions/sensitivities, round number | Prompt-prefix string with `REP COORDINATION CONTEXT` block | `run_pipeline.py` when `schema_round > 1`; output passes through `_run_prose_batch` to `_spawn_prose_worker` |
| `compute_continuity_drift(prev_round_decisions, curr_decisions)` | Prior/current decision maps keyed by scene number | Integer count of adjacent exit/entry mismatches | `run_pipeline.py` when `schema_round > 1`; used for logging |
| `rep_prose_loop(scene_numbers, skeleton_path, prompt_file, worker_runner=None, max_rounds=2, max_concurrent=10, convergence_threshold=0, frame_budget=None)` | Scene numbers, skeleton path, prompt file path, required worker runner hook, round/concurrency settings | List of worker results ordered by scene | No external callers; duplicates loop ownership already implemented in `run_pipeline.py` |

## Active Caller Flow

`run_pipeline.py` Phase 2 integrated REP owns the active orchestration loop:

1. Imports five prose coordinator helpers inside the Phase 2 function.
2. Calls `build_story_coordination_state(decisions, frame_budget, round_number)` at the top of each schema REP round.
3. For rounds after the first, calls `inject_prose_coordination_context(...)` per pending scene and passes the returned text through `context_by_scene`.
4. `_run_prose_batch(...)` forwards that context into `_spawn_prose_worker(...)`, which appends it to the prose prompt prefix.
5. After workers finish, calls `extract_prose_decision(...)` and `extract_prose_sensitivity(...)` for each pending draft.
6. For rounds after the first, calls `compute_continuity_drift(...)` and logs the result.

## Design Constraints For 4.3

- The merge target should preserve the active Phase 2 prose behavior and avoid reviving unused frame-enrichment REP paths.
- The new module should avoid duplicate names with incompatible signatures, especially `aggregate_neighbor_sensitivities`.
- The active data contract still uses `scene_*` identifiers because Phase 2 prose files and the writer contract are scene-shaped. The merge design should isolate that compatibility at the coordinator boundary rather than spreading it further into graph code.
- `rep_prose_loop` is not part of the hot path. Unless a hidden caller appears, the merged module should not carry the duplicate loop wrapper forward.

## Merge Design For 4.3

`graph/coordinator.py` is the single replacement module. It owns the active Phase 2 prose coordination data structures and deterministic helpers:

- `ProseDecision`
- `ProseSensitivity`
- `StoryCoordinationState`
- `extract_prose_decision`
- `extract_prose_sensitivity`
- `build_story_coordination_state`
- `inject_prose_coordination_context`
- `compute_continuity_drift`

The frame-enrichment REP surface from `graph/rep_coordinator.py` is not carried forward because it has no live callers. The exported but unused `rep_prose_loop` wrapper is not carried forward because `run_pipeline.py` owns the active worker loop and already supplies the extra schema/counterwave/guiding-agent context that the wrapper does not model.

The coordinator intentionally contains the remaining `scene_*` Phase 2 prose identifiers at one boundary. Downstream graph construction still converts prose output into the canonical Beat/Frame graph shape.
