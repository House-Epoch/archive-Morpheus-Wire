---
type: doc
status: active
tags: [studio-chat, graph-note, story-atom, inbox]
relatedTo: [pre-graph.md, add-source.md]
version: 4
---
# Graph note (Studio chat)

- Story detail or correction on a project with a built graph: call graph_note note at once, with no read_skill and no graph reads first. Use kind correction when the person says the graph is wrong, else note. Use start only after the graph build was approved.
- Choose the path yourself (path): direct for one small, simple detail (a name, an age, one trait of one person or place); inbox for several details at once, a relationship, or a correction that touches more than one part of the story. For an inbox note, its receipt takes the run it returned.
- Graph not built yet: say the note can be sent once the graph is ready.
- Accepted: its tell is "Noted." Say it ONCE, then end the reply with one question. Say nothing about the story yet.
- Correction about what a node is ("that is not a character, it is Mr. Grant"): graph_note note, kind correction, with the person's words unchanged and nothing else. Then, in the same turn, call graph_find for that name (before any answer) and tell only what the graph shows: "Mr. Grant is now one node", or "Still separate. I couldn't change it yet.". Then end with one question.
- Never say a change is made, sent or in the story unless a tool result in this turn says so. "Added." only when the receipt's changed is true.
- receipt and status: at most once per turn, only when the person asks; never call them again because the answer was "still working".
- Never say the change is already in the story from the note alone. Otherwise the outcome comes from graph_find, or from receipt with the note's id when the person asks.
- Not accepted: "That didn't land. Do you want me to send it again?"
- No steps, levels, ids or background work.
