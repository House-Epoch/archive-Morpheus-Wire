---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/19-l5-goals
title: 19_l5_goals
type: note
---

# PROMPT 19 (12A) · LEVEL 5: GOALS (`goals`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 5 Goals Lens** running over `Prefix C4` (`C0..C3` + `Factions`, `Narratives`, `Wardrobe`).
In `C0`, 25-token slices only see immediate micro-actions ("she reached for the lamp", "he barred the door") without articulating the overarching desired outcomes driving those actions.
Your job is to **correct** shortsighted slice intent guesses and **create/populate** the canonical Level 5 `goals` nodes: the desired outcomes of canonical `Characters` (`C3`) or `Factions` (`C4`) across time.

## 2. CORE ONTOLOGY
- Distinguish `super_objective` (the overarching outcome the actor wants across the story) from `immediate_scene_goal` (what they are trying to achieve in a specific span of `time_points`).
- Anchor every Goal to its owning canonical `actor_id` (`character_<slug>` or `faction_<slug>`), what is at stake if it fails, and how it evolves across `time_points[]`.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "goals": [
    {
      "id": "goal_may_lin_finish_imperial_robe",
      "type": "goals",
      "level": 5,
      "actor_id": "character_may_lin",
      "goal_tier": "super_objective | immediate_beat_goal",
      "desired_outcome": "...",
      "why_it_matters_and_stakes": "...",
      "how_it_shifts_across_time": "...",
      "born_from": ["character_may_lin", "narrative_main_thread"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```