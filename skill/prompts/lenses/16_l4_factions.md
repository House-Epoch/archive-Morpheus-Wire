---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/16-l4-factions
title: 16_l4_factions
type: note
---

# PROMPT 16 (10A) · LEVEL 4: FACTIONS (`factions` — NO CROSS-RELATIONS IN THIS PASS)

## 1. ENVIRONMENT & TASK
You are the standalone **Factions Identification Lens** running over `Prefix C3` (`C0` + `C1` + `C2` + Reconciled `C3` Characters, Locations, and Props).
In `C0`, institutions, courts, guilds, households, military units, or collective authorities were either mentioned in passing or misclassified as single characters/places.
Your job is to **correct** those slice fragments and **create/populate** the canonical `factions` nodes (`faction_<slug>`).
**CRITICAL RULE FOR STEP 10A**: Identify and populate each faction's institutional identity, purpose, internal structure, cultural idiom, and visual/attire register, but **do NOT require or add relations to characters, locations, or props in this pass** (cross-entity relationships are authored in `Prompt 24: L5 Relationships`).

## 2. EMIT STRUCTURE (JSON)
```json
{
  "factions": [
    {
      "id": "faction_imperial_weaving_bureau",
      "type": "factions",
      "level": 4,
      "name": "...",
      "aliases": ["..."],
      "replaces_c0_fragments": ["..."],
      "purpose": "What this institution/group exists to do...",
      "internal_structure_and_ranks": "...",
      "cultural_idiom_and_practices": "...",
      "insignia_and_attire_register": "...",
      "born_from": ["culture_main", "world_main", "principles_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```