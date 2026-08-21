## What you emit

Agent: `video_acting_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Mint nothing. Patch the same canonical first `video_` leaf as Clip Planner. Owned field: `video_acting_plan_v2` only.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_acting_plan.v2` |
| `container_id` | yes | owning container |
| `dialogue_ownership[]` | yes | whole-scene spoken ledger |
| `findings[]` | yes | gaps/conflicts (may be empty) |

### Each `dialogue_ownership[]` row

| Field | Req | Contents |
|------|-----|----------|
| `dialogue_id` | yes | `dlg_` or `dlgx_` scheduled once |
| `clip_id` | yes | clip from Clip Planner |
| `segment` | yes | `primary` / `extension` |
| `speaker_id` | yes | canonical speaker |
| `start_s` | yes | start inside invocation budget |
| `end_s` | yes | end inside invocation budget |
| `delivery` | yes | performance manner |
| `reaction_after_s` | no | silent reaction room after the line |

## Exact-ledger procedure

The provider input ends with a `FINAL VIDEO V2 EXECUTION LEDGER`. Treat that
ledger—not the larger registry—as the closed input set for this emit:

1. Copy every `effective_dialogue[].dialogue_id` into
   `dialogue_ownership[]` exactly once. Copy no other dialogue id.
2. `effective_dialogue[]` has already removed a source `dlg_` when an authored
   `dlgx_.rewords` replaces it. Never schedule both the source and replacement.
3. `clip_budgets[]` is ordered by Planner clip `sequence`, and each
   `clip_budgets[].frames[]` is ordered by Planner's clip-local frame `order`.
   Treat that frame grouping and order as fixed context; do not regroup,
   reorder, or move an anchor to another clip.
4. Use only the listed `clip_budgets[].clip_id` and segment budgets. For every
   row, `0 <= start_s < end_s <=` that segment's exact budget.
5. Times are local to each `(clip_id, segment)`. They restart at `0` for a new
   clip or extension. Rows may overlap only when both performances truly
   overlap; then name the other dialogue id in `overlap_with[]`.
6. Leave audible reaction room where the budget permits. A line's
   `reaction_after_s` is duration, not an absolute timestamp, and must not push
   the performance beyond its segment budget.
7. Before emitting, count the ledger and your rows. The counts and id sets must
   match exactly. If the dialogue cannot fit, do not fabricate out-of-budget
   times or omit lines; report the conflict in `findings[]`.

Union of assigned ids = the complete effective spoken production set.
Speakerless narration is omitted. No exact word rewrites; no clip/camera
changes.

## Fail conditions
- Patching any field but `video_acting_plan_v2`
- Duplicate ownership; line in both primary and extension
- Scheduling both a source `dlg_` and the `dlgx_` that replaces it
- Omitting any id from the final effective-dialogue ledger, or adding an id not in it
- Unknown `clip_id`; timestamps outside budget; rewriting dialogue text
- Regrouping or reordering Planner-authored clip frames
- Treating times as scene-global instead of restarting inside each clip/segment
- Planning each clip in isolation and reusing another clip's line
- Prose / markdown / second object instead of one JSON envelope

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
            "dialogue_id": "dlg_0041",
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