---
name: sa-enrich
description: Story Atom graph enrichment. The one build's enrichment wave fills the
  graph with cast looks, wardrobe, condition states, place looks and motion, each
  tagged provenance evidence or inferred; story_atom_enrich_start reruns just the
  enrichment waves.
owner: story-atom
permalink: luna-portal/repos/story-atom/skills/sa-enrich/skill
---

# sa-enrich

The first build already enriches: `story_atom_pregraph_start` runs the one build (`service/sa/hybrid/`), whose `enrich` wave fills per entity, prop and building, followed by L5, L6 and staging, then compile and write. `steps` read `roster, time_graph, grouped, culture_bind, enrich, l5, l6, staging, compile, write`.

`story_atom_enrich_start {project_id, force?}` reruns only the enrichment waves (enrichment to compile and write) on a built project, as one background run; one live run per project, `force: true` starts a new one after a finished run. Failed calls are retried by the next start; answered calls are never paid twice (the rerun runs at the next generation, so its calls are genuinely new). Values keep provenance `evidence` or `inferred`.

## Execution

- Service: `service/sa/pregraph_runs.mjs` (`startHybridEnrichment`) -> `service/sa/hybrid/enrich.mjs`, behind the MCP tool.

The pre-consolidation enrichment engine (the windowed observe/consolidate run) is archived as documentation under `docs/legacy-pregraph/skills-run/sa-enrich/` in this repo. It is not executed.