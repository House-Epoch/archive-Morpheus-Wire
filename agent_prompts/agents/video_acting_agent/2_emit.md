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

Union of assigned ids = complete spoken production set. Speakerless narration omitted. If `dlgx_.rewords` a `dlg_`, schedule the replacement once and not the source. No exact word rewrites; no clip/camera changes.

## Fail conditions
- Patching any field but `video_acting_plan_v2`
- Duplicate ownership; line in both primary and extension
- Unknown `clip_id`; timestamps outside budget; rewriting dialogue text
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