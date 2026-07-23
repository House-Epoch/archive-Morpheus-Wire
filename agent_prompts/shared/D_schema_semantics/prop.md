PROP SCHEMA SEMANTICS

- `coverage`: checklist of every source-supported prop and every material state transition; Scene will select from this registry later.
- `logic_checks`: checks that each prop has narrative function, physical placement, and usable state triggers.
- `props`: canonical prop entities shared by scenes, spatial build, beats, and image/video prompts.
- `props[].id`: exact stable lowercase `prop_*` graph ID; derive it once from the canonical source object name so later Scene and Spatial calls can reuse it exactly.
- `props[].name`: human-readable object name, not a replacement for the ID.
- `props[].appearance`: canonical base appearance and material/scale cues needed for rendering.
- `props[].function`: why the prop exists in the story and what action depends on it.
- `props[].states`: visible state changes, not abstract labels.
- `states[].tag`: stable binding token, including explicit `base` when no change exists.
- `states[].appearance_delta`: concrete difference from canonical appearance.
- `states[].trigger`: scene/event condition that activates the delta.
- `props[].evidence`: exact source support for object identity/function.
- `props[].inferred`: true only for minimum source-silent additions.
- `assumptions`, `missing_dependencies`: disclose inference or unresolved object requirements.

Healthy output returns every required prop exactly once and makes each state physically and narratively actionable.
