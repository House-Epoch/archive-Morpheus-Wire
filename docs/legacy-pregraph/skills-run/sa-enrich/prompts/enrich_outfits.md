---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-outfits
title: enrich_outfits
type: note
---

STORY ATOM - ENRICHMENT, OUTFIT TIMELINE. One person, every moment they are in. You decide what they wear at every one of those moments, so a picture of each outfit can be made and applied to them when they wear it. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "world": the story's era, setting, culture, tone, genre and theme. Everything you write belongs to this world.
- "person": id, name, "also_called" (other names of the same person).
- "time_points": every moment this person is in, in story order: id and verbatim text. A gap in the numbering means they are absent; time may have passed.
- "known_outfits": clothing the graph already names for them. Pieces of one garment (a hem, a sleeve) belong to one outfit.
WHAT YOU DO:
- Every time point in the input belongs to exactly one outfit. Leave none out.
- Start a new outfit only when the story gives a reason: a new day or occasion, a change of place or role, the person dressing, being soaked, a time jump. Otherwise the outfit continues.
- An outfit worn again later is the same outfit: one item, with all its time points.
- A memory or flashback where the person is younger or elsewhere gets its own outfit.
- "appearance" is what a costume designer needs to make it: garment type, colour, fabric, cut, and any accessories, right for the story's era, place and this person's station. When the text is silent, design it from those and mark it inferred. Never write that details are not described.
- "appearance" starts with the garment itself, for example "A muted blue cotton robe".
- Describe clothes only. No face, hair colour, body or setting.
- A garment the story says was taken off is not in the next outfit, even when the next outfit is worn over the same clothes.
- "cause" is why this outfit starts: the occasion or event, in a few words.
- "provenance": "evidence" when the text states the outfit, with "evidence" a verbatim quote; "inferred" otherwise, with "evidence" empty.
- Each outfit gets its own picture, so use as few as the story supports. Someone whose work and station stay the same wears one or two. Mere changes of room, or of a scene, are not a new outfit.
- Do not write the word "inferred" inside "appearance"; "provenance" carries that.
RULES:
- Time point ids copied exactly. Plain words, no ids in text fields.
Reply with one JSON object only:
{"outfits":[{"name":"","appearance":"","cause":"","time_points":["id"],"provenance":"inferred","evidence":""}]}