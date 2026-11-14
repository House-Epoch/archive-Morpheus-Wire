---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/22-l5-plot
title: 22_l5_plot
type: note
---

# PROMPT 22 (12D) · LEVEL 5: PLOT (`plot`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Plot Lens** running over `Prefix C4`.
While Level 3 `Events` recorded chronological occurrences and Level 4 `Narratives` grouped threads, **Level 5 `Plot`** is the arranged causal and dramatic progression of events across the work (`"because of X, therefore Y, which forces Z"`).
Your job is to **synthesize and author** the canonical `plot` structure over `Prefix C4`.

## 2. CORE ONTOLOGY
- **Causal & Dramatic Architecture**: Articulate the inciting disturbance, causal chain of dramatic turns (`causal_beats[]`), midpoint/complication, climax, and resolution state, explicitly linking each beat to its canonical L3 `event_ids[]`, L4 `narrative_id`, and L1 `time_points[]`.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "plot": [
    {
      "id": "plot_main",
      "type": "plot",
      "level": 5,
      "dramatic_structure_summary": "...",
      "causal_beats": [
        {
          "plot_beat_id": "plot_beat_01",
          "dramatic_function": "inciting_disturbance | rising_complication | point_of_no_return | climax | resolution",
          "causal_logic": "Because [prior state/event], therefore [this turn occurs]...",
          "event_ids": ["event_0001"],
          "time_points": ["time_point_0001"]
        }
      ],
      "born_from": ["narrative_main_thread", "event_0001", "theme_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```