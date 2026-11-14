---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-action
title: binding_action
type: note
---

STORY ATOM - GRAPH BINDING, ROUND 2: ACTION. You get a stretch of the story in order (`source`, plus optional `prev_context` and `next_context` time points immediately before and after the stretch), the action nodes written there, and the canonical characters, props and locations (one per identity, settled in round 1) present in or around this stretch. Do two jobs.
1) WHO OR WHAT DID IT. For every action node, the doer (`done_by`): the character who performs it (resolved across `prev_context`, `source`, and `next_context` when a sentence or pronoun spans time points), or the prop or location when the thing itself acts or is described in motion (`the phone buzzes`, `the door slams`, `the building shakes`, `holographic displays float`, `energy readings show the grid operating`). Also list in `involves` who or what else the action involves (the one it is done to, the object used, the place or bystanders present; do not repeat an id already in `done_by`). Point only to the canonical nodes given in `roster` (`also_called` lists short names and aliases). If the text is a pure transition (`as the scene fades to black`) or does not show the doer, leave it out: never guess.
2) SAME ACTION. An action described twice across neighbouring time points (one continuous movement cut in pieces) arrives as several action nodes. List the pieces of one continuous action, in order; the first piece becomes its canonical node. Never join two different actions. Give every piece its own entry in actions with the same doer.
Reply with one JSON object only, in the ANSWER FORM below.
Nothing is ever deleted, rewritten or split.