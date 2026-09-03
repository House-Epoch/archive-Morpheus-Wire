---
tags: [type/decision, project/morpheus-wire, status/ratified]
status: ratified
date: 2026-09-03
---
# ADR-006 Retire v5 authoring and the prompt library

## Decision

Delete the in-process authoring engines and everything only they used: the
ensemble runner/CLI/media runtime, the Stage 0–7 orchestrator and phase
modules, the v3/v5 graph packages, the Morpheus v5 render bridge, the terminal
testbed, and the `agent_prompts/` role library (roles, phase and stage prompts,
manifest prompts, spatial3d prompts). Keep only the render-side templates the
media tools still read, now at `pipeline/prompts/R_templates/`, and the
Morpheus core prompt at `pipeline/llm/prompts/m_core.md`.

## Context

The import graph rooted at the live entry points (worker, gateway, sidecar,
worker bridge, media CLI, Story Atom CLI) showed 135 of 367 pipeline modules
unreachable, and the two largest live-looking files (`media_runtime.py` 7.1k
lines, `runner.py` 4.6k lines) held on only through one dataclass import each.
The prompt library existed to drive agents that no longer run; Story Atom
ships its own prompts.

## Consequences

- ~110 k lines removed; see [[Deletion Ledger]].
- `AgentCall` lives with the usage harvester (`pipeline/storyatom/observability.py`);
  `SpendGrant` lives in `pipeline/media/workflow.py`.
- Correlation tracing moved from the graph package to `core/correlation.py`.
- Tests that pinned deleted code were deleted or pruned with them; coverage
  of Story Atom paths is rebuilt in WP-8.

Related: [[ADR-001 Story Atom is the only story model]] · [[Deletion Ledger]]
