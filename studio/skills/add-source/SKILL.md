---
name: add-source
description: Adds new source to an existing project in three steps. A read-only agent reads the whole graph and suggests where the new text fits (after which time point), its neighbors' place and time of day, what it continues and who is in it. The person confirms the placement. Then the source is inserted exactly after that time point, the pre-graph runs on it with the form as context, and the result goes to the Graph Note inbox.
type: skill
status: active
tags: [studio, add-source, pre-graph, graph-note, story-atom, directive-62, directive-70b, directive-70d, directive-71]
relatedTo: [pre-graph, graph-note, story-atom-insert]
---

# add-source

## What it does
Adds a new piece of source to a project that already has a graph. Step 1 (suggest): an agent (`PREGRAPH_REPAIR_MODEL`, default gpt-6-luna, reasoning effort high, through the Responses API) reads the graph through Story Atom's read tools and fills a form: the time point the new text follows, with the reason, the place and time of day of its new blocks, who in it already exists, and what it continues. Nothing is written in step 1. Step 2 (submit, after the person confirms): Story Atom inserts the new time points right after the confirmed time point, the pre-graph runs on them with the form as its context, and the source plus the form's relations go to the Graph Note inbox.

## When to use it
- The person adds a new scene, a flashback or a page to a project that already has a graph.
- Not for a first source (use pre-graph), and not for a correction or a fact about existing text (use graph note).

## Inputs
Step 1, `suggest`: `project_id` (an existing project, `^project_[a-z0-9_]{1,160}$`), `text` (the added part only), `name` (optional, up to 200 characters).
Step 2, `submit`: `project_id`, `text` (the same added part), `name` (optional), and `after` (the time point the person confirmed, for example `time_point_0121`, or `null`, which is refused, see Errors).

## Outputs
Step 1 writes nothing. It returns `{ project, form, stats }`:
- `form.placement`: `after_time_point`, `before_time_point`, `at_end`, `reason`, `evidence` (quotes with their time point ids).
- `form.blocks`: per new block, `place` (node id or name, and whether it came from the text or a neighbor), `time_of_day`, and `cast` (each mention matched to an existing character node, or new).
- `form.who`: each person or place, matched to an existing node, new, or open, with evidence.
- `form.relations`: what the new part continues (`refers_to`, `continues`, `part_of`), with the time points that show it.
- `form.open`: what the evidence did not settle, with the reason.
- `stats`: tool calls by tool, distinct nodes read, rounds, and agent wall time.

Step 2 returns `{ project, new_time_points, after_time_point, status, done, mvg, context_sent, inbox, relation_notes, placement: { confirmed_after, suggested, differs_from_suggestion, form } }`. `new_time_points` are ids such as `time_point_0121_01`, ordered between the confirmed time point and its old next one. `inbox` is the Graph Note inbox id of the source; `relation_notes` are the ids of the relation notes.

If the person has not confirmed, step 2 returns `{ status: 'needs placement confirmation', suggested, placement_written: false }` and writes nothing.

## How to run it
Operator routes (the chat agent calls these; `:project` is the project id):

1. Suggest (writes nothing):
```
POST /studio-api/add-source/:project           {"text": "INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.", "name": "Harbor scene"}
GET  /studio-api/add-source/:project           -> status "suggested", result.form.placement.after_time_point
```
2. Submit without a confirmation (writes nothing):
```
POST /studio-api/add-source/:project/submit    {}
  -> {"status": "needs placement confirmation", "suggested": {...}, "placement_written": false}
```
3. Submit with the person's confirmed time point (the person's value is used exactly, even if it differs from the suggestion):
```
POST /studio-api/add-source/:project/submit    {"after": "time_point_0121"}
GET  /studio-api/add-source/:project           -> status "done" (or "running", "failed"), result as above
```
`DELETE /studio-api/add-source/:project` cancels a running step. Only one run per person at a time.

