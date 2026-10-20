# Story Atom agent instructions

For pregraph operations, when sub-agents are available, spawn one sub-agent using the lightest-weight model available and its lowest supported reasoning effort. Give it the current project ID, source and job context, and this Story Atom workflow. If model or effort selection is unavailable, use the host's available default; if sub-agents are unavailable, perform the operation directly. Keep one active graph writer per project and preserve the normal forms, validation, and read-back checks.

Follow the canonical workflow in [skill/SKILL.md](skill/SKILL.md).
