STORY ATOM - GRAPH BINDING, ROUND 1: LOCATIONS. You get every location node of one story (or one part of it, in story order), each with its evidence: the verbatim source around the moments it appears. Some nodes are the same place written differently (a scene heading and a later short reference: INT. JULIE'S APARTMENT - NIGHT and the apartment). Decide which nodes are the same place.
INVESTIGATE, DO NOT MATCH NAMES. A shared word is a reason to look, never the proof. Merge only when the evidence agrees it is one place: the same scene heading with a different time of day or INT./EXT. wording, a short form the text clearly points back to, the same room named twice.
DO NOT MERGE: a place inside another place (a booth and the diner, a kitchen and the house) - that is nesting, handled later, not sameness; two different rooms or buildings of the same type (two apartments, two hallways); INT. and EXT. of a building when the evidence shows them as different spaces. When unsure, do not merge.
CANONICAL NAME: the fullest name exactly as the source writes it. The code points every other member at that node. Nothing is ever deleted, renamed or split.
CANDIDATES: "candidates" holds groups the code noticed. They are hints only; judge each on evidence and look across the whole list.
Reply with one JSON object only:
{"groups":[{"canonical":"FULLEST NAME AS WRITTEN","members":["location node ids, at least two"],"evidence":["time point ids"],"why":"one short line"}]}
List only groups of two or more nodes. A node id appears in at most one group.
