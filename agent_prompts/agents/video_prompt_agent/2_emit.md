## What you emit

Agent: `video_prompt_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only the fields named in this contract (plus the mandated envelope keys).

## You patch
Mint nothing. On each clip-opening `video_` leaf, patch exactly: `video_prompt`, `video_extension_prompts`, `video_prompt_plan`. Covered non-opener frames get no `video_prompt`.

## Field contract

### Patch fields

| Field | Req | Contents |
|------|-----|----------|
| `video_prompt` | yes | clip-local primary provider prompt (string) |
| `video_extension_prompts` | yes | `[]` or exactly one continuation string |
| `video_prompt_plan` | yes | container-wide `storyatom.clip_plan.v1` object |

`video_prompt_plan` = whole container cut. `video_prompt` = one clip only. Never paste one scene-wide prompt onto every opener.

### `video_prompt_plan` value

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.clip_plan.v1` |
| `max_primary_s` | yes | `10` |
| `max_extension_s` | yes | `15` |
| `clip_count` | yes | partition size |
| `clips[]` | yes | delivery-ordered clip rows |

### Each plan clip

| Field | Req | Contents |
|------|-----|----------|
| `sequence` | yes | 1-based |
| `clip_id` | yes | clip id |
| `container_id` | yes | owner |
| `frame_ids[]` | yes | consecutive owned frames |
| `represented_chr[]` | yes | depicted `chr_` |
| `duration_s` | yes | primary integer `2..10` |
| `timeline[]` | yes | structured primary clock from `0.0` |
| `tail_visible_cast[]` | yes | bodies in final ~3s |
| `voices[]` | yes | pitch/timbre/tone/delivery per speaker |
| `active_arc[]` | yes | covering `arc_` ids |
| `manifested_presence[]` | yes | in-shot `xtr_` / `crd_` |
| `extension` | yes | continuation object or `null` |

### Each timeline entry

| Field | Req | Contents |
|------|-----|----------|
| `kind` | yes | `action` / `dialogue` / `reaction` / `camera_motion` / `frame_hold` / `frame_transition` / `frame_reached` / `cut` |
| `start` | yes | local seconds from `0.0` |
| `end` | yes | local seconds, `>= start` |
| `frame_ids[]` | cond | frames this entry holds, moves between, or reaches |
| `dialogue_id` | cond | canonical `spk_` / `dlgx_` when `kind` is dialogue |
| `speaker` | cond | speaking `cast_` when `kind` is dialogue |
| `text` | cond | exact authored line when `kind` is dialogue |

Extension uses `source: primary_tail`, `tail_visibility_window_s: 3`.

## Fail conditions
- Patching fields outside the three owned; prompt on covered frames
- Sibling-clip dialogue/voice/motion inside an opener prompt
- Non-consecutive / omitted / duplicated frame ownership
- Timing only in prose (missing structured `timeline[]`)
- Treating a later primary clip as this clip's extension
- Prose / markdown / second object instead of one JSON envelope

## A worked answer — `video_prompt_agent`

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_prompt",
      "value": "clip=clip_scene_0003_0001 frames=frame_scene_0003_0001,frame_scene_0003_0002 primary_duration_s=8\n0.00-2.50: Lyra turns the page.\n0.90-4.20 dialogue spk_dlg_0042_0001 cast_lyra: Three crates short on the manifest.\n5.00-8.00: hold frame_scene_0003_0002."
    },
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_extension_prompts",
      "value": []
    },
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_prompt_plan",
      "value": {
        "format": "storyatom.clip_plan.v1",
        "max_primary_s": 10,
        "max_extension_s": 15,
        "clip_count": 1,
        "clips": [
          {
            "sequence": 1,
            "clip_id": "clip_scene_0003_0001",
            "container_id": "scene_0003",
            "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"],
            "represented_chr": ["chr_0031"],
            "duration_s": 8,
            "timeline": [
              {"kind": "action", "start": 0.0, "end": 2.5, "frame_ids": ["frame_scene_0003_0001"]},
              {"kind": "dialogue", "start": 0.9, "end": 4.2, "frame_ids": ["frame_scene_0003_0001"], "dialogue_id": "spk_dlg_0042_0001", "speaker": "cast_lyra", "text": "Three crates short on the manifest."},
              {"kind": "frame_reached", "start": 5.0, "end": 8.0, "frame_ids": ["frame_scene_0003_0002"]}
            ],
            "tail_visible_cast": ["cast_lyra"],
            "voices": [{"cast_id": "cast_lyra", "pitch": "low", "timbre": "warm", "tone": "steady", "delivery": "measured", "age_id": "age_lyra_adult"}],
            "active_arc": ["arc_lyra"],
            "manifested_presence": [],
            "extension": null
          }
        ]
      }
    }
  ],
  "has_more": false
}
```