---
type: doc
status: active
tags: [studio-chat, graph-note, story-atom, inbox]
relatedTo: [pre-graph.md]
---
# Graph Note (Studio chat)

Graph Note grows the story graph after the pre-graph, one level at a time (root atoms, foundations, world and events, characters and narratives, development, expression). It runs on its own. The person can steer it from the chat.

## Actions (tool `graph_note`)
- `status`: which level is running, which are done.
- `resume`: continue the loop if it stopped (only for a project whose graph build the person approved).
- `note` with `text`: the person's note about the story, exactly as they said it. It goes into the same loop's inbox and is applied when the current level finishes; the levels it touches run again.
- `add_source` with `text` (or `attached: true` for an attached file): more story text, placed into the graph the same way.

## How to answer
- After sending a note: one line, e.g. "Got it. I'll apply that when the current step finishes."
- Never promise the change is already in the graph; it lands at the next level.
- If the graph has not been built yet, say the note can be sent once the graph is ready.
