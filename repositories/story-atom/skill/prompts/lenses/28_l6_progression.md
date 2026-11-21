---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/28-l6-progression
title: 28_l6_progression
type: note
---

# PROMPT 28 (14D) · LEVEL 6: PROGRESSION (`progression`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Progression Expression Lens** running over `Prefix C5`.
In `C0`, the 25-token slices are raw equal-sized text chunks (~25 tokens each), but dramatic time does not feel uniform—some moments stretch in suspense while others cut rapidly.
Your job is to author the canonical Level 6 `progression` nodes: how the expression of the story advances, paces, transitions, and sequences disclosures across the 25-token `time_points[]`, guided by Level 5 `Plot` (`Prompt 22`) and `Perspective / Viewer` (`Prompt 23`).

## 2. CORE ONTOLOGY
- **Pacing, Rhythm & Beat Transitions**: Define the temporal density, cut rhythm, hold duration, transition style between rooms/time points, and how `Viewer` transitions (`Unknowing -> Knowing`) are paced for maximum dramatic impact.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "progression": [
    {
      "id": "progression_0001",
      "type": "progression",
      "level": 6,
      "pacing_and_tempo": "...",
      "cut_and_transition_logic": "...",
      "disclosure_ordering_and_suspense_holds": "...",
      "time_point_span_progression": [
        { "time_point_id": "time_point_0001", "beat_rhythm": "...", "transition_to_next": "..." }
      ],
      "born_from": ["plot_main", "perspective_viewer_spine"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "populated_from_context"
    }
  ]
}
```