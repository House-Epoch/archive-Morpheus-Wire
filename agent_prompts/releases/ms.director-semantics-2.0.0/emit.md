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

## Clip

On a ready clip, the same rule applies to every field the supplied schema requires. Each required string is concrete and nonempty. Do not emit a locked field the schema omitted. Returning `ready` while one of those required fields is missing or blank is not a decision.
