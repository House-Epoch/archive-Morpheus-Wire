---
name: sa-timegraph
description: RETIRED. The Time Graph is a step inside the one Story Atom build, not
  a separate skill or stage.
owner: story-atom
permalink: luna-portal/repos/story-atom/skills/sa-timegraph/skill
---

# sa-timegraph — retired

The standalone Time Graph stage was retired in the Phase 3 engine consolidation (2026-11-10). There is one graph build: `story_atom_pregraph_start` runs the hybrid chain (`service/sa/hybrid/`), whose `time_graph` step produces the Time Graph inside the single run. The stage tool `story_atom_timegraph_start` no longer exists.

The retired stage's code and prompts are archived as documentation under `docs/legacy-pregraph/skills-run/sa-timegraph/` in this repo. They are not executed.