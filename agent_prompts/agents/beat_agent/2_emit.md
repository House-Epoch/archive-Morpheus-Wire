## What you emit

Agent: `beat_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You mint
`beat_` and `evt_` only -- owned ids: `beat_<scene_cid>_<nnnn>`, `evt_<beat_cid>_<nnnn>`. Never bare `beat_0044` / `evt_0187`. Never mint `chr_`, `mov_`, `dlg_`, `dlgx_`, `scene_`, or composite pointer ids.

Every `events[]` id has one peer `evt_` node in the same `nodes[]`; every `evt_` is named by exactly one beat. Never nest event objects inside beats.

## Field contract

### `beat_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `beat_scene_0012_0003` |
| `scene_id` | yes | owning scene |
| `delivery_order` | yes | position within scene, from 1 |
| `intent` | yes | what this beat is for -- one prose line |
| `source_events[]` | yes | showcase `chr_` ids this beat opens |
| `events[]` | yes | `evt_` **ids** only, delivery order |
| `dialogue[]` | yes | `dlg_` / `dlgx_` delivered in this beat (may be empty) |
| `cast_present[]` | yes | `cast_` / `xtr_` / `crd_` |
| `movements[]` | yes | existing `mov_` ids |
| `turn` | yes | boolean -- scene pivot lands here |
| `edges[]` | yes | `belongs_to` scene; `cites` source `chr_` |

### `evt_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `evt_beat_scene_0012_0003_0001` |
| `delivery_order` | yes | position within beat, from 1 |
| `description` | yes | what is happening at this instant |
| `cast_age_state[]` | yes | `{cast_id, age_id, state_id, condition_state_ids}` -- exact ledger ids |
| `prop_state[]` | yes | `{prop_id, mode_id}` (may be empty) |
| `location` | yes | declared `loc_` / `subloc_` |
| `motion_phase` | yes | `<mov_id> anticipation|execution|aftermath` |
| `dialogue[]` | yes | ids from source `chr_.dialogue[]` / matching `dlgx_` only |
| `disclosure` | yes | what the audience gains (or "nothing new") |
| `edges[]` | yes | `belongs_to` owning beat |

Cover every showcase `chr_` in some beat's `source_events[]`. Place dialogue only from claimed `chr_.dialogue[]` (mode A).

## Fail conditions
- Nested `evt_` objects inside beats; id with no peer node (or orphan `evt_`)
- Bare / cross-piece numbering; inventing identity, motion, or dialogue text
- Dropping or adding unselected showcase `chr_`; padding to fill a guide
- Fusing two pivots into one beat; prose string instead of structured bindings
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `beat_agent`

```json
{
  "nodes": [
    {
      "cid": "beat_scene_0012_0003",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "scene_id": "scene_0012",
      "delivery_order": 3,
      "intent": "Sett is given the chance to take the ledger back, and does not take it.",
      "source_events": ["chr_0031", "chr_0032"],
      "events": [
        "evt_beat_scene_0012_0003_0001",
        "evt_beat_scene_0012_0003_0002"
      ],
      "dialogue": ["dlgx_chr_0031_0001", "dlg_0042"],
      "cast_present": ["cast_ren", "cast_sett"],
      "movements": ["mov_chr_0031_0001"],
      "turn": true,
      "edges": [
        {"to": "scene_0012", "type": "belongs_to"},
        {"to": "chr_0031", "type": "cites", "evidence": "ledger set down", "span": [412, 428]},
        {"to": "chr_0032", "type": "cites", "evidence": "the refusal", "span": [429, 437]}
      ]
    },
    {
      "cid": "evt_beat_scene_0012_0003_0001",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "delivery_order": 1,
      "description": "The ledger comes down on the counter and the hand does not leave it.",
      "cast_age_state": [
        {"cast_id": "cast_ren", "age_id": "age_ren_grown", "state_id": "state_ren_walked_the_sea_wall", "condition_state_ids": []}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "location": "subloc_harbour_countinghouse",
      "motion_phase": "mov_chr_0031_0001 anticipation",
      "dialogue": ["dlgx_chr_0031_0001"],
      "disclosure": "the debt is being called in tonight",
      "edges": [{"to": "beat_scene_0012_0003", "type": "belongs_to"}]
    },
    {
      "cid": "evt_beat_scene_0012_0003_0002",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "delivery_order": 2,
      "description": "Sett looks at the ledger, then away, and puts both hands flat on the counter.",
      "cast_age_state": [
        {"cast_id": "cast_sett", "age_id": "age_sett_grown", "state_id": "state_sett_good_coat", "condition_state_ids": []}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "location": "subloc_harbour_countinghouse",
      "motion_phase": "mov_chr_0031_0001 aftermath",
      "dialogue": ["dlg_0042"],
      "disclosure": "nothing new; it lands what the prior instant set up",
      "edges": [{"to": "beat_scene_0012_0003", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```