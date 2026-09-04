---
aliases: [WP-11 S8 proof, vision review proof]
tags: [type/report, area/agent, area/media, project/morpheus-wire]
updated: 2026-09-03
---
# 2026-09-03 WP-11 S8 — review a picture (live proof)

Evidence for [[WP-11 Morpheus Assistant]] operation O2. The real vision seat
(`grok-4.3` through `xai_client.generate_json_with_images`) reviewed a
production frame from Strangers in the Night with the two plates it was
rendered from. LLM cost only, no media spend.

## Setup

Scratch project assembled from storage pulls: the graph projection,
`graph/production_state.json`, `frame_scene_0003_0003` (the dressing-room
two-shot) and the Bowen and Sinatra state plates.
`review_picture(project, "frame_scene_0003_0003", question="Are both men the right people? Name who is who.")`.

## What the model returned

```json
{
  "verdict": "ok",
  "summary": "Left figure matches cast_frank_sinatra reference; right figure matches cast_jimmy_bowen reference.",
  "entities_seen": [
    {"entity_id": "cast_frank_sinatra", "present": true, "matches_reference": true, "where": "left foreground at mirror table"},
    {"entity_id": "cast_jimmy_bowen", "present": true, "matches_reference": true, "where": "right midground near door"}
  ],
  "issues": [],
  "confidence": 0.9
}
```

Plates were sent as image 2 (Frank Sinatra) and image 3 (Jimmy Bowen), each
named in the prompt; the frame went first.

## Reading

The mechanics are proved: the tool hydrates the frame, finds and labels the
plates, calls the vision seat with the schema, and returns structured
findings the chat can act on.

The judgement itself is **advisory** ([[ADR-004 Verifiers are advisory]]).
On this frame a human reading (this session's audit of the reference
shipping) sees Sinatra's face on both men; the model rated both figures as
matching their plates at 0.9. The reviewer is useful for "who is in the
shot" and gross errors (missing or extra figures, wardrobe, text artifacts);
it is not yet a reliable judge of identity bleed between two suited men, and
the prompt should be tightened with a face-comparison instruction before the
verdict drives an automatic edit.

Fix found while proving: `frame_reference_ids` lists dict rows under
`props` on production graphs; the reviewer and the swap planner now read
`prop_id` from those rows instead of stringifying them.

Script: `scratchpad/proof_vision_review.py`.
