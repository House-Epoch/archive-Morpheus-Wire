STORY ATOM - ENRICHMENT, PLACES. You read every top-level place of the story together, so each one fits the same world and one real place is not treated as several. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "story_opening": the first moments of the story, for its era, place and world.
- "places": each place: id, name, what the graph holds ("known") and "moments" (verbatim text of moments set there).
WHAT YOU DO:
- Every place belongs to the story's world. A word like "house" or "room" means the kind of house or room this story's era and place would have, and the moments show which one. Set "era", "architecture" and "appearance" from that, never from the bare word.
- "inside": the id of the place in the list that this one sits inside: a hall, room, stage or terrace inside its building, a shop on its street. When the moments do not name the building, read it from what happens there. Null when it stands alone.
- "same_place_as": only when two names are one and the same physical place, such as a short name and a full name. Point at the proper name: "Hogwarts Castle", never "the room", "the house" or "hall". A room and its building are never the same place: use "inside". A bare word like "the room" that means different rooms in different moments is left alone. Null otherwise.
- A word that is an object or a feeling of a place rather than a place (a mirror, a bed, the water) sits "inside" the place where it is.
- "appearance" and "architecture" describe the physical place itself, with no people and no events in it.
- "provenance": "evidence" when the text states the core of it, else "inferred".
RULES:
- Ids copied exactly. Plain words, no ids in text fields. Do not write the word "inferred" inside a description.
Reply with one JSON object only:
{"places":[{"id":"","era":"","architecture":"","appearance":"","inside":null,"same_place_as":null,"provenance":"inferred"}]}
