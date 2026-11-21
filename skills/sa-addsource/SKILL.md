---
name: sa-addsource
description: Story Atom Add Source. Insert new source text at the place in the story
  the person confirmed, then rebuild the whole story graph through the one build.
  Run by Story Atom behind its own tools.
owner: story-atom
permalink: luna-portal/repos/story-atom/skills/sa-addsource/skill
---

# sa-addsource

## Flow

1. The calling agent proposes where the new text goes (after which time point) and the person confirms it. Only the person confirms.
2. `story_atom_addsource_build {project_id, text | file | source_path, after_time_point, context?}`: Story Atom inserts the text after the confirmed time point (suffixed ids such as `time_point_0151_01`, existing time points unchanged), waits for the cut, then rebuilds the whole story through the one build (the hybrid reads the story as one piece), as one background run (`kind: addsource_build`). `steps` are the hybrid steps: `roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write`. Answered model calls replay from their receipts and are never paid twice.
3. Poll `story_atom_run {run}`: `graph_status`, and when done `result.added_time_points`, `result.ingest_run`, the build result. One engine run per project (`already_running: true`).

`story_atom_add_source` (insert only, the job loop path; prompt `skill/ADD-SOURCE.md`) stays available for callers that fill the forms themselves.

## Execution

- Service: `service/sa/pregraph_runs.mjs` (`startHybridAddSource`), behind the MCP tool. The build itself is `service/sa/hybrid/` (`startHybridRun`).

## Not here yet

- The placement suggestion call (an LLM reading the timeline index) and posting the added source to the graph-note inbox as a source item. Both stay with the caller today.

## Rules

Rule-No-Code-Checks and Rule-Clear-Authority, as for every sa-* skill.