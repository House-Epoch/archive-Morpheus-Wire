---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/21-l5-arcs
title: 21_l5_arcs
type: note
---

# PROMPT 21 (12C) · LEVEL 5: ARCS (`arcs`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Arcs Lens** running over `Prefix C4`.
In `C0`, each 25-token slice saw a character only at one frozen 8-second moment. Now that `Prefix C3` has unified the canonical `Characters` and `Prefix C4` has organized the `Events` and `Narratives`, your job is to trace and **create** the Level 5 `arcs` nodes: the development and change of each featured character (or evolving entity) across time.

## 2. CORE ONTOLOGY
- **Arc Shapes**: A strong arc does not require a total personality reversal; it may be `transformation`, `adaptation`, `recognition`, `deterioration`, `recovery`, `hardened_commitment`, or `meaningful_stability_under_escalating_pressure` (when the world tests what the character refuses to surrender).
- Specify `from_state` (who they are at the start), `to_state` (who they are at the end), `arc_shape`, and the exact `turning_points[]` anchored to `time_points[]`.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "arcs": [
    {
      "id": "arc_character_may_lin",
      "type": "arcs",
      "level": 5,
      "character_id": "character_may_lin",
      "arc_shape": "transformation | adaptation | recognition | deterioration | recovery | commitment | tested_stability",
      "from_state": "Who the character is internally and externally when the story opens...",
      "to_state": "Who the character is when the story settles...",
      "turning_points": [
        { "moment": "...", "shift_in_character": "...", "time_points": ["time_point_0002"] }
      ],
      "born_from": ["character_may_lin", "narrative_main_thread", "theme_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```