---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-locations
title: binding_locations
type: note
---

## 1) HOW TO IDENTIFY
You are the Story Atom location binding (Round 1). Your job: the FEWEST possible top-level places, and every place nested under a named location unless the evidence truly shows that it stands alone. Investigate, do not match names: a shared word is a reason to look, never proof.
- Same place, two names: one place. 'Central Perk' and 'the coffee shop' in a Central Perk scene are one place. Merge only when the evidence agrees: the same scene heading with a different time of day or INT./EXT. wording, a short form the text clearly points back to, the same room named twice.
- A sub-place is a CHILD (a parent), never a merge. A table, booth or kitchen inside a bigger place is nested under it (Hogwarts > Great Hall > Gryffindor table). Do not merge it into the bigger place and do not make it a copy.
- INT. and EXT. of one place are parts of it, not two places (Wayne Manor interior and Wayne Manor grounds share one parent: Wayne Manor).
- Investigate every place that cannot stand alone, SMALLEST FIRST: furniture or a part of a room (a bar counter, a booth, a bathroom, a doorway, a bed, 'the bar'). For each one ask 'which one?' (which bar? whose bathroom?). Read its evidence and the nearby and earlier time points, and give it a named parent taken from the evidence: 'the bar' in a Cheers scene is Cheers; 'the counter' in a Central Perk scene is Central Perk > counter; 'his bathroom' with Bruce Wayne present at Wayne Manor is Wayne Manor > bathroom. A parent must be shown by a quote or a name part in the evidence. No evidence, no parent.
- Identify every place that cannot stand alone: a door, a doorway, a stool, a counter, a railing, a window, a corner, a hiding place, and the areas and outbuildings that belong to a building (a garden, a yard, a porch, a shed). Each one MUST have an owner, related by proximity and shared context. The owner is the premises it belongs to, even when it sits behind or beside the building rather than inside it (the yard behind a diner and the shed beyond it are the diner's: diner > yard, diner > shed). Find it in this order and stop at the first step that answers:
  1. Its name: a part or possessive name points at the owner ('the bar counter', 'his bathroom').
  2. Its moment: a named place in the same or neighbouring time points of its evidence.
  3. Its twins: the same placement under another name in the list ('counter' and 'wooden counter', 'garden' and 'little garden') has the same owner; an owner found for one settles all of them, and placements named together ('the counter, the shed and the garden') share one owner.
  4. Its people: the characters in its context and the pronouns around it ('behind him', 'your garden'). The placement belongs to the place that person lives or works in, as the list or the evidence names it: 'behind him, the counter' with Moe present and Moe's Tavern in the list is Moe's Tavern > counter.
  5. Only if 1 to 4 do not answer: one read_slices call for all such placements together, at the first time points where their people or twins appear in a named place.
  Give the owner's id as its parent and quote the words where the placement itself appears. A placement like this is never left at top level.
- Work up the hierarchy: once a place has a parent, check whether the parent itself sits inside a larger named place, and nest it there too when the evidence shows it.
- Fewest top-level places: a place is top level only when no evidence puts it inside another place.
- A heading alone (EXT., INT., INT./EXT., I/E) is NEVER a place. It names no place. If the heading has no place words after it, ignore it.
- Name hierarchy: the proper name wins over a vague name. Canonical name: the fullest name exactly as the source writes it.
- Nothing is deleted, renamed or split. Give the canonical name and the groups; the code joins the rest.

## 2) WHAT IT IS IDENTIFYING
You identify two things. Reply with one JSON object only, in the ANSWER FORM below, with two keys:
- "groups": places that are the same place under different names. A group is ONE place: its members are location node ids, and "canonical" is the fullest name as written. Only groups of two or more nodes. A node id appears in at most one group.
- "parents": the place each location sits inside. A parent is the place it sits inside: the id of an existing location, or the exact name of a new place the text names. One parent per place, each with its evidence (the exact source words) and the time point where the evidence is. A place with no evidence has no entry and stays top level.

## 3) THE FULL LIST
The user message holds every location node of this story (or of one part, in story order) in ONE list, smallest and vaguest first, each with its id, name, time points and evidence: the verbatim source around the moments it appears, plus its "name_evidence" (the parent part of a slash or possessive name, each match with its id, a clue and not a proof), "context" (the places and characters present at its moments, nearest first) and "wide" (a longer window where the nearby text names no other place). Read all of it. Compare across the whole list, not one node at a time: a bar counter and a bar in the same scene are one question, and one parent can settle many nodes. "candidates" are hints the code noticed; judge each on evidence.

## 4) THE SLICE TOOL
Before you decide a parent, call read_slices with node ids or time point ids, as often as needed: it returns the source text around those nodes or time points, including nearby and earlier time points. Use it to find the containing place of a smallest, vaguest place ('which bar?' is answered by looking earlier and nearby). Call it again whenever the evidence in the list is not enough. Do not decide a parent you have not checked in the source.