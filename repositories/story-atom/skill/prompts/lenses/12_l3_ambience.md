---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/12-l3-ambience
title: 12_l3_ambience
type: note
---

# PROMPT 12 (6B.6) · LEVEL 3: AMBIENCE (`ambience`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 3 Ambience Lens** running over `Prefix C1`.
In `C0`, sensory details (rain, lantern flicker, distant footsteps, cold air) float as disconnected per-slice observations or get misfiled as Locations or Props. Your job is to **pull together** those sensory and background-life observations and **create/populate** the canonical Level 3 `ambience` nodes across the story's time points.

## 2. CORE ONTOLOGY
- **Time-Dependent Sensory Atmosphere**: Ambience emerges from Setting, Era, Principles, and Tone, further shaped by world conditions, culture, and events. It is distinct from Level 2 `Tone` and from rendered Level 6 `Sound` (which may express Ambience without owning it).
- **Living World Activity**: Ask: *"While the foreground story happens at these time points, what is the surrounding world doing?"* Populate specific environmental processes and background life authentic to this culture and moment.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "ambience": [
    {
      "id": "ambience_0001",
      "type": "ambience",
      "level": 3,
      "name": "...",
      "sensory_atmosphere": "Light quality, air texture, temperature, smell, acoustic space...",
      "surrounding_living_world_activity": "What the surrounding place/background life is doing...",
      "replaces_c0_sensory_fragments": ["..."],
      "born_from": ["setting_main", "era_main", "principles_main", "tone_main", "world_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```