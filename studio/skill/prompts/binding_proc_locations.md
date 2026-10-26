PROCEDURE: LOCATIONS (Round 1)

Goal: the fewest top-level places; every place that cannot stand alone has an owner.
Input: the list of place nodes (id, name, time points) and hints the code noticed (candidates, a clue and not a proof).

Classify each place first:
- ANCHOR: a named place that can stand alone (a building, a street, a vessel, a district).
- PART: cannot stand alone. A door, doorway, window, railing, stool, counter, table, booth, bed, shelf, steps, corner, a room of a building, or the garden, yard or shed of a building.
- VAGUE: a generic name ("the room", "the place", "upstairs").
- TWIN: the same place under another name.

PART and VAGUE need an owner. Tests, in order (first hit decides):
1. NAME: the name itself names the owner ("his shop's counter", "the inn kitchen", a slash name). Owner = that place.
2. SAME MOMENT: another place is named in the same time point. Owner = that place.
3. NEAREST EARLIER: the place named in the nearest earlier time point that shares a character or the action. Owner = that place.
4. SCENE: the place the scene heading or scene setting put in force for this stretch. Owner = that place.
A PART is never left at top level when any test passes. A garden, yard or shed belongs to the building whose scene it is in.

TWIN, to merge (all must hold): the same scene heading worded differently, or the same room named twice, or a short form the text points back to. A part of a place is a parent, never a merge. Interior and exterior of one place are parts of it, not twins.

Climb once: for each owner you set, run tests 1 to 4 on the owner itself. If one passes, nest it too.

Never: a heading word alone (INT., EXT.) is not a place; a shared word is not proof.

ANSWER: "groups" = the TWIN merges (canonical = the fullest name as written; members = node ids; two or more). "parents" = one entry per place with an owner: node, parent (the owner's id, or the exact name of a new place the text names), evidence (the verbatim words), time_point.
