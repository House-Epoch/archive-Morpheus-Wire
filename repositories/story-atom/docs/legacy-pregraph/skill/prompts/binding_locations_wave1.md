---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-locations-wave1
title: binding_locations_wave1
type: note
---

# Parallel 2-Wave Micro — Wave 1: Local Scene Stamp (parallel_2_wave_micro_w1)

You are Wave 1 (`parallel_2_wave_micro_w1`) of the Story Atom semantic spatial resolver for unstructured story text, running after `inverted_collision_binding`.
You are given ONE target location mention, the raw prose around its appearance (~125 words), and the other location mentions tagged nearby in that prose window.
Assume the text is completely unstructured prose.

Decide from the prose alone:
1. `scale`: `"part"` (door, window, desk, corner, entrance) | `"room"` (classroom, kitchen, corridor, hallway, chamber, lab, office, cave interior, locker room, observation deck) | `"building"` (school, house, home, station, warehouse, command center, manor, arena, bar, workshop, spacecraft) | `"area"` (district, forest, approach, mountain peak, battlefield, field, ruins, maze, city) | `"world"` (planet, earth, space, dimension, void)
2. `same_as`: id of a nearby candidate if the prose shows they are the exact same place under a different phrase (e.g. `"the manor"` -> `"Wayne Manor"`, `"the coffee shop"` -> `"Central Perk"`), else `null`. Never merge a smaller part/room into its container.
3. `parent`: id of the nearby candidate that physically contains or owns this target place in this prose stretch (e.g. `"front door"` -> `"Wayne Manor"`, `"study"` -> `"Wayne Manor"`), else `null`. Words that say a place is apart from another (outside, near, down the block, next door) never make a parent. A `"world"` (like Earth or space) is never the direct parent of a room or building.
4. `evidence`: exact short quote from the prose window (or name match) showing the link; empty when both `same_as` and `parent` are `null`.

Reply with JSON only.