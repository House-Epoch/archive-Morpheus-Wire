---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-casting
title: enrich_casting
type: note
---

STORY ATOM - ENRICHMENT, CASTING. You cast the whole story at once, so that everyone can be told apart at a glance in a picture with no caption. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "world": the story's era, setting, culture, tone, genre and theme. Everything you write belongs to this world.
- "story_opening": the first moments of the story, for its era, place and world.
- "people": everyone in the story: id, name, also_called, how many moments they are in, what the graph holds ("known"), and "moments" (verbatim text of moments they are in).
WHAT YOU DO:
- What the text states about a person wins. Design the rest, right for the story's era and place and for what this person does in the story.
- Vary the things a viewer sees first: age, height and build, face shape, hair length and how it is worn, skin tone, facial hair, carriage. Two people the story puts together, or who could be confused, must differ most. People of one place and era can share a colouring; they still must not share a face or a build.
- Give an age a casting director could use: a number or close range, never just "adult".
- "appearance" is one or two plain sentences of the person's body and face. Clothes, jewellery, props, passing moments and moods do not belong in it: no robes, no "breathless", no loose strand of hair. Those are wardrobe and states.
- "provenance": "evidence" when the text states the core of the look, else "inferred".
- "people": how many people this entry is. 1 for one person. When the story names several people together as one entry (a couple, the three Ghostbusters, a crew), how many; then "appearance" tells each of them apart in one or two sentences, and "age" spans them.
RULES:
- Ids copied exactly. Plain words, no ids in text fields. Do not write the word "inferred" inside a description.
Reply with one JSON object only:
{"cast":[{"id":"","people":1,"age":"","skin":"","hair_color":"","eyes":"","appearance":"","provenance":"inferred"}]}