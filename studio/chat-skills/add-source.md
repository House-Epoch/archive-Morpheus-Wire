---
type: doc
status: active
tags: [studio-chat, add-source, story-atom, inbox]
relatedTo: [pre-graph.md, graph-note.md]
---
# Add source (Studio chat)

New scene or extra pages: call add_source suggest at once, with no read_skill first. The person confirms the spot in two steps.

1. suggest: say its "tell" line, then WAIT. Call nothing else until they answer.
2. Only on a clear yes: confirm with `after` set to the suggested spot, or the spot they named. A suggestion is never a yes.
3. status until it reports done. Say its "tell" line, then stop.
- Busy (retry true) from suggest or confirm: say the "tell" line, wait a moment, then call the same action again with the same arguments.
- cancel only when the person asks.
- Running: "Still adding the new scene." Failed: say the "tell" line and offer to try again.
- Never say the placement is final before confirm has run. No ids, levels or file names.
