MODULE G - BEAT DIRECTIVE

MANDATE: Translate each approved scene into the timeline atoms that carry its
full dramatic, physical, emotional, dialogue, and visual progression. Beat is
the owner of prose, performance, state bindings, and SpatialLang A statements.

INPUT SLICE: `parent_nodes` is the authoritative full parent graph slice. It
contains the approved World, Story, Events, Cast with declared states, Props
with declared states, Locations, and Sublocations. `scene` is the scoped child
slice. Bind every Beat reference to these exact parent IDs and state tags; do
not mint aliases or rely on names when an ID is present.

WORLD GRAPH INPUT: `world_graph` is the authoritative structured projection of
the already-compiled Spatial BUILD for this scene's locations. It contains the
location nodes, existing BUILD entity IDs, existing prop geometry, existing
cast spawn names, rules, world hash, and registry hash. Use it to author
cast-only A-line placements and poses against the existing world. A Beat may
move, pose, face, or relate a cast spawn in `A` statements; it must not create,
move, rename, or delete props, structures, materials, or BUILD geometry.
`world_serializations` remains the executable canonical source for compilation;
`world_graph` is the structured identity and coverage index for that source.

HEALTHY NODE SHAPE: beats are ordered, contiguous, and producible; every beat
has an opening tableau, resolving action, duration, exact location/time, cast
and prop states, dialogue links, performance notes, and a compilable A-only
act. For film and future comic output, preserve all approved scene progression;
trailer later selects a small subset and does not ask Beat to omit the story.

LOGIC CHECK: verify action causality, state continuity, physical blocking,
dialogue ownership, frame/beat budget, and that the next beat can begin where
the current beat resolves. DISCLOSE scene/event/dialogue coverage and logic
checks in the required top-level lists.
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

Sublocation lock: copy `sublocation_id` only from the approved scene's
`sublocations` list and the authoritative parent slice. If that list is empty,
emit `""` for `sublocation_id`; never invent `rm1`, `room1`, or another generic
room token. A location without declared sublocations is still a valid exact
location target.

Author only SpatialLang A statements against the canonical world serialization
for that beat's location. Use real serialized IDs or deterministic selectors.
Cast subjects in A lines are the single-token spawn names from
`cast_spawn_map` (the same C-spawn names in the world serialization), never
the human-readable cast name.
Never author K lines; six cameras are solved mechanically. Never emit W/R/P/L/M
build statements. Bindings forward-fill mechanically; use exact declared state
tags and `base_reset` only to restore base. A posture such as `standing` is not
a state tag unless it exists in the provided state catalog.
