---
name: sa-graphbinding
description: Story Atom Graph Binding. Stage 2 of the graph build (PLAN-010), run by Story Atom behind its own tool. Two named steps after time_graph: inverted_collision_binding (collision buckets) and parallel_2_wave_micro (two-wave location consolidation with the Planetary Guard).
owner: story-atom
plan: PLAN-009 B2 (Rule-Clear-Authority detail 4); B3 (EXP-022) is re-applied here as a story-atom experiment
---
# sa-graphbinding

## Hybrid build (default)

The default `story_atom_pregraph_start` runs the hybrid build (`service/sa/hybrid/`, frozen engine in `hybrid/`), not the steps below. `steps` read `roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write`. In the hybrid, binding is done by the roster and lane pool (Wave 0) and the culture and mop-up bind (Wave 2, `culture_bind`); there is no separate Graph Binding run. `story_atom_pregraph_start` runs the whole chain once. Failed calls are retried by the next start; answered calls are never paid twice. `story_atom_graphbinding_start` is a legacy-build tool.

## Legacy build (STORY_ATOM_BUILD=legacy, one release)

The text below describes the older build. It runs only with the rollback setting `STORY_ATOM_BUILD=legacy` on the service, for one release.

## PLAN-010 steps

The build runs `PREGRAPH_STEPS` in order: `time_graph` (sa-timegraph), then this skill's two steps (`BINDING_STEPS`, `pregraph/skill/binding.mjs`):

1. **`inverted_collision_binding`**: characters and locations split into bounded parallel collision buckets (`buildCollisionBuckets`: lexical and scene co-presence collisions), effort low.
2. **`parallel_2_wave_micro`**: surviving locations in two parallel micro-call waves: Wave 1 (`parallel_2_wave_micro_w1`, local scene stamp, `prompts/binding_locations_wave1.md`) and Wave 2 (`parallel_2_wave_micro_w2`, surviving container reduce, `prompts/binding_locations_wave2.md`), with the Planetary Guard (`isWorldLocation`).

Defaults (`CONFIG`): `bindingEffort` low, `bindingPasses` 1, code name-merges off (`noCodeMerges`, `PREGRAPH_CODE_MERGES=1` turns them on), collision buckets on (`PREGRAPH_COLLISION_BUCKETS`, max `PREGRAPH_COLLISION_BUCKET_MAX` 18), two-wave locations on (`PREGRAPH_TWO_WAVE_LOCATIONS`). The Planetary Guard, the collision buckets and the `noCodeMerges` default were placed and approved by EJ. `story_atom_graphbinding_start` runs answer and `story_atom_run` list `steps: ["inverted_collision_binding", "parallel_2_wave_micro"]`.

## Tools

| Tool | What it does |
|---|---|
| `story_atom_graphbinding_start {project_id}` | Graph Binding alone on a project whose Time Graph is written, as a background run (`kind: graphbinding_build`). |
| `story_atom_pregraph_start {project_id}` | The whole build (Time Graph, Binding, close-out). |

Answer at once: `{project_id, run, kind: "graphbinding_build", steps: ["inverted_collision_binding", "parallel_2_wave_micro"], status: "running", done: false}` (or `already_running: true`: one engine run per project). Poll `story_atom_run {run}`: `steps`, `graph_status`, and when done `result`:

```
{ binding_done: true,
  step_sequence: ["inverted_collision_binding", "parallel_2_wave_micro"],
  step_stats: {
    inverted_collision_binding: { characters: {step, chunks, ...}, locations_collision_chunks },
    parallel_2_wave_micro: { step, step_sequence, collision_chunks, chunks, wave1_calls, wave2_calls,
                             surviving_roots, world_nodes_guarded, mode } },
  mvg_ms, steps, completion_scope: "graph_workflow", graph_status }
```

The stats are the ones `runBinding` returns (`round1.characters.stats`, `round1.locations.stats`). `story_atom_pregraph_start` reports the same `step_stats`, plus `time_graph: {time_points, stage1}`, with `step_sequence: ["time_graph", "inverted_collision_binding", "parallel_2_wave_micro"]`.

## Execution

- `run/index.mjs`: `startGraphBindingRun`, the tool's entry, and `bindingStepStats`. It calls main's `runBinding` (`pregraph/skill/binding.mjs`) with main's `CONFIG` through `service/sa/pregraph_runs.mjs` `startEngineRun`; nothing is copied or re-implemented. `story_atom_pregraph_start` runs `time_graph` and then the same `runBinding` (inside `runPregraph`).
- One pass (`BINDING_PASSES` 1): inside it, `runBinding` runs both steps for characters and locations (with time of day and the mention calls in the same wave), then the owners of dialogue, action and wardrobe, as main's binding.mjs does them.
- Engine code (shared, not copied): `pregraph/skill/binding.mjs` (`BINDING_STEPS`, `buildCollisionBuckets`, `runTwoWaveLocations`, `isWorldLocation`), `mentions.mjs`, `names.mjs` and `merge-rules.mjs` (the name merge pre-binding, off by default), `places.mjs`, `slice-tool.mjs` (`read_slices`), `context-block.mjs`, prompts `pregraph/skill/prompts/binding_*.md`.
- Model: `PREGRAPH_REPAIR_MODEL` (default gpt-6-luna), effort `PREGRAPH_BINDING_EFFORT` / `PREGRAPH_REPAIR_EFFORT` (default low); passes `BINDING_PASSES` (default 1).
- Binding only, on a local file store, outside the server: `pregraph/skill/run-binding-only.mjs`.

## Rules

The name merge pre-binding is the one allowed deterministic step, and under PLAN-010 it is off by default (`noCodeMerges`). The PLAN-010 guards above are EJ's own and approved. Otherwise nothing deterministic runs after a model answer (Rule-No-Code-Checks). The code checks still in the engine are listed in `docs/reports/engine-code-checks.md` (report only; removal needs EJ's approval).
