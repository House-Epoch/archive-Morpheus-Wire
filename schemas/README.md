# Graph schema examples

Concrete JSON forms for Story Atom graph nodes, derived from the northstar `schema_exmaple` section.

| File | Phase / owner |
|------|----------------|
| `world_graph_example.json` | Phase 1 World Agent → `graph/world.json` |
| `cast_graph_example.json` | Phase 3 Cast Agent enrich → `agents/phase_03_enrich/cast/*.json` |
| `location_graph_example.json` | Phase 3 Location Agent enrich |
| `prop_graph_example.json` | Phase 3 Prop Agent enrich |
| `story_graph_example.json` | Phase 2 Story Agent → `graph/story.json` |
| `scene_graph_example.json` | Phase 4 Scene Agent → `graph/scenes.json` |
| `beat_graph_example.json` | Phase 5 Beat Agent → per-scene beats |
| `frames_graph_example.json` | Phase 6 Frame Agent → per-event frames |

## Pointer types (graph edges)

### `cast_age_state`
Resolves a cast member **at a specific age and wardrobe/condition state**.

```json
{
  "cast_id": "cast_*",
  "age_id": "age_*",
  "state_id": "state_*"
}
```

- Required wherever appearance or speaker identity must be stage-accurate (beats present, frames visible, dialogue speakers when known).
- At story phase (before enrich states exist), `state_id` may be `null`; fill once enrich is available.
- Never put a `prop_*` id in `cast_id`.

### `prop_state`
Resolves a prop **in a specific appearance/operation state**.

```json
{
  "prop_id": "prop_*",
  "state_id": "state_*"
}
```

- Used on scene entities, beat event present lists, and frame visible props.
- Bare `prop_*` strings are accepted for legacy and upgraded to `{prop_id, state_id: null}` when needed.
