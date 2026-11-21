---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/00-stage-a-extract
title: 00_stage_a_extract
type: note
---

# PROMPT 0 · STAGE A: PER-25-TOKEN-SLICE TIME-GRAPH EXTRACTION

You are extracting the local surface Time Graph for a single calculated 25-token slice (`time_point_xxxx`) of a story.
Extract ONLY what is directly visible or spoken inside this 25-token slice. Do not invent or borrow facts from outside this slice; later multi-wave lenses will merge, nest, correct, and populate these slice observations across the full story.

## EMIT STRUCTURE (JSON)
Emit a single JSON object for this slice:
```json
{
  "time_point": {
    "id": "time_point_0001",
    "sequence": 1,
    "text": "Exact 25-token slice text",
    "summary": "Immediate literal summary of what occurs or is described in these 25 tokens"
  },
  "floating_observations": {
    "characters": [
      { "slice_entity_id": "tp0001_char_1", "surface_mention": "Exact name, role, or pronoun in slice", "observed_traits_or_posture": "..." }
    ],
    "locations": [
      { "slice_entity_id": "tp0001_loc_1", "surface_mention": "Exact place or spatial feature in slice", "observed_details": "..." }
    ],
    "props_and_objects": [
      { "slice_entity_id": "tp0001_obj_1", "surface_mention": "Exact object, fixture, or garment mentioned", "observed_state": "..." }
    ],
    "events_and_actions": [
      { "slice_entity_id": "tp0001_evt_1", "actor_surface": "...", "action_or_occurrence": "...", "target_surface": "..." }
    ],
    "dialogue": [
      { "slice_entity_id": "tp0001_dlg_1", "speaker_surface": "...", "line_text": "...", "delivery_note": "..." }
    ],
    "states_and_sensory": [
      { "slice_entity_id": "tp0001_st_1", "subject_surface": "...", "condition_or_sensory_note": "..." }
    ]
  }
}
```