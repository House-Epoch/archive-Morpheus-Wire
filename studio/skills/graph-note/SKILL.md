---
name: graph-note
description: Grows a project graph after the MVG with a postman and six parallel level specialists (L1-L6, medium effort); accepts notes, added sources and corrections, and returns a receipt for each.
type: skill
status: active
tags: [studio, graph-note, story-atom, postman, level-specialists, directive-55]
relatedTo: [pre-graph]
---

# graph-note

## Purpose
After the minimum viable graph (MVG) exists, the graph is grown level by level through the six levels (`LEVEL_NAMES`): L1 Root Atoms, L2 Story Foundations, L3 World and Events, L4 Entities and Narratives, L5 Narrative Development, L6 Expression. User notes, added sources and corrections arrive at any time and each gets a receipt. A thin wrapper (`studio/skills/graph-note/index.mjs`) over `GraphNoteMesh` (`studio/skill/graph-note-mesh.mjs`, directive 55); it also works with the sequential `GraphNoteLoop` (`studio/skill/graph-note.mjs`), which has no `receipt()`.

## Design
- Flow: postbox -> postman (`graph_note_postman`) -> six level inboxes -> specialists `graph_note_L1` .. `graph_note_L6`, running in parallel.
- Postbox: user notes, sources and corrections, plus change reports and bounces from the specialists. The postman takes the whole postbox as one batch (after a short window), splits each item per level and delivers each fragment to every level it belongs to. If the postman names no level for an item (other than a change report), it is re-sent once, then delivered to every candidate level (`postman_fallback`).
- One watcher per level: when a level inbox has items and its specialist is idle, the specialist takes all items as one batch; when it finishes and the inbox has items it fires again; empty inbox = idle.
- Write ownership: only the specialist of a level writes nodes of that level's kinds. Links may point to any level. Content it cannot own (another level's node, nothing to attach to) is forwarded as a correction for the owning level (`converted`); after `hopsMax` forwards it is kept on the receipt as `unplaced` and never written by a non-owner.
- Ripples: after writing, a specialist posts a `change_report` to the postman, which delivers ripples to the levels that depend on the change. A ripple obeys `rippleCap` (default 2) per origin note per level and `rippleDepth` (default 3); the full pass ripples once per level. A ripple over the limit is recorded on the receipt as `capped`.
- Bounce: a specialist may bounce an item that does not belong to its level. The first bounce goes back to the postman (never back to the bouncing level when other levels exist); a second bounce becomes a correction for L4 information. Full-pass and ripple items are not bounced.
- Latest note wins: `set_description` / `set_fields` replace a value on the node; the node holds only the current value and no "Earlier version" line is written. The replaced or losing value stays readable in Story Atom's node versions. Nothing is deleted or dropped.
- Concurrency: model calls run in parallel; the Story Atom write phase of each batch is serialized by one write lock, so specialists never race on node versions.
- No cost rows (directive 55g): operational events only, through `report()`.

## Entry points
- Function: `graphNote(loop, { action, text, name, id })` in `studio/skills/graph-note/index.mjs`. Descriptor: `GRAPH_NOTE`. `start`/`resume` run `loop.start()`; `status` awaits `loop.ready` then `loop.status()`; `note`/`source`/`correction` call `loop.inbox({kind, text, name?})` and return `{id}`; `receipt` requires `id` matching `/^inbox_\d+$/`, awaits `loop.ready`, and returns `loop.receipt(id)`. Errors: Error code `invalid_request` for bad input or a loop without `receipt()`; code `not_found` for an unknown receipt id.
- Routes: `POST /studio-api/graph-note/:project/start`; `GET /studio-api/graph-note/:project`; `POST /studio-api/graph-note/:project/inbox` with `{kind: 'note'|'source'|'correction', text, name?}`; `GET /studio-api/graph-note/:project/receipt/:id`.

