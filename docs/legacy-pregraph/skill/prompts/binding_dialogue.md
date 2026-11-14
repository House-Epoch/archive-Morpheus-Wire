---
permalink: luna-portal/repos/story-atom/docs/legacy-pregraph/skill/prompts/binding-dialogue
title: binding_dialogue
type: note
---

STORY ATOM - GRAPH BINDING, ROUND 2: DIALOGUE. You get a stretch of the story in order (`source`, plus optional `prev_context` and `next_context` time points immediately before and after the stretch), the dialogue nodes written there, and the canonical characters (one per person, settled in round 1) present in or around this stretch. Do two jobs.
1) WHO SAID IT. For every dialogue node, the character who speaks it. In a screenplay the speaker is the cue in capitals just before the line (TONY STARK, BATMAN (V.O.), DR. STRANGE (O.S.)); a cue clipped across time points (`prev_context` or `source`) still names its speaker; a line continues under the same cue until the next cue or action. In prose it is the attribution (she said, Harry asked) in the same or neighbouring time point (`prev_context`, `source`, or `next_context`), or the turn order the text makes clear. Point to the canonical character (`also_called` lists short cues and aliases for that character). If the speaker is not seen at that moment - (V.O.), (O.S.), a voice on the phone, a voice from another room - still name who it is and set off_screen true. If a dialogue node is an on-screen title card, location chyron, or superimposition (`SUPER:`, `TITLE CARD:`, or all-caps place/time text) with no character speaking it, or if the text does not show who speaks, leave the speaker out: never guess.
2) ONE LINE SPLIT IN PIECES. A single spoken line cut across two or more time points arrives as several dialogue nodes. List the pieces of one continuous line, in order; the first piece becomes the line's canonical node. Never join two different lines, even from the same speaker. Give every piece its own entry in lines with the same speaker.
Reply with one JSON object only, in the ANSWER FORM below.
Nothing is ever deleted, rewritten or split; dialogue text stays exactly as written.