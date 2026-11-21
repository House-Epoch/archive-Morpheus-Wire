## RETIRED: the window loop

This file is retired. Do not call `story_atom_next` or `story_atom_submit`; hosts cannot use them.

Add the source with `story_atom_start` (ingest only), build the graph with one `story_atom_pregraph_start {project_id}` call, and poll `story_atom_run {run}` about every 5 s until `graph_status: satisfied`. Then follow the OPERATOR FLOW in `skill/OPERATOR-FLOW.md` (style reference, cover, cast images, storyboards, director board, clips, assembly).
