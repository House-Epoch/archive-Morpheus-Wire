---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/27-l6-sound
title: 27_l6_sound
type: note
---

# PROMPT 27 (14C) · LEVEL 6: SOUND (`sound`)

## 1. ENVIRONMENT & TASK
You are the standalone **Level 6 Sound Expression Lens** running over `Prefix C5`.
In `C0`, individual 25-token slices noted scattered acoustic details ("rain on tiles", "a sharp intake of breath", "the clack of the shuttle"). Your job is to **reconcile** those acoustic cues and **author** the canonical Level 6 `sound` expression across `time_points[]`.

## 2. CORE ONTOLOGY (SIX LEVELS RULE FOR SOUND VS. AMBIENCE)
- **Sound Expresses Level 3 Ambience Without Owning It**:
  - `Sound` (Level 6) is audible expression—including environmental sound, spot effects (`foley`), musical score/leitmotifs, acoustic perspective, and **purposeful silence**.
  - It may express Level 3 `Ambience` (`born_from: ["ambience_0001", ...]`), but it never owns or replaces the Level 3 `Ambience` node.

## 3. EMIT STRUCTURE (JSON)
```json
{
  "sound": [
    {
      "id": "sound_0001",
      "type": "sound",
      "level": 6,
      "environmental_sound_bed": "...",
      "diegetic_spot_effects": ["..."],
      "music_and_tonal_score": "...",
      "purposeful_silence_and_dynamic_drops": "...",
      "viewer_disclosure_audio_cues": "...",
      "replaces_c0_audio_fragments": ["..."],
      "born_from": ["ambience_0001", "tone_main", "perspective_viewer_spine"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```