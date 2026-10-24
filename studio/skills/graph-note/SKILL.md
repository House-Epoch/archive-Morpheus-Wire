---
name: graph-note
description: Grows a project graph after the MVG, level by level (L1-L6), with an inbox for notes and added sources.
type: skill
status: active
tags: [studio, graph-note, story-atom]
relatedTo: [pre-graph]
---

# graph-note

## Purpose
After the MVG, one gpt-6-luna extra-high agent grows the graph through six levels (`LEVEL_NAMES`): L1 Root Atoms, L2 Story Foundations, L3 World and Events, L4 Entities and Narratives, L5 Narrative Development, L6 Expression. Levels run sequentially; each level is written against Story Atom's schema. A thin wrapper over `GraphNoteLoop` (`studio/skill/graph-note.mjs`).

## Entry point
- Function: `graphNote(loop, { action, text, name })` in `studio/skills/graph-note/index.mjs`. Descriptor: `GRAPH_NOTE`. `start`/`resume` run `loop.start()`; `status` awaits `loop.ready` then `loop.status()`; `note`/`source` call `loop.inbox(...)` and return `{id}`. Bad input throws Error code `invalid_request`.
- Routes: `POST /studio-api/graph-note/:project/start`; `GET /studio-api/graph-note/:project`; `POST /studio-api/graph-note/:project/inbox` with `{kind: 'note'|'source', text, name?}`.

## Inputs
`project_id`, `action` (start | resume | status | note | source), `text` (required for note/source), `name` (optional, for source). The route also caps `text` at the pregraph character limit (413).

## Outputs
Status: `{ project, running, current_level, queue[], completed[], failed[], inbox[] (text cut to 300 chars), runs, last_error }`; the route adds the latest 8 `events`. note/source: `{ id }` like `inbox_3`.

## Inbox semantics
An item jumps ahead of the queue and is applied at the next level boundary. Affected levels are re-queued. An added source is placed from existing evidence; inferences are marked. Up to 50 pending items (`inbox_full` beyond).

## Persistence and resume
State is saved with `fileStateStore` at `FILE_DIR/graph-note/<project>.json`. After a restart the running level goes back to the front of the queue; `start`/`resume` re-queues failed levels. Completed levels never re-run. `start` is idempotent.

## Writes policy
Nothing dropped. Differently named personas are not identity-linked; the grouping lands as text on both nodes.

## Prompts
`studio/skill/prompts/graph_note_level.md`, `studio/skill/prompts/graph_note_inbox.md`.

## How Chat Lead wires it
A chat tool calls the routes above (or `graphNote()` with a loop from the server) for start/status, and posts the person's remarks or pasted sources to the inbox as `note`/`source`. It runs after pre-graph reports `mvg` (autostart is on by default).
