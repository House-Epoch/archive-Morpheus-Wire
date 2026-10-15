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
