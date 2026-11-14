---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/15-l4-props
title: 15_l4_props
type: note
---

# PROMPT 15 (8C) · LEVEL 4: PROPS (`props` — CORRECT & CREATE · NEST · MERGE · POPULATE)

## 1. THE MESS YOU ENTER IN `C0` & YOUR TASK
You are the standalone **Level 4 Prop Reconciliation Lens** running over `Prefix C2` in parallel with `8A Characters` and `8B Locations`.
In `Prefix C0`, the 25-token slices have dumped every noun into objects/props:
- Immovable architectural fixtures (`"heavy oak door"`, `"stone hearth"`, `"window lattice"`) are mixed in with true movable props.
- Worn clothing items (`"silk robe"`, `"jade hairpin"`) are mixed in with handled props.
- The same handled object is extracted multiple times across slices under different surface descriptions (`"the needle"`, `"silver embroidery needle"`, `"it"`).

Your job is **CORRECTING AND CREATING**:
1. **CORRECT (Enforce the Prop vs. Fixture vs. Garment Boundary)**:
   - A **Prop** is a physical object that can move, change hands, or be manipulated across the story.
   - Re-home immovable fixtures into `rehomed_to_location_fixtures[]` and ordinary worn garments into `rehomed_to_wardrobe[]` so the `props` registry is 100% clean.
2. **MERGE**: Merge all slice mentions of the same physical prop into one canonical `prop_<slug>` (`aliases[]`, `replaces_c0_prop_ids[]`, `time_points[]`).
3. **NEST (`modes[]` Condition States)**: Under each canonical `prop_<slug>`, nest `modes[]` (`mode_id`, `condition_name`, `visual_description`, `time_points[]`) for every state the object enters (e.g., unthreaded vs. threaded, clean vs. bloodstained, sealed vs. broken).
4. **CREATE & POPULATE**: Using `Prefix C2` (`Culture` craft idiom, `Advancements`, `Era`, `World`), populate full `material_and_finish`, `scale_and_weight`, `cultural_craft_idiom`, `function`, `operation`, and `wear_marks`.

## 2. EMIT STRUCTURE (JSON)
```json
{
  "props": [
    {
      "id": "prop_silver_embroidery_needle",
      "type": "props",
      "level": 4,
      "name": "...",
      "aliases": ["..."],
      "replaces_c0_prop_ids": ["tp0001_obj_1"],
      "material_and_finish": "...",
      "scale_and_weight": "...",
      "cultural_craft_idiom": "...",
      "function_and_operation": "...",
      "wear_and_identifying_marks": "...",
      "modes": [
        {
          "mode_id": "mode_silver_embroidery_needle_threaded_gold",
          "condition_name": "...",
          "visual_description": "...",
          "time_points": ["time_point_0001"]
        }
      ],
      "born_from": ["culture_main", "advancements_main", "world_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ],
  "rehomed_to_location_fixtures": [
    { "c0_slice_id": "tp0001_obj_2", "surface_mention": "...", "reason": "Immovable fixture belonging to Location contents" }
  ],
  "rehomed_to_wardrobe": [
    { "c0_slice_id": "tp0002_obj_1", "surface_mention": "...", "reason": "Garment belonging to Character Wardrobe" }
  ]
}
```