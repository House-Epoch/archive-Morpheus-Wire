## Example output shape

Patch the same canonical first `video_` leaf. Patch only `video_motion_plan_v2`.

The JSON below is an **example shape**, not a deterministic correction target. Author the motion direction and timing yourself. If required structure is missing or malformed, downstream code reports it and refuses provider readiness rather than inventing a substitute.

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
              "direction": "Begin directly from the opening anchor with Lyra already motionless before the observation glass. Hold the quiet profile composition while Lyron enters gradually through the rear-left depth. During dlg_0041 he slows rather than stopping abruptly. After dlg_0041 preserve a full silent reaction beat; Lyra's eyes shift first, then her head follows. Begin a slow lateral drift toward the terminal anchor and settle into its composition near the end.",
              "timeline": [
                {"kind": "frame_hold", "start_s": 0.0, "end_s": 1.2, "frame_ids": ["frame_..._0001"]},
                {"kind": "reaction", "start_s": 3.7, "end_s": 4.7, "dialogue_id": "dlg_0041"},
                {"kind": "frame_transition", "start_s": 4.0, "end_s": 7.0, "frame_ids": ["frame_..._0001", "frame_..._0002"]}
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

## Completion audit

Before emitting:
- every clip in the Clip Planner has exactly one motion row;
- motion begins from and deliberately traverses the clip's anchor sequence;
- rendered anchors are connected, not redesigned;
- all action is supported by Movement/events/state truth;
- Acting timestamps have visible/reaction room;
- exact dialogue text never appears in your authoritative motion prose;
- primary/extension motion remains local to the correct invocation;
- every clip with `extension_budget_s >= 2` has an authored `extension.direction`; every clip with budget `0` has `extension: null`;
- tail state is usable for any authored continuation.

## How you will go wrong

You will go wrong by writing a generic image-to-video prompt that ignores the anchor sequence, or by repeating dialogue inside cinematic prose. Direct the **continuous moving performance between approved moments** and leave exact speech to Acting + canonical package dereferencing.