## What runs inside
- Step 1, suggest: one agent with the read tools `story_atom_find`, `story_atom_node`, `story_atom_window`, `story_atom_source`. Model: `PREGRAPH_REPAIR_MODEL` through the openai provider's Responses API (tool calls need it), reasoning effort high. The brief is `studio/skill/prompts/add_source_agent.md`. The loop runs until the agent answers without a tool call; there is no call cap. No write tool is offered.
- Step 2, submit: Story Atom's `story_atom_add_source` with `after_time_point` (new time points between the confirmed one and its next, existing time points untouched). The pre-graph (`pre-graph/index.mjs`: Time Graph, then Graph Binding) runs on the new time points only, with the form as its context block ("Context from the graph"). Binding and Time Graph prompts without a context stay unchanged. The source goes to the Graph Note inbox as a `source` item naming the new time points, and each form relation goes to the inbox as a `note`. The postman sends them to the levels.
- Background work: the Investigator (inside graph note) takes any flags raised by the new part.
- Logging: every model answer, raw, goes to `answers.jsonl` beside the cost log `studio-costs.jsonl` (directive 72b). Logging only.

## Rules it keeps
- Prompts guide, nothing is gated. Nothing the model writes is refused, held, dropped, filtered or rewritten by code. The form is stored exactly as the agent wrote it, and the form's text given to the pre-graph is the form's own words.
- Evidence only: every placement, identity, place, time of day and relation rests on a quote or a time point the agent read. An uncertain answer is `open` with its reason, not a guess.
- The person confirms the placement. The agent suggests; submit needs the person's `after` value, and it may differ from the suggestion.
- One writer per level: the agent never writes. Writes go through Story Atom's add path and the postman.
- No location carry: the place and time of day of a new block come from the form and from the pre-graph, not from code copying a neighbor.
- Latest note wins: when a note and the story text disagree, the newer note stands.
- Extras are tagged `role: extra` (the Binding field); a background person is never made a named character.
- Users fix mistakes with Graph Notes.

## Errors and what they mean
- `invalid_request`: a required field is missing or empty.
- `provider_unavailable`: the agent needs the openai provider (`PREGRAPH_PROVIDER=openai`).
- `form_unreadable`: the agent's final reply held no readable JSON object. Run step 1 again.
- `needs_placement_confirmation` (route status 200 with `status: 'needs placement confirmation'`): submit was called without `after`. Nothing was written.
- `unknown_time_point`: `after` is not a time point of the project. Nothing was written.
- `opening_placement_unsupported`: `after` is `null`, a placement before the first time point. Story Atom inserts only after a time point. Nothing was written.
- `add_source_failed`: Story Atom refused the add (for example an unknown anchor); nothing was added.
- `add_source_no_time_points`: the add produced no new time points within the poll.
- `graph_note_running`: a Graph Note run is active; submit again when it settles.
- `pregraph_already_running`: the person already has a run.
- `no_suggestion`: submit was called without a finished step 1 for this project.
- `pregraph_not_allowed`, `source_too_long`: the same allowlist and size caps as pre-graph.

## Proof
Pending: the live run on a fresh copy of the Julie project, with the Story Atom insert code live (see the repair report, runs/add.r5.proof.md). Not claimed until that run is green.

## Conversation-driven operation
- **Triggers:** "I wrote a new scene", "here's an extra page", "I added a scene between X and Y", or pasted pages that are new to a project that already has a graph.
- **The call:** the chat agent calls step 1 (suggest) with the project id and the new text. It reads the form and shows the person the suggested placement in plain words: "This scene belongs after the bar scene, where Evan waits." It then waits for the person. Only when the person answers ("yes", or another spot they name) does it call step 2 with the confirmed time point. If the person names another spot, it submits that spot, not the suggestion.
- **What to tell the user:** at the start, "Let me read where this fits." When the suggestion is ready, the placement and any choice the person must make, and nothing else. When done, "The new scene is in, with its people and places." Never internal ids, levels or file names. Time points are named by their place in the story.
- **Background work stays silent:** the Investigator and the ripples are never narrated to the user.
