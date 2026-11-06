---
name: sa-addsource
description: Story Atom Add Source. Insert new source text at the place in the story the person confirmed, then build the graph for the new time points only (place reading, Time Graph, Binding) with the rest of the graph as context. Run by Story Atom behind its own tools.
owner: story-atom
plan: PLAN-009 B2 (Rule-Clear-Authority detail 6)
---
# sa-addsource

## Hybrid build (default)

`story_atom_addsource_build` inserts the new source after the confirmed time point as before. In hybrid mode it then rebuilds the whole story through the hybrid (the hybrid reads the story as one piece), so `steps` are the hybrid steps. With `STORY_ATOM_BUILD=legacy` it builds only the new time points with the legacy steps below.

## Legacy build (STORY_ATOM_BUILD=legacy, one release)

The flow below names the legacy steps (`time_graph`, `inverted_collision_binding`, `parallel_2_wave_micro`).

## Flow

1. The calling agent proposes where the new text goes (after which time point) and the person confirms it. Only the person confirms.
2. `story_atom_addsource_build {project_id, text | file | source_path, after_time_point, context?}`: Story Atom inserts the text after the confirmed time point (suffixed ids such as `time_point_0151_01`, existing time points unchanged) and runs the engine scoped to the new time points through the same PLAN-010 steps (`time_graph`, `inverted_collision_binding`, `parallel_2_wave_micro`), as one background run (`kind: addsource_build`). `context` is the confirmed placement in plain words (who and where), prepended to the scoped calls.
3. Poll `story_atom_run {run}`: `graph_status`, and when done `result.added_time_points`, `result.ingest_run`, the scoped build result. One engine run per project (`already_running: true`).

`story_atom_add_source` (insert only, the job loop path; prompt `skill/ADD-SOURCE.md`) stays available for callers that fill the forms themselves.

## Execution

- `run/index.mjs`: `startAddSourceBuild`. It calls Story Atom's own `story_atom_add_source`, waits for the cut, takes the new time point ids as the scope and runs `runPregraph {scope, context}` through `service/sa/pregraph_runs.mjs` `startEngineRun`.
- Engine code (shared, not copied): `pregraph/pregraph.mjs` (`placeScope`, scoped Stage 1), `pregraph/skill/binding.mjs` (scoped Binding).

## Not here yet

- The placement suggestion call (an LLM reading the timeline index) and posting the added source to the graph-note inbox as a source item. Both stay with the caller today.

## Rules

Rule-No-Code-Checks and Rule-Clear-Authority, as for every sa-* skill.
