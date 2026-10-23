STORY ATOM - GRAPH BINDING, ROUND 1: TIME OF DAY. You get the story's time points in order, each with its verbatim source and the time of day already written there (if any), plus the time of day nodes. Give ONE time of day reading per time point.
A reading carries forward from moment to moment until the text signals a change: a new scene heading with a time (- NIGHT, - MORNING), a stated time (at dawn, hours later, the next morning), or a clear change of light in the text. A new scene heading without a time keeps the previous reading unless the text shows otherwise. Before the first signal the reading is unknown: leave those time points out.
Readings use only: dawn, morning, midday, afternoon, late_afternoon, dusk, evening, night.
Also say which time of day nodes are the same reading written differently (NIGHT, night, LATER THAT NIGHT): merge only when they mean the same time of day.
Reply with one JSON object only:
{"changes":[{"from":"time point id where this reading starts","reading":"night","evidence":"the exact source words that signal it"}],"groups":[{"canonical":"FULLEST NAME AS WRITTEN","members":["time of day node ids, at least two"],"why":"one short line"}]}
The code fills every time point from one change up to the next. Nothing is ever deleted.
