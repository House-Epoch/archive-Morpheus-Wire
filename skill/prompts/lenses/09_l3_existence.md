---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/09-l3-existence
title: 09_l3_existence
type: note
---

# PROMPT 9 (6B.3) · LEVEL 3: EXISTENCE (`existence`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 Existence Lens** running over `Prefix C1`.
In `C0`, 25-token slices mention individual people, animals, or entities, sometimes confusing an individual's personal traits (a scar, tall stature, a tool) with what kind of being they are. Your job is to **correct** that confusion and **create** the canonical Level 3 `existence` nodes defining what categories of things and beings can exist in this world—including species and beings, organic, inorganic, artificial, and supernatural as applicable.

## 2. CORE ONTOLOGY
- **Define the Kind, Never the Individual**: Separate species/category truths from individual character variation.
- **Coherent Morphology & Limits**: For each category of existence (e.g., humans, specific creatures, artificial constructs, supernatural beings), define its ontological category (`organic | inorganic | artificial | supernatural`), shared morphology/scale, sensory and physical capabilities, bodily limits, and life stages.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "existence": [
    {
      "id": "existence_human",
      "type": "existence",
      "level": 3,
      "name": "...",
      "ontological_category": "organic | inorganic | artificial | supernatural",
      "shared_morphology_and_scale": "...",
      "capabilities_and_limits": "...",
      "life_and_maturation_stages": ["..."],
      "born_from": ["principles_main", "world_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```