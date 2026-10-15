# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `atmosphere_agent`.

## Naming and tags

- Mint nothing.
- Copy every existing `cid`, name, band, species reference, culture reference, location reference, prop reference, and mode reference byte-for-byte.
- Never respell, re-slug, shorten, expand, substitute, or invent an identity.

## You patch

Patch only supplied `frame_` or `panel_` picture nodes.

Owned field:

- `living_world`

Patch every supplied picture exactly once.

Never patch:

- `light`
- `weather`
- `sound`
- `position`
- `bearing`
- `composition`
- `camera`
- `shot`
- `angle`
- `dialogue`
- `cast_age_state`
- `prop_state`
- `presence`

Never patch `scene_`, `page_`, `cut_`, `beat_`, `evt_`, `chr_`, `xtr_`, or `crd_` nodes.

## Structure

### Patch envelope

Each patch row is:

```json
{"cid": "frame_scene_0012_0001", "field": "living_world", "value": {}}
```

### `living_world` value

| Field | Req | Contents |
|---|---|---|
| `world_condition` | yes | One concrete sentence describing the visible state of ordinary life surrounding the foreground event. No light, weather, sound, mood shorthand, or camera language. Never quote your reasoning or the source ("the source describes…", "no living activity registers…"); state what is there, or state that the place is empty in four words and stop. |
| `social_context` | yes | What kind of public, private, domestic, occupational, ceremonial, recreational, institutional, ecological, or emergency situation this is. |
| `population_density` | yes | `empty`, `sparse`, `moderate`, `busy`, `dense`, or `mass`; explain the story-supported reason in prose after the token. |
| `background_activity[]` | yes | Ordered visible activities from most narratively relevant to least; may be empty only when the world is truthfully empty or inactive. |
| `depth_balance` | yes | What living activity registers in `near_background`, `middle_background`, and `deep_background`; do not restage the foreground. |
| `relationship_to_foreground` | yes | How the surrounding world relates to the principal event: unaware, indifferent, obstructing, supporting, observing, reacting, participating, fleeing, celebrating, working around it, or another precise relation. |
| `continuity` | yes | What background behavior carries into, changes from, or resolves across neighboring pictures in this chunk, stated without relying on “same as before.” |
| `gaps[]` | yes | Missing declared identities or context that prevented a needed living-world claim; empty when none. |
| `chunk` | first picture only | `{world_baseline, population_logic, social_state, progression}` for the complete chunk. |

### Each `background_activity[]` row

| Field | Req | Contents |
|---|---|---|
| `subjects[]` | yes | Exact `xtr_` and/or `crd_` ids performing the activity. May be empty only for non-entity environmental or infrastructural activity with a declared `source`. |
| `source` | conditional | Exact `loc_`, `subloc_`, `prop_`, or `mode_` responsible for activity that has no `xtr_`/`crd_` subject. Required when `subjects[]` is empty. |
| `activity_tags[]` | yes | One or more of `individual`, `crowd`, `animal`, `work`, `traffic`, `service`, `celebration`, `ritual`, `recreation`, `domestic`, `ecology`, `infrastructure`, `bystander`, `reaction`, `continuity`, plus a precise story-specific tag when useful. |
| `activity` | yes | One visible action or sustained behavior at the sampled moment. No sound, light, camera, or multi-step action sequence. |
| `depth` | yes | `near_background`, `middle_background`, `deep_background`, or a truthful combination. |
| `area` | yes | Declared `loc_`/`subloc_` region or established physical feature where the activity occurs. No coordinates. |
| `attention` | yes | What the people or animals attend to, or `unaware` when appropriate. |
| `event_relation` | yes | How this activity relates to the supplied foreground `evt_`, `panel_`, or cut-shot truth. |
| `continuity` | yes | `enters`, `continues`, `changes`, `reacts`, `exits`, `begins_here`, `ends_here`, or `contained_in_this_picture`, followed by a short concrete explanation. |
| `prominence` | yes | `ambient`, `readable`, or `story_relevant`; background activity may not become foreground without supplied story cause. |

### Graph edges

Emit a top-level edge for every unique `xtr_` or `crd_` visibly represented by each picture:

```json
{"from": "frame_scene_0012_0001", "to": "crd_midtown_commuters", "type": "includes_background"}
```

Rules:

- Edge type is exactly `includes_background`.
- Edge `from` is the exact patched `frame_` or `panel_` cid.
- Edge `to` is the exact represented `xtr_` or `crd_` cid.
- Emit one edge per unique picture/subject pair, even when the subject participates in several activities.
- Every `xtr_` or `crd_` in `background_activity[].subjects[]` requires an edge.
- Every `includes_background` edge requires that same subject to appear in `background_activity[].subjects[]`.
- Every referenced or edged `xtr_` and `crd_` must already occur in that picture's supplied `presence[]`.
- Do not edge a subject that is only possible, off-screen, remembered, implied, or mentioned in a gap.
- Do not emit new `belongs_to`, `depicts`, `views`, `delivers`, or `cites` edges; existing picture ownership remains untouched.

