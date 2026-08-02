# Graph schema examples

Concrete JSON forms for Story Atom graph nodes, derived from the northstar `schema_exmaple` section.

The northstar **Schema Graph** section is the **final coalesced graph** shape (after enrich + scenes/beats/frames). Phase examples below are phase-scoped: World scaffolds locations as sub_location **name+id only**; Location enrich fills **six directional views** (NW/N/NE/SE/S/SW).

| File | Phase / owner |
|------|----------------|
| `world_graph_example.json` | Phase 1 World Agent → `graph/world.json` (sub_location scaffolds: id+name only) |
| `cast_graph_example.json` | Phase 3 Cast Agent enrich → `agents/phase_03_enrich/cast/*.json` |
| `location_graph_example.json` | Phase 3 Location Agent enrich (**per sub_location** fan-out; assembled main has zone description + six directional views) |
| `prop_graph_example.json` | Phase 3 Prop Agent enrich |
| `story_graph_example.json` | Phase 2 Story Agent → `graph/story.json` |
| `scene_graph_example.json` | Phase 4 Scene Agent → `graph/scenes.json` |
| `beat_graph_example.json` | Phase 5 Beat Agent → per-scene beats |
| `frames_graph_example.json` | Phase 6 Frame Agent → per-event frames |

JSON Schema validators (`*.schema.json`) document machine-checkable shapes for the same phases.

## Pointer types (graph edges)

### ID contract (nodes vs pointers)

| Kind | On the **node** | On **pointers / enrich FK** |
|------|-----------------|-----------------------------|
| Cast, loc, prop, scene, beat, event, state | `id` | `cast_id`, `location_id`, `prop_id`, `state_id`, … |
| **Age (cast_age)** | World: `cast.ages[].**id**` | Enrich + edges: **`age_id`** (same value) |

DAG: **cast owns ages; each age owns states**.  
`cast_age_state` is the edge into that chain, not a free-floating type.

**State nodes** (under an age): both **`id`** (machine, `state_*`) and **`name`** (human classifier, e.g. `"on duty"`).  
Legacy field `label` is accepted and normalized to `name`. Pointers use `state_id` (= state.id), not the name.

### `cast_age_state`
Resolves a cast member **at a specific age and wardrobe/condition state**.

```json
{
  "cast_id": "cast_*",
  "age_id": "age_*",
  "state_id": "state_*"
}
```

- `age_id` must match World `cast.ages[].id` (Phase 3 enrich echoes it as `ages[].age_id`).
- `state_id` must match enrich `ages[].states[].id` once states exist.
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

### `main_locations`
World **main location** ids (`loc_*`). Used on:

- Story narrative `edges.main_locations` (northstar also accepts bare `locations`)
- Scene `entities.main_locations` (singular `main_location` is accepted and normalized)

Legacy field name `locations` is still accepted and normalized to `main_locations`.

### Scene `sub_locations`
Plan shape: main_location → sub_location for where a scene stages:

```json
"sub_locations": [{
  "main_location_id": "loc_*",
  "zone": "interior|exterior",
  "sub_location": { "id": "subloc_*", "name": "kitchen" }
}]
```

Beat events still assign interior/exterior → sub_location per event; frames inherit via `assigned_by_beat`.

### `main_factions`
World faction ids (`fac_*`) that drive a narrative. Northstar field on story narrative edges.

- Canonical: `edges.main_factions`
- Legacy alias: `edges.factions` (normalized to both keys)

### Beat event space (`interior` / `exterior` → `sub_location`)
Each beat **event** points into a main location’s geography:

```json
{
  "interior": { "sub_location": { "id": "subloc_*", "name": "kitchen" } },
  "exterior": null
}
```

or outdoor:

```json
{
  "exterior": { "sub_location": { "id": "subloc_*", "name": "pier face" } },
  "interior": null
}
```

Frames **inherit** this space assignment from the parent beat event (`assigned_by_beat`) along with dialogue / time_of_day / **atmosphere** mapping.

### Beat atmosphere
Each beat may carry `atmosphere` — living-environment prose (NPCs at daily life, cars, birds, park ducks, ambient background that grounds place). Authored once on the beat; every child frame inherits the same string via `map_frame_from_parents`.

Location **enrichment** uses the same interior/exterior hierarchy. Plan boolean “no” / `n/a` / `false` normalizes to JSON `null` (no zone). Boolean “yes” is an object with `sub_locations`.

### Frame visible + camera
- Visible cast: `cast_age_state` with `position.depth` (alias `ground_depth`), `facing` (six directions), `pose`, and optional `interaction_with.{cast,environment,prop}`
- Visible props: `prop_state`
- Camera shot tech: `angle`, `focus`, `focal_length`, optional wire **`facing_direction`** (northwest|north|northeast|southeast|south|southwest)
- **First-class edge `camera_facing_direction`**: independent of cast facing and of shot angle/focus. Pipeline selects one of the assigned sub_location’s six `*_view` fields and fills:
  - `direction`, `view` (e.g. `northeast_view`), `description` (from location enrich)
  - `sub_location.{id,name}`, `zone`, `main_location_id`
  - mirrored under `edges.camera_facing_direction` and compat `camera.sublocation_view`
- Shot prose (DeepSeek plain text) answers: what is happening; which cast/props are visible; what each visible cast is doing; which way the camera faces

### Location directional views (Phase 3)
Each applicable sub_location carries six visual objective fields:

`northwest_view`, `north_view`, `northeast_view`, `southeast_view`, `south_view`, `southwest_view`

Legacy `west_view` / `east_view` are accepted and folded into the western/eastern diagonals during normalize.

### Excerpt tokens (`source/excerpts.json`)
Categories: `dg` dialogue, `lr` lore, `sn` scene, `ds` description.

Forms:
- Coordinate object: `{"in":[line,indent],"out":[line,indent],"cat":"dg"}`
- ASCII: `dg:L12-L14`, `ds:L3`, `lr:[10,0]-[12,5]`, registry `dg:01`

Pipeline harvests edges, assigns short tokens, stamps resolved `text`, and expands tokens at package time.

### Species enum
`schemas/species_enum.json` + `agent_prompts/species_enum.md` — common single-word humanoid/fantasy classifiers for `world.species.enum`.
