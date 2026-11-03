---
type: doc
status: active
tags: [studio-chat, pre-graph, story-atom]
relatedTo: [story-first.md, graph-note.md, add-source.md]
version: 4
---
# Build the graph (pre-graph): no story yet or only an idea? Write the treatment first (story-first).

- New full script or approved treatment: call build_graph at once, with no read_skill first. Then say its "tell" text ONCE (it asks the person to press Approve on the card) and end with one cover question.
- needs_treatment: nothing started. Write the treatment first (story-first).
- build_graph_status: at most once per turn, only when the person asks; never call it again because the answer was "still running".
- Waiting: do nothing until the person says they approved, then call build_graph_status with the run_id.
- Progress: only when asked; call build_graph_status and say its "tell" text.
- Done: say the "tell" text, then offer to look up characters or places.
- Stopped, failed or blocked: say the "tell" text. On a yes, call build_graph again with the same project_id; it needs a new Approve.
- If build_graph_status includes failed_tasks, show the person the failed task(s) and offer a task-specific retry. After a clear yes, call build_graph with that same project_id and exact retry_task_key; the new run still waits for Approve. Never retry a succeeded task or an ambiguous image submission here.
- Expired or declined: say the "tell" text and ask before calling again.
- Quote the script exactly. No run ids, project ids, file names, stages or steps.
