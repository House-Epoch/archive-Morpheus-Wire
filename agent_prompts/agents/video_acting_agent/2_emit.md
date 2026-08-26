## What you emit

Agent: `video_acting_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only fields allowed by this contract plus the mandated envelope keys/diagnostics.

## Prerequisite

The assigned container must already provide:

- the canonical Wave 8 opener `video_` leaf you are allowed to patch;
- a complete `video_clip_plan_v2` on that exact leaf;
- the Planner clip/frame/budget roster for this container;
- the `FINAL VIDEO V2 EXECUTION LEDGER` with `effective_dialogue[]`.

If any prerequisite is absent, malformed, belongs to another container, or contains unknown/incomplete clip ownership:

- emit no `video_acting_plan_v2` patch;
- report the prerequisite failure through the standard problem/diagnostic surface;
- do not invent a patch target, clip id, frame grouping, duration, or dialogue placement.

## You patch
Mint nothing. Patch the same canonical opener `video_` leaf as Clip Planner. Owned field: `video_acting_plan_v2` only.

## Field contract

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

The canonical `spk_` / `dlgx_` node remains the only source of exact words for each scheduled line. You do not copy or rewrite the text.

## Exact-ledger procedure

1. Validate the prerequisite opener and Clip Planner plan before authoring anything.
2. Copy every `effective_dialogue[].dialogue_id` (`spk_` or `dlgx_`) into `dialogue_ownership[]` exactly once. Copy no other dialogue id.
3. Never schedule both a source `spk_` and a `dlgx_` that explicitly `rewords` it.
4. Use only Planner-authored `clip_id` values, frame grouping/order, and `speech[]` placement. If the plan lists `speech[]`, copy each tag's `clip_id` and `segment` from that list.
5. Times are local to each `(clip_id, segment)` and restart at `0` for each new clip or extension. Space owned tags evenly at **fifteen words = ten seconds** (`slot_s = 10 × word_count ÷ 15`) as consecutive non-overlapping slots.
6. If a line still outruns the planner duration after that rate, keep the honest span and record the mismatch in `findings[]`.
7. Before emitting, compare the closed effective-dialogue id set with your ownership id set. They must match exactly.

## Fail conditions
- Attempting to patch without the canonical Wave 8 opener or complete `video_clip_plan_v2`
- Inventing/guessing a `video_` patch target, `clip_id`, duration, or frame grouping
- Patching any field but `video_acting_plan_v2`
- Duplicate ownership; line in both primary and extension
- Scheduling both a source `spk_` and its authored replacement
- Omitting any id from the final effective-dialogue ledger, or adding an id not in it
- Unknown `clip_id`; rewriting dialogue text
- Regrouping/reordering Planner-authored clip frames
- Treating times as scene-global instead of local to clip/segment
- Prose / markdown / second object instead of one JSON envelope

## A worked answer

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