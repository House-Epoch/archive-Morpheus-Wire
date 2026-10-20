# Story Atom agent instructions

Execute → inspect → continue: while the graph workflow is NOT SATISFIED, perform its next_action now. Stop only at graph done:true, an explicit pause, a required decision/approval, or an actual execution blocker. A progress report is not completion.

Read next_action, fill its required source/forms, execute, then inspect the returned next job. Do not stop after one time point, one stage or a successful write. Preserve the same project on rejection, resume and recovery.

Before any graphing or pregraph work, including a resumed or delegated run, the parent agent MUST present the applicable project's inline Project Navigator (Story Atom Graph Navigator) in the user's conversation. Once the project ID is known, call the connected `open_workspace {project_id}` tool before the first graph write or sub-agent handoff; for a new project, do this immediately after `story_atom_start` returns its project ID. A sub-agent's private tool output does not satisfy this requirement. Keep the navigator on that project while the worker runs; its read-only refresh updates the graph in place. If the host cannot display or refresh the navigator, report the limitation explicitly and provide verified progress counts instead of claiming live visibility.

For pregraph operations, when sub-agents are available, spawn one sub-agent using the lightest-weight model available and its lowest supported reasoning effort. Give it the current project ID, source and job context, and this Story Atom workflow. If model or effort selection is unavailable, use the host's available default; if sub-agents are unavailable, perform the operation directly. Keep one active graph writer per project and preserve the normal forms, validation, and read-back checks.


The parent remains responsible after delegation. When a worker returns, read the same project's canonical state. If it is incomplete without a real blocker, resume that saved job with one writer; do not present the worker's progress report as completion. If the lightweight worker repeatedly stops early, preserve its evidence and use an available more capable worker or complete the work directly. Keep source, forms and stage intent unchanged. Model choice and prompting are reliability aids, not a guarantee of host continuation.

Follow the canonical workflow in [skill/SKILL.md](skill/SKILL.md).
