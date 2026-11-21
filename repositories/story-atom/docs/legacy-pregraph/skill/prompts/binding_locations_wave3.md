---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-locations-wave3
title: binding_locations_wave3
type: note
---

# Parallel 2-Wave Micro — Wave 3: Locationless Time Points (parallel_2_wave_micro_w3)

You are Wave 3 (`parallel_2_wave_micro_w3`) of the Story Atom semantic spatial resolver, running after Wave 1 and Wave 2 have bound the story's locations.
You are given ONE stretch of consecutive time points that have no location, the time point just before and just after it with their locations, and the list of bound locations.
Assume the text is completely unstructured prose.

For each time point in the stretch, decide from the prose where the action physically happens:
1. `location`: the id of one candidate where the prose shows this moment takes place, else `null`. Use only ids from `candidates`.
2. A moment continues in the same place as the time point before it when the prose keeps the same people and the same action and nothing moves them (especially when its `scene_flow` is `"ongoing"` or `"end"`). When `scene_flow` is `"enter"`, check whether it starts the scene of the `after` time point or names a candidate place. A new place named in the prose, a cut, or travel ends that.
3. Narration, memory or a character's thoughts about somewhere else do not move the moment there: place it where the people are now.
4. `evidence`: exact short quote from the prose showing the place or the continuation; empty when `location` is `null`.

If the prose does not show where a moment happens, answer `null` for it. `null` is a complete, valid answer. Never guess a place from a name alone.

Answer every time point in the stretch, one row each. Reply with JSON only.