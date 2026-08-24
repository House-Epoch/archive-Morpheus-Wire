## What you emit

Agent: `frame_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`frame_` only -- `frame_<container_cid>_<nnnn>` (scene/page/cut). Never bare `frame_0913`. Never mint `evt_`, `panel_`, `mov_`, `dlg_`, `loc_`, or identity ids. Film: >=1 frame per event (2nd earned only). Comic/trailer: one frame per panel/shot.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `frame_scene_0012_0001` |
| `container_id` | yes | assigned `scene_` / `page_` / `cut_` |
| `delivery_order` | yes | viewer order inside this chunk, from 1 |
| `evt_id` | yes | film: `evt_`; comic: `panel_`; trailer: shot identity from cut |
| `location` | yes | `loc_` / `subloc_` |
| `view` | yes | exactly one orbital/radial slice the camera faces |
| `shot` | yes | `wide` / `full` / `medium` / `close` / `detail` |
| `angle` | yes | level / low / high / over-shoulder |
| `cast_age_state[]` | yes | structured `{cast_id, age_id, state_id, condition_state_ids}` for featured cast in shot |
| `presence[]` | yes | visible extras/crowds (may be empty). Each `xtr_` is `{xtr_id, band, state}` copied from the `xtr_` node (`band` + `dress`). Each `crd_` is `{crd_id}`. Bare id strings fail. |
| `prop_state[]` | yes | structured `{prop_id, mode_id}` in shot |
| `motion_phase` | yes | `<mov_id> anticipation|execution|aftermath` |
| `composition` | yes | relational placement prose -- not coordinates |
| `dialogue[]` | yes | `dlg_` / `dlgx_` ids delivered in this frame |
| `focus` | yes | what the eye lands on |
| `palette_roles[]` | yes | which `vis_` roles appear, and where |
| `edges[]` | yes | `views` the faced place; `belongs_to` the container; `depicts` `evt_id`; `delivers` each `dialogue[]` id; `cites` the `mov_` in `motion_phase` |

Neutral base only -- no light/weather/mood/sound/blocking. Second film frame must name a different phase and state why it was earned.

### Required edges (each `frame_`)

| `type` | `to` | When |
|------|------|------|
| `views` | faced `loc_` / `subloc_`, carrying `view` | always |
| `belongs_to` | this frame's `container_id` | always |
| `depicts` | this frame's `evt_id` | always |
| `delivers` | each `dialogue[]` id | when `dialogue[]` is non-empty |
| `cites` | the `mov_` named in `motion_phase` | when `motion_phase` names a `mov_` |

`cast_age_state[]`, `prop_state[]`, and `presence[]` stay fields. Do not invent edges from `mark[]`.

## Fail conditions
- Missing `view` / `views` edge; one frame spanning two slices
- Missing `belongs_to` to `container_id`; missing `depicts` to `evt_id`
- `dialogue[]` without matching `delivers` edges; `motion_phase` `mov_` without `cites`
- Undrawn event; unearned second frames everywhere or nowhere without tests
- Dialogue text in prose; inventing geography/variants/identity
- Cast or prop physical description in `composition` / `focus` — tags select the plate; location wrap prose is allowed
- `as before` / `same as last` / `still wearing` — each picture is a stateless prompt
- Baking wave-7 light/sound/position into the base
- Emptying applied presence on a close-up; inventing presence
- Bare `xtr_` id in `presence[]`; inventing `band` / `state` the `xtr_` node did not write
- Bare `frame_` id; prose / markdown / second object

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
      "location": "subloc_harbour_countinghouse",
      "view": "rad_180",
      "shot": "detail",
      "angle": "level",
      "cast_age_state": [
        {"cast_id": "cast_ren", "age_id": "age_ren_grown", "state_id": "state_ren_walked_the_sea_wall", "condition_state_ids": []}
      ],
      "presence": [],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "motion_phase": "mov_chr_0031_0001 execution",
      "composition": "Hand fills the lower half on the cover; counter runs off left; the man is out of frame above.",
      "dialogue": ["dlgx_chr_0031_0001"],
      "focus": "the knuckles that have not moved",
      "palette_roles": ["vis_tarnished_brass on the clasp", "vis_harbour_grey on the boards"],
      "edges": [
        {"to": "subloc_harbour_countinghouse", "type": "views", "view": "rad_180"},
        {"to": "scene_0012", "type": "belongs_to"},
        {"to": "evt_beat_scene_0012_0003_0001", "type": "depicts"},
        {"to": "dlgx_chr_0031_0001", "type": "delivers"},
        {"to": "mov_chr_0031_0001", "type": "cites"}
      ]
    },
    {
      "cid": "frame_scene_0012_0002",
      "tags": {"wave": "6", "kind": "render", "scope": "full-feature", "authored_by": "frame_agent"},
      "container_id": "scene_0012",
      "delivery_order": 2,
      "evt_id": "evt_beat_scene_0012_0003_0001",
      "location": "subloc_harbour_countinghouse",
      "view": "rad_000",
      "shot": "close",
      "angle": "level",
      "cast_age_state": [
        {"cast_id": "cast_sett", "age_id": "age_sett_grown", "state_id": "state_sett_good_coat", "condition_state_ids": []}
      ],
      "presence": [
        {"xtr_id": "xtr_second_clerk", "band": "adult", "state": "Short dark wool coat fastened high at the throat."}
      ],
      "prop_state": [],
      "motion_phase": "mov_chr_0031_0001 aftermath",
      "composition": "Earned second picture (reaction): Sett alone; answer is on his face after the ledger lands.",
      "dialogue": [],
      "focus": "Sett's face at the settle",
      "palette_roles": ["vis_harbour_grey on the door boards"],
      "edges": [
        {"to": "subloc_harbour_countinghouse", "type": "views", "view": "rad_000"},
        {"to": "scene_0012", "type": "belongs_to"},
        {"to": "evt_beat_scene_0012_0003_0001", "type": "depicts"},
        {"to": "mov_chr_0031_0001", "type": "cites"}
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```