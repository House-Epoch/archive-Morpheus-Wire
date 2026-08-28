# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `video_acting_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Mint nothing. Patch `video_{first approved frame cid}` — the mailbox for this container's acting plan. Owned field: `video_acting_plan_v2` only.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_acting_plan.v2` |
| `container_id` | yes | owning container |
| `dialogue_ownership[]` | yes | whole-scene spoken ledger |
| `findings[]` | yes | timing gaps/conflicts (may be empty) |

### Each `dialogue_ownership[]` row

| Field | Req | Contents |
|------|-----|----------|
| `dialogue_id` | yes | `spk_` speech tag or `dlgx_` line scheduled once |
| `clip_id` | yes | existing Clip Planner clip |
| `segment` | yes | `primary` / `extension` |
| `speaker_id` | yes | canonical speaker |
| `start_s` | yes | local start on clip/segment clock |
| `end_s` | yes | local end; may exceed planner estimate when natural delivery requires it |
| `delivery` | yes | performance manner |
| `reaction_after_s` | no | silent reaction room after the line |

The canonical `spk_` / `dlgx_` node remains the only source of exact words for each scheduled line.

### Reference `role` (closed)

`opening_anchor` · `intermediate_anchor` · `terminal_anchor` · `cast_identity` · `extra_identity` · `location_reference` · `cast_state` · `prop_state` · `prop_reference`

Prefer `prop_state` for prop/mode appearance plates.

## A worked answer — `video_acting_agent`

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_acting_plan_v2",
      "value": {
        "format": "storyatom.video_acting_plan.v2",
        "container_id": "scene_0003",
        "dialogue_ownership": [
          {
            "dialogue_id": "spk_dlg_0041_0001",
            "clip_id": "clip_scene_0003_0001",
            "segment": "primary",
            "speaker_id": "cast_lyron",
            "start_s": 1.2,
            "end_s": 3.7,
            "delivery": "quietly, concerned, without forcing her attention",
            "reaction_after_s": 1.0
          }
        ],
        "findings": []
      }
    }
  ],
  "has_more": false
}
```
