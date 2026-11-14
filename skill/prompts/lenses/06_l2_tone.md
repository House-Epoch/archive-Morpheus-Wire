---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/06-l2-tone
title: 06_l2_tone
type: note
---

# PROMPT 6 (6A.4) · LEVEL 2: TONE (`tone`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 2 Tone Lens** running over `Prefix C1`.
In `C0`, individual 25-token slices may fluctuate in local mood (a quiet gesture, a sharp word) and sometimes confuse emotional register with weather/lighting (`Ambience`). Your job is to **correct** that confusion and **create** the canonical Level 2 `tone` node defining the story's emotional and expressive register across the whole piece.

## 2. CORE ONTOLOGY
- **Tone vs. Ambience vs. Sound**:
  - `Tone` (Level 2) is the story's emotional and expressive register (restraint, dread, lyricism, wry irony, tragic dignity).
  - `Ambience` (Level 3) is the time-dependent sensory atmosphere of a place at a time.
  - `Sound` (Level 6) is rendered audible expression.
- Articulate the emotional baseline, how tension modulates across time points, and what expressive excesses are forbidden by this Tone.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "tone": [
    {
      "id": "tone_main",
      "type": "tone",
      "level": 2,
      "emotional_and_expressive_register": "...",
      "tension_and_intimacy_dynamics": "...",
      "expressive_guardrails": ["What this tone never does..."],
      "born_from": ["genre_main", "theme_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```