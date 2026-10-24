# Studio skills

The Story Atom skill set is exactly three skills. Each has a folder with `SKILL.md` and an entry module `index.mjs`.

- **pre-graph** (`pre-graph/`, entry `preGraph()` in `pre-graph/index.mjs`): builds the minimum viable graph (MVG) from source text, through Time Graph and Graph Binding Round 1 and Round 2. Route: `POST /studio-api/pregraph`. Doc: [pre-graph/SKILL.md](pre-graph/SKILL.md).
- **graph note** (`graph-note/`, entry `graphNote(loop, {...})` in `graph-note/index.mjs`): grows the graph after the MVG with a postman and six level specialists; accepts notes, sources and corrections and returns a receipt for each. Its Investigator (background repair watcher) runs inside this skill. Routes: `/studio-api/graph-note/:project/...`. Doc: [graph-note/SKILL.md](graph-note/SKILL.md).
- **add source** (`add-source/`, delivered by the Repair Lead): takes a new source and places it into an existing graph (when, where, relates), runs pre-graph on the new part, then sends it to the main graph note inbox. Doc: `add-source/SKILL.md` (pending delivery).

How they connect: pre-graph -> graph note <- add source. Pre-graph hands its MVG to graph note (autostart after `mvg`, `server.mjs:337-338`). Add source runs pre-graph on the new part and sends the result to the graph note inbox. The Investigator is inside graph note.

Conversation-driven operation: the chat agent runs these skills from what the person says; each SKILL.md has a "Conversation-driven operation" section (today only pre-graph is wired to chat, through `build_graph`).
