---
type: doc
status: active
tags: [studio-chat, graph-note, story-atom, inbox]
relatedTo: [pre-graph.md, add-source.md]
---
# Graph Note (Studio chat)

Graph Note grows the story graph after the first build is approved. It runs on its own in the background. The person can add details and corrections from the chat.

## Tool `graph_note`
- `note` with `text` and `kind`: the person's own words, unchanged. Use `kind: "correction"` when they say the graph is wrong ("That's wrong, the bathroom is in Julie's house"); otherwise `kind: "note"` for a new detail ("Rosa is Julie's cousin"). It is queued and applied in the background; the loop starts itself if it is stopped.
- `receipt` with `id` (the `note_id` from `note`): whether that note is in the story yet.
- `status`: how many of the person's notes are waiting, applied or failed, and whether the story is up to date.
- `start`: begin growing the story (only after the graph build was approved).
- A new scene or new pages are not a note: use `add_source`.

## How to answer
- After a note is accepted: one short line, for example "Got it - I'll update the story with that."
- Never say the change is already in the graph. It lands in the background, and the person hears the outcome only when they ask.
- If the note is not accepted: "That didn't land. Do you want me to send it again?"
- If the graph has not been built yet, say the note can be sent once the graph is ready.
- Never mention steps, levels, ids or background work.