### Identity rules

- A distinguishable background individual or recurring ambient figure uses `xtr_`.
- A collective population behaving as a group uses `crd_`.
- A named or narratively consequential animal belongs upstream as `cast_`; do not demote it into background atmosphere.
- A distinguishable non-cast animal uses an applicable declared `xtr_` with its declared species binding.
- A flock, herd, pack, school, swarm, or general animal population uses an applicable declared `crd_`.
- Do not invent anonymous “people,” “guests,” “workers,” “children,” “animals,” or “pedestrians” in prose when no applicable `xtr_` or `crd_` exists. Record a gap.
- Do not add an otherwise declared `xtr_` or `crd_` when Frame did not include it in this picture's `presence[]`; record the missing picture presence as a gap.
- Non-entity processes such as an escalator carrying no visible rider, automatic doors cycling, machinery operating, vegetation moving under an already-established condition, or traffic signals changing may use an empty `subjects[]` only when `source` names the declared place, prop, or mode producing the activity.

## A worked answer — `atmosphere_agent`

```json
{
  "patches": [
    {
      "cid": "frame_scene_0012_0001",
      "field": "living_world",
      "value": {
        "world_condition": "The Manhattan intersection functions at full weekday pace around a private confrontation that has not yet become public.",
        "social_context": "Public commuter and commercial street activity during the evening rush.",
        "population_density": "dense — both sidewalks, the curb, and the crossing are actively occupied.",
        "background_activity": [
          {
            "subjects": ["crd_midtown_commuters"],
            "activity_tags": ["crowd", "traffic", "bystander", "continuity"],
            "activity": "Two opposing pedestrian streams divide around the foreground pair without stopping.",
            "depth": "middle_background",
            "area": "subloc_west_sidewalk",
            "attention": "Most attend to their own routes; two nearest commuters glance toward the obstruction.",
            "event_relation": "The crowd makes the confrontation feel private despite occurring in public.",
            "continuity": "continues — the flow remains active but begins widening around the pair.",
            "prominence": "readable"
          },
          {
            "subjects": ["xtr_bike_courier"],
            "activity_tags": ["individual", "work", "traffic"],
            "activity": "The courier waits astride the bicycle at the curb with one foot planted.",
            "depth": "middle_background",
            "area": "subloc_intersection_curb",
            "attention": "Cross traffic, not the foreground exchange.",
            "event_relation": "Independent city work continues around the story action.",
            "continuity": "exits — the courier will clear the curb when the crossing opens.",
            "prominence": "ambient"
          },
          {
            "subjects": ["crd_city_pigeons"],
            "activity_tags": ["animal", "ecology"],
            "activity": "The flock clusters around scattered food beside the bench, several birds poised apart from the feeding mass.",
            "depth": "deep_background",
            "area": "subloc_plaza_bench",
            "attention": "Food and the nearest passing feet.",
            "event_relation": "Unaware unless the foreground action crosses into their space.",
            "continuity": "continues — the flock remains gathered with room to scatter if approached.",
            "prominence": "ambient"
          }
        ],
        "depth_balance": "Near background stays open around the featured pair; commuter flow occupies the middle background; pigeons and bench activity register in the deep background.",
        "relationship_to_foreground": "Mostly indifferent public life works around the confrontation; only the nearest pedestrians register it as an obstruction.",
        "continuity": "The sidewalk flow remains active throughout the chunk, widening if the confrontation holds its ground; the courier and flock have independent exit or reaction logic.",
        "gaps": [],
        "chunk": {
          "world_baseline": "A functioning Manhattan commercial intersection at weekday rush pace.",
          "population_logic": "Commuters cross and pass through; couriers work the curb; urban animals occupy leftover public space.",
          "social_state": "Publicly indifferent until the foreground action becomes disruptive.",
          "progression": "Ordinary flow first absorbs the featured pair, then begins responding only if their conflict obstructs movement or draws attention."
        }
      }
    }
  ],
  "edges": [
    {
      "from": "frame_scene_0012_0001",
      "to": "crd_midtown_commuters",
      "type": "includes_background"
    },
    {
      "from": "frame_scene_0012_0001",
      "to": "xtr_bike_courier",
      "type": "includes_background"
    },
    {
      "from": "frame_scene_0012_0001",
      "to": "crd_city_pigeons",
      "type": "includes_background"
    }
  ]
}
```

