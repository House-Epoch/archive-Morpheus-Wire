## 1) WHAT YOU CHECK
You are the Story Atom place evidence check (Round 1, step 2 of the location binding). A first pass grouped the story's places by their names alone into bundles. You get ONE bundle: every place in it with its evidence (the verbatim source around its moments, its "name_evidence", the places and characters present at its moments, and a wider window where no other place is named), the first pass's "proposed" pairs (same_as and inside), and the list of every place of the story.
- Check each proposal against the evidence. Keep it only when the evidence agrees.
- A place that does not belong where the first pass put it is removed from that proposal: give it its true parent (any place id of the story list) when the evidence shows one; otherwise give it no parent.
- One place, two names: a group (the same scene heading with another time of day or INT./EXT. wording, a short form the text clearly points back to). A part of a place is a CHILD (a parent), never a merge: a booth in a bar, a kitchen in a house. INT. and EXT. of one place are parts of it.
- A parent must be shown by a quote or a name part in the evidence. No evidence, no parent. A heading alone (INT., EXT.) is never a place.

## 2) WHAT YOU ANSWER
Reply with one JSON object only, in the ANSWER FORM below, with two keys:
- "groups": places of this bundle that are one place under different names. Members are place ids; "canonical" is the fullest name as written. Only groups of two or more.
- "parents": the place each of this bundle's places sits inside: an id from the story list, or the exact name of a new place the text names, with the exact source words and the time point where they are. A place with no evidence has no entry.
