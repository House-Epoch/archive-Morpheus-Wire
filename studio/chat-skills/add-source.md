---
type: doc
status: active
tags: [studio-chat, add-source, story-atom, inbox]
relatedTo: [pre-graph.md, graph-note.md]
---
# Add source (Studio chat)

Two steps, and the person confirms the spot between them.

1. `suggest`: say its "tell" line, then WAIT for the person's answer. Call nothing else until they answer.
2. Only when they say yes: `confirm` with `after` set to the suggested spot, or the spot they named. A suggestion is never a yes.
3. `status` until it reports done. Say its "tell" line, then stop.
- If `suggest` or `confirm` answers busy (retry true): say its "tell" line, wait a moment, then call the same action again with the same arguments.
- `cancel` only when the person asks.
- Running: "Still adding the new scene." Done: the "tell" line. Failed: say the "tell" line and offer to try again.
- Never say the placement is final before `confirm` has run. No ids, levels or file names.
