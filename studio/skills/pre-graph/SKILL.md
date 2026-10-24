---
name: pre-graph
description: Builds a project's minimum viable graph (MVG) through Story Atom - Time Graph, then Graph Binding R1 and R2.
type: skill
status: active
tags: [studio, pregraph, story-atom, mvg]
relatedTo: [graph-note]
---

# pre-graph

## Purpose
Turns a project's source into the minimum viable graph (MVG). A thin wrapper over `runPregraph` (`studio/pregraph.mjs`); there is no second pipeline.

## Entry point
- Function: `preGraph({ client, project, source, report, record, signal, config })` in `studio/skills/pre-graph/index.mjs` (runs binding mode; `stage1Only`, `stage2Mode` and a test-only `run` are optional). Descriptor: `PRE_GRAPH`.
- Operator HTTP routes (`studio/server.mjs`): `POST /studio-api/pregraph` with `{name, text}` or `{project_id}`; `GET /studio-api/pregraph/:id`; `POST /studio-api/pregraph/:id/approve`; `DELETE /studio-api/pregraph/:id`.

## Inputs
`project_id` (existing project) OR `{name, text}` (new project). `signal` (abort) is passed by the caller, not part of the schema. Allowlist, size caps and one-run-per-person apply in the route.

## Outputs
`preGraph` resolves to `{ project, mvg, done, status, result }`. `mvg` is true if a report event of type `mvg` was seen.
Route run status: `done`, `needs_repair`, `stage1_done`, `blocked`, `stopped`, `failed` (error thrown), plus `awaiting_approval`, `running`, `declined`. Events (latest 60 kept, 8 shown) include `waiting`, `windows_done`, `blocked`, `mvg`, `graph_note_autostart_failed`.

## Phases
1. Time Graph: gpt-6-luna, low effort, 2 time points per call, one wave.
2. Binding Round 1: characters, locations, props, time_of_day; one high-effort call per type (doubled, with a tie-break where the two answers disagree).
3. Binding Round 1 loops (`studio/skill/refine.mjs`, characters and locations): up to 3 loops (`config.refinePasses`, default 3; 0 = off). Each loop re-reads the graph, so loop 2 builds on loop 1. A loop resolves pronouns and vague mentions ("he", "her", "an older woman") per time point, with the exact source words as evidence; links same-person / same-place identities (born_from / same_as, places `parent`). Nothing is deleted or split. A loop that adds no link ends the loops early (`stop: no_change`; `config.refineMinPasses` = 1 loop at least). After the last loop, a mention still without evidence is marked on its node: `unresolved: true`, and a character is marked `role: extra` with its time points (a background character, never guessed onto a main character).
4. Binding Round 2: dialogue (speaker), action (doer), wardrobe (wearer); loop 1 binds every node.
5. Binding Round 2 loops: exactly 2 (`config.round2Loops`, default 2). Loop 2 re-reads the graph and asks only the nodes still without an owner or noted as text in loop 1.
MVG = the graph after Round 2 is written (`mvg` event, after `binding_loops_done`): every time point has its entities and their bindings; the Graph Note loop grows the rest.

## Binding loop records
Every loop emits one `binding_loop` row, both as a report event and as a record (`kind: 'binding_loop'`), read from the graph after the loop: `loop` (`R1.0` = after Round 1 and before the loops, `R1.1`..`R1.3`, `R2.1`, `R2.2`), `round`, `pass`, `label`, character and location node / identity counts, pronoun and vague mention nodes (total and still open), `links` (refers_to, born_from, same_as, parent totals), `merges` (links this loop added, per kind) with `merges_total` and `changed`, owner coverage (`owners`: dialogue with speaker, action with doer, wardrobe with wearer), `unresolved_extras` (`{node, name, class, time_points}`), `unresolved_locations`, `wall_ms`, and `stop` on the last Round 1 loop. The run ends with one `binding_loops_done` record (`r1_loops`, `r1_stop`, `r2_loops`, `marked`, the final unresolved lists). No cost fields. `node _loop/tools/loops-table.mjs <records.jsonl>` prints the per-loop table from these rows.

## Writes policy
Nothing dropped: no write is refused. What does not fit a field lands as text in the node's notes. Nothing is deleted, renamed or split: identities are linked (`born_from` for characters, `same_as` for other kinds), owners as `spoken_by` / `done_by` / `involves` / `worn_by`, mentions as time-scoped `refers_to`.

## Prompts
Single source of truth, `studio/skill/prompts/`: `time_graph.md`, `binding_characters.md`, `binding_locations.md`, `binding_props.md`, `binding_time_of_day.md`, `binding_dialogue.md`, `binding_action.md`, `binding_wardrobe.md`, `binding_reconcile.md`, `binding_tiebreak.md`, and the Round 1 loop prompts `binding_refine_characters.md` and `binding_refine_locations.md`.

## Health and cost records
Every model call is recorded through `record` (cost log, `kind: 'model'`); also `stage1_summary`, `stage1_submit`, `stage2_mode_done`, `stage2_closeout`, `binding_write`, `binding_loop`, `binding_loops_done` and `mvg` entries.

## Graph Note autostart
After a binding run reports `mvg`, the server starts the Graph Note loop for the project unless `GRAPH_NOTE_AUTOSTART=0`. A failure is reported as `graph_note_autostart_failed`.

## How Chat Lead wires it
A chat tool calls `POST /studio-api/pregraph` or `preGraph()` (the existing `startPregraph` in `chatCtx`). It must keep the person's Approve press before spending: the chat starts the run with `approved: false` (status `awaiting_approval`); only the person's `POST /:id/approve` launches it. A run left unapproved lapses after 30 minutes.
