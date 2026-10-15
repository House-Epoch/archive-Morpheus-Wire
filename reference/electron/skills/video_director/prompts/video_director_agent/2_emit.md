# video_director_agent — exact output contract

Prompt release: `ms.directors/1.0.0`. Generated from the shared schema, authored field guidance and the checked reference example. Do not hand-edit this leaf.

## Return one decision

Return one JSON object, with no Markdown fences, commentary, additional keys, trailing commas or placeholders. Use `schema_version: "1.0.0"`, `agent_role: "video_director"` and the supplied context-manifest ID as `context_id`. A ready result is exactly one `VideoDirection`. The field contract and reference example below are authoritative for shape; example story content is illustrative only.

For `ready`, `missing_ids` and `errors` are empty arrays. For any non-ready status, `result` is null. Do not provide a partial clip direction beside an error. Both envelope and result `decision_summary` are required on a ready answer; use the same concise review summary in both.

## Interpret each field precisely

Copy `decision_id` from CALL; `clip_id`, ordered `chr_ids` and `look_snapshot_id` from TARGET_CLIP; and `revision` and `context_manifest_id` from the pinned context. Use unused supplied binding IDs. Do not allocate identities or invent an endpoint, board or previous observation.

Copy every `base_design` field verbatim when it is absent from `allowed_changes`. Preserve locks and required start/progression/end facts even when editing a descriptive field. Copy `dialogue_timing` verbatim from the authored baseline. A needed timing change requires a new authored intent. `preserve` and `change` are bounded explanations, never a bypass around these rules.

`selected_frame_ids` is nonempty, unique and in the supplied candidate order. Under `exact` selection it equals `base_design.selected_frame_ids`. Under `subset_allowed` with selection-editing permission it can be a subsequence of those candidates that retains all `required_frame_ids` and the opening frame when specified. No future/unselected frame can be appended. These logical frame IDs must resolve to accepted image artifacts in the supplied mapping.

`previous_clip_artifact_id` and `previous_observation_id` come from CONTINUITY. They are both null when no previous clip exists, or both populated with the exact supplied pair. A predecessor used only to understand continuity need not be a provider input. Add it to `references` only when that operation actually consumes it. Missing necessary predecessor evidence is not the same as having no predecessor.

`operation` selects one exact allowed operation option. `references` is nonempty and supplies actual media bindings in the selected route's input order. Match each reference role to supported controls. A single opening image can be the entire list. No cast, place, prop or closing-anchor binding is required universally. A whole frame/clip/board can use `variant_id: null`. Every non-null variant must own its asset.

For image-to-video, bind an accepted selected opening image with role `opening_anchor`. For verified temporal anchors, use the roles and count the route actually supports; `closing_anchor` is not automatically required for other routes. For extension/editing, bind the required actual video source through the allowed mapping. For a storyboard, bind an existing eligible clean board and preserve its cell mapping. For montage, bind the sources required by the supplied deterministic assembly plan; do not invent an untyped per-shot timeline inside a text field.

`target_duration_ms` is a positive integer within the chosen capability and authored limits. It is generation/operation duration, not a misleading substitute for delivered duration. All `dialogue_timing` values are relative to this clip's generated timeline: `0 <= start_ms < end_ms <= target_duration_ms`. Preserve ordered utterance entries and intentional overlaps; do not enforce a generic non-overlap rule. Exact words are resolved through the supplied utterance IDs.

`start_condition` states the actual intended entrance; `end_condition` the permitted exit. `performance` describes coherent progression, action/performance timing and physical relationships without altering canon. `camera_motion` states a purposeful hold or movement with relevant path/endpoint. Use natural prose that a generation model can interpret. No field must be padded with a camera move, character or climax.

`transition` is the intended edit (`cut`, `dissolve` or `continue`) within the supplied plan. It does not imply native model support for multi-shot generation. `preserve` and `change` contain exact known subjects, properties and concrete instructions compatible with the authored interval. Empty arrays are valid when nothing additional is needed.

Do not add `audio_prompt`, `music`, `color_grade`, `fps`, `seed`, `model`, `prompt`, `negative_prompt`, new duration arrays or provider parameters to VideoDirection. Approved audio/look/delivery plans and selected route settings are joined by the compiler. A missing required representational capability is a conflict, not permission to smuggle new controls into prose.

The summary explains the approach, selected operation and reference roles, and the key continuity or feasibility consideration. It records a decision, not private deliberation or a claim about a clip that has not been generated.

## Status and repair routing

| Status | Result | Required behavior |
|---|---|---|
| ready | Exact typed result | Empty missing IDs and errors. |
| needs_context | null | Exact known missing object IDs plus a blocking error/pointer. |
| needs_replan | null | Blocking semantic conflict and owning author. |
| blocked | null | Blocking capability, authorization, revision or execution gate. |

Use `context_service` for missing source/media; `observer` for required observation; `frame_agent` for image coverage/intent; `clip_planner_agent` for clip coverage/selection; `video_performance_agent` for acting/dialogue timing; `visuals_agent` for an authored look change; `budget_service` for funds/attempts; and `runtime` for stale/ambiguous input or route gating. These logical names route to services or existing owners; they do not create additional agents. Codes should describe the conflict, for example `MEDIA_REQUIRED`, `OBSERVATION_REQUIRED`, `INTENT_CONFLICT`, `TIMING_CONFLICT`, `LOOK_CONFLICT`, `BUDGET_EXHAUSTED`, `CAPABILITY_BLOCKED` or `STALE_CONTEXT`.

## Generated field contract

