BEAT SCHEMA SEMANTICS

- `coverage`: checklist of scene events, emotional turns, dialogue, states, visual progression, and budget represented.
- `logic_checks`: checks for causality, continuity, affordances, exact bindings, and A-line compilation.
- `scene_id`: exact approved scene being decomposed; never change the scene's ownership.
- `beats`: ordered timeline atoms; film/comic preserve full scene progression, trailer selects later.
- `beats[].id`: stable unique beat identity used by frames, clips, and pages.
- `beats[].order`: one-based scene-local order with no silent gaps or duplicates.
- `location_id`, `sublocation_id`: exact spatial targets; sublocation must belong to the location.
- `time_of_day`: controlled lighting/time token matching the scene and world.
- `initial_action`: opening tableau in prose; it must describe the same space staged by `act.lines`.
- `resolving_action`: visible outcome that closes this atom and provides the next beat's opening condition.
- `performance`: short performable notes for each visible cast member.
- `performance[].cast_id`, `note`: exact cast binding plus expression/demeanor/action note.
- `dialogue_ids`: exact approved dialogue IDs spoken or heard in this beat.
- `cast_states`, `prop_states`: exact entity/state bindings; `base_reset` only restores base.
- `duration_target`: positive production duration appropriate to the action, not arbitrary padding.
- `narration`: optional editorial voiceover intent, never a substitute for action or dialogue.
- `act.t`: timestamp for the act snapshot.
- `act.lines`: A-only SpatialLang statements against canonical serialization; no W/R/P/L/M/K lines.
- `assumptions`, `missing_dependencies`: disclose choices or unavailable bindings.

Healthy output is a complete causal chain: the resolving action of one beat leaves the next beat physically and emotionally possible.
