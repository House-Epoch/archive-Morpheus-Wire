---
name: sa-graphbinding
description: RETIRED. Binding is a step inside the one Story Atom build, not a separate
  skill or stage.
owner: story-atom
permalink: luna-portal/repos/story-atom/skills/sa-graphbinding/skill
---

# sa-graphbinding — retired

The standalone Graph Binding stage was retired in the Phase 3 engine consolidation (2026-11-10). There is one graph build: `story_atom_pregraph_start` runs the hybrid chain (`service/sa/hybrid/`), whose `grouped` and `culture_bind` steps bind the Time Graph into the story graph inside the single run. The stage tool `story_atom_graphbinding_start` no longer exists.

The retired stage's code and prompts are archived as documentation under `docs/legacy-pregraph/skills-run/sa-graphbinding/` in this repo. They are not executed.