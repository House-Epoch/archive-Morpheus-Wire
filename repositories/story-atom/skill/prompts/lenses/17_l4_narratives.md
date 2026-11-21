---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/17-l4-narratives
title: 17_l4_narratives
type: note
---

# PROMPT 17 (10B) · LEVEL 4: NARRATIVES (`narratives` — NESTED BEATS & TIME-POINTS, NO EXTERNAL RELATIONS YET)

## 1. ENVIRONMENT & TASK
You are the standalone **Narratives Identification Lens** running over `Prefix C3` in parallel with `10A Factions` and `10C Wardrobe`.
Narratives organize established story material and Level 3 `Events` across Time; they are a Level 4 organizer, not a Level 2 primitive.
Your job is to read the reconciled Level 3 `Events` (`Prompt 11`) and the 25-token `time_point` slices in `Prefix C3`, **pull them together** into coherent narrative threads (`narrative_<slug>`), and **nest** the events and 25-token time points into ordered dramatic `beats[]` inside each narrative thread.
**CRITICAL RULE FOR STEP 10B**: Identify narratives and their nested beat/time-point spines **without relating them to external character/faction nodes at this identification stage** (cross-entity relations are handled in Level 5).

## 2. EMIT STRUCTURE (JSON)
```json
{
  "narratives": [
    {
      "id": "narrative_main_thread",
      "type": "narratives",
      "level": 4,
      "title": "...",
      "spine_summary": "Causal and dramatic throughline of this narrative thread...",
      "resolution_status": "open | resolved | suspended",
      "beats": [
        {
          "beat_id": "beat_0001",
          "title": "...",
          "summary": "...",
          "is_key_dramatic_turn": true,
          "nested_event_ids": ["event_0001", "event_0002"],
          "time_points": ["time_point_0001", "time_point_0002"]
        }
      ],
      "born_from": ["theme_main", "genre_main", "event_0001"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```