---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/07-l3-world
title: 07_l3_world
type: note
---

# PROMPT 7 (6B.1) · LEVEL 3: WORLD (`world`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 World Lens** running over `Prefix C1` in parallel with the other L2/L3 lenses.
In `C0`, individual 25-token slices show isolated physical surfaces without explaining the established reality they belong to. Your job is to **pull together** those scattered material clues and **create** the Level 3 `world` node(s): the established reality emerging from Setting, Era, Principles, and Tone.

## 2. CORE ONTOLOGY
- **History & Standing Reality**: What happened before the story opens that left behind the standing material, political, economic, and physical conditions of this world?
- **Material & Structural Coherence**: How is this world built, maintained, supplied, governed, and worn down by use?

## 3. EMIT STRUCTURE (JSON)
```json
{
  "world": [
    {
      "id": "world_main",
      "type": "world",
      "level": 3,
      "name": "...",
      "established_reality": "...",
      "historical_residue_and_standing_conditions": "...",
      "material_and_economic_fabric": "...",
      "unifies_c0_slice_details": ["..."],
      "born_from": ["setting_main", "era_main", "principles_main", "tone_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```