## Inputs
`project_id`, `action` (start | resume | status | note | source | correction | receipt), `text` (required for note/source/correction), `name` (optional, for source), `id` (receipt id `inbox_N`, required for receipt). The inbox route also caps `text` at the pregraph character limit (413).

## Outputs
Status (mesh): `{ project, mode: 'mesh', started, running, settled, running_levels[], max_parallel, postman: {running, items[]}, postbox: [{id, type}], inboxes: {L1..L6: [{item, type, depth, delivery?}]}, completed[], failed[], receipts[], runs, last_error }`. `settled` is true when no task runs and no postbox or inbox has items. `failed` entries list their item ids.

note / source / correction: `{ id }` like `inbox_3`.

Receipt: `{ id, kind, seq, at, status: queued|routed|applied|failed, deliveries: [{id, level, fragment, status, applied, at}], ripples: [{id, level, from_level, fragment, status, applied, at, depth}], applied_at, receipt }`. Delivery and ripple status values seen in code: queued, running, applied, failed, bounced, capped (ripples). `receipt` is a plain-text summary written when the status becomes applied or failed. A receipt may also carry `unplaced: [{from_level, level, text}]`.

## Events
Reported through `report()` as `{ type: 'graph_note', event, ... }`:
- `inbox_added {item, kind}`
- `postman_start {items}`; `postman_done {items, deliveries}`; `postman_failed {items, error}`; `postman_fallback {item, levels}`; `source_failed {item, error}`
- `delivered {item, level, depth, type}`; `capped {item, level, depth, origin_notes}`
- `bounced {item, level, to}` with `to` = `postman` or `L4_information`
- `converted {level, to_level, kind, origin_notes}`; `unplaced {level, to_level, origin_notes, text}`
- `specialist_start {level, items, running_levels}`; `specialist_done {level, items, running_levels, added, updated, links}`; `specialist_failed {level, error}`
- `change_report {level, changed, origin_notes}`; `change_settled {item, level}`
- `receipt_applied {id, status}`; `settled {}`; `task_failed {task, error}`

## Config knobs
Defaults (`MESH_DEFAULTS`) can be overridden through `config`:
- `postmanWindowMs` 1500 (batch window of the postman)
- `rippleCap` 2 (ripples per origin note per level); `rippleDepth` 3
- `effort` 'medium'; `config.graphNoteEffort` takes precedence (the server sets it from env `GRAPH_NOTE_EFFORT`)
- `inboxMax` 50 (open receipts, queued or routed; `inbox_full` beyond)
- `timePointsPerNode` 12, `timePointsMax` 80 (time points cited to a specialist)
- `hopsMax` 3 (forwards before an item is kept as `unplaced`)
- `graphNotePartSize` = `PART_SIZE` 120 (nodes per kind per full-pass part)
- `GRAPH_NOTE_MODE=sequential` selects the old `GraphNoteLoop` (a server-side choice; the mesh code does not read it).

## Persistence
State is saved with `fileStateStore` at `FILE_DIR/graph-note/<project>.mesh.json`. After a restart a running level batch goes back to the front of its inbox and the postman batch back to the postbox; running deliveries return to queued. `start()` is idempotent: the first call queues a full pass into all six inboxes, later calls re-queue failed batches (once each).

## Investigator (background repair, inside graph note)

**What it does.** Looks at every open unresolved mention or extra (a vague name or a pronoun that the Binding pass could not resolve) and tries to resolve it from the wider source. Each flag gets one investigation and then closes. The graph changes only through the owning level's specialist.

