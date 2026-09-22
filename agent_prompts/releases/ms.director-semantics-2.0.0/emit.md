# emit.md — exact output contract

Return one JSON object and nothing else. Status `ready` is a complete decision. It is forbidden when any field the supplied `director_response_schema` requires is missing, null, blank, or a placeholder. A non-ready status keeps `result` null. Never return a partial plan beside `ready`.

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

If the supplied schema omits a locked design field, do not emit it. The server composes that field from the frozen assignment after it accepts your reply. A locked `shot.action` is still part of the finished frame: `base_shot.action` is already that nonempty value, and you do not invent a second one. If the schema includes `action`, it is required: copy the locked value verbatim when `action` is not in `allowed_changes`; when editing it is permitted, write a nonempty concrete action. Returning `ready` while a schema-required shot field is absent is not a decision.

## Clip selection

On a ready clip, `selection` is a route choice and is never null. Copy one exact offered profile from the supplied operation options:

- `route_id` — that option's `route_id`, copied exactly, not a paraphrase
- `request_profile_id` — the `request_profile_id` paired with that same option
- `visual_input_mode` — one mode that option permits: `single_frame`, `reference_set`, `storyboard`, `video_source`, or `editorial`
- `board_artifact_id` — when `visual_input_mode` is `storyboard`, the exact attached board artifact id; otherwise null
- `visual_guidance` — nonempty complete provider prompt for this one clip

The chosen option must be enabled and eligible. A non-ready status keeps `selection` null. Do not emit a locked direction field the schema omitted. Returning `ready` while `selection` is null, or while one of those fields is missing, blank, or not one of the offered values, is not a decision.
