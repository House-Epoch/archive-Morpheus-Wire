---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/04-l2-era
title: 04_l2_era
type: note
---

# PROMPT 4 (6A.2) · LEVEL 2: ERA (`era`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 2 Era Lens** running over `Prefix C1`.
In `C0`, period clues are often scattered across isolated slices (an honorific in slice 2, a coin or textile in slice 9). Your job is to **pull together** every period clue across `C0` and `C1` to **create and populate** the canonical Level 2 `era` node defining the historical or fictional period and its recognizable context (such as mid-Ming Dynasty).

## 2. CORE ONTOLOGY
- **Era vs. Advancements**: `Era` is the historical or fictional period and its recognizable epochal context (reign, century, historical moment, political/generational mood). Keep it strictly distinct from technological or craft capabilities (which belong to Level 3 `Advancements`).
- **Context Synthesis (`Populate`)**: If the source does not name an explicit calendar date, deduce and populate the precise recognizable historical or fictional period from the lexical, cultural, and material clues in `C0`/`C1` (`"evidence": "populated_from_context"`).

## 3. EMIT STRUCTURE (JSON)
```json
{
  "era": [
    {
      "id": "era_main",
      "type": "era",
      "level": 2,
      "period_name": "...",
      "historical_or_fictional_context": "...",
      "epochal_and_generational_markers": ["..."],
      "unifies_c0_slice_clues": ["..."],
      "born_from": ["genre_main", "theme_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```