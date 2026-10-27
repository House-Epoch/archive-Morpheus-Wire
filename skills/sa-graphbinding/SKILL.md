---
name: sa-graphbinding
description: Story Atom Graph Binding. Stage 2 of the graph build, run by Story Atom behind its own tool. The name merge pre-binding, then two passes of Round 1 (identities, places, time of day, mentions) and Round 2 (owners of dialogue, action and wardrobe).
owner: story-atom
plan: PLAN-009 B2 (Rule-Clear-Authority detail 4); B3 (EXP-022) is re-applied here as a story-atom experiment
---
# sa-graphbinding

## Tools

| Tool | What it does |
|---|---|
| `story_atom_graphbinding_start {project_id}` | Graph Binding alone on a project whose Time Graph is written, as a background run (`kind: graphbinding_build`). |
| `story_atom_pregraph_start {project_id}` | The whole build (Time Graph, Binding, close-out). |

Same answer and polling as sa-timegraph: `{project_id, run, status: "running"}` at once, then `story_atom_run {run}` with `graph_status`; `result.binding_done` when Binding finished. One engine run per project (`already_running: true`).

## Execution

- `run/index.mjs`: `startGraphBindingRun`, the tool's entry (`runBinding` through `service/sa/pregraph_runs.mjs` `startEngineRun`).
- Engine code (shared, not copied): `pregraph/skill/binding.mjs`, `mentions.mjs`, `names.mjs` and `merge-rules.mjs` (the name merge pre-binding), `places.mjs`, `slice-tool.mjs` (`read_slices`), `context-block.mjs`, prompts `pregraph/skill/prompts/binding_*.md`.
- Model: `PREGRAPH_REPAIR_MODEL` (default gpt-6-luna), effort `PREGRAPH_REPAIR_EFFORT`; passes `BINDING_PASSES` (2).
- Binding only, on a local file store, outside the server: `pregraph/skill/run-binding-only.mjs`.

## Rules

The name merge pre-binding is the one allowed deterministic step; nothing deterministic runs after a model answer (Rule-No-Code-Checks). The code checks still in the engine are listed in `docs/reports/engine-code-checks.md` (report only; removal needs EJ's approval).
