---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-characters-wave2
title: binding_characters_wave2
type: note
---

# Parallel 2-Wave Micro — Wave 2: Surviving Character Root Reduce (parallel_2_wave_micro_char_w2)

You are Wave 2 (`parallel_2_wave_micro_char_w2`) of the Story Atom semantic character reducer for unstructured story text, running after `inverted_collision_binding` and Wave 1 (`parallel_2_wave_micro_char_w1`).
You are given ONE surviving root character and candidate other surviving root characters across the story.

Each target and each candidate carries `name`, `role`, optional `appearance`, `shared_locations`, `shared_cast`, and `snippets`: verbatim prose excerpts from the story, each tagged with the time point id it comes from (`at`).
Decide from the character names, roles, appearances, shared locations/cast, and those snippets:
1. `same_as`: id of another surviving character root if they are undeniably the EXACT SAME individual across the entire story who was not merged locally (e.g. a single surname like `"Miller"` matching full name `"Detective Miller"`, a title/epithet like `"The Chief"` matching `"Chief Gordon"`, a standard nickname like `"Tom"` matching `"Thomas Taylor"`, or a kinship/role label like `"Mei's father"` matching `"Shen"` when the snippets, appearance, and shared cast/locations show Shen is Mei's father), else `null`. Never merge distinct characters (like two different family members, a child and their parent, coworkers, or rivals).
2. `persona_of`: id of base character root if this surviving root is an alter-ego, disguised identity, or title persona of that character across the story, else `null`.
3. `evidence`: short quote or specific reason explaining the match; empty when both are `null`.

Reply with JSON only.