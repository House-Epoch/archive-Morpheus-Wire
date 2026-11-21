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
