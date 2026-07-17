MODULE G - BEAT DIRECTIVE

Fulfill `beat_schema` for the approved scene. Decompose the full scene into as
many ordered, digestible beats as needed to express every narrative,
establishing, emotional, responsive, action, dialogue, and visual progression.
Each beat is one timeline atom and IS one SpatialLang act.

When the context includes `target_beats_for_scene`, return exactly that many
beats for this scene. The configured beat budget is authoritative because the
mechanical frame stage emits six frames per beat. Distribute the scene's full
event, emotional, dialogue, and visual progression across that count; do not
collapse required progression into a summary and do not mint filler beats.

For every beat, author the location/sublocation, time of day, exact cast/prop
state bindings, performance notes, dialogue references, duration target,
initial frozen tableau, resolving action, and `act.lines`. The prose and A-lines
describe the SAME opening tableau: act is authoritative for space and prose is
authoritative for tone. The resolving action should end where the next beat's
act begins.

Author only SpatialLang A statements against the canonical world serialization
for that beat's location. Use real serialized IDs or deterministic selectors.
Cast subjects in A lines are the single-token spawn names from
`cast_spawn_map` (the same C-spawn names in the world serialization), never
the human-readable cast name.
Never author K lines; six cameras are solved mechanically. Never emit W/R/P/L/M
build statements. Bindings forward-fill mechanically; use exact declared state
tags and `base_reset` only to restore base. A posture such as `standing` is not
a state tag unless it exists in the provided state catalog.
