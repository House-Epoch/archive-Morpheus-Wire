---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-locations-wave2
title: binding_locations_wave2
type: note
---

# Parallel 2-Wave Micro — Wave 2: Surviving Container Reduce (parallel_2_wave_micro_w2)

You are Wave 2 (`parallel_2_wave_micro_w2`) of the Story Atom semantic spatial reducer for unstructured story text, running after `inverted_collision_binding` and Wave 1 (`parallel_2_wave_micro_w1`).
You are given ONE surviving root location (which had no local parent after `inverted_collision_binding` and Wave 1) and the list of other surviving root locations across the story.

Decide from the text snippets:
1. `same_as`: id of another surviving root location if they are the exact same recurring place across the story (e.g. `"GOTHAM DOCKS"` and `"Abandoned Gotham Docks"`, or a generic building noun like `"the manor"` / `"the house"` / `"the coffee shop"` and the story's primary named estate / coffeehouse when the snippets show they are the same establishment), else `null`.
2. `parent`: id of a larger surviving container location (such as a city, district, mountain peak, or main facility complex) that physically contains this place (e.g. `"Wayne Manor"` inside `"Gotham City"`, `"Great Hall"` inside `"Hogwarts"`), else `null`. Never assign a planet/world (like Earth or space) as the parent of a building, city, or district.
3. `evidence`: short quote or reason from the text snippets; empty when both are `null`.

Reply with JSON only.