**When it runs.** It starts with the mesh: the graph note entry (`graphNote()` `start` or `resume`, which the server's start route also calls) starts it after the mesh starts. It is one object per project, so a second start does not start a second one. It has its own watcher and its own flag list, separate from the postman and the six level inboxes. It polls the graph every 3 seconds and again on each mesh change (`specialist_done`, `settled`). When its list is empty it idles; when a new flag appears it fires again.

**Inputs (the flags it admits).** A node carrying `unresolved: true` and not `investigated: true`, when the node is a character or a location. A Story Atom flag of kind `review_finding` or `state_evidence` on such a node also enters. Every other Story Atom flag (for example `empty_optional_field`) is counted by kind and filtered out before any call is made. A node enters once.

**Outputs.** One correction per flag, routed through the postman to the owning level (the level of the node's kind):
- attach: `refers_to`, `part_of` or `absorb` to one related node, with the evidence chain (verbatim quotes with their time point ids);
- open: no link; the reason and the steps looked at;
- both: `investigated: true` on the node; a character closed as open gets `role: extra (background character at <time points>; the text does not show who this is)`; a character that attaches loses its `role: extra` line; locations are never tagged.
The owning level's specialist writes these in its own write, with its other changes.

**What runs inside.** One model call per flag, all in parallel, at most 8 in flight. Model `repairModel`, reasoning effort medium, no retries. The evidence for each call: the flag's time-point windows, widened by at least 200 tokens on each side (measured); the related characters and locations (on the same and the neighbouring time points, named in the widened text, or on a location's part_of chain), at most 40, nearest first; earlier versions of up to 4 nodes from Story Atom; the user's notes that name the flag. Prompt: `studio/skill/prompts/investigator.md`, schema first, answer form `{decision, relation, target_id, evidence_chain, reason}`.

**Rules.** Evidence only. Code keeps an attach only when the target is one of the related nodes and at least one quote is verbatim in the windows; otherwise it becomes open. One pass: every flag closes; no retries, no re-queue. One writer per level: the investigator never writes a node. Pure background: no chat lines, no UI, no receipts. Nothing is dropped: a flag that does not resolve leaves its node as it was, plus the investigated line.

**Errors.** A failed model call or a failed correction closes the flag as `error` with no correction. The node is left as it was, not marked investigated, so it stays unresolved and is reported as an error in the status. A failed Story Atom flag read is logged once and the scan goes on. A failed poll is logged as `poll_failed`. After a restart, a flag whose call was running goes back to the queue.

**Status and log.** `GET /studio-api/investigator/:project` is read only, for proof, and answers only the project's owner (404 otherwise). It returns `running`, `settled`, `queued`, `in_flight`, `counts`, `sa_flags` (seen and filtered by kind, entering), `flags[]` and `timeline`. The JSONL log is `FILE_DIR/investigator/<project>.jsonl` (rows `flag_in`, `call_start`, `call_end` with the input counts and the parsed answer, `correction`, `closed`). The state is `FILE_DIR/investigator/<project>.state.json`.

**Proof** (project `project_repair_lead_investigator_extras_tagged_run_4`, a fresh Julie copy, run 4). 21 flags in (14 characters, 7 locations). 131 Story Atom flags seen, all `empty_optional_field`, all filtered, no call spent on them. 21 calls, 21 closed (closed == in). 1 attach (`a table` part_of `the last light bar`, written as the location's `parent`), 20 open. Unresolved lines went from 21 to 1 resolved by link and 20 investigated-open. The 14 open characters carry `role: extra`; the locations carry none. The investigator window was 55 s. The note was sent during the run and applied after the investigator's last close, with 7 mesh events inside that window. Mesh start to settled: 292 s.

## Prompts
`studio/skill/prompts/graph_note_postman.md`, `studio/skill/prompts/graph_note_specialist.md` (`{{LEVEL}}` and `{{LEVEL_NAME}}` filled per level). Legacy for sequential mode: `graph_note_level.md`, `graph_note_inbox.md`.

## How Chat Lead wires it
A chat tool calls the routes above (or `graphNote()` with a loop from the server) for start/status, posts the person's remarks, pasted sources or corrections to the inbox as `note`/`source`/`correction`, keeps the returned `inbox_N` id, and reads the receipt to tell the person where the item landed and whether it was applied. It runs after pre-graph reports `mvg` (autostart is on by default).
