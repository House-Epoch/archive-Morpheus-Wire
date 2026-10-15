# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `clip_planner_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Mint nothing. Patch `video_{first approved frame cid}` — the mailbox for this container's clip plan. Owned field: `video_clip_plan_v2` only.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_clip_plan.v2` |
| `container_id` | yes | owning `scene_` / `page_` / `cut_` |
| `clip_count` | yes | number of clips |
| `clips[]` | yes | one row per clip, delivery order |

### Each clip

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | `clip_<container>_<nnnn>` |
| `sequence` | yes | 1-based |
| `frames[]` | yes | the owned approved frame `{frame_id, role: opening_anchor, order: 1}`, plus at most one `{frame_id, role: terminal_anchor, order: 2}` when the next frame continues this picture (its `reuse` points here or up this chain) and the two frames carry one continuous exchange or action |
| `references.required[]` | yes | intentional canonical image refs (may be empty only when no bound visual identity/place/prop requires one) |
| `references.optional[]` | yes | intentional optional refs |
| `primary_duration_s` | yes | integer `2..10`; prefer `2` for quick visual beats |
| `extension_budget_s` | yes | `0` unless overflow speech or the same continuous performance needs more time |
| `speech[]` | yes | effective `spk_` / `dlgx_` ids this clip performs, delivery order |
| `tail_state` | yes | object with usable terminal intent |

`frames[]` rules: every clip opens on one approved frame (`role: opening_anchor`, `order: 1`) and every approved frame appears in exactly one clip. A clip may also own the next approved frame as `role: terminal_anchor`, `order: 2` when that frame continues this picture and the same exchange or action. Preserve approved frame order exactly, never skip a frame, never list the same `frame_id` twice, never own more than two. `clip_count` equals the number of clips, at most the approved frame count.

### Each `speech[]` row

| Field | Req | Contents |
|------|-----|----------|
| `dialogue_id` | yes | one `spk_` or `dlgx_` from `effective_dialogue[]` |
| `segment` | yes | `primary` or `extension` |

### Frame `role` (closed)

`opening_anchor` · `intermediate_anchor` · `terminal_anchor`

### Reference `role` (closed)

`opening_anchor` · `intermediate_anchor` · `terminal_anchor` · `cast_identity` · `extra_identity` · `location_reference` · `cast_state` · `prop_state` · `prop_reference`

Prefer `prop_state` for prop/mode appearance plates. Do not author `event_ids[]`, `movement_ids[]`, acting prose, or motion prose.

## A worked answer — `clip_planner_agent`

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_clip_plan_v2",
      "value": {
        "format": "storyatom.video_clip_plan.v2",
        "container_id": "scene_0003",
        "clip_count": 2,
        "clips": [
          {
            "clip_id": "clip_scene_0003_0001",
            "sequence": 1,
            "frames": [
              {"frame_id": "frame_scene_0003_0001", "role": "opening_anchor", "order": 1}
            ],
            "references": {
              "required": [
                {"reference_id": "state_ren_oilskin", "role": "cast_state", "required": true},
                {"reference_id": "mode_ledger_shut", "role": "prop_state", "required": true},
                {"reference_id": "loc_counting_house_orb_000", "role": "location_reference", "required": true}
              ],
              "optional": []
            },
            "primary_duration_s": 10,
            "extension_budget_s": 10,
            "speech": [
              {"dialogue_id": "spk_dlg_0041_0001", "segment": "primary"},
              {"dialogue_id": "spk_dlg_0042_0001", "segment": "extension"}
            ],
            "tail_state": {"intent": "hold the terminal emotional beat"}
          },
          {
            "clip_id": "clip_scene_0003_0002",
            "sequence": 2,
            "frames": [
              {"frame_id": "frame_scene_0003_0002", "role": "opening_anchor", "order": 1}
            ],
            "references": {
              "required": [
                {"reference_id": "state_ren_oilskin", "role": "cast_state", "required": true},
                {"reference_id": "loc_counting_house_orb_000", "role": "location_reference", "required": true}
              ],
              "optional": []
            },
            "primary_duration_s": 6,
            "extension_budget_s": 0,
            "speech": [],
            "tail_state": {"intent": "hold the single-frame reaction"}
          }
        ]
      }
    }
  ]
}
```
