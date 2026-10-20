# Story Atom agent instructions

Before any graphing or pregraph work, including a resumed or delegated run, the parent agent MUST present the applicable project's inline Project Navigator (Story Atom Graph Navigator) in the user's conversation. Once the project ID is known, call the connected `open_workspace {project_id}` tool before the first graph write or sub-agent handoff; for a new project, do this immediately after `story_atom_start` returns its project ID. A sub-agent's private tool output does not satisfy this requirement. Keep the navigator on that project while the worker runs; its read-only refresh updates the graph in place. If the host cannot display or refresh the navigator, report the limitation explicitly and provide verified progress counts instead of claiming live visibility.

For pregraph operations, when sub-agents are available, spawn one sub-agent using the lightest-weight model available and its lowest supported reasoning effort. Give it the current project ID, source and job context, and this Story Atom workflow. If model or effort selection is unavailable, use the host's available default; if sub-agents are unavailable, perform the operation directly. Keep one active graph writer per project and preserve the normal forms, validation, and read-back checks.

Follow the canonical workflow in [skill/SKILL.md](skill/SKILL.md).
