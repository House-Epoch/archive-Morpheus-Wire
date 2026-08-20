## Example output shape

Patch exactly one canonical `video_` leaf for this container: the leaf corresponding to the first frame in delivery order. Patch only `video_clip_plan_v2`.

The JSON below is an **example of the authored shape**, not a target that deterministic code will repair your response toward. Author every decision and value explicitly. If you omit or malformedly author a required value, downstream code reports the gap; it does not invent a replacement.

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_clip_plan_v2",
      "value": {
        "format": "storyatom.video_clip_plan.v2",
        "container_id": "scene_0003",
        "clip_count": 1,
        "clips": [
          {
            "clip_id": "clip_scene_0003_0001",
            "sequence": 1,
            "frames": [
              {"frame_id": "frame_scene_0003_0001", "role": "opening_anchor", "order": 1},
              {"frame_id": "frame_scene_0003_0002", "role": "terminal_anchor", "order": 2}
            ],
            "references": {
              "required": [],
              "optional": [
                {"reference_id": "frame_scene_0003_0001", "role": "opening_anchor", "required": false},
                {"reference_id": "frame_scene_0003_0002", "role": "terminal_anchor", "required": false},
                {"reference_id": "loc_counting_house", "role": "location_reference", "required": false}
              ]
            },
            "primary_duration_s": 8,
            "extension_budget_s": 0,
            "tail_state": {"intent": "hold the terminal emotional beat"}
          }
        ]
      }
    }
  ],
  "has_more": false
}
```

The example includes opening/terminal anchor images and a location image only to show possible optional conditioning. None is required. The exact authored details of the opening frame still enter the package even when both reference lists are empty.

## Completion audit

Before emitting, prove to yourself:
- every approved frame appears exactly once in `frames[]` ownership;
- every clip restarts `frames[].order` at `1` and increments it without gaps;
- no redundant `event_ids[]` or `movement_ids[]` are authored; packaging gathers them from exact owned frames;
- no clip owns non-consecutive frames;
- sequence and frame order match delivery order;
- each clip has exactly one opening anchor;
- later anchor roles are intentional;
- duration is feasible for the authored action and dialogue density;
- extension is used only when the same continuous performance needs more generated time;
- every clip carries explicit `references.required[]` and `references.optional[]`; every row is intentionally selected, grounded in that clip, uses the closed role vocabulary, carries the boolean matching its list, and appears in intentional transport order;
- no opening/intermediate/terminal frame, cast/state/extra, prop, or location image reference is added merely because it exists in the graph or belongs to the clip;
- a clip with no image-conditioning references is valid because its opening frame details are packaged separately as required semantic context;
- every non-zero `extension_budget_s` is an explicit continuation you expect Motion to write; `0` otherwise;
- no downstream acting/motion decision has been pre-authored here.

## How you will go wrong

You will go wrong by treating frames as independent videos, by becoming an acting/camera prompt writer, by treating clip ownership as provider-reference requiredness, or by assuming packaging will choose/rank references for you. Do none of those. Your answer is the cut: **what one continuous generated unit owns, which approved visual moments it must traverse, and which additional canonical references are actually useful to condition its execution.**
