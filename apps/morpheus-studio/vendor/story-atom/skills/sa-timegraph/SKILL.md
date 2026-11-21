---
name: sa-timegraph
description: Story Atom Time Graph. Stage 1 of the graph build, run by Story Atom behind its own tool. Reads the cut source 4 time points per call and writes cast, wardrobe, locations, props, verbatim dialogue, action, time of day and owners.
owner: story-atom
plan: PLAN-009 B2 (Rule-Clear-Authority detail 3)
---
# sa-timegraph

The Time Graph is a Story Atom function and a premier tool of this repo. Callers only call the tool.

## Hybrid build (default)

The default `story_atom_pregraph_start` runs the hybrid build (`service/sa/hybrid/`, frozen engine in `hybrid/`), not the steps below. `steps` read `roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write`. In the hybrid the Time Graph is Wave 1: 4 time points per call from the project's stored time points (ids unchanged), followed by the grouped calls for the story-wide kinds. It is one wave of the single build; the whole chain runs from one `story_atom_pregraph_start` call, through compile and write into the store. A failed call is retried by the next start; an answered call is never paid twice (provider task ledger). `story_atom_timegraph_start` (Time Graph alone) is a legacy-build tool.

## Legacy build (STORY_ATOM_BUILD=legacy, one release)

The text below describes the older build. It runs only with the rollback setting `STORY_ATOM_BUILD=legacy` on the service, for one release.


## PLAN-010 steps

The build runs three named steps in order (`PREGRAPH_STEPS`, `pregraph/pregraph.mjs`): **`time_graph`** (this skill), then **`inverted_collision_binding`** and **`parallel_2_wave_micro`** (sa-graphbinding). Every run answer and `story_atom_run` lists the steps it covers in `steps`: `story_atom_timegraph_start` covers `["time_graph"]`, `story_atom_pregraph_start` all three.

## Tools

| Tool | What it does |
|---|---|
| `story_atom_timegraph_start {project_id}` | The Time Graph alone, as a background run (`kind: timegraph_build`). |
| `story_atom_pregraph_start {project_id}` | The whole build: Time Graph, Graph Binding and the close-out (Nik's build tool, PR #41). Use this for a fresh project. |

Both return `{project_id, run, status: "running", done: false}` at once (or `already_running: true` with the run already going: one engine run per project). Poll `story_atom_run {run}`: `completion_scope: "graph_workflow"`, `graph_status` (`running | satisfied | repair | blocked | stopped | unfinished | failed`), and when done `result` (`stage1_done`, `time_points`, `flagged`, `jobs`, `stage1`). After the Time Graph alone the graph is not done yet, so `graph_status` reads `unfinished` until Binding runs.

## Execution

- `run/index.mjs`: `startTimeGraphRun`, the tool's entry. It runs the engine in process through Story Atom's own tool handler as the requesting user (`service/sa/pregraph_runs.mjs` `startEngineRun`).
- Engine code (shared with sa-graphbinding and sa-addsource, not copied): `pregraph/pregraph.mjs` (Stage 1, `runPregraph {stage1Only}`), `pregraph/windows.mjs`, `pregraph/time-graph-owners.mjs`, prompt `pregraph/skill/prompts/time_graph.md`, schema block `pregraph/skill/schema.mjs`.
- Model: `PREGRAPH_STAGE1_MODEL` (default gpt-6-luna), effort `PREGRAPH_STAGE1_EFFORT` (low). See `pregraph/README.md`.

## Rules

Rule-No-Code-Checks: what the model returns is written as given; fix wrong results in `time_graph.md`. Rule-Clear-Authority: the Studio never runs this engine; it calls the tool.
