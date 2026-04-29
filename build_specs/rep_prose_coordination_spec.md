# REP Prose Coordination Specification

Status: active implementation.

This spec documents Phase 2, `Creative Writer Parallel (REP)`. The graph is not
the coordination surface. The authoritative creative inputs are text documents:

- `creative_output/outline_skeleton.md`
- `creative_output/scenes/scene_NN_draft.md`
- `creative_output/creative_output.md`

Runtime model: Phase 2 prose workers are pinned to
`grok-4-1-fast-reasoning`. Phase 1 outline generation remains on the Stage 1
Grok 4.2 reasoning model (`grok-4.20-reasoning`).

## LLM Boundary

All normal-path LLM interpretation happens before graph construction. Phase 2
writers do not merely write prose; they author graph-ready frame contracts.
Phase 2 also runs the graph-rule counterwave inside the same scene chunks as
creative REP: deterministic schema signals are fed back into the affected REP
writer chunks until the assembled text is parsable. Phase 3 only rehydrates
from that resolved text and must not call an LLM to infer composition,
lighting, directing, cast frame state, prop state, or location state. The
legacy frame enricher is disabled by default and remains only as an explicit
repair escape hatch via `MORPHEUSWIRE_FRAME_ENRICHER_ENABLE=1`.

## Phase 2 Contract

Scene writers are neighbors in a linear chain. Round 1 writes each scene from
the skeleton and scene pack. Round 2+ injects adjacent scene decisions,
sensitivities, and story-wide budget/tone variables before rewriting affected
drafts.

Every visual frame in a scene draft must use this order:

```text
/// cast:cast_id | cam:north | looking_at:cast_id=target | facing_towards:cast_id=toward_camera | eye_direction:cast_id=forward
Visual prose paragraph.

///FRAME_CONTRACT: scene_id=scene_NN | local_frame=1
| action_summary: concise visible action
| video_optimized_prompt_block: dense image/video prompt source
| visual_flow_element: establishment|motion|dialogue|reaction|action|weight
| emotional_arc: rising|falling|static|peak|release
| composition.shot: medium
| composition.angle: eye_level
| composition.movement: static
| composition.focus: character
| environment.lighting.direction: ambient
| environment.lighting.quality: soft
| directing.dramatic_purpose: establish
| directing.beat_turn: what changes by the end of the frame
| directing.pov_owner: audience
| cast.cast_id.screen_position: frame_center
| cast.cast_id.looking_at: target
| cast.cast_id.facing_direction: toward_camera
| cast.cast_id.eye_direction: forward
| cast.cast_id.emotion: concise emotional state
```

Each scene draft must end with:

```text
///CONTRACT: scene_number=NN
| entry_state: cast_id=state, cast_id=state
| exit_state: cast_id=state, cast_id=state
| dialogue_count: N
| frame_count: N
| props_introduced: prop_id
| props_resolved:
| plot_threads_opened: thread_id
| plot_threads_closed:
| emotional_arc_endpoint: description

///SENSITIVITY: scene_number=NN
| entry_sensitivity: how draft changes if previous scene exit changes
| exit_sensitivity: how draft changes if next scene entry changes
| frame_budget_sensitivity: how draft changes if frame budget shifts
| dialogue_density_sensitivity: how draft changes if neighbor dialogue density shifts
| tone_sensitivity: how draft changes if global tone shifts
| pacing_sensitivity: how draft changes if neighbor pacing shifts
| parser_contract_sensitivity: how exact ///FRAME_CONTRACT fields would change if the Phase 2 graph-rule counterwave reports a missing field
| enum_vocabulary_sensitivity: how invalid controlled values would be mapped to canonical parser enums
| id_consistency_sensitivity: how aliases would be replaced with canonical cast_/prop_/loc_ IDs
| frame_contract_completeness_sensitivity: which required contract group would be added first if incomplete
| continuity_confidence: 0.0-1.0
| budget_confidence: 0.0-1.0
```

The sensitivity block follows REP's domain-template pattern: workers share not
only the scene draft decision but how the draft should change when coordination
variables shift. For this pipeline, parser compatibility is a coordination
variable. Sensitivities must therefore be counterfactual repair instructions,
not loose rationale. Example: `If posture "lounging" is flagged, I would set
cast.cast_lyra.posture to lying and keep the lounging nuance in action_summary`.

Controlled parser fields must use one canonical token. For posture, the allowed
tokens are `standing`, `sitting`, `crouching`, `kneeling`, `lying`, `walking`,
`running`, `leaning`, and `hunched`; workers must map free-form terms such as
`lounging`, `pacing`, `standing_hunched`, or `standing|walking` before writing.

Dialogue parser frames are one-primary-turn units. A `| dlg` frame may contain
one screenplay speaker turn only. If two speakers talk in sequence, the writer
must split them into adjacent `| dlg` parser frames, each with its own visual
paragraph and `///FRAME_CONTRACT`, so every dialogue node owns a distinct
primary visual frame.

## Phase 2 Graph-Rule Counterwave

`graph/prose_schema_counterwave.py` turns the graph schema's known needs into
REP repair signals before Phase 3 starts. It checks that every parser frame has
one `///FRAME_CONTRACT`, that controlled values use canonical tokens, that
visible cast members have full `cast.cast_id.*` bundles, that primary dialogue
frames contain only one speaker turn, and that contract IDs match the skeleton.
A failed signal re-runs only the affected scene writers with schema context in
the same REP chunk. Phase 2 advances only when the assembled text has no hard
counterwave issues.

`MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS` defaults to `7`; each wave feeds the
graph-rule counterwave signals back into the affected scene writers so
successive rounds correct toward the schema until the assembled text is
graph-ready or the cap is hit. `MORPHEUSWIRE_PROSE_SCHEMA_REP_MAX_ROUNDS=unlimited`
(or `0`) removes the fixed round cap entirely. In unbounded mode Phase 2 keeps
rerunning affected scene writers until the assembled text is clean, unless the
issue set is unchanged for `MORPHEUSWIRE_PROSE_SCHEMA_REP_NO_PROGRESS_LIMIT`
rounds.

## Implementation

`graph/prose_rep_coordinator.py` owns:

- `ProseDecision`
- `ProseSensitivity`
- `StoryCoordinationState`
- `extract_prose_decision`
- `extract_prose_sensitivity`
- `build_story_coordination_state`
- `aggregate_neighbor_sensitivities`
- `inject_prose_coordination_context`
- `compute_continuity_drift`
- `rep_prose_loop`

The loop is intentionally runner-agnostic. `run_pipeline.phase_2_creative_writer_rep`
passes a worker callback that launches the actual scene writer. This keeps REP
coordination testable without invoking the agent runtime.

## Morpheus Action Rule

Morpheus Agent Action never mutates graph JSON for story changes. It edits the
Phase 2 text outputs, reassembles `creative_output.md`, and calls
`mark_project_file_change(..., source="morpheus_action")`. That invalidates
Phase 3+ so `cc_parser.parse_cc_output()` rehydrates the graph from text.