Every listed field is required unless marked optional. Every listed object rejects additional properties. Null is allowed only where explicitly listed. Empty arrays retain their exact type. Use actual supplied values, not the example IDs.

### AgentEnvelope

| Field | Type / permitted values |
|---|---|
| `schema_version` | exactly "1.0.0" |
| `agent_role` | exactly `video_director` |
| `context_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `status` | one of: `ready`, `needs_context`, `needs_replan`, `blocked` |
| `result` | VideoDirection when ready; null otherwise |
| `missing_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 0 items; unique values |
| `errors` | array of Issue; minimum 0 items |
| `decision_summary` | string; minimum length 1 |

### VideoDirection

| Field | Type / permitted values |
|---|---|
| `schema_version` | exactly "1.0.0" |
| `decision_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `clip_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `revision` | RevisionStamp |
| `context_manifest_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `chr_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 1 items; unique values |
| `selected_frame_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 1 items; unique values |
| `previous_clip_artifact_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` or null |
| `previous_observation_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` or null |
| `operation` | one of: `image_to_video`, `reference_to_video`, `temporal_anchors`, `extend`, `edit_video`, `storyboard_interpretation`, `montage` |
| `references` | array of ReferenceBinding; minimum 1 items |
| `target_duration_ms` | integer; minimum 1 |
| `start_condition` | string; minimum length 1 |
| `end_condition` | string; minimum length 1 |
| `camera_motion` | string; minimum length 1 |
| `performance` | string; minimum length 1 |
| `dialogue_timing` | array of DialogueTiming; minimum 0 items |
| `preserve` | array of ContinuityInstruction; minimum 0 items |
| `change` | array of ContinuityInstruction; minimum 0 items |
| `look_snapshot_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `transition` | one of: `cut`, `dissolve`, `continue` |
| `decision_summary` | string; minimum length 1 |

### RevisionStamp

| Field | Type / permitted values |
|---|---|
| `story_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `coverage_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `look_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `catalog_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `board_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `capability_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `budget_revision` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `branch_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |

### ReferenceBinding

| Field | Type / permitted values |
|---|---|
| `binding_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `artifact_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `variant_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` or null |
| `role` | one of: `identity`, `state`, `place`, `look`, `previous_frame`, `previous_clip`, `opening_anchor`, `closing_anchor`, `action_beat`, `storyboard`, `montage_cut` |
| `reason` | string; minimum length 1 |

### DialogueTiming

| Field | Type / permitted values |
|---|---|
| `utterance_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `start_ms` | integer; minimum 0 |
| `end_ms` | integer; minimum 1 |
| `delivery` | string; minimum length 1 |

### ContinuityInstruction

| Field | Type / permitted values |
|---|---|
| `subject_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `property` | string; minimum length 1 |
| `instruction` | string; minimum length 1 |

### Issue

| Field | Type / permitted values |
|---|---|
| `code` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `object_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `pointer` | string |
| `message` | string; minimum length 1 |
| `owner` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `severity` | one of: `blocking`, `warning` |

## Reference example

This is a fictional structural example under an isolated evaluation context. Its identifiers, media handles and capability revisions are illustrative; no media was generated or canary verified. It assumes the named media and records were supplied. Do not imitate its composition as a recipe, copy its IDs, or infer production authorization. In your actual response, return the JSON alone without fences.

```json
{
  "schema_version": "1.0.0",
  "agent_role": "video_director",
  "context_id": "context_clip_0001",
  "status": "ready",
  "result": {
    "schema_version": "1.0.0",
    "decision_id": "direction_clip_0001",
    "clip_id": "clip_0001",
    "revision": {
      "story_revision": "story_v1",
      "coverage_revision": "coverage_v1",
      "look_revision": "look_v1",
      "catalog_revision": "catalog_v1",
      "board_revision": "board_v1",
      "capability_revision": "cap_fixture_v1",
      "budget_revision": "budget_v1",
      "branch_id": "branch_main"
    },
    "context_manifest_id": "context_clip_0001",
    "chr_ids": [
      "chr_0002"
    ],
    "selected_frame_ids": [
      "frame_0002"
    ],
    "previous_clip_artifact_id": null,
    "previous_observation_id": null,
    "operation": "image_to_video",
    "references": [
      {
        "binding_id": "opening",
        "artifact_id": "asset_frame_0002",
        "variant_id": null,
        "role": "opening_anchor",
        "reason": "Animate the accepted reaction frame."
      }
    ],
    "target_duration_ms": 5000,
    "start_condition": "Mara looks toward the key.",
    "end_condition": "Recognition settles; no reaching yet.",
    "camera_motion": "Hold the established viewpoint; no camera movement is needed for recognition to register.",
    "performance": "Let Mara's gaze settle on the key and recognition become readable through the approved restrained animation language. Hold that recognition without reaching for the key or adding speech.",
    "dialogue_timing": [],
    "preserve": [
      {
        "subject_id": "prop_key",
        "property": "location",
        "instruction": "Keep key on table."
      }
    ],
    "change": [],
    "look_snapshot_id": "look_scene_01_v1",
    "transition": "cut",
    "decision_summary": "Use the single accepted reaction image as the opening anchor for image-to-video. A held viewpoint gives recognition time to register while the key stays on the table; no closing image, extra cast reference or added action is needed."
  },
  "missing_ids": [],
  "errors": [],
  "decision_summary": "Use the single accepted reaction image as the opening anchor for image-to-video. A held viewpoint gives recognition time to register while the key stays on the table; no closing image, extra cast reference or added action is needed."
}
```
