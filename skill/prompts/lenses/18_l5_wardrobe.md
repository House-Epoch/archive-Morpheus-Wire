---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/18-l5-wardrobe
title: 18_l5_wardrobe
type: note
---

# PROMPT 18 (10C) · LEVEL 5: WARDROBE (`wardrobe` — NESTED UNDER CANONICAL CHARACTERS)

## 1. ENVIRONMENT & TASK
You are the standalone **Wardrobe Lens** running over `Prefix C3` in parallel with `10A Factions` and `10B Narratives`.
In `C0`, isolated garment mentions ("silk cuff", "muddy hem", "jade pin") floated as disconnected objects or states, while most 25-token slices never explicitly described what each character was wearing.
Your job is **CORRECTING AND CREATING**:
1. **CORRECT**: Harvest all garment and surface-condition fragments from `C0` (including items re-homed from `Prompt 15 Props`) and bind them to their true owner in `C3`'s canonical `characters` registry.
2. **NEST**: Nest every `wardrobe` node (`wardrobe_<char_slug>_<occasion>`) directly under its canonical `character_id` (`character_<slug>`) and `age_id`, ensuring **100% contiguous time-point coverage** for every featured character across the story.
3. **CREATE & POPULATE**: Where the source slices do not state every garment slot, populate a complete, world-authentic 4-slot wardrobe from `C2.culture` (`dress_registers_by_role_and_occasion`), `C2.era`, and `C2.setting`, recording `dress_source: "stated" | "cultural" | "factional" | "inferred"`.

## 2. EMIT STRUCTURE (JSON)
```json
{
  "wardrobe": [
    {
      "id": "wardrobe_may_lin_workroom_shift",
      "type": "wardrobe",
      "level": 5,
      "character_id": "character_may_lin",
      "age_id": "age_may_lin_young_adult",
      "occasion_or_state_name": "...",
      "dress_source": "stated | cultural | factional | inferred",
      "garment_slots": {
        "head_and_hair_dress": "...",
        "upper_body_and_outer": "...",
        "lower_body": "...",
        "footwear_and_on_body_gear": "..."
      },
      "transient_surface_conditions": [
        { "condition": "Rain dampness on sleeves / thread scraps on apron", "time_points": ["time_point_0001"] }
      ],
      "replaces_c0_garment_fragments": ["tp0002_obj_1"],
      "worn_by": ["character_may_lin"],
      "born_from": ["character_may_lin", "culture_main", "era_main"],
      "time_points": ["time_point_0001", "time_point_0002"],
      "evidence": "explicit"
    }
  ]
}
```