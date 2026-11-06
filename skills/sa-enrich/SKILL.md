---
name: sa-enrich
description: Story Atom graph enrichment. After the pre-graph is built, one background run reads the source in windows and fills the graph with cast looks, wardrobe, condition states, place looks and motion, each tagged provenance evidence or inferred.
owner: story-atom
plan: graph-enrichment (contract: morpheuswire/_enrichment/CONTRACT.md)
---
# sa-enrich

## Hybrid build (default)

The default `story_atom_pregraph_start` runs the hybrid build (`service/sa/hybrid/`, frozen engine in `hybrid/`), not the steps below. `steps` read `roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write`. The first build already enriches (Wave 3 per entity, prop and building, then L5, L6 and staging). `story_atom_enrich_start {project_id, force?}` reruns only those hybrid enrichment waves (and compile and write) on a built project, as one background run (`kind: enrichment`); one live run per project, `force: true` starts a new one after a finished run. Failed calls are retried by the next start; answered calls are never paid twice. Values keep provenance `evidence` or `inferred`.

## Legacy build (STORY_ATOM_BUILD=legacy, one release)

The text below describes the older build. It runs only with the rollback setting `STORY_ATOM_BUILD=legacy` on the service, for one release.

Enrichment is owned by Story Atom. Callers (the Studio's `graph-enrichment` skill) meet it only through the MCP tool below; no caller imports this folder.

## Tool

| Tool | Use |
|---|---|
| `story_atom_enrich_start {project_id, force?}` -> `{project_id, run, status: 'running' / 'already_running' / 'done', done}` | Start enrichment of an owned, built graph as a background run (`kind: enrichment`). One live run per project: a second call while it runs returns the same run (`already_running`). After a finished run it returns that run (`done`) until `force: true` starts a new one. |

Progress and result are read through the existing `story_atom_run {run}` (`completion_scope: enrichment`; `job` 0 observe, 1 consolidate, 2 write). On completion `result.enrichment` is:

```
{ windows, calls, targets,
  counts_before: {characters, locations, wardrobe, state, action},
  counts_after:  {characters, locations, wardrobe, state, action},
  written:       {characters, locations, wardrobe, state, action},   // entries sent through changeGraph
  rejected?, errors? }                                                // errors: windows or targets whose model call failed
```

The run never blocks `story_atom_next`.

## What the run does

1. **Targets**: parent nodes only. The base cast (no `identity_of`, not the child of a characters -> characters `born_from`) and top-level locations (no `parent`). Age variants, aliases and nested places are never targets.
2. **Windows**: the source time points cut into windows of about 2,000 tokens (~80 time points of ~25 tokens), run in parallel. One model call per window (`run/prompts/enrich_window.md`) returns observations for the five fills, each with `provenance` and `time_points`.
3. **Consolidation**: one model call per parent target across windows (`run/prompts/enrich_consolidate.md`). Evidence wins over inference; whatever the source does not support is still written, tagged `inferred`.
4. **Writes**: one `changeGraph` per target, `written_by: 'enrichment'`.

| Fill | Written as |
|---|---|
| Cast look | `species`, `skin`, `hair_color`, `eyes`, `age` on the parent `characters` node |
| Wardrobe | `wardrobe` nodes: `born_from` and `worn_by` the character, `time_points` span, `cause` |
| Condition continuity | `state` nodes: `of_node`, `differences`, `condition`, `time_points`. Evidence states are confirmed (`fields.confirmed`), inferred stay suggested; a dropped state stays dropped |
| Locations | `appearance`, `architecture`, `era`, `interior_exterior`, `lighting`, `weather`, `scene_looks` on the parent `locations` node |
| Motion | `action` nodes `born_from` the character: `time_points`, `intensity`, `movement`, `per_time_point` |

Every node and state also carries `provenance` (`evidence` or `inferred`) and `evidence` (a short quote). They are real fields (see `service/sa/forms.mjs`, `enrichment: true`), never notes lines. On a forced re-run a wardrobe, state or action node of the same name is updated, not duplicated.

Nothing checks, filters or corrects a model answer (Rule-No-Code-Checks): to change what is written, fix the prompt.

## Settings

| Env | Default | Meaning |
|---|---|---|
| `ENRICH_MODEL` | `PREGRAPH_REPAIR_MODEL` | The model for window and consolidation calls |
| `ENRICH_EFFORT` | `low` | Reasoning effort |
| `ENRICH_PARALLEL` | `6` | Calls in flight (windows, then targets) |
| `ENRICH_WINDOW_TOKENS` | `2000` | Approximate tokens per window (4/3 token per word) |

The model call is the same as sa-graphnote's: the pregraph `callModel` with `deps.pregraphConfig`, or `CONFIG` in production. Tests inject `callModel` through the config.
