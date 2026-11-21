---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/08-l3-culture
title: 08_l3_culture
type: note
---

# PROMPT 8 (6B.2) · LEVEL 3: CULTURE (`culture`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 Culture Lens** running over `Prefix C1`.
In `C0`, 25-token slices capture isolated gestures, forms of address, garments, or customs without connecting them into a lived way of life. Your job is to **harvest and unify** those cultural traces and **create/populate** the canonical Level 3 `culture` nodes: social customs, traditions, values, dress registers, and shared practices within that world.

## 2. CORE ONTOLOGY
- **Lived Way of Life**: Ask: *"If I lived among these people for a year, what repeated ways of living would I recognize as normal here? How does this culture show in what people wear, do, avoid, build, eat, expect, permit, celebrate, mourn, value, and take for granted?"*
- **Dress Registers (Load-Bearing for L5 Wardrobe)**: Explicitly populate the culture's clothing and grooming registers by class, occupation, gender, and occasion so downstream Character and Wardrobe prompts can clothe every person authentically.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "culture": [
    {
      "id": "culture_main",
      "type": "culture",
      "level": 3,
      "name": "...",
      "lived_way_of_life": "...",
      "social_customs_and_etiquette": ["..."],
      "traditions_values_and_taboos": ["..."],
      "material_and_craft_idiom": "...",
      "dress_registers_by_role_and_occasion": [
        { "register_name": "...", "who_wears_it": "...", "garment_and_grooming_spec": "..." }
      ],
      "born_from": ["setting_main", "era_main", "principles_main", "world_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```