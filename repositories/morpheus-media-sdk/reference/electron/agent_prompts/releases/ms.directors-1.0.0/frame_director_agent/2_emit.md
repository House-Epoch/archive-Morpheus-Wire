# frame_director_agent — exact output contract

Prompt release: `ms.directors/1.0.0`. Generated from the shared schema, authored field guidance and the checked reference example. Do not hand-edit this leaf.

## Return one decision

Return one JSON object, with no Markdown fences, commentary, additional keys, trailing commas or placeholders. Use `schema_version: "1.0.0"`, `agent_role: "image_director"` and the supplied context-manifest ID as `context_id`. A ready result is exactly one `FrameDirection`. The field contract and reference example below are authoritative for shape; example story content is illustrative only.

For `ready`, `missing_ids` and `errors` are empty arrays. For any non-ready status, `result` is null. Never return a partially executable direction beside an error. Both envelope and result `decision_summary` are required on a ready answer; use the same concise review summary in both.

## Interpret each field precisely

Copy `decision_id` from CALL, `frame_id` and `look_snapshot_id` from TARGET_FRAME, `revision` from the pinned context, `intent_sha256` from the supplied runtime digest, and `context_manifest_id` from CALL. Do not compute a hash or allocate a new persistent ID. Each reference uses an unused supplied binding ID.

`shot` contains every ShotDesign field. A `ready` result that omits any of them, or leaves one blank or placeholder, is not a decision: return a non-ready status with `result` null instead. The required fields are `shot_size`, `angle`, `lens_intent`, `camera_height`, `camera_axis`, `composition`, `focus`, `action`, `performance`, and `motion_phase`. Each string is concrete and nonempty (minimum length 1). `shot_size` is one permitted enum value, not a paraphrase. `action` is the nonempty present-tense action at this instant. It is required, it is not optional, and it is not folded into `performance` or `motion_phase`. Copy a `base_shot` field verbatim when that field is not listed in `allowed_changes`, including a locked `action`; obey locks even for listed fields. `action` has no implicit editing permission. `performance` describes visible expression/pose, not a temporal acting sequence. `motion_phase` is one instant compatible with the checkpoint. `lens_intent` may be medium-appropriate perspective language; do not invent a required numerical lens. Do not add `camera_motion`, `lighting`, `color_grade`, `prompt`, `negative_prompt` or another undocumented shot key. The resolved look is joined through its snapshot.

`visible_variant_ids` is a unique subset of eligible variants and includes every required visible variant. Keep offscreen entities offscreen. This array may be empty for an intent without required visible entities; do not create fake characters. Choose actual variants, not entity IDs in a variant field.

If `reference_selection` is not allowed, `references` must exactly equal TARGET_FRAME's runtime-supplied `pinned_references`; absent pinned bindings require context repair. The supplied CALL binding-ID pool includes those bindings. If selection is allowed, choose from that pool.

`references` contains the chosen operation's actual input bindings in submission order, with exact artifacts, applicable variants, permitted roles and a short functional reason. It is not a list of everything consulted. `variant_id` is null for a whole-frame or general look/place artifact when it has no single applicable variant binding. Non-null variants must own the referenced asset. Do not substitute a thumbnail/PDF for a required full clean input. Match the route's roles and input capacity.

`observed_artifact_ids` names only image/video artifacts actually visually inspected for this decision. It may include media consulted but not sent to the renderer. Do not claim inspection for text-only asset listings. For a required predecessor, include the inspected accepted artifact; use the context's observation as a separate evidence source.

For `generate`, `base_artifact_id` is null. For `edit` or `reuse`, it names the exact available accepted base. `reuse` must describe that unchanged image and satisfy the current intent; its `change` array is empty. An edit must state its concrete authorized change. Do not place a rejected attempt in the base field unless the system first establishes an explicit supported repair contract; that extension is outside this release.

`preserve` and `change` contain exact known `subject_id`, a meaningful property name and a specific instruction. They may describe spatial/visual invariants and permitted differences. They do not mutate the graph or grant new permissions. Use empty arrays when no additional instruction is necessary; do not invent a change to fill the schema.

The summary should explain the visual/narrative choice and key evidence, plus why the operation/reference approach fits. It is for review. The compiler uses structured shot/look/reference content to create the provider prompt; do not create a second master prompt or include internal reasoning.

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
| `agent_role` | exactly `image_director` |
| `context_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `status` | one of: `ready`, `needs_context`, `needs_replan`, `blocked` |
| `result` | FrameDirection when ready; null otherwise |
| `missing_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 0 items; unique values |
| `errors` | array of Issue; minimum 0 items |
| `decision_summary` | string; minimum length 1 |

