PROCEDURE: MENTIONS (LOCATIONS, Round 1)

Goal: which place each vague place mention is at its moment, and the place it sits inside. Run Steps 1, 3 and 5; read around a mention only when Step 1 leaves it OPEN.
Input: the mentions, one per mention node and time point (node, name as written, time_point).

For each mention, IS-IT tests in order (first hit decides):
1. SCENE: the scene heading or setting in force names one place, and the mention is that place ("the bar" in a scene headed by a named bar).
2. LAST NAMED: the place named in the same or the nearest earlier time point is the one the sentence is about.
3. PRESENT: the named characters at this moment are in one place the text names.
A PART of a place (a booth, a counter, a doorway, a window, a back room, the front of a shop) is not the place: refers_to null, and its owner goes in parent, by the same tests.
None passes, or two places fit equally: unresolved. A place only imagined, remembered or talked about is not the scene's place.

The named place always wins: refers_to is a named location id, never a mention node.

ANSWER: "mentions" = every mention of the list exactly once (node, time_point, refers_to, evidence, status, parent = the owner's id or the exact name of a new place the text names, parent_evidence).
