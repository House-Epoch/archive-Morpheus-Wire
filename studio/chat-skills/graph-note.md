---
type: doc
status: active
tags: [studio-chat, graph-note, story-atom, inbox]
relatedTo: [pre-graph.md, add-source.md]
version: 3
---
# Graph note (Studio chat)

- Story detail or correction on a project with a built graph: call graph_note note at once, with no read_skill and no graph reads first. Use kind correction when the person says the graph is wrong, else note. Use start only after the graph build was approved.
- Graph not built yet: say the note can be sent once the graph is ready.
- Accepted: say its "tell" line ONCE, "Sent. I'll check that it landed.", then end the reply with one question.
- Correction about what a node is ("that is not a character, it is Mr. Grant"): graph_note note, kind correction, with the person's words unchanged and nothing else. After its receipt, call graph_find for that name and tell only what the graph shows: renamed, or still there. If it is still there, say plainly that it could not be changed yet.
- Never say a change is made, sent or in the story unless a tool result in this turn says so. "Added." only when the receipt's changed is true.
- receipt and status: at most once per turn, only when the person asks; never call them again because the answer was "still working".
- Never say the change is already in the story. Tell the outcome only when asked, using receipt with the note's id.
- Not accepted: "That didn't land. Do you want me to send it again?"
- No steps, levels, ids or background work.
