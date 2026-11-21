---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/20-l5-conflicts
title: 20_l5_conflicts
type: note
---

# PROMPT 20 (12B) · LEVEL 5: CONFLICTS (`conflicts`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Conflicts Lens** running over `Prefix C4` in parallel with `12A Goals`, `12C Arcs`, `12D Plot`, `12E Perspective`, and `12F Relationships`.
In `C0`, 25-token slices capture surface friction (an argument, a locked door, a trembling hand) in isolation. Your job is to **pull together** those surface frictions and **create/populate** the canonical Level 5 `conflicts` nodes: opposition between incompatible forces, conditions, desires, or states.

## 2. CORE ONTOLOGY (SIX LEVELS RULE)
- **Conflict Can Pre-Exist Narrative**: Remember the Six Levels specification: *Conflict can exist before a fully formed narrative; it may arise directly from governing Level 2 `Principles`, circumstances (`Setting`/`World`), and actor desires (`Goals`).*
- For each Conflict, define the opposing forces (`actor_ vs. actor_`, `actor_ vs. principle_`, `actor_ vs. world_condition`, or `internal division`), the pressure escalations across `time_points[]`, and what makes the two sides irreconcilable without cost.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "conflicts": [
    {
      "id": "conflict_artisan_perfection_vs_imperial_deadline",
      "type": "conflicts",
      "level": 5,
      "name": "...",
      "conflict_kind": "interpersonal | institutional | principle_constraint | environmental | internal",
      "opposing_forces": ["character_may_lin", "faction_imperial_weaving_bureau", "principles_main"],
      "incompatible_conditions_or_desires": "...",
      "escalations_across_time": [
        { "escalation": "...", "time_points": ["time_point_0001"] }
      ],
      "born_from": ["principles_main", "world_main", "character_may_lin"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```