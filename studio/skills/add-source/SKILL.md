---
name: add-source
description: Adds new source to an existing project in two steps. One model call reads the timeline index and the new text and suggests the time point the new text follows, with the reason, who is in it, its place and time of day, and what it continues. The person confirms the placement (or names another one). Then the source is inserted exactly after that time point, the pre-graph runs on it with the form as context, and the result goes to the Graph Note inbox.
type: skill
status: active
tags: [studio, add-source, pre-graph, graph-note, story-atom, directive-62, directive-70b, directive-70d, directive-71, correction-wadd-6]
relatedTo: [pre-graph, graph-note, story-atom-insert]
---

# add-source

## What it does
Adds a new piece of source to a project that already has a graph. Step 1 (suggest): one model call (`PREGRAPH_REPAIR_MODEL`, default gpt-6-luna, reasoning effort high, structured output, no tools) gets the timeline index (every time point: id, place, time of day, cast, first 15 words) and the new text, and returns the placement form. Nothing is written in step 1. Step 2 (submit, after the person confirms): Story Atom inserts the new time points right after the confirmed time point, the pre-graph runs on them with the form as its context, and the source plus the form's relations go to the Graph Note inbox.

## When to use it
- The person adds a new scene, a flashback or a page to a project that already has a graph.
- Not for a first source (use pre-graph), and not for a correction or a fact about existing text (use graph note).

## Inputs
Step 1, `suggest`: `project_id` (an existing project, `^project_[a-z0-9_]{1,160}$`), `text` (the added part only).
Step 2, `submit`: `project_id`, `text` (the same added part), `name` (optional, up to 200 characters), and `after` (the time point the person confirmed, for example `time_point_0121`). `after` absent: nothing is written. `after: null` is refused (see Errors).

## Outputs
Step 1 writes nothing. It returns `{ project, form, stats }`. The form (flat, as the model wrote it):
- `after_time_point`: the existing time point the new text follows (null only if it opens the story).
- `reason`: the placement in plain words.
- `evidence`: `[{time_point, quote}]`, the ids and verbatim words that show it.
- `who`: `[{mention, node_id, why}]`, each person or place matched to an existing node id, or `"new"`.
- `per_new_time_point`: `[{place, time_of_day}]`, per new time point in order, from the text or the neighbors when the scene continues.
- `relations`: `[{to_node_id, kind (refers_to | continues | part_of), why}]`.
`stats`: model calls, index windows read, index lines, tokens, wall time.

Step 2 returns `{ project, new_time_points, after_time_point, status, done, mvg, context_sent, inbox, relation_notes, placement: { confirmed_after, suggested, differs_from_suggestion, form } }`. `new_time_points` are ids such as `time_point_0121_01`, between the confirmed time point and its old next one.

Without `after`, step 2 returns `{ status: 'needs placement confirmation', suggested: <the form>, placement_written: false }` and writes nothing.

## How to run it
Operator routes (the chat agent calls these; `:project` is the project id):

1. Suggest (one model call, writes nothing):
```
POST /studio-api/add-source/:project           {"text": "INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.", "name": "Harbor scene"}
GET  /studio-api/add-source/:project           -> status "suggested", result.form.after_time_point and result.form.reason
```
2. Submit without a confirmation (writes nothing):
```
POST /studio-api/add-source/:project/submit    {}
  -> {"status": "needs placement confirmation", "suggested": {...}, "placement_written": false}
```
3. Submit with the person's confirmed time point (used exactly, even if it differs from the suggestion):
```
POST /studio-api/add-source/:project/submit    {"after": "time_point_0121"}
GET  /studio-api/add-source/:project           -> status "done" (or "running", "failed"), result as above
```
`DELETE /studio-api/add-source/:project` cancels a running step. Only one run per person at a time.

