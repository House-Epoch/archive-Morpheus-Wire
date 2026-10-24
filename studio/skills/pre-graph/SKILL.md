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
2. Binding Round 1, one parallel wave: characters, locations, props, time_of_day (one high-effort call per type, doubled, with a tie-break where the two answers disagree) AND the mention calls for characters and locations (`studio/skill/mentions.mjs`, small chunks of 12 mentions, not doubled). A mention is a pronoun or a vague description ("he", "her", "they", "the man", "the men", "an older woman", "here", "the front"). Each mention time point goes to the model with ~200 tokens of source around it and the named nodes present there; the model resolves it decisively when the text points to one named person or place (refers_to at that time point, the exact source words as evidence), else leaves it open. Writes after the groups: refers_to links + evidence notes; a mention node whose every moment is one identity is absorbed by it (born_from for characters, same_as for places). A mention still without evidence is marked on its node: `unresolved: true`, and a character `role: extra` with its time points (a background character, never guessed onto a main character). Nothing is deleted or split.
3. Binding Round 2, once: dialogue (speaker), action (doer), wardrobe (wearer).
No extra loops (OVERRIDE 8 = directive 58): one Round 1 and one Round 2.
MVG = the graph after Round 2 is written (`mvg` event, after `binding_loops_done`): every time point has its entities and their bindings; the Graph Note loop grows the rest.

## Binding round records
Three `binding_loop` rows (record kind kept for the table tool), both as a report event and as a record, read from the graph: `loop` `R0` (before Binding), `R1` (after Round 1, with `mentions` stats per kind), `R2` (after Round 2); `round`, `label`, character and location node / identity counts, pronoun and vague mention nodes (total and still open), mention time points (total and open), `links` (refers_to, born_from, same_as, parent totals), `merges` (links this round added) with `merges_total` and `changed`, owner coverage (`owners`), `unresolved_extras` (`{node, name, class, time_points}`), `unresolved_locations`, `wall_ms`. The run ends with one `binding_loops_done` record (`r1_loops` 1, `r2_loops` 1, `marked`, the final unresolved lists) and `mvg` (`ms_round1`, `ms_round2`, `ms_total`). No cost fields. `node _loop/tools/loops-table.mjs <records.jsonl>` prints the table from these rows.

## Writes policy
Nothing dropped: no write is refused. What does not fit a field lands as text in the node's notes. Nothing is deleted, renamed or split: identities are linked (`born_from` for characters, `same_as` for other kinds), owners as `spoken_by` / `done_by` / `involves` / `worn_by`, mentions as time-scoped `refers_to`.

## Prompts
Single source of truth, `studio/skill/prompts/`: `time_graph.md`, `binding_characters.md`, `binding_locations.md`, `binding_props.md`, `binding_time_of_day.md`, `binding_dialogue.md`, `binding_action.md`, `binding_wardrobe.md`, `binding_reconcile.md`, `binding_tiebreak.md`, and the Round 1 mention prompts `binding_mentions_characters.md` and `binding_mentions_locations.md`.

## Health and cost records
Every model call is recorded through `record` (cost log, `kind: 'model'`); also `stage1_summary`, `stage1_submit`, `stage2_mode_done`, `stage2_closeout`, `binding_write`, `binding_loop`, `binding_loops_done` and `mvg` entries.

## Graph Note autostart
After a binding run reports `mvg`, the server starts the Graph Note loop for the project unless `GRAPH_NOTE_AUTOSTART=0`. A failure is reported as `graph_note_autostart_failed`.

## How Chat Lead wires it
A chat tool calls `POST /studio-api/pregraph` or `preGraph()` (the existing `startPregraph` in `chatCtx`). It must keep the person's Approve press before spending: the chat starts the run with `approved: false` (status `awaiting_approval`); only the person's `POST /:id/approve` launches it. A run left unapproved lapses after 30 minutes.