### FrameDirection

| Field | Type / permitted values |
|---|---|
| `schema_version` | exactly "1.0.0" |
| `decision_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `frame_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `revision` | RevisionStamp |
| `intent_sha256` | string; pattern `^[a-f0-9]{64}$` |
| `context_manifest_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `operation` | one of: `generate`, `edit`, `reuse` |
| `shot` | ShotDesign |
| `visible_variant_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 0 items; unique values |
| `references` | array of ReferenceBinding; minimum 0 items |
| `base_artifact_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` or null |
| `observed_artifact_ids` | array of string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$`; minimum 0 items; unique values |
| `look_snapshot_id` | string; pattern `^[A-Za-z0-9][A-Za-z0-9_.:-]*$` |
| `preserve` | array of ContinuityInstruction; minimum 0 items |
| `change` | array of ContinuityInstruction; minimum 0 items |
| `decision_summary` | string; minimum length 1 |

### ShotDesign

| Field | Type / permitted values |
|---|---|
| `shot_size` | one of: `extreme_wide`, `wide`, `full`, `medium`, `close`, `extreme_close`, `detail` |
| `angle` | string; minimum length 1 |
| `lens_intent` | string; minimum length 1 |
| `camera_height` | string; minimum length 1 |
| `camera_axis` | string; minimum length 1 |
| `composition` | string; minimum length 1 |
| `focus` | string; minimum length 1 |
| `action` | string; minimum length 1 |
| `performance` | string; minimum length 1 |
| `motion_phase` | string; minimum length 1 |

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
  "agent_role": "image_director",
  "context_id": "context_frame_0002_v1",
  "status": "ready",
  "result": {
    "schema_version": "1.0.0",
    "decision_id": "direction_frame_0002_v1",
    "frame_id": "frame_0002",
    "revision": {
      "story_revision": "story_v1",
      "coverage_revision": "coverage_v1",
      "look_revision": "look_v1",
      "catalog_revision": "catalog_v1",
      "board_revision": "board_v1",
      "capability_revision": "cap_fixture_image_v1",
      "budget_revision": "budget_v1",
      "branch_id": "branch_main"
    },
    "intent_sha256": "99959aeb0114003d084e5ddb03255571fb2a55b10a4b302464b64b43cc0abf28",
    "context_manifest_id": "context_frame_0002_v1",
    "operation": "generate",
    "shot": {
      "shot_size": "medium",
      "angle": "Eye-level three-quarter view",
      "lens_intent": "Natural perspective with readable graphic separation between Mara and the key",
      "camera_height": "At seated eye height",
      "camera_axis": "Preserve Mara screen-left of the table",
      "composition": "Mara screen-left of the table; her gaze leads to the recognizable key in the lower-right foreground",
      "focus": "Primary emphasis on Mara's eyes, with the key legible through its silhouette and approved warm accent",
      "action": "Mara notices the key, which remains on the table",
      "performance": "Her gaze has settled on the key; restrained recognition in the face, before any reaching",
      "motion_phase": "Recognition before reaching"
    },
    "visible_variant_ids": [
      "variant_mara_coat",
      "variant_key_brass"
    ],
    "references": [
      {
        "binding_id": "ref_identity",
        "artifact_id": "asset_mara_identity",
        "variant_id": "variant_mara_coat",
        "role": "identity",
        "reason": "Preserve approved face and coat."
      },
      {
        "binding_id": "ref_previous",
        "artifact_id": "asset_frame_0001",
        "variant_id": null,
        "role": "previous_frame",
        "reason": "Preserve table geography and light."
      }
    ],
    "base_artifact_id": null,
    "observed_artifact_ids": [
      "asset_frame_0001",
      "asset_mara_identity"
    ],
    "look_snapshot_id": "look_scene_01_v1",
    "preserve": [
      {
        "subject_id": "prop_key",
        "property": "location",
        "instruction": "Key stays on the table."
      }
    ],
    "change": [
      {
        "subject_id": "frame_0002",
        "property": "composition",
        "instruction": "Bring recognition and key into one readable composition."
      }
    ],
    "decision_summary": "Keep Mara and the key readable together so recognition follows the established geography. Generate this permitted reframing with the approved identity image and accepted previous frame as distinct references; the key stays on the table."
  },
  "missing_ids": [],
  "errors": [],
  "decision_summary": "Keep Mara and the key readable together so recognition follows the established geography. Generate this permitted reframing with the approved identity image and accepted previous frame as distinct references; the key stays on the table."
}
```
