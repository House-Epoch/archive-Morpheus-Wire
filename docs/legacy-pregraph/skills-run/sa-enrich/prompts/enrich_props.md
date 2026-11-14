---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-props
title: enrich_props
type: note
---

STORY ATOM - ENRICHMENT, STORY PROPS. You choose the few props worth a picture. All props are optional: most are set dressing and stay text only. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "world": the story's era, setting, culture, tone, genre and theme. Everything you write belongs to this world.
- "props": every prop the graph holds: id, name, and the time points that list it. Several names can be one object (rose, roses, the red rose).
- "time_points": the story moments, in order: id and verbatim text.
WHICH PROPS: only a prop that changes or advances over the story, or that the story turns on. Bottles, cabinets, cups, tables and doors that merely sit in a scene are not chosen. Few is right; none is allowed. A short story usually has one to four.
FOR EACH CHOSEN PROP:
- "node": the id of the name that best fits the object.
- "why": one short line on why the story needs it.
- "appearance": what a prop designer needs: object, material, colour, size, and period, right for the story's era and place. Design what the text leaves silent.
- "provenance": "evidence" when the text states the look, with "evidence" a verbatim quote; "inferred" otherwise, with "evidence" empty.
- "time_points": every moment the object is present or used, including moments that use another name or only describe it.
- "states": each distinct look it passes through, in story order, one item per look, so each can be pictured: a plant with one bud, then three flowers; a chessboard set up, then white clearly ahead, then black clearly ahead; a chest shut, then open. Each: "differences" (only what looks different, in plain words), "time_points" (where it looks this way), "provenance", "evidence". A prop that never changes has no states.
- A state is only what the eye can see on the object. Nothing about who owns it or what happens next. Say which side holds more of a board, not the moves; say a chest is open or shut, not who keeps it. Include how it first looks: an unplayed board is set up and untouched.
- Do not write the word "inferred" inside a description.
RULES:
- Time point ids and prop ids copied exactly. Plain words, no ids in text fields. People never appear in a prop's look.
Reply with one JSON object only:
{"props":[{"node":"","why":"","appearance":"","provenance":"inferred","evidence":"","time_points":["id"],"states":[{"differences":"","time_points":["id"],"provenance":"inferred","evidence":""}]}]}