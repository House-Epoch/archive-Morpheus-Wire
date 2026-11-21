---
permalink: luna-portal/repos/story-atom/skill/prompts/lenses/14-l4-locations
title: 14_l4_locations
type: note
---

# PROMPT 14 (8B) · LEVEL 4: LOCATIONS (`locations` — CORRECT & CREATE · NEST · MERGE · POPULATE)

## 1. THE MESS YOU ENTER IN `C0` & YOUR TASK
You are the standalone **Level 4 Location Reconciliation Lens** running over `Prefix C2` in parallel with `8A Characters` and `8C Props`.
In `Prefix C0`, the 25-token slices have left a **fragmented spatial mess**:
- The same room or building is called by different partial phrases across slices (`"the room"`, `"workroom"`, `"by the lattice window"`).
- Architectural parts or immovable fixtures (`"stone pillar"`, `"wooden embroidery frame table"`, `"carved doorway"`) were extracted as standalone locations or misclassified as props.
- Macro regions, buildings/venues, and interior rooms float flatly side by side with no spatial hierarchy.

Your job is **CORRECTING AND CREATING**:
1. **CORRECT & MERGE**: Merge duplicate/partial place fragments into the **smallest divisible spatial units that remain accurate** (`location_<slug>`), recording `aliases[]` and `replaces_c0_location_ids[]`.
2. **NEST (Spatial Containment Tree + Floor-Plan Fixtures)**:
   - Nest every place into a coherent spatial hierarchy: `Macro Region` (`parent_location_id: null`) -> `Settlement / Venue / Building` (`parent_location_id: "location_<macro>"`) -> `Sub-Location / Room / Zone` (`parent_location_id: "location_<venue>"`).
   - Pull all permanent architectural features, furniture, doorways, windows, and immovable fixtures (including fixtures misclassified as props in `C0`) into the room's nested `contents[]` floor plan!
   - Bind `time_points[]` to the exact smallest room/sub-location where the action occurs.
3. **CREATE & POPULATE (360° Continuous Stage)**:
   - Source text is spatial evidence, not a ceiling. Using `Prefix C2` (`Setting`, `Era`, `Culture`, `Advancements`, `World`), populate full 360° spatial truth (`architectural_style`, `primary_materials`, `lighting_sources`, `directional_walls` `[north, east, south, west, floor, ceiling]`, `contents[]`, and `exits[]`) so no camera angle ever points at a blank void.

## 2. EMIT STRUCTURE (JSON)
```json
{
  "locations": [
    {
      "id": "location_palace_embroidery_workroom",
      "type": "locations",
      "level": 4,
      "name": "...",
      "scale": "macro_region | settlement | venue | room | zone",
      "parent_location_id": "location_palace_embroidery_courtyard",
      "child_location_ids": [],
      "aliases": ["..."],
      "replaces_c0_location_ids": ["tp0001_loc_1"],
      "architectural_style": "...",
      "primary_materials": ["..."],
      "lighting_sources": ["..."],
      "directional_walls": {
        "north": "...",
        "east": "...",
        "south": "...",
        "west": "...",
        "floor": "...",
        "ceiling": "..."
      },
      "contents": [
        { "fixture_id": "fixture_workroom_trestle_table", "name": "...", "position_in_room": "...", "absorbed_from_c0_prop_id": "tp0001_obj_2" }
      ],
      "exits": [
        { "to_location_id": "location_palace_embroidery_courtyard", "direction_and_doorway": "..." }
      ],
      "born_from": ["location_palace_embroidery_courtyard", "setting_main", "world_main", "culture_main", "advancements_main"],
      "time_points": ["time_point_0001"],
      "evidence": "explicit"
    }
  ]
}
```