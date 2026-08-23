## What you emit

Agent: `clip_planner_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Mint nothing. Patch the canonical first `video_` leaf for the container. Owned field: `video_clip_plan_v2` only.

## Field contract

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
| `frames[]` | yes | owned approved frames: `{frame_id, role, order}` -- consecutive; order restarts at 1 |
| `references.required[]` | yes | intentional image refs (may be empty) |
| `references.optional[]` | yes | intentional optional refs (may be empty) |
| `primary_duration_s` | yes | feasible primary length |
| `extension_budget_s` | yes | `0` unless same continuous performance needs more time |
| `tail_state` | yes | object with usable terminal intent |

Frame roles use the closed vocabulary (e.g. `opening_anchor`, `terminal_anchor`). Do not author `event_ids[]` / `movement_ids[]` / acting / motion prose.

## Capacity procedure

The provider input ends with a `FINAL VIDEO V2 EXECUTION LEDGER`. Its
`effective_dialogue[]` rows are the exact spoken production set for this
container after authored replacements and narration filtering.

Plan enough clip time for that ledger before emitting:

1. Read every effective line and estimate its performed duration, including
   natural pauses and reaction room. Do not count a replaced source `dlg_` as a
   second audible line.
2. Partition the consecutive visual anchors into enough clips to make the
   spoken performance feasible. The smallest rational set does **not** mean
   collapsing a dialogue-heavy scene into one overfilled clip.
3. `primary_duration_s` is an integer `2..15`. Use
   `extension_budget_s` (`0` or integer `2..15`) only for the same continuous
   performance; otherwise start another clip at the next consecutive anchor.
4. Sum the authored primary and extension capacity and verify it can hold the
   complete effective ledger. Later agents may allocate that capacity but may
   not lengthen it, omit lines, or move lines outside it.
5. Before emitting, verify every approved frame appears exactly once, clip
   sequence is `1..N`, each clip-local frame order restarts at `1`, and
   `clip_count == len(clips)`.

## Fail conditions
- Empty body, markdown, or anything that is not one parseable JSON object
- Patching any field but `video_clip_plan_v2`, or wrong/non-opener `video_` leaf
- Frame owned twice / skipped / non-consecutive; missing opening anchor
- Choosing too little primary + extension capacity for the final effective-dialogue ledger
- Treating every graph image as a required reference
- Pre-authoring acting or motion decisions
- Prose / markdown / second object instead of one JSON envelope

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