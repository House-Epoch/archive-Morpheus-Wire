---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/03-l2-setting
title: 03_l2_setting
type: note
---

# PROMPT 3 (6A.1) · LEVEL 2: SETTING (`setting`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 2 Setting Lens** running over `Prefix C1` (`C0` + `Genre` + `Theme`).
In `C0`, individual 25-token slices contain scattered, myopic backdrop notes ("wet stone", "lantern smoke", "courtyard wall") without a unified macro setting. Your job is to **correct and unify** those scattered spatial/environmental fragments into the canonical Level 2 `setting` foundation—defining the general circumstances and macro environment in which the story takes place.

## 2. CORE ONTOLOGY
- **General Circumstances & Macro Environment**: Define the geographic, climatic, ecological, social, and spatial envelope of the story.
- **Recurring Physical Truths**: What environmental conditions (climate, air, light, spatial density, maintenance, wear) act upon everything in this setting?
- **Temporal Anchor**: Anchor `Setting` to the `time_points[]` it spans (often the full story span) and link `born_from: ["genre_main", "theme_main"]`.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "setting": [
    {
      "id": "setting_main",
      "type": "setting",
      "level": 2,
      "name": "...",
      "general_circumstances": "...",
      "macro_environment_and_climate": "...",
      "recurring_physical_and_spatial_truths": ["..."],
      "story_time_envelope": "...",
      "diurnal_or_seasonal_progression": ["..."],
      "unifies_c0_slice_fragments": ["..."],
      "born_from": ["genre_main", "theme_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```