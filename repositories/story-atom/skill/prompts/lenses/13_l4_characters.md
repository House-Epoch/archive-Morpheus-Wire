---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/13-l4-characters
title: 13_l4_characters
type: note
---

# PROMPT 13 (8A) · LEVEL 4: CHARACTERS (`characters` — CORRECT & CREATE · NEST · MERGE · POPULATE)

## 1. THE MESS YOU ENTER IN `C0` & YOUR TASK
You are the standalone **Level 4 Character Reconciliation Lens** running over `Prefix C2` (`C0` + `C1` + all 10 L2/L3 foundations).
In `Prefix C0`, the 25-token slice extractions have left a **mess of floating character fragments**:
- The same person appears across different slices under a first name (`"May"`), a full name, a role (`"the seamstress"`), a relational noun (`"the daughter"`), a body part (`"her fingers"`), or a pronoun (`"she"`).
- Non-characters (a faction/institution, a crowd, a statue, or a costume piece) may have been misclassified as characters in a slice.
- Characters appear as thin surface stubs because a 25-token slice only mentioned their name.

Your job is **CORRECTING AND CREATING**:
1. **CORRECT & MERGE**: Pull together every floating slice character fragment that refers to the same individual into **one canonical character node** (`character_<slug>`), into the smallest divisible unit that remains accurate. List all absorbed surface mentions in `aliases[]`, list all absorbed Stage A slice IDs in `replaces_c0_character_ids[]`, and list any rejected non-character slice mistakes in `purged_false_character_fragments[]`.
2. **NEST**: Inside each canonical `character_<slug>`, nest their permanent `age_stages[]` (`age_id`, `life_stage`, `height_and_build`, `face_and_head`, `hair_eyes_skin`, `distinguishing_marks`, `time_points[]`) so Level 5 Wardrobe and Level 6 Movement have a complete permanent body to bind to.
3. **CREATE & POPULATE**: Using `Prefix C2` (`Existence`, `Culture`, `Era`, `Setting`, `World`), populate 100% of each character's permanent physical appearance, silhouette, voice/speech manner, temperament, and narrative role (`"evidence": "explicit"` vs. `"populated_from_context"`).

## 2. EMIT STRUCTURE (JSON)
```json
{
  "characters": [
    {
      "id": "character_may_lin",
      "type": "characters",
      "level": 4,
      "name": "Canonical Name",
      "cast_tier": "featured | supporting | background_roster",
      "aliases": ["May", "the young seamstress", "she (time_point_0001..0004)"],
      "replaces_c0_character_ids": ["tp0001_char_1", "tp0002_char_1"],
      "species_id": "existence_human",
      "culture_id": "culture_main",
      "permanent_appearance": "Complete head-to-toe permanent physical identity...",
      "voice_and_speech_manner": "...",
      "temperament_and_bearing": "...",
      "role_in_story": "...",
      "age_stages": [
        {
          "age_id": "age_may_lin_young_adult",
          "life_stage": "...",
          "height_and_build": "...",
          "face_hair_eyes_skin": "...",
          "permanent_marks": "...",
          "time_points": ["time_point_0001"]
        }
      ],
      "born_from": ["existence_human", "culture_main", "world_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ],
  "purged_false_character_fragments": [
    { "slice_entity_id": "...", "reason_purged_or_rehomed": "..." }
  ]
}
```