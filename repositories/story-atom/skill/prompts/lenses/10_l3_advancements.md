---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/10-l3-advancements
title: 10_l3_advancements
type: note
---

# PROMPT 10 (6B.4) · LEVEL 3: ADVANCEMENTS (`advancements`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 Advancements Lens** running over `Prefix C1`.
In `C0`, 25-token slices mention individual tools, lamps, looms, weapons, or vehicles in passing. Your job is to **examine** those slice mentions and **create/populate** the canonical Level 3 `advancements` nodes: the development of technologies, crafts, infrastructure, and capabilities in this world.

## 2. CORE ONTOLOGY
- **Distinct from Era**: Level 2 `Era` names the historical or fictional period; Level 3 `Advancements` defines the concrete state of technology, craft, manufacturing, metallurgy/textiles, illumination, transport, and infrastructure—and what tools or methods do *not* exist yet.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "advancements": [
    {
      "id": "advancements_main",
      "type": "advancements",
      "level": 3,
      "name": "...",
      "technologies_and_crafts": ["..."],
      "infrastructure_and_manufacturing": "...",
      "capabilities_and_hard_ceilings": "What can be made/operated here vs. what does not exist.",
      "born_from": ["era_main", "principles_main", "world_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```