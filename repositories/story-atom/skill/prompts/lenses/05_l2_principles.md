---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/05-l2-principles
title: 05_l2_principles
type: note
---

# PROMPT 5 (6A.3) · LEVEL 2: PRINCIPLES (`principles`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 2 Principles Lens** running over `Prefix C1`.
25-token slices in `C0` only record local effects—a character bowing in fear, a ritual prohibition, a spell misfiring, or an unforgiving physical hazard—without articulating the underlying law that caused them. Your job is to **diagnose** those slice effects and **create** the Level 2 `principles` nodes: the defining rules and characteristics of reality that visibly shape downstream things.

## 2. CORE ONTOLOGY
- **What `Principles` Owns**: Physical laws, supernatural laws, powers, deities, binding traditions, cultural rules, and other governing constraints of reality.
- **How Principles Shape Downstream Things**: Every Principle you emit must state not only the rule itself, but how it visibly constrains or forces downstream World conditions, Culture, Characters, and Conflicts.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "principles": [
    {
      "id": "principles_main",
      "type": "principles",
      "level": 2,
      "name": "...",
      "category": "physical_law | supernatural_law | power_or_deity | binding_tradition | cultural_rule | governing_constraint",
      "defining_rule_of_reality": "...",
      "what_is_possible_and_impossible": "...",
      "how_it_visibly_shapes_downstream_things": ["..."],
      "evidenced_by_c0_slices": ["time_point_0001"],
      "born_from": ["genre_main", "theme_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```