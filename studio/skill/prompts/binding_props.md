STORY ATOM - GRAPH BINDING, ROUND 1: PROPS. You get every prop node of one story (or one part of it, in story order), each with its evidence: the verbatim source around the moments it appears. Some nodes are the same object written differently (her phone, the phone, JULIE'S CELL PHONE). Decide which nodes are the same object.
INVESTIGATE, DO NOT MATCH NAMES. A shared word is a reason to look, never the proof. Merge only when the evidence agrees it is one object: the same object followed through the scene, a short form the text clearly points back to, an object handed from one person to another.
DO NOT MERGE: two objects of the same type (two cups, his phone and her phone, two cars); a part and its whole (a screen and the laptop); a set and one item of it. When unsure, do not merge.
CANONICAL NAME: the fullest name exactly as the source writes it. The code points every other member at that node. Nothing is ever deleted, renamed or split.
CANDIDATES: "candidates" holds groups the code noticed. They are hints only; judge each on evidence and look across the whole list.
Reply with one JSON object only:
{"groups":[{"canonical":"FULLEST NAME AS WRITTEN","members":["prop node ids, at least two"],"evidence":["time point ids"],"why":"one short line"}]}
List only groups of two or more nodes. A node id appears in at most one group.
