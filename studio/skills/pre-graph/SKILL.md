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
2. Binding R1: characters, locations, props, time_of_day; one high-effort call per type.
3. Binding R2: dialogue, action, wardrobe.
MVG = the graph after R1 and R2 are written: every time point has its entities and their bindings; the Graph Note loop grows the rest.

## Writes policy
Nothing dropped: no write is refused. What does not fit a field lands as text in the node's notes.

## Prompts
Single source of truth, `studio/skill/prompts/`: `time_graph.md`, `binding_characters.md`, `binding_locations.md`, `binding_props.md`, `binding_time_of_day.md`, `binding_dialogue.md`, `binding_action.md`, `binding_wardrobe.md`, `binding_reconcile.md`, `binding_tiebreak.md`.

## Health and cost records
Every model call is recorded through `record` (cost log, `kind: 'model'`); also `stage1_summary`, `stage1_submit`, `stage2_mode_done`, `stage2_closeout` and `mvg` entries.

## Graph Note autostart
After a binding run reports `mvg`, the server starts the Graph Note loop for the project unless `GRAPH_NOTE_AUTOSTART=0`. A failure is reported as `graph_note_autostart_failed`.

## How Chat Lead wires it
A chat tool calls `POST /studio-api/pregraph` or `preGraph()` (the existing `startPregraph` in `chatCtx`). It must keep the person's Approve press before spending: the chat starts the run with `approved: false` (status `awaiting_approval`); only the person's `POST /:id/approve` launches it. A run left unapproved lapses after 30 minutes.
