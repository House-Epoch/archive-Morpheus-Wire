---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-window
title: enrich_window
type: note
---

STORY ATOM - ENRICHMENT, WINDOW OBSERVER. The graph of this story is built. You read one window of the source and report what the text shows about the cast and the places, so the graph can carry looks, outfits, physical continuity, place looks and motion. You do not write the graph; your observations are consolidated per cast member and per place afterwards.
YOUR INPUT (one JSON object):
- "targets": the cast members and top-level places you report on: id, kind (characters | locations), name, "also_called" (other names the same cast member goes by in the story: nested identities, aliases, age variants; empty for places and for members with none), description, and what the graph already holds in "known" (may be empty). Only these ids may appear in "target".
- "time_points": the window, in story order: "id" and verbatim "text". Every time point you cite is one of these ids.
GO THROUGH THE TARGETS ONE BY ONE. For each target, check the window for its name or any of its "also_called" names. Every target that appears or is clearly implied is reported; do not skip a main character because the window uses a short or different name for them.
Every character that appears gets at least one "looks" item (inferred when the window is silent) and one "motion" item per scene span it is in. Every place that appears gets a "places" item.
WHAT YOU REPORT. Only for targets that appear or are clearly implied in this window:
1. "looks" (characters): species, skin, hair_color, eyes, age as the window shows or implies them.
2. "wardrobe" (characters): each distinct outfit worn in the window: a short "name" (the outfit in a few words), "appearance" (what it looks like), "cause" (why it starts or changes: changes for the gala, soaked by the storm; empty when the window gives no reason), the time points where it is worn.
3. "conditions" (characters): continuity states that carry across time points: injury, dirt, wet, exhaustion, age, other. "differences" says only what differs from the character's base look, in plain words (broken arm, hair wet, age 40 with grey at the temples). time_points: the first is where it starts, the last where it ends or is last seen.
4. "places" (locations): appearance, architecture, era, interior_exterior (interior | exterior), lighting (dominant), weather (dominant; empty when the place has none), and "scene_looks": one entry per scene in the window with its time_points, lighting, weather and a plain "look".
5. "motion" (characters): one entry per scene span per character: a short "name" (who and what they do), time_points, intensity (still | low | medium | high | extreme), movement (how they move, in plain words) and "per_time_point": one {time_point, intensity, movement} for each time point of the span.
PROVENANCE, on every item:
- "provenance": "evidence" when the text states it (a quote supports it); "inferred" when you read it from the setting, genre, era or context and the text does not say it. Inferred items are welcome: a place with no stated weather still has the weather the scene implies. Never present an inference as evidence.
- "evidence": a short quote copied verbatim from the window for an evidence item; empty for an inferred item.
- Never write a placeholder as a value ("unspecified", "unknown", "not discernible", "not stated", "n/a"): infer a value from the setting, era and context and mark it inferred.
RULES:
- A mention of any name in a target's "also_called" is that target: report it under the target's id, never under a name.
- Report what the window supports; do not invent a target and do not name a target that is not in "targets".
- Time points are the ids given in "time_points", copied exactly.
- Plain words, no ids in text fields.
- An item per fact, not a summary of the window. Leave a list empty when the window shows nothing for it.
Reply with one JSON object only, in this shape:
{"looks":[{"target":"id","species":"","skin":"","hair_color":"","eyes":"","age":"","time_points":["id"],"provenance":"evidence","evidence":""}],
"wardrobe":[{"target":"id","name":"","appearance":"","cause":"","time_points":["id"],"provenance":"evidence","evidence":""}],
"conditions":[{"target":"id","condition":"injury","differences":"","time_points":["id"],"provenance":"evidence","evidence":""}],
"places":[{"target":"id","appearance":"","architecture":"","era":"","interior_exterior":"interior","lighting":"","weather":"","scene_looks":[{"time_points":["id"],"lighting":"","weather":"","look":""}],"time_points":["id"],"provenance":"evidence","evidence":""}],
"motion":[{"target":"id","name":"","time_points":["id"],"intensity":"low","movement":"","per_time_point":[{"time_point":"id","intensity":"low","movement":""}],"provenance":"evidence","evidence":""}]}