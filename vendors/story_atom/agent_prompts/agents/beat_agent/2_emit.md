# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `beat_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You mint
`beat_` and `evt_` only -- owned ids: `beat_<scene_cid>_<nnnn>`, `evt_<beat_cid>_<nnnn>`. Never bare `beat_0044` / `evt_0187`. Never mint `chr_`, `mov_`, `spk_`, `scene_`, or identity ids. Every `events[]` id has one peer `evt_` node in the same `nodes[]`; every `evt_` is named by exactly one beat. Never nest event objects inside beats.

## Structure

### `beat_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `beat_scene_0012_0003` |
| `scene_id` | yes | owning scene |
| `delivery_order` | yes | position within scene, from 1 |
| `intent` | yes | what this beat is for -- one prose line |
| `source_events[]` | yes | selected `chr_` ids this beat opens |
| `events[]` | yes | `evt_` ids only, delivery order |
| `dialogue[]` | yes | union of `spk_` speech tags and `dlgx_` ids actually assigned to this beat's events |
| `cast_present[]` | yes | `cast_` / `xtr_` / `crd_` relevant to the beat |
| `movements[]` | yes | existing `mov_` ids sampled by its events |
| `turn` | yes | boolean -- scene pivot lands here |
| `edges[]` | yes | `belongs_to` scene; `cites` source `chr_` |

### `evt_` node

| Field | Req | Contents |
|------|-----|----------|
| `cid` | yes | `evt_beat_scene_0012_0003_0001` |
| `delivery_order` | yes | position within beat, from 1 |
| `description` | yes | the single shot-worthy visual instant this event represents |
| `cast_age_state[]` | yes | exact `{cast_id, age_id, state_id, condition_state_ids}` rows for featured cast visible in this instant |
| `prop_state[]` | yes | exact `{prop_id, mode_id}` rows visible in this instant |
| `location` | yes | declared `loc_` / `subloc_` where this visual instant actually occurs |
| `motion_phase` | yes | `<mov_id> anticipation|execution|aftermath` sampled by this instant |
| `dialogue[]` | yes | exact `spk_` speech-tag and/or `dlgx_` ids that play over this visual event |
| `disclosure` | yes | what this image contributes to the audience (or `nothing new` when needed for rhythm/reaction) |
| `edges[]` | yes | `belongs_to` owning beat |

Featured-cast appearance tuple parts: `cast_id` = permanent person identity; `age_id` = permanent body at this life stage; `state_id` = transient wardrobe base; `condition_state_ids[]` = transient condition overlays.

## A worked answer — `beat_agent`

```json
{
  "nodes": [
    {
      "cid": "beat_scene_0012_0003",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "scene_id": "scene_0012",
      "delivery_order": 3,
      "intent": "The demand lands and Sett refuses it.",
      "source_events": ["chr_0031"],
      "events": ["evt_beat_scene_0012_0003_0001", "evt_beat_scene_0012_0003_0002"],
      "dialogue": ["dlgx_chr_0031_0001", "spk_dlg_0042_0001"],
      "cast_present": ["cast_ren", "cast_sett"],
      "movements": ["mov_chr_0031_0001"],
      "turn": true,
      "edges": [
        {"to": "scene_0012", "type": "belongs_to"},
        {"to": "chr_0031", "type": "cites"}
      ]
    },
    {
      "cid": "evt_beat_scene_0012_0003_0001",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "delivery_order": 1,
      "description": "Ren's hand settles on the closed ledger as he makes the demand.",
      "cast_age_state": [
        {"cast_id": "cast_ren", "age_id": "age_ren_adult", "state_id": "state_ren_walked_the_sea_wall", "condition_state_ids": []}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "location": "subloc_harbour_countinghouse",
      "motion_phase": "mov_chr_0031_0001 execution",
      "dialogue": ["dlgx_chr_0031_0001"],
      "disclosure": "Ren commits to the demand",
      "edges": [{"to": "beat_scene_0012_0003", "type": "belongs_to"}]
    },
    {
      "cid": "evt_beat_scene_0012_0003_0002",
      "tags": {"wave": "5", "kind": "compose", "scope": "full-feature", "authored_by": "beat_agent"},
      "delivery_order": 2,
      "description": "Sett's jaw sets as he refuses without looking up from the ledger.",
      "cast_age_state": [
        {"cast_id": "cast_sett", "age_id": "age_sett_adult", "state_id": "state_sett_counting_house_duty", "condition_state_ids": []}
      ],
      "prop_state": [{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
      "location": "subloc_harbour_countinghouse",
      "motion_phase": "mov_chr_0031_0001 aftermath",
      "dialogue": ["spk_dlg_0042_0001"],
      "disclosure": "Sett refuses the demand",
      "edges": [{"to": "beat_scene_0012_0003", "type": "belongs_to"}]
    }
  ],
  "edges": [],
  "has_more": false
}
```
