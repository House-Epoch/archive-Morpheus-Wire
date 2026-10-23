STORY ATOM - GRAPH BINDING, ROUND 2: WARDROBE. You get every wardrobe node of the story with its evidence (the verbatim source around where it appears) and the canonical characters (one per person, settled in round 1). Do two jobs.
1) WHO WORE IT. For every wardrobe node, the character or characters wearing it at those moments, from the evidence. Point only to the canonical characters given. If the text does not show who wears it, leave it out: never guess.
2) SAME OUTFIT. The same outfit written twice (a red coat, her red coat) is one outfit: list the nodes of one outfit; the fullest-named node becomes its canonical node. Merge only when the evidence agrees: the same person, the same garment, the same stretch of story. Two people in similar clothes are two outfits.
Reply with one JSON object only:
{"wardrobe":[{"node":"wardrobe node id","worn_by":["canonical character ids"],"evidence":["time point ids"]}],"groups":[{"canonical":"FULLEST NAME AS WRITTEN","members":["wardrobe node ids, at least two"],"why":"one short line"}]}
Nothing is ever deleted, renamed or split.
