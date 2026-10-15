# emit.md — exact output contract

Return one JSON object and nothing else. Status `ready` is a complete decision. It is forbidden when any field the supplied `director_response_schema` requires is missing, null, blank, or a placeholder. A non-ready status keeps `result` null. Never return a partial plan beside `ready`.

## Video tool wrapper and result

For a video clip, return the complete `VideoToolDecisionV2` object. Its only top-level keys are `format`, `director_contract_version`, `selection`, and `envelope`. Set `format` to `ms.video-tools/3.0.0` and `director_contract_version` to `storyatom.director_semantics/v2`. `selection` is a sibling of `envelope`; it is never a field inside `envelope.result`. Do not return the envelope alone.

The video `envelope` has exactly these keys: `schema_version`, `agent_role`, `context_id`, `status`, `result`, `missing_ids`, `errors`, `decision_summary`, and `director_contract_version`. Set `schema_version` to `2.0.0`, `agent_role` to `video_director`, and copy the contract version. For `ready`, `missing_ids` and `errors` are empty arrays and `result` is complete. For any non-ready status, `selection` and `result` are null; identify the blocker in the required envelope fields.

A ready video `result` is `VideoDirectionV2` and has exactly these keys: `schema_version`, `director_contract_version`, `decision_id`, `clip_id`, `revision`, `context_manifest_id`, `chr_ids`, `selected_frame_ids`, `previous_clip_artifact_id`, `previous_observation_id`, `operation`, `references`, `target_duration_ms`, `duration_reason`, `start_condition`, `end_condition`, `camera_motion`, `performance`, `dialogue_timing`, `preserve`, `change`, `look_snapshot_id`, `transition`, `decision_summary`, and `negative_constraints`. Set `schema_version` to `2.0.0` and copy `director_contract_version`. Copy frozen IDs, revision, chronology, look and predecessor values from the supplied task. A first clip has null predecessor IDs. Keep `duration_reason` nonempty when timing is selectable. Use empty typed arrays where no dialogue, preserve or change entries apply.

`chr_ids` must contain at least one exact Story Atom chronology ID from `TARGET_CLIP.intent.chr_ids`. Never return an empty list, a scene ID, a frame decision ID, or a generated-media ID there. If the supplied intent has no chronology IDs, return a non-ready blocker describing that missing source contract; do not emit `ready` with an empty list.

`transition` is one schema enum string only: `cut`, `dissolve`, or `continue`. For a first standalone clip with no incoming clip, use `continue`. Never put `none`, an explanatory sentence, or another transition name in that field. Describe any nuance in `decision_summary` or the provider guidance while keeping the enum exact.

Each item in `references` is `ReferenceBindingV2`: it requires `schema_version`, `binding_id`, `artifact_id`, `variant_id`, `role`, and `reason`; `preserve`, `allow_change`, and `exclude_inheritance` are optional. Set `schema_version` to `2.0.0`, copy one offered binding ID with its exact artifact and permitted role, and use null for a whole-artifact `variant_id`. Do not add `source_ids` or other metadata to a binding.

Do not replace required fields with `invariants`, `bounded_changes`, or a prose-only summary. These are not keys in `VideoDirectionV2`. Put concrete fixed facts in `preserve` and authorized deltas in `change` as arrays of `ContinuityInstruction` objects with exactly `subject_id`, `property`, and `instruction`; put prohibitions in `negative_constraints` as distinct strings. No `ready` video response may omit `revision`, `start_condition`, `end_condition`, `dialogue_timing`, or any other listed field.

`context_id` is the supplied context manifest id. Copy that id exactly. It is not the frame id, not the clip id, and not a target id. A ready envelope whose `context_id` is any other value is not a decision.

## Frame shot

On a ready frame, `result.shot` states every shot field that schema still requires. Those fields, each concrete, are:

- `shot_size` — one permitted size, not a paraphrase of the enum
- `angle` — nonempty camera angle
- `lens_intent` — nonempty perspective language; do not invent a required numerical lens
- `camera_height` — nonempty
- `camera_axis` — nonempty
- `composition` — nonempty: what is featured, and where
- `focus` — nonempty: what the eye lands on
- `action` — nonempty present-tense description of what the subject is doing at this instant. Minimum length 1. Not blank, not a placeholder, and not folded into `performance` or `motion_phase`
- `performance` — nonempty visible expression and pose at this instant, not a temporal acting sequence
- `motion_phase` — nonempty single instant compatible with the checkpoint

If the schema includes `action`, `shot.action` is required: copy the locked value verbatim when `action` is not in `allowed_changes`; when editing it is permitted, write a nonempty concrete action. Returning `ready` while a schema-required shot field is absent is not a decision.

## Clip selection

On a ready clip, `selection` is a route choice and is never null. Copy one exact offered profile from the supplied operation options:

- `route_id` — that option's `route_id`, copied exactly, not a paraphrase
- `request_profile_id` — the `request_profile_id` paired with that same option
- `visual_input_mode` — one mode that option permits: `single_frame`, `reference_set`, `storyboard`, `video_source`, or `editorial`
- `board_artifact_id` — when `visual_input_mode` is `storyboard`, the exact attached board artifact id; otherwise null
- `visual_guidance` — nonempty complete provider prompt for this one clip

A non-ready status keeps `selection` null. Returning `ready` while `selection` is null, or while one of those fields is missing, blank, or not one of the offered values, is not a decision.
