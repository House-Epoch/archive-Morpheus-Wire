## What you emit

Agent: `video_motion_agent`.

## Only output
Return exactly one JSON object matching the OUTPUT mandate. No markdown fence, no commentary, no preface/trailer, no second object. Emit only fields allowed by this contract plus the mandated envelope keys/diagnostics.

## Prerequisite

The assigned container must already provide:

- the canonical Wave 8 opener `video_` leaf you are allowed to patch;
- a complete `video_clip_plan_v2` on that leaf;
- a complete `video_acting_plan_v2` on that leaf;
- the Planner clip/frame/budget roster;
- the Acting ownership ledger;
- the rendered-anchor grid and exact frame-id mapping.

If any prerequisite is absent, malformed, belongs to another container, or disagrees with another prerequisite:

- emit no `video_motion_plan_v2` patch;
- report the prerequisite failure through the standard problem/diagnostic surface;
- do not invent a patch target, clip, duration, frame grouping, acting timing, anchor image, or motion context.

## You patch
Mint nothing. Patch the same canonical opener `video_` leaf. Owned field: `video_motion_plan_v2` only.

## Field contract

| Field | Req | Contents |
|------|-----|----------|
| `format` | yes | `storyatom.video_motion_plan.v2` |
| `container_id` | yes | owning container |
| `clips[]` | yes | exactly one motion row per Clip Planner clip |

### Each clip row

| Field | Req | Contents |
|------|-----|----------|
| `clip_id` | yes | existing Planner clip |
| `primary.direction` | yes | time-segmented photographed performance through the primary clock |
| `extension` | yes | `null` when extension budget is `0`; else `{direction}` when extension budget is present |

Do not emit `timeline[]`. Duration is not yours to set.

## Direction contract

`primary.direction` is the action half of the clip prompt. It must:

- start at `0` and end at the exact Planner primary duration;
- connect only this clip's owned rendered anchors, in Planner order;
- stage body/prop/environment/camera motion around Acting's authored spoken timing;
- preserve canonical cast identity, age, state/condition, place, props, presence, and anchor truth;
- stand alone without cross-clip continuity phrases;
- contain no dialogue quotation/paraphrase and no authoring IDs/tags/grid labels as picture content.

When extension budget is nonzero, `extension.direction` follows the same rules with its local clock restarting at `0`.

## Exact-ledger procedure

1. Validate every prerequisite before authoring anything.
2. Emit exactly one `clips[]` row for every Planner clip id, in Planner sequence, and no others.
3. Traverse only Planner-owned frame ids in their exact clip-local order.
4. Keep every primary time range inside the exact primary budget and every extension range inside the exact extension budget.
5. Use only Acting-owned spoken spans for that exact clip/segment as performance timing context. Do not quote or duplicate the words.
6. Preserve authored reaction room.
7. Before emitting, compare clip-id sets, ordered frame ownership, duration bounds, and prerequisite container ids for exact agreement.

## Fail conditions
- Attempting to patch without the canonical opener, complete Clip Planner plan, complete Acting plan, or rendered-anchor mapping
- Inventing/guessing a `video_` patch target, clip, duration, frame grouping, or acting timing
- Patching any field but `video_motion_plan_v2`
- Missing, duplicating, reordering, or inventing a Planner clip
- Regrouping, omitting, moving, or reordering Planner-authored clip frames
- Time ranges outside the corresponding local budget
- Quoting/paraphrasing dialogue or staging a line Acting did not assign to that clip/segment
- Direction that depends on another clip or contains no time ranges
- Redesigning anchors or inventing unsupported action/identity/state/place
- `extension: null` when extension budget is nonzero, or inventing extension when budget is zero
- Prose / markdown / second object instead of one JSON envelope

## A worked answer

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
              "direction": "0.00–1.20s Medium shot. Lyron holds the opening mark, body quiet, eyeline set. Camera holds.\n1.20–3.70s He crosses toward the chair as the spoken beat lands, coat moving naturally, hands easing.\n3.70–4.70s Silent reaction: shoulders settle, no step.\n4.70–8.00s Camera drifts with him as he reaches the chair, sits, and arrives at the terminal-anchor pose. Hold."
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