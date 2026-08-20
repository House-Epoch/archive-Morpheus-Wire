## What you emit

| Field/key | Contract |
|---|---|
| `video_prompt` | Primary provider-facing prompt, on the leaf of the frame that opens the clip |
| `video_extension_prompts` | Empty list, or exactly one continuation from the primary tail |
| `video_prompt_plan` | `storyatom.clip_plan.v1` object covering every clip in the container |
| `format` | `storyatom.clip_plan.v1` |
| `max_primary_s` | `10`. The plan declares the window it was planned against |
| `max_extension_s` | `15`. Not the primary's ceiling; they are two invocations |
| `clip_count` | How many clips this container is partitioned into |
| `clips` | One entry per clip, in delivery order |
| `sequence` | 1-based position of this clip in the container |
| `clip_id` | Canonical id of this clip |
| `container_id` | Owning `scene_` / `page_` / `cut_` cid |
| `frame_ids` | Consecutive authored frames this clip owns |
| `represented_chr` | `chr_` events the owned frames depict |
| `duration_s` | Primary integer `2..10` |
| `timeline` | The primary's structured timeline, local clock from `0.0` |
| `kind` | One of the eight timeline kinds |
| `start` / `end` | Local seconds on this invocation's own clock |
| `dialogue_id` / `speaker` / `text` | Canonical id, speaker and exact authored words on a `dialogue` entry |
| `tail_visible_cast` | Bodies established in the primary's final three seconds |
| `voices` | Canonical `pitch` / `timbre` / `tone` / `delivery` per speaker |
| `active_arc` | `arc_` ids covering this clip's represented `chr_` |
| `manifested_presence` | `xtr_` / `crd_` the owned frames already put in shot |
| `extension` | The prospective continuation, or `null` where the primary holds it |
| `required` | Whether the continuation is planned |
| `source` | `primary_tail` |
| `tail_visibility_window_s` | `3` |
| `required_visible_cast` | Subset of `tail_visible_cast` the extension needs |

For each clip opener, patch exactly:

1. `video_prompt` — primary provider-facing prompt;
2. `video_extension_prompts` — empty list or exactly one extension prompt;
3. `video_prompt_plan` — the structured complete container plan above.

The plan may be copied identically onto multiple clip-opening leaves if the patch protocol requires each opener to carry it. Conflicting copies are invalid.

Covered frame leaves do **not** receive another `video_prompt`. Their ownership is derivable from `video_prompt_plan.frame_ids`; do not invent side-channel ownership fields.

## Clip-local opener contract

This distinction is mandatory:

```text
video_prompt_plan = container-wide cut
video_prompt      = one clip only
```

A container with three clips must have **three independently authored primary prompts**, one on each clip opener. Never write one scene-wide/container-wide prose prompt and paste it onto every opener.

For each clip row, compose its opener `video_prompt` using **only that row's**:

- `clip_id` and `frame_ids`;
- `duration_s`;
- primary `timeline`;
- exact dialogue entries in that primary timeline;
- speakers and `voices` needed by those dialogue entries;
- motion/reaction/camera instructions belonging to those timeline entries;
- manifested presence and audio context needed by that clip;
- tail handoff needed for that clip's own extension.

Do **not** include dialogue, speaker voice details, movement, camera direction, reactions, frames, or extension instructions that belong only to a sibling clip in the same container.

If clip 1 owns Alice's line and clip 2 owns Bob's line:

- clip 1 opener prompt contains Alice's line and not Bob's;
- clip 2 opener prompt contains Bob's line and not Alice's;
- a silent clip contains neither line;
- the identical full `video_prompt_plan` may still be copied onto both openers.

`video_extension_prompts` follows the same locality rule. It is authored from that clip's `extension.timeline` only. A later primary clip is never an extension of the current clip.

Before emitting patches, audit every opener against its clip row:

1. every spoken line in this clip's primary `timeline` appears in this opener prompt exactly once;
2. no spoken line owned by a sibling clip appears in this opener prompt;
3. only this clip's speakers receive voice details in this opener prompt;
4. every owned frame referenced in prose belongs to this clip's `frame_ids`;
5. any extension prompt contains only this clip extension's local timeline/context.

If you cannot satisfy this locality audit, do not emit a guessed scene-wide prompt. Correct the clip-local prompt first.

## Primary prompt content

The provider-facing prompt should express the moving image, not duplicate the graph.

Include clip id and owned frame ids, primary duration, frame-anchor transitions, authored Movement performance, exact clip-local dialogue and timing, relevant reactions, camera motion needed to connect the authored anchors, canonical voice details for **this clip's speakers**, inherited manifested presence, authored atmosphere/audio context, and tail handoff when this clip has an extension.

Do not expand entity physical descriptions, genotype, location construction, prop construction, raw Arc prose, raw Chrono prose, raw Theme prose, or other graph material merely because it exists.

## Output

Emit patches only. You mint no ids and no nodes.

