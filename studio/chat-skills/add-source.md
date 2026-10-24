---
type: doc
status: active
tags: [studio-chat, add-source, story-atom, inbox]
relatedTo: [pre-graph.md, graph-note.md]
---
# Add source (Studio chat)

Adds new pages or a new scene to a project that already has a graph. Two steps, and the person confirms the spot between them. Tool `add_source`.

## Steps (in order)
1. `suggest` with the new pages as `text`, or `attached: true` for the script the person attached. Writes nothing. Returns `tell`, the placement in plain words.
2. Say the `tell` line to the person, then WAIT for their answer. Do not call anything else until they answer.
3. When they say yes, call `confirm` with `after` set to the `suggested_after` from step 1. If they name another spot, use the spot they named.
4. Call `status` until it reports done. Say the `tell` it returns, then stop.
- `cancel` stops a running add when the person asks.

## Rules
- Call `confirm` ONLY after the person explicitly agreed in the chat. A suggestion is never a yes.
- Speak only the `tell` lines (and the placement details they contain). Never read ids, levels or file names.
- Never say the placement is final before `confirm` has been called.
- A correction or a fact about existing text is not a new scene: use graph note.
- Background work (the Investigator, ripples) is never narrated.

## Replies
- After `suggest`: the `tell` line as it is, e.g. "This scene fits after the scene at The Bar at night. Shall I put it there?"
- `status` running: "Still adding the new scene." Check again when the person asks, or after a short wait.
- `status` done: "The new scene is in, with its people and places. It adds N new time points."
- `failed`: say the `tell` line; offer to try again.
