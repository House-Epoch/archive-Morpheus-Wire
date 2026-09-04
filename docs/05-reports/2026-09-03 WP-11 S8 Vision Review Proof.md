---
aliases: [WP-11 S8 proof, vision review proof]
tags: [type/report, area/agent, area/media, project/morpheus-wire]
updated: 2026-09-03
---
# 2026-09-03 WP-11 S8 — review a picture (live proof)

Evidence for [[WP-11 Morpheus Assistant]] operation O2. The real vision seat
(`grok-4.3` through `xai_client.generate_json_with_images`) reviewed a
production frame from Strangers in the Night. LLM cost only, no media spend.

## Setup

Scratch project assembled from storage pulls: the graph projection,
`graph/production_state.json`, `frame_scene_0003_0003` (the dressing-room
two-shot, which a human reads as Sinatra's face on both men) and the Bowen and
Sinatra state plates.
`review_picture(project, "frame_scene_0003_0003", question="Are both men the right people? Name who is who.")`.

## Run 1 — plates and prompt only: wrong

With the frame, the two plates and the render prompt, the model rated both
figures as matching at 0.9 and even reported a fedora on the right-hand man.
There is no fedora in the picture. Given expectations before it looked, it saw
what it expected.

## Run 2 — the full story slice, observe first: right

Two changes, both now in the code:

1. **The full slice** (`pipeline/storyatom/context_slice.py`): for each
   expected character the cast colouring and description, the age node
   (build, height relative to the other, face, hair, marks), the state
   wardrobe for this shot, and the blocking mark that places them; plus the
   location, scene, event and dialogue. The same slice is on the agent's
   `get_frame_context` tool under `context`.
2. **Observe, then judge.** Pass 1 sees only the frame and is told nothing
   ("describe every human figure; do not identify anyone"). Pass 2 gets the
   plates, the slice and pass 1's observations as the facts about the pixels.

Pass 1 observed the right-hand figure as: headwear none, hair dark short,
face angular, build slim, height similar to the left figure. Pass 2:

```json
{
  "verdict": "needs_edit",
  "summary": "Left figure matches Frank Sinatra reference (slicked-back hair, angular face, no hat, left position). Right figure is present but does not match Jimmy Bowen (missing fedora, angular face instead of oval, similar height/build to left figure instead of shorter/compact).",
  "entities_seen": [
    {"entity_id": "cast_frank_sinatra", "present": true, "matches_reference": true, "where": "left foreground at mirror table"},
    {"entity_id": "cast_jimmy_bowen", "present": true, "matches_reference": false, "where": "right midground near door",
     "note": "no fedora, angular face instead of oval, similar height to Sinatra instead of shorter compact build"}
  ],
  "issues": [
    {"kind": "wardrobe", "description": "Jimmy Bowen missing fedora required by reference and wardrobe description"},
    {"kind": "identity_mismatch", "description": "Right figure does not match Jimmy Bowen face, hair style, or physiology"}
  ],
  "suggested_edit_prompt": "Replace the man on the right side of the frame (standing near the door) with the exact face, black short neatly combed hair, olive skin, compact square-shouldered build, and fedora from the Jimmy Bowen reference plate while keeping his dark suit, white shirt, tie, position, and pose unchanged.",
  "confidence": 0.85
}
```

That is the proper assessment: the figure in Bowen's blocking position is not
Bowen, and the edit instruction targets that figure and nothing else. It
stopped short of naming the face as Sinatra's (pass 1 reported no shared
face), so `duplicate_identity` was not raised; `identity_mismatch` on Bowen is
the actionable flag and feeds O6 directly.

## Bug found while proving

`StoryAtomGraph.frame_reference_ids` parsed every cast row as text. Production
frames carry `cast_age_state` as dict rows, so each row also produced a bogus
"cast" whose id was the stringified dict. Fixed in `graph_handle.py` (dict rows
are read by key; prop rows likewise). Every reader of `frame_reference_ids`
(swap planner, reviewer, reference paths) benefits.

Script: `scratchpad/proof_vision_review.py`.
