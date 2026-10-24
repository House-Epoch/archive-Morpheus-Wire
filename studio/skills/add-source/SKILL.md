---
name: add-source
description: Adds new source to an existing project in two steps. A read-only agent reads the whole graph and suggests where the new text fits (when), its neighbors' place and time of day (where), what it continues (relates) and who is in it (who). The person confirms the placement, and the new part is pre-graphed and sent to the Graph Note inbox.
type: skill
status: active
tags: [studio, add-source, pre-graph, graph-note, story-atom, directive-62, directive-70b, directive-71]
relatedTo: [pre-graph, graph-note]
---

# add-source

## What it does
Adds a new piece of source to a project that already has a graph. Step 1: an agent (strongest model, reasoning effort high) reads the graph through Story Atom's read tools and fills a form: where the new text fits on the timeline, the place and time of day of its new time points, who in it already exists, and what it continues. Nothing is written in step 1. Step 2, after the person confirms the placement, adds the source, runs the pre-graph on its new part and sends it to the Graph Note inbox.

## When to use it
- The person adds a new scene, a flashback or a page to a project that already has a graph.
- Not for a first source (use pre-graph) and not for a correction or a fact about existing text (use graph note).

## Inputs
Step 1, `suggest`: `project_id` (an existing project, `^project_[a-z0-9_]{1,160}$`), `text` (the added part only).
Step 2, `submit`: `project_id`, `text` (the same added part), `name` (optional, up to 200 characters), `confirmed_after` (required: the time point the new text follows, or `null` if it opens the story).

Routes: `POST /studio-api/add-source/:project` with `{text, name}` for step 1; `POST /studio-api/add-source/:project/submit` with `{after, name}` for step 2 (`after` is the confirmed time point, or `null`). `GET /studio-api/add-source/:project` shows the state and the form; `DELETE` cancels a running step.

## Outputs
Step 1 writes nothing. It returns `{ form, stats }`. The form (the agent's JSON, kept exactly as written):
- `placement`: `after_time_point`, `before_time_point`, `at_end`, `reason`, `evidence` (quotes with their time point ids).
- `blocks`: per new block, the `place` (node id or name, and whether it came from the text or a neighbor), `time_of_day`, and `cast` (each mention matched to an existing character node, or new).
- `who`: each person or place in the new text, matched to an existing node, new, or open, with evidence.
- `relations`: what the new part continues (`refers_to`, `continues`, `part_of`), with the time points that show it.
- `open`: what the evidence did not settle, with the reason.
`stats`: tool calls by tool, the distinct nodes read, the rounds and the agent wall time.

Step 2 returns `{ project, new_time_points, status, done, mvg, location_carried, inbox, placement: { confirmed_after, form } }`. `inbox` is the Graph Note inbox id.

## How to run it
Step 1, one call, then read the form:
```
POST /studio-api/add-source/project_julie   {"text": "INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters."}
GET  /studio-api/add-source/project_julie   -> status "suggested", result.form.placement.after_time_point
```
Step 2, only after the person confirms the placement:
```
POST /studio-api/add-source/project_julie/submit   {"after": "time_point_0003"}
```
Submit without `after` is refused with `needs_placement_confirmation`.

## What runs inside
- Step 1, suggest: one agent with the read tools `story_atom_find`, `story_atom_node`, `story_atom_window`, `story_atom_source`. Model: `PREGRAPH_REPAIR_MODEL` (default gpt-6-luna) through the openai provider, reasoning effort high. The brief is `studio/skill/prompts/add_source_agent.md`. The loop runs until the agent answers without a tool call; there is no call cap. No write tool is offered.
- Step 2, submit: the append path. Story Atom's `story_atom_add_source` adds the text as time points at the end of the story. The pre-graph (`pre-graph/index.mjs`, Time Graph then Graph Binding, scoped to the new time points) runs on them. Empty location fields on the new time points are filled from the nearest earlier stated location (`carryLocations`). The result goes to the Graph Note inbox as a `source` item that names the new time points, and the postman sends it to the levels.
- Background work: the Investigator (inside graph note) takes any flags raised by the new part.

## Rules it keeps
- Prompts guide, code never gates. Nothing the model writes is refused, held, dropped, filtered or rewritten by code. The form is stored exactly as the agent wrote it.
- Evidence only: every placement, identity, place, time of day and relation rests on a quote or a time point the agent read. An uncertain answer is `open` with its reason, not a guess.
- The person confirms the placement. The agent suggests; the form is not submitted until `confirmed_after` is given.
- One writer per level: the agent never writes. Writes go through Story Atom's add path and the postman.
- Latest note wins: when a note and the story text disagree, the newer note stands.
- Extras are tagged `role: extra` (the Binding field); a background person is never made a named character.
- Users fix mistakes with Graph Notes.
- Known gap: a confirmed placement inside the story (not the end) is refused as `placement_unsupported`. Story Atom's add path only appends time points; an insert primitive is needed before a mid-story source can be placed. Nothing is written in that case.
- Known gap: the agent's form is recorded with the result but is not yet passed into the pre-graph as context. The new part is pre-graphed on its own text.

## Errors and what they mean
- `invalid_request`: a required field is missing or empty.
- `provider_unavailable`: the agent needs the openai provider (`PREGRAPH_PROVIDER=openai`).
- `form_unreadable`: the agent's final reply held no readable JSON object. Run step 1 again.
- `needs_placement_confirmation`: submit was called without `confirmed_after`.
- `unknown_time_point`: `confirmed_after` is not a time point of the project.
- `placement_unsupported`: the confirmed placement is inside the story; Story Atom has no insert primitive yet. Nothing was written.
- `add_source_failed`: Story Atom's add path failed; nothing was added.
- `add_source_no_time_points`: the add produced no new time points within the poll.
- `graph_note_running`: a Graph Note run is active; submit again when it settles.
- `pregraph_already_running`: the person already has a run.
- `no_suggestion`: submit was called without a finished step 1 for this project.
- `pregraph_not_allowed`, `source_too_long`: the same allowlist and size caps as pre-graph.
- `location_carry_failed` (reported on the result, `location_carry_error`): the empty-location fill failed; the source is still posted.

## Proof
Pending: the live run on a fresh copy of the Julie project (see the repair report, runs/add.r3.proof.md). Not claimed until that run is green.

## Conversation-driven operation
- **Triggers:** "I wrote a new scene", "here's an extra page", "I added a scene between X and Y", or pasted pages that are new to a project that already has a graph.
- **The call:** the chat agent calls step 1 with the project id and the new text (`suggest`). It reads the returned form and shows the person the suggested placement in plain words: "This scene belongs after the bar scene, where Evan waits." It then waits for the person's answer. Only on the person's yes does it call step 2 (`submit`) with the confirmed time point. If the person names another spot, it submits that spot instead.
- **What to tell the user:** at the start, "Let me read where this fits." When the suggestion is ready, the placement and any choice the person must make, and nothing else. When done, "The new scene is in, with its people and places." Never internal ids, levels or file names; the time point is named by its place in the story.
- **Background work stays silent:** the Investigator and the ripples are never narrated to the user.
