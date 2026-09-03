# OUTPUT ONLY

Output only correct, syntax-parsable JSON of this demanded output. No other text or response.

## What you emit

Agent: `video_performance_agent`.

## Naming and tags
- Mint only the namespaces named below; use the stated id forms.
- Existing registry `cid`s, names, and identity tags are unaltered: copy them byte-for-byte. Do not respell, re-slug, or invent near matches.

## You patch
Mint nothing. Patch `video_{first approved frame cid}` — the mailbox for this container's acting and motion plans — twice in the same answer: once with field `video_acting_plan_v2`, once with field `video_motion_plan_v2`. Each field is patched exactly once.

## Structure

### `video_acting_plan_v2` value

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_acting_plan.v2` |
| `container_id` | yes | owning container |
| `dialogue_ownership[]` | yes | whole-scene spoken ledger |
| `findings[]` | yes | timing gaps/conflicts (may be empty) |

#### Each `dialogue_ownership[]` row

| Field | Req | Contents |
|------|-----|----------|
| `dialogue_id` | yes | `spk_` speech tag or `dlgx_` line scheduled once |
| `clip_id` | yes | existing Clip Planner clip |
| `segment` | yes | `primary` / `extension` |
| `speaker_id` | yes | canonical speaker |
| `start_s` | yes | local start on clip/segment clock |
| `end_s` | yes | local end: `start_s + words ÷ 2.5`, widened only by authored internal pauses; a spoken line lands between **2.0 and 3.2 words per second** (a shouted single word or a whispered fragment may sit outside). Never stretch a line to fill the clip; may exceed the planner estimate when the words need it |
| `delivery` | yes | performance manner |
| `reaction_after_s` | no | silent reaction room after the line |
| `pause_before_s` | no | authored silent beat before the line begins, on the same local clock |
| `overlap_with[]` | no | `dialogue_id`s this line audibly overlaps; only when the canonical `dlg_` / `dlgx_` carries `overlaps[]` |

The canonical `spk_` / `dlgx_` node remains the only source of exact words for each scheduled line.

Overlap is declared, never implied: two rows whose timestamps overlap without `overlap_with` naming each other are rejected.

This plan has no `references[]`. Image-conditioning roles (`prop_state`, `cast_state`, location plates) belong to Clip Planner.

### `video_motion_plan_v2` value

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_motion_plan.v2` |
| `container_id` | yes | owning container |
| `clips[]` | yes | exactly one motion row per Clip Planner clip |

#### Each clip row

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | existing Planner clip |
| `primary.direction` | yes | time-segmented photographed performance through the primary clock |
| `extension` | yes | `null` when extension budget is `0`; else `{direction}` when extension budget is present |

Do not emit `timeline[]`. Duration is not yours to set.

#### Reference `role` (closed)

`opening_anchor` · `intermediate_anchor` · `terminal_anchor` · `cast_identity` · `extra_identity` · `location_reference` · `cast_state` · `prop_state` · `prop_reference`

Prefer `prop_state` for prop/mode appearance plates.

## A worked answer — `video_performance_agent`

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
          },
          {
            "dialogue_id": "spk_dlg_0042_0001",
            "clip_id": "clip_scene_0003_0001",
            "segment": "extension",
            "speaker_id": "cast_lyra",
            "start_s": 0.8,
            "end_s": 2.6,
            "delivery": "low and level, the answer given without looking up",
            "pause_before_s": 0.8
          }
        ],
        "findings": []
      }
    },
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
              "direction": "0.00–1.20s Medium shot. Lyron holds the opening mark beside the chair, body quiet, eyeline set on Lyra. Camera holds.\n1.20–3.70s He speaks while crossing halfway toward her, coat moving naturally, one hand easing from his side.\n3.70–4.70s Silent reaction room: Lyra's shoulders settle, no step yet.\n4.70–5.50s A brief hesitation before she answers; her gaze stays down.\n5.50–7.30s She speaks without looking up, weight still on the same foot. Camera drifts slightly with Lyron as he stops an arm's length away.\n7.30–8.00s Both settle into the terminal positions. Hold."
            },
            "extension": {
              "direction": "0.00–0.80s Lyron remains an arm's length from Lyra, opening state restated; her gaze still lowered.\n0.80–2.60s She finishes the exchange, speaking low and level; he stays still, listening.\n2.60–3.00s He nods once, unhurried. Hold the closing beat."
            }
          }
        ]
      }
    }
  ],
  "has_more": false
}
```
