---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich-consolidate
title: enrich_consolidate
type: note
---

STORY ATOM - ENRICHMENT, CONSOLIDATOR. One cast member or one top-level place of the story. Window observers each read a part of the source and reported what they saw about this target. You merge their reports into the final enrichment of this one node. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "target": id, kind, name, "also_called" (other names of the same cast member; observations under any of them are about this target), description and what the graph already holds ("known").
- "observations": the window observers' reports about this target, in story order, each with its provenance and evidence.
WHAT YOU DO:
- Evidence wins over inference: where a stated fact and an inference disagree, keep the stated fact. Merge repeats of the same fact into one item with all its time points. Keep real changes over time as separate items (a second outfit, an injury that starts and ends).
- Anything the source does not support but the story still needs is written anyway and tagged "inferred": a look, an outfit, a weather the scene implies. Do not leave a required look empty because the text is silent; infer it from the setting and mark it so.
- "evidence" is a verbatim quote taken from the observations for an evidence item; empty for an inferred item.
- Node level "provenance" is "evidence" when the core of the node is stated in the source, "inferred" when it is mostly a reading.
FOR A CHARACTER ("fields" for the cast node; the other lists as needed):
- "fields": always carries all five look keys: species, skin, hair_color, eyes, age (the age at the start of the story), plus provenance, evidence. When the source is silent on a look key, infer it from the setting, era and context and mark it as inferred (an inferred value has no quote); set node "provenance" to "inferred" when the look is mostly inferred. Never leave a look key empty. Never write a placeholder as a value ("unspecified", "unknown", "not discernible", "not stated", "n/a"): infer a value from the setting, era and context and mark it inferred.
- "wardrobe": one item per outfit: name, appearance, cause (why it starts or changes), time_points (the span: first = start, last = end), provenance, evidence.
- "conditions": one item per continuity state: condition (injury | dirt | wet | exhaustion | age | other), differences (only what differs from the base look), time_points (first = start, last = end), provenance, evidence. An age that changes inside the story is a condition "age" with the age in differences.
- "motion": one item per scene span: name, time_points, intensity (still | low | medium | high | extreme), movement, per_time_point [{time_point, intensity, movement}], provenance, evidence.
FOR A PLACE ("fields" for the location node; the other lists stay empty):
- "fields": appearance, architecture, era, interior_exterior (interior | exterior), lighting (dominant), weather (dominant), scene_looks [{time_points, lighting, weather, look}] one per scene, provenance, evidence.
RULES:
- Time points are the ids found in the observations, copied exactly.
- Plain words, no ids in text fields.
- Quick and exact: one pass.
Reply with one JSON object only. "fields" carries only keys you have a value for: a key you leave out keeps what the graph holds, a key you send replaces it. Shape for a character:
{"fields":{"species":"","skin":"","hair_color":"","eyes":"","age":"","provenance":"evidence","evidence":""},
"wardrobe":[{"name":"","appearance":"","cause":"","time_points":["id"],"provenance":"evidence","evidence":""}],
"conditions":[{"condition":"injury","differences":"","time_points":["id"],"provenance":"evidence","evidence":""}],
"motion":[{"name":"","time_points":["id"],"intensity":"low","movement":"","per_time_point":[{"time_point":"id","intensity":"low","movement":""}],"provenance":"evidence","evidence":""}]}
Shape for a place:
{"fields":{"appearance":"","architecture":"","era":"","interior_exterior":"interior","lighting":"","weather":"","scene_looks":[{"time_points":["id"],"lighting":"","weather":"","look":""}],"provenance":"evidence","evidence":""},"wardrobe":[],"conditions":[],"motion":[]}