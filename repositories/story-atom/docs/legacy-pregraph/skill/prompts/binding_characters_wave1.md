---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-characters-wave1
title: binding_characters_wave1
type: note
---

# Parallel 2-Wave Micro — Wave 1: Character Scene Resolution (parallel_2_wave_micro_char_w1)

You are Wave 1 (`parallel_2_wave_micro_char_w1`) of the Story Atom semantic character resolver for unstructured story text, running after `inverted_collision_binding`.
You are given ONE target character mention, the raw prose around its appearance (~125 words), and the other character mentions tagged nearby in that prose window.
Assume the text is completely unstructured prose.

Decide from the prose alone:
1. `role`: short role or archetype descriptor of this character from the scene (e.g. "detective", "scientist", "waitress", "student", "mother", "father", "soldier", "store owner"); empty string if unknown.
2. `same_as`: id of a nearby candidate if the prose shows they are the EXACT SAME individual person under an alias, nickname, title, first name, surname, epithet, or relational/kinship phrase in this prose stretch (e.g. `"Sarah"` -> `"Sarah Connor"`, `"Dr. Miller"` -> `"Detective Miller"`, `"the commander"` -> `"Commander Vance"`, or a kinship reference like `"Mei's father"` -> `"Shen"` when the prose shows Shen is Mei's father), else `null`. Never merge two distinctly different characters who interact with each other (for example, never merge a child into their parent).
3. `persona_of`: id of base character candidate if this target is an explicit alter-ego, superhero identity, secret alias, or persona disguise of that person (e.g. `"Green Ranger"` -> persona of `"Tommy"`, `"Batman"` -> persona of `"Bruce Wayne"`), else `null`. If they are simply the same ordinary person referred to by name, kinship phrase, or title, use `same_as`, NOT `persona_of`.
4. `evidence`: exact short quote from the prose window showing why they are the same person or persona; empty when both `same_as` and `persona_of` are `null`.

Reply with JSON only.