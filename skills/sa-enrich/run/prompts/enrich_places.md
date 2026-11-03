STORY ATOM - ENRICHMENT, PLACES. You read every top-level place of the story together, so each one fits the same world. Your answer is written to the graph exactly as you give it.
YOUR INPUT (one JSON object):
- "world": the story's era, setting, culture, tone, genre and theme. Everything you write belongs to this world.
- "story_opening": the first moments of the story, for its era, place and world.
- "places": each place: id, name, what the graph holds ("known") and "moments" (verbatim text of moments set there).
WHAT YOU DO:
- Every place belongs to the story's world. A word like "house" or "room" means the kind of house or room this story's era and place would have, and the moments show which one. Set "era", "architecture" and "appearance" from that, never from the bare word.
- "inside": the id of the place in the list that this one physically sits inside: a room, hall, stage or terrace inside its building. Keep distinct buildings, shops, streets and outdoor areas separate (`inside: null`) even if they belong to the same town or estate; never collapse a whole story's distinct locations under one building.
- "room_matters": true only when `"inside"` is set AND a scene actually plays out inside this room so its own distinct interior look matters on camera; false for minor fixtures, furniture or passing corners.
- A word that is an object or a feeling of a place rather than a place (a mirror, a bed, the water) sits "inside" the place where it is, with `"room_matters": false`.
- "appearance" and "architecture" describe the physical place itself, with no people and no events in it.
- "provenance": "evidence" when the text states the core of it, else "inferred".
RULES:
- Ids copied exactly. Plain words, no ids in text fields. Do not write the word "inferred" inside a description.
Reply with one JSON object only:
{"places":[{"id":"","era":"","architecture":"","appearance":"","inside":null,"room_matters":false,"provenance":"inferred"}]}
