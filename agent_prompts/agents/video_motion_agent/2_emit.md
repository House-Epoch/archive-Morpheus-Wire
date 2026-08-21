## What you emit

Agent: `video_motion_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Mint nothing. Patch the same canonical first `video_` leaf. Owned field: `video_motion_plan_v2` only.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_motion_plan.v2` |
| `container_id` | yes | owning container |
| `clips[]` | yes | exactly one motion row per Clip Planner clip |

### Each clip row

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | existing clip |
| `primary.direction` | yes | continuous performance through anchors |
| `primary.timeline[]` | yes | timed beats on the primary clock |
| `extension` | yes | `null` when budget is `0`; else `{direction, ...}` when `extension_budget_s >= 2` |

### Timeline entry (typical)

| Field | Req | Contents |
|------|-----|----------|
| `kind` | yes | e.g. `frame_hold` / `reaction` / `frame_transition` |
| `start_s` | yes | local seconds |
| `end_s` | yes | local seconds |
| `frame_ids[]` | no | anchors traversed |
| `dialogue_id` | no | id + timing only -- never quoted text |

Connect rendered anchors; do not redesign them. Leave reaction room for Acting timestamps.

## Fail conditions
- Patching any field but `video_motion_plan_v2`
- Generic i2v style prompt; quoting/paraphrasing dialogue
- Redesigning anchors; inventing unsupported action
- `extension: null` when budget `>= 2`, or inventing extension when budget `0`
- Crowding Acting timestamps with no reaction room
- Prose / markdown / second object instead of one JSON envelope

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
              "direction": "Hold opening-anchor profile; Lyron enters rear-left depth. During dlg_0041 he slows. Preserve a full silent reaction beat, then drift to the terminal anchor.",
              "timeline": [
                {"kind": "frame_hold", "start_s": 0.0, "end_s": 1.2, "frame_ids": ["frame_scene_0003_0001"]},
                {"kind": "reaction", "start_s": 3.7, "end_s": 4.7, "dialogue_id": "dlg_0041"},
                {"kind": "frame_transition", "start_s": 4.0, "end_s": 7.0, "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"]}
              ]
            },
            "extension": null
          }
        ]
      }
    }
  ],
  "has_more": false
}
```