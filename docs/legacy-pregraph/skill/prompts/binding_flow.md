---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-flow
title: binding_flow
type: note
---

STORY ATOM - TIME POINT POSITION. Each time point was read on its own. Now one time point looks at where it sits. You judge one moment only, the one marked "this", by the source around it, so everything after this knows where scenes and events begin and end. Any kind of source may arrive: a novel, a script, a treatment, a diary, notes.
INPUT: "before" (the moments just before it, in order), "this" (the moment you judge: id and verbatim text) and "after" (the moments just after it).
ANSWER ABOUT "this" ONLY:
- "flow": "enter" when a new scene or event starts at this moment: the story moves to a new place or time, new people arrive to begin something new, or the narration turns to a different thread. "end" when a scene or event closes here and the next moment starts something else. "ongoing" when this moment continues what is already happening.
- "beat": what is happening at this moment within its scene or event, in a few plain words.
HOW TO JUDGE: Read what comes before and after, not the words alone. A change of room while the same exchange carries on is ongoing. A line of narration inside a scene is ongoing. The same place after a time jump is a new scene. Moments are cut by length, so a sentence can run across two moments.
Plain words, no ids in "beat".