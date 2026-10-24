# Studio skills

The Story Atom skill set is exactly three skills. Each has a folder with `SKILL.md` and an entry module `index.mjs`.

- **pre-graph** (`pre-graph/`, entry `preGraph()` in `pre-graph/index.mjs`): builds the minimum viable graph (MVG) from source text, through Time Graph and Graph Binding Round 1 and Round 2. Route: `POST /studio-api/pregraph`. Doc: [pre-graph/SKILL.md](pre-graph/SKILL.md).
- **graph note** (`graph-note/`, entry `graphNote(loop, {...})` in `graph-note/index.mjs`): grows the graph after the MVG with a postman and six level specialists; accepts notes, sources and corrections and returns a receipt for each. Its Investigator (background repair watcher) runs inside this skill. Routes: `/studio-api/graph-note/:project/...`. Doc: [graph-note/SKILL.md](graph-note/SKILL.md).
- **add source** (`add-source/`, entry `suggestPlacement()` and `submitPlacement()` in `add-source/index.mjs`): one model call reads the timeline index and the new text and suggests the placement (the time point it follows, who is in it, place and time of day, relations); the person confirms; the source is then inserted after that time point, pre-graphed with the form as context and sent to the graph note inbox. Doc: [add-source/SKILL.md](add-source/SKILL.md).

How they connect: pre-graph -> graph note <- add source. Pre-graph hands its MVG to graph note (autostart after `mvg`, `server.mjs:337-338`). Add source runs pre-graph on the new part and sends the result to the graph note inbox. The Investigator is inside graph note.

Conversation-driven operation: the chat agent runs these skills from what the person says; each SKILL.md has a "Conversation-driven operation" section (today only pre-graph is wired to chat, through `build_graph`).

Cover skill (not one of the three): **create-cover** (`create-cover/`, steps `COVER_STEPS` in `create-cover/index.mjs`). After pre-graph, the chat puts a cover on the story: the look, genre and tone, the main characters, props and places. It writes through fill-media-fields (`fill_fields`) and holds answers while the graph builds (`cover` tool, `studio/chat-tools/create-cover.mjs`); the approved cover picture is linked to the style node. It feeds the media skills.

Supporting skill (not one of the three): **fill-media-fields** (`fill-media-fields/`, steps `FILL_STEPS` in `fill-media-fields/index.mjs`). The chat tool `fill_fields` (`studio/chat-tools/fill-fields.mjs`) checks a character, place or prop for the details its picture needs, shows example options, and writes only what the person picked, through graph note.
