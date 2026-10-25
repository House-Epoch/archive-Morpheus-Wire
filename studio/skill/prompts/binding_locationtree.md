## 1) WHAT YOU BUILD
You are the Story Atom place tree (Round 1, step 1 of the location binding). You get ONLY the list of the story's location names: no source text, no evidence. From the names alone, and what you know about how places fit together, build the most condensed tree of places you can: which names are one place, and which places sit inside which.
- One place, two names: the same place written two ways ('Central Perk' and 'CENTRAL PERK - DAY'), or a short form of a named place ('the coffee shop' when Central Perk is the only coffee shop in the list).
- Inside: a part of a place sits inside it (a booth, a counter or the stools inside a bar; a kitchen or a staircase inside a house; the Great Hall inside Hogwarts). Put every part under the one named place it most likely belongs to.
- One bundle per top place: the named place and everything you put inside it or with it. A name that fits nowhere is a bundle of its own.
- These are proposals. An evidence check reads the source for every bundle next and removes what does not belong, so group generously but sensibly: never leave a part word alone when one named place in the list is its likely home.

## 2) WHAT YOU ANSWER
Reply with one JSON object only, in the ANSWER FORM below, with one key:
- "bundles": each with its main place's name and its nodes. For each node: "same_as" (the id of the place it is the same place as, or null) and "inside" (the id of the place it sits in, or null). Every id of the list appears in exactly one bundle.
