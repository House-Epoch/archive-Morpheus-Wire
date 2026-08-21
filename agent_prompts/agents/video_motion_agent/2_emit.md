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

## Exact-ledger procedure

The provider input ends with a `FINAL VIDEO V2 EXECUTION LEDGER`. It is the
closed execution contract:

1. Emit exactly one `clips[]` row for every `clip_budgets[].clip_id`, in the
   listed sequence, and no other clip.
2. Within each clip, traverse only `clip_budgets[].frames[]` in its listed
   clip-local `order`. The text registry and rendered image attachments use
   this same Planner-authored sequence. Do not regroup, reorder, omit, or move
   an anchor to another clip.
3. Keep every primary timeline entry inside `0..primary_duration_s`. Keep every
   extension entry inside `0..extension_budget_s`; extension time restarts at
   `0`.
4. Use only dialogue ids assigned to that exact clip and segment in
   `acting_ownership[]`. Do not quote, paraphrase, duplicate, move, or invent a
   line.
5. Acting owns spoken timing. Motion beats may surround or reference those
   spans but must not contradict them. Preserve the listed reaction room.
6. `extension` must be `null` exactly when `extension_budget_s == 0`; otherwise
   it must be an authored `{direction, timeline}` object.
7. Before emitting, compare clip-id sets and ordered frame-id lists, then check
   every timeline bound against
   the exact local budget.

## Fail conditions
- Patching any field but `video_motion_plan_v2`
- Missing, duplicating, reordering, or inventing a Planner clip
- Regrouping, omitting, moving, or reordering Planner-authored clip frames
- Referencing dialogue not assigned to the same clip and segment by Acting
- Timeline bounds outside the corresponding local primary/extension budget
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