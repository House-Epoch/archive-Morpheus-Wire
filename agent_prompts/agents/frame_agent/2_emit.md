# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `frame_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`frame_` only -- `frame_<container_cid>_<nnnn>` (scene/page/cut). Never bare `frame_0913`. Never mint `evt_`, `panel_`, `mov_`, `spk_`, `loc_`, or identity ids. With an explicit authored coverage plan, copy its assigned frame IDs and emit exactly one frame per slot; preserve its many-to-many chronology/event mapping. Several frames may cover one event and one frame may cover several chronology records. With only legacy visual units and no slot plan, film retains one frame per supplied `evt_`; comic/trailer retains one frame per supplied panel/shot. Never allocate extra coverage yourself.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `frame_scene_0012_0001` |
| `container_id` | yes | assigned `scene_` / `page_` / `cut_` |
| `delivery_order` | yes | viewer order inside this chunk, from 1 |
| `evt_id` | yes | film: `evt_`; comic: `panel_`; trailer: shot identity from cut |
| `chr_ids[]` | yes | complete ordered canonical chronology mapping from the assigned slot or supplied event; copy all IDs, never choose a single representative or fabricate a mapping |
| `evt_ids[]` | when assigned | complete ordered event mapping from an explicit coverage slot; keep its separately supplied primary `evt_id` for existing joins |
| `location` | yes | `loc_` / `subloc_` already bound to the supplied visual event |
| `view` | yes | exactly one orbital/radial slice the camera faces |
| `shot` | yes | `wide` / `full` / `medium` / `close` / `detail` |
| `angle` | yes | level / low / high / over-shoulder |
| `cast_age_state[]` | yes | structured `{cast_id, age_id, state_id, condition_state_ids}` for featured cast in shot |
| `presence[]` | yes | visible extras/crowds (may be empty). Each `xtr_` is `{xtr_id, band}` copied from the `xtr_` node. Each `crd_` is `{crd_id}`. Extras have no `state_` id — Body Roster appearance/dress lives on the `xtr_` itself. Do not invent a `state_`. |
| `prop_state[]` | yes | structured `{prop_id, mode_id}` in shot |
| `motion_phase` | yes | `<mov_id> anticipation|execution|aftermath` |
| `composition` | yes | the visible arrangement at the sampled instant **with the movement written into the bodies**: weight, stride, reach, turn, cloth and hair mid-motion; relational placement prose, not coordinates, and never a sequence of actions |
| `expression[]` | yes | one row per visible featured cast face: `{cast_id, expression, gaze}` -- the face as the renderer must draw it and what the eyes are on; may be empty only when no featured face is visible |
| `dialogue[]` | yes | `spk_` and/or `dlgx_` ids Beat placed on this event |
| `focus` | yes | what the eye lands on in this still |
| `palette_roles[]` | yes | which `vis_` roles appear, and where |
| `edges[]` | yes | `views` the faced place; `belongs_to` the container; `depicts` `evt_id`; `delivers` each `dialogue[]` id; `cites` the `mov_` in `motion_phase` |

Neutral base only -- no light/weather/mood/sound/blocking.

### Required edges (each `frame_`)

| `type` | `to` | When |
|------|------|------|
| `views` | faced `loc_` / `subloc_`, carrying `view` | always |
| `belongs_to` | this frame's `container_id` | always |
| `depicts` | this frame's `evt_id` | always |
| `delivers` | each `dialogue[]` id | when `dialogue[]` is non-empty |
| `cites` | the `mov_` named in `motion_phase` | when `motion_phase` names a `mov_` |

## A worked answer — `frame_agent`

```json
{
  "nodes": [
    {
      "cid": "frame_scene_0012_0001",
      "tags": {"wave": "6", "kind": "render", "scope": "full-feature", "authored_by": "frame_agent"},
      "container_id": "scene_0012",
      "delivery_order": 1,
      "evt_id": "evt_beat_scene_0012_0003_0001",
      "chr_ids": ["chr_0031"],
      "location": "subloc_harbour_countinghouse",
      "view": "rad_180",
      "shot": "detail",
      "angle": "level",
      "cast_age_state": [
        {"cast_id": "cast_ren", "age_id": "age_ren_grown", "state_id": "state_ren_walked_the_sea_wall", "condition_state_ids": []}
      ],
      "presence": [
        {"xtr_id": "xtr_clerk_harbour", "band": "adult"}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "motion_phase": "mov_chr_0031_0001 execution",
      "composition": "cast_ren's hand fills the lower half of frame, pressed flat over prop_ledger on the counter with the fingers still spreading from the slap; the cuff has ridden up the wrist; his body is cropped above the wrist; xtr_clerk_harbour stands mid behind the counter edge, leaning back from it.",
      "expression": [],
      "dialogue": ["dlgx_chr_0031_0001"],
      "focus": "the hand fixed on the closed ledger",
      "palette_roles": ["vis_tarnished_brass on the clasp", "vis_harbour_grey on the boards"],
      "edges": [
        {"to": "subloc_harbour_countinghouse", "type": "views", "view": "rad_180"},
        {"to": "scene_0012", "type": "belongs_to"},
        {"to": "evt_beat_scene_0012_0003_0001", "type": "depicts"},
        {"to": "dlgx_chr_0031_0001", "type": "delivers"},
        {"to": "mov_chr_0031_0001", "type": "cites"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
