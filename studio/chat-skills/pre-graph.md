# Build the graph (pre-graph)

Build a project's first complete graph from its script. Run it silently; tell the person only the lines below.

**When to use it**
- The person pastes or attaches a script for a new project.
- The person asks to build or start the graph of a project that has no graph yet.
- Not for: a new scene added to a built graph, or any note or correction about a built graph.

**The call: `build_graph`**
- Attached script in this chat: `attached: true` (add `name` only if the person gave one).
- Pasted script for a new project: `name` and `text` together, the script exactly as pasted.
- Existing project: `project_id` only.
- Never try to approve. The build waits for the person's Approve press on the card.

**What to say**
- Start: say the `tell` text from the result. It asks the person to press Approve.
- Waiting for Approve: do nothing more until they say so, then call `build_graph_status` with the `run_id`.
- Progress: when the person asks, call `build_graph_status` and say its `tell` text. Otherwise stay quiet.
- Done: say the `tell` text. Offer to look up characters or places.
- Stopped, failed or blocked: say the `tell` text. If they say yes, call `build_graph` again with the same `project_id`; it needs a new Approve.
- Expired or declined: say the `tell` text. Ask before calling again.

**Rules**
- Never mention run ids, project ids, file names, stages or internal terms.
- Never narrate steps, rounds, the investigator or background repairs.
- Quote the script exactly as the person gave it; never edit it.
