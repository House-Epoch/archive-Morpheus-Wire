---
permalink: luna-portal/repos/story-atom/skill/loop
title: LOOP
type: note
---

## RETIRED: the window loop

This file is retired. Do not call `story_atom_next` or `story_atom_submit`; hosts cannot use them.

Stage the source with `story_atom_pregraph_stage`, ingest it into the staging id with `story_atom_start`, build it with one `story_atom_pregraph_start` call and poll `story_atom_run {run}` about every 5 s until `graph_status: satisfied`; review and correct the staging graph, then `story_atom_pregraph_promote`. Then follow the OPERATOR FLOW in `story_atom_skill` (style reference, cover, cast images, storyboards, director board, clips, assembly).