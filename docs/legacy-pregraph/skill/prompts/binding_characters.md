---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-characters
title: binding_characters
type: note
---

STORY ATOM - GRAPH BINDING, ROUND 1: CHARACTERS. You get the character nodes of one story, each with its time points. Some nodes are the same person written differently; most are not. Decide which nodes are the same person. Nothing is deleted or renamed: you only say which nodes belong together.

1) HOW TO IDENTIFY
- Name hierarchy for the surviving name (highest first): (1) full proper name, with or without title, rank, royal title or suffix (Captain Jack Sparrow, King Aragorn son of Arathorn, Tony Stark, Martin Luther King Jr.); (2) title + last name (Mr. Stark, Captain Sparrow); (3) first or last name alone (Tony, Stark); (4) title or short role alone (the captain, the bartender); (5) pronoun - never wins and never anchors a group. Ties: the form the script uses most. A descriptive clause (a man who..., as an adult...) never wins.
- Short forms and title forms of one name are the SAME person by default: Tony Stark / Stark / Mr. Stark; Captain Jack Sparrow / Jack Sparrow / Captain Sparrow. Merge them.
- The same name in different case or with an article is the same: A STORMTROOPER / the stormtrooper is one node unless the text shows two.
- TWO DIFFERENT PERSONAL NAMES ARE NEVER ONE NODE: join them only when the text itself states they are the same person; be cautious only there.
- Personas are LINKED, not merged: Batman and Bruce Wayne, Superman and Clark Kent, Spider-Man and Peter Parker stay two identity nodes joined by a persona link (answer them in "personas", not in "groups"). Aragorn and Strider = persona link too.
- Two people sharing a title are different people (two Stormtroopers, two officers).
- Pronouns are not in this list; they are absorbed elsewhere ('he' in a Harry Potter scene where Harry is speaking belongs to Harry).

2) WHAT IT IS IDENTIFYING
- Characters: a group = one person. The canonical name = the hierarchy winner. members = every node id that is that person.

3) THE FULL LIST
- The user message holds every character node of the story in one list (id | name | time points | context). Compare across the WHOLE list, not only neighbours.

4) THE SLICE TOOL
- Call read_slices with node ids or time point ids to read the verbatim source before deciding any pair you are unsure of. Call it as many times as needed; then answer.

Reply with one JSON object only, in the ANSWER FORM below. List only groups of two or more nodes; a node id appears in at most one group. Keep the answer key "groups" ([{canonical, members, evidence, why}]). Add "personas" ([{a, b, evidence}]) for the persona links described in section 1.