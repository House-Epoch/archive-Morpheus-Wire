---
type: doc
status: active
tags: [studio-chat, pre-graph, story-atom, mvg]
relatedTo: [graph-note.md]
---
# Pre-graph (Studio chat)

Builds the minimum story graph from the person's script: Time Graph (every moment of the script, read in small pieces), then Binding (the same people, places and things joined, speakers and actions attached). When it finishes, Graph Note starts by itself and keeps growing the graph level by level.

## Steps
1. If the person attached a script, call `build_graph` with `attached: true` (and `project_id` of the open project when it has no source yet, or `name` for a new one). Never copy the script into the call.
2. A card with an Approve button appears. Nothing runs or spends until the person presses it. Say so in one short line and stop.
3. When asked how it is going, call `build_graph_status`. Describe it in plain words: reading the script, joining the cast and places, growing the graph.

## Do not
- Do not start Graph Note yourself before the graph is built; it starts on its own.
- Do not call `build_graph` twice for the same script.