## What runs inside
- Step 1, suggest: the timeline index is read from Story Atom (`story_atom_graph` for the ids, then `story_atom_window` in parts of 90 time points). One model call with the placement prompt (`studio/skill/prompts/add_source_agent.md`, V2) as the system message, the index and the new text as the user message, and the placement form as structured output. No tools. Through `callModel`, reasoning effort high.
- Step 2, submit: Story Atom's `story_atom_add_source` with `after_time_point` (new time points between the confirmed one and its next; existing time points untouched). The pre-graph (`pre-graph/index.mjs`) runs on the new time points only, with the form as its context block ("Context from the graph"). The place comes first. If the new time points are already past the extract stage (a point inserted between existing ones always is), the place of each is read from its own text by Stage 1's locations reading (the same prompt, model and effort) and written as the time point's `location` through `story_atom_change`, in the same time point form Binding uses for time of day; a point whose text names no place keeps `location` empty. A place that is not a graph node yet is added as a location node in that same write. If the new time points are still at extract, Stage 1 writes them through the job as before. Then Graph Binding runs, scoped to the same time points, and sees the places. Without a context the prompts are byte-identical to before. The source goes to the Graph Note inbox as a `source` item naming the new time points, and each form relation goes to the inbox as a `note`. The postman sends them to the levels.
- Background work: the Investigator (inside graph note) takes any flags raised by the new part.
- Logging: every model answer, raw, goes to `answers.jsonl` beside the cost log `studio-costs.jsonl` (directive 72b). Logging only.

## Rules it keeps
- The gates are in code: nothing is written without the person's confirmed placement (`confirmed_after`); `null` and an unknown time point are refused; a missing project, client or text is `invalid_request`. The form is not rewritten: it is stored as the model wrote it, and the context text is built from the form's own words.
- Evidence only: each placement, identity, place, time of day and relation rests on a quote or a time point the model was given. An uncertain answer is a guess the person can correct; the person confirms every placement.
- The person confirms the placement. The model suggests; submit needs the person's `after` value, and it may differ from the suggestion.
- One writer per level: the model never writes. Writes go through Story Atom's add path and the postman.
- No location carry: a new time point's `location` is the place its own text gives (Stage 1's reading, written through `story_atom_change`). A point whose text gives no place stays empty. The form's suggested place is context for that reading and is never written, and code never copies a neighbor.
- Latest note wins: when a note and the story text disagree, the newer note stands.
- Extras are tagged `role: extra` (the Binding field); a background person is never made a named character.
- Users fix mistakes with Graph Notes.

## Errors and what they mean
- `invalid_request`: a required field is missing or empty.
- `provider_unavailable`: the placement call needs the openai provider (`PREGRAPH_PROVIDER=openai`).
- `form_unreadable`: the model's reply held no readable JSON object. Run step 1 again.
- `index_read_failed`: a Story Atom window read failed while building the index. Nothing was written.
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
Pending: the live run on a fresh copy of the Julie project with the Story Atom insert code live (see the repair report, runs/add.r6.proof.md). Not claimed until that run is green.

## Conversation-driven operation
- **Triggers:** "I wrote a new scene", "here's an extra page", "I added a scene between X and Y", or pasted pages that are new to a project that already has a graph.
- **The call:** the chat tool is `add_source` (Studio chat, studio/chat-tools/add-source.mjs), with action `suggest`, `confirm`, `status` or `cancel`.
  1. `suggest` with `text` (the new pages only), or `attached: true` for the script the person attached; optional `name`. It writes nothing and returns `tell` (the placement in plain words, e.g. "This scene fits after the scene at The Bar at night. Shall I put it there?"), `suggested_after`, `where_in_story`, `who`, `places`, `reason`. Then it waits for the person.
  2. When the person says yes, `confirm` with `after` set to `suggested_after`. If the person names another spot, `after` is the spot they named, not the suggestion. Call `confirm` only after the person explicitly agreed in the chat.
  3. `status` until it reports done. `cancel` stops a running add when the person asks.
  4. When `suggest` or `confirm` answers `busy` (`retry: true`), say its `tell` line, wait a moment, and call the same action again with the same arguments.
- **What to tell the user:** the `tell` line of each answer, as it is, and nothing else. At the start, "Let me read where this fits." When the suggestion is ready, the placement and any choice the person must make. When done, "The new scene is in, with its people and places." Busy: "I'm still updating the story from your last note. I'll put the scene in as soon as that's done." or "Something else is still being built. I'll try again in a moment." Never internal ids, levels or file names. Time points are named by their place in the story.
- **Background work stays silent:** the Investigator and the ripples are never narrated to the user.
