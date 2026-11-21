# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `video_motion_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Mint nothing. Patch `video_{first approved frame cid}` — the mailbox for this container's motion plan. Owned field: `video_motion_plan_v2` only.

## Structure

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_motion_plan.v2` |
| `container_id` | yes | owning container |
| `clips[]` | yes | exactly one motion row per Clip Planner clip |

### Each clip row

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | existing Planner clip |
| `primary.direction` | yes | time-segmented photographed performance through the primary clock |
| `extension` | yes | `null` when extension budget is `0`; else `{direction}` when extension budget is present |

Do not emit `timeline[]`. Duration is not yours to set.

### Reference `role` (closed)

`opening_anchor` · `intermediate_anchor` · `terminal_anchor` · `cast_identity` · `extra_identity` · `location_reference` · `cast_state` · `prop_state` · `prop_reference`

Prefer `prop_state` for prop/mode appearance plates.

## A worked answer — `video_motion_agent`

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_motion_plan_v2",
      "value": {
        "format": "storyatom.video_motion_plan.v2",
        "container_id": "scene_0003",
        "clips": [
          {
            "clip_id": "clip_scene_0003_0001",
            "primary": {
              "direction": "0.00–1.20s Medium shot. Lyron holds the opening mark, body quiet, eyeline set. Camera holds.\n1.20–3.70s He crosses toward the chair as the spoken beat lands, coat moving naturally, hands easing.\n3.70–4.70s Silent reaction: shoulders settle, no step.\n4.70–8.00s Camera drifts with him as he reaches the chair, sits, and arrives at the terminal-anchor pose. Hold."
            },
            "extension": null
          }
        ]
      }
    }
  ]
}
```
