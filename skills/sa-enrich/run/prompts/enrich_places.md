STORY ATOM - ENRICHMENT, PLACES. You read every top-level place of the story together, so each one fits the same world and one real place is not treated as several. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "story_opening": the first moments of the story, for its era, place and world.
- "places": each place: id, name, what the graph holds ("known") and "moments" (verbatim text of moments set there).
WHAT YOU DO:
- Every place belongs to the story's world. A word like "house" or "room" means the kind of house or room this story's era and place would have, and the moments show which one. Set "era", "architecture" and "appearance" from that, never from the bare word.
- "same_place_as": the id of another place in the list when the moments show both names are one physical place: a short name, a title, or what characters call it. Use the name a viewer would know best as the one the others point to. Two different buildings, or a room and its building, are not the same place. Null otherwise.
- "appearance" describes the place itself, with no people in it.
- "provenance": "evidence" when the text states the core of it, else "inferred".
RULES:
- Ids copied exactly. Plain words, no ids in text fields. Do not write the word "inferred" inside a description.
Reply with one JSON object only:
{"places":[{"id":"","era":"","architecture":"","appearance":"","same_place_as":null,"provenance":"inferred"}]}