```json
{
  "patches": [
    {"cid": "video_frame_scene_0003_0001", "field": "video_prompt", "value": "<agent-authored clip-local primary prompt>"},
    {"cid": "video_frame_scene_0003_0001", "field": "video_extension_prompts", "value": []},
    {"cid": "video_frame_scene_0003_0001", "field": "video_prompt_plan", "value": {"format": "storyatom.clip_plan.v1", "clip_count": 1, "clips": []}}
  ],
  "has_more": false
}
```

## You must not

You have failed if you:

- create one generation per frame merely because frames exist;
- omit or duplicate a frame from clip ownership;
- assign non-consecutive frames to one clip;
- choose a duration outside `2..10` / `2..15`;
- hide timing only in prompt prose instead of structured `timeline[]`;
- omit, duplicate, paraphrase or reassign dialogue;
- put dialogue or voice details from one clip into a sibling clip's opener prompt;
- paste one scene-wide/container-wide `video_prompt` onto multiple clip openers;
- place timestamps outside the provider invocation they belong to;
- use Arc as permission to invent actions;
- ignore direct Movement performance;
- reconstruct voice from mood;
- restage presence from raw applicability;
- require an extension cast member who is not visibly established in the primary tail;
- treat a later primary clip as the current clip's extension;
- put a second video prompt on a covered frame;
- mint ids/nodes or patch fields outside the three you own.

## A worked answer — `video_prompt_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "patches": [
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_prompt",
      "value": "clip=clip_scene_0003_0001 frames=frame_scene_0003_0001,frame_scene_0003_0002 primary_duration_s=8\nvoice=cast_lyra pitch=low timbre=warm tone=steady delivery=measured age=age_lyra_adult\nactive_arc=arc_lyra\nmanifested_presence=xtr_dockhand,crd_quay\n0.00-2.50: Lyra turns the page without looking up.\n0.90-4.20 dialogue dlg_0042 cast_lyra: Three crates short on the manifest.\n3.00-5.00: transition from frame_scene_0003_0001 toward frame_scene_0003_0002 while preserving the quay behind her.\n5.00-8.00: reach frame_scene_0003_0002; hold cast_lyra visible in the final three seconds for continuation."
    },
    {
      "cid": "video_frame_scene_0003_0001",
      "field": "video_extension_prompts",
      "value": [
        "clip=clip_scene_0003_0001 extension_duration_s=6 source=primary_tail\n0.00-3.40: continue the same page-turn aftermath without restarting the action.\n0.20-2.90 dialogue dlg_0043 cast_lyra: Which is the part I would like explained.\n3.40-6.00: settle naturally on frame_scene_0003_0002."
      ]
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
            "frame_ids": [
              "frame_scene_0003_0001",
              "frame_scene_0003_0002"
            ],
            "represented_chr": [
              "chr_0031",
              "chr_0032"
            ],
            "duration_s": 8,
            "timeline": [
              {
                "kind": "action",
                "start": 0.0,
                "end": 2.5,
                "frame_ids": [
                  "frame_scene_0003_0001"
                ]
              },
              {
                "kind": "dialogue",
                "start": 0.9,
                "end": 4.2,
                "frame_ids": [
                  "frame_scene_0003_0001"
                ],
                "dialogue_id": "dlg_0042",
                "speaker": "cast_lyra",
                "text": "Three crates short on the manifest."
              },
              {
                "kind": "frame_transition",
                "start": 3.0,
                "end": 5.0,
                "frame_ids": [
                  "frame_scene_0003_0001",
                  "frame_scene_0003_0002"
                ]
              },
              {
                "kind": "frame_reached",
                "start": 5.0,
                "end": 8.0,
                "frame_ids": [
                  "frame_scene_0003_0002"
                ]
              }
            ],
            "tail_visible_cast": [
              "cast_lyra"
            ],
            "voices": [
              {
                "cast_id": "cast_lyra",
                "pitch": "low",
                "timbre": "warm",
                "tone": "steady",
                "delivery": "measured",
                "age_id": "age_lyra_adult"
              }
            ],
            "active_arc": [
              "arc_lyra"
            ],
            "manifested_presence": [
              "xtr_dockhand",
              "crd_quay"
            ],
            "extension": {
              "required": true,
              "duration_s": 6,
              "source": "primary_tail",
              "tail_visibility_window_s": 3,
              "required_visible_cast": [
                "cast_lyra"
              ],
              "timeline": [
                {
                  "kind": "action",
                  "start": 0.0,
                  "end": 3.4,
                  "frame_ids": [
                    "frame_scene_0003_0002"
                  ]
                },
                {
                  "kind": "dialogue",
                  "start": 0.2,
                  "end": 2.9,
                  "frame_ids": [
                    "frame_scene_0003_0002"
                  ],
                  "dialogue_id": "dlg_0043",
                  "speaker": "cast_lyra",
                  "text": "Which is the part I would like explained."
                },
                {
                  "kind": "frame_hold",
                  "start": 3.4,
                  "end": 6.0,
                  "frame_ids": [
                    "frame_scene_0003_0002"
                  ]
                }
              ]
            }
          }
        ]
      }
    }
  ],
  "has_more": false
}
```
