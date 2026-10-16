---
name: morpheus-workflow-orchestrator
description: Orchestrate Morpheus Wire story graphing and the ordered image, board, and video workflows through cloud MCP tools, with explicit gates, revision-safe persistence and truthful provider status.
---

# Morpheus Wire workflow orchestration

## Authority and tool surface

The host agent reasons and directs. The MCP service owns canonical state, stage validation, persistence, provider routing and recovery. This skill is guidance, not a background worker or authorization grant. The server's workflow contract, stage doctrine, current project state and exposed tools are authoritative. Tool availability varies by MCP host profile: inspect the available tools and use the corresponding `run_*` macro when atomic tools are hidden. Never call a tool that is not exposed, infer stage completion from conversation or UI, or treat a provider receipt as a persisted asset.

## Start or resume

1. Confirm the selected project; never silently create or switch projects. For a resumed project, read `get_project_state` first.
2. Read `get_workflow_contract`, the relevant stage doctrine, and applicable pinned instructions. When available, use `list_workflow_instructions` and `read_workflow_instruction`, following pagination. If required doctrine or tools are missing or conflict, stop at that boundary and report it.
3. Read the project's graph, documents and existing plan as needed. Record authoritative stage status and revisions. Determine the next eligible stage from the server response and dependencies; do not hard-code unconditional stage transitions.
4. Propose a plan in conversation. Persist it with `create_workflow_plan` only when the person asks for a saved plan and the connection has write scope; a saved plan is not approval to execute it.

## Story Atom graphing skill

Invoke the callable `morpheus_story_atom` MCP prompt when the host supports MCP prompts. It is built from the six canonical cloud files in `prompts/levels/1.md` through `6.md`; use those levels, not the Electron agent prompts. If the host cannot fetch MCP prompts, follow the same six files through `vault_pack` and the server workflow instructions.

Graph story information as it is obtained. Do not wait for the complete story before organizing facts. Map each fact to the current or next Story Atom level, preserve what is extracted versus inferred or unresolved, and do not invent canon to fill gaps.

For a new vault, walk levels 1 through 6 in order. Read `vault_pack` before each level and use focused reads such as `vault_search`, `vault_at_time`, `vault_neighbors` and `get_time_window` instead of dumping the whole graph. For each level, explain the proposed notes and ask for one confirmation for that level. After confirmation, write that level in one `run_graph_batch` transaction (or use `write_story_node` for a single note when it is exposed), reopen and show the graph with `open_workspace`, and ask whether the picture is accurate. Apply corrections and show them before calling `complete_level` with approval. Never complete a level before its graph has been shown and confirmed. Continue to the next level only after the server confirms the pass. On older v1.5 projects, follow the server's legacy graph contract instead of writing vault envelopes.

On graph or revision conflict, reload the relevant context and reconcile with the person; never blindly retry stale writes. Use idempotency keys on mutations that require them. After a graph change, use `verify_workspace` or the exposed workspace snapshot macro and resolve reported issues before advancing.

## Image reference skills

Media planning starts only after the six vault levels are confirmed, or the legacy story stage is complete. Follow the server's production contract and stage gates.

### Initial reference generation

Establish the style moodboard first with `plan_moodboard`. A completed moodboard must be persisted and linked as the current `style_guide` before planning dependent images. For a character, location or prop without a base reference, use `plan_plate` with `plate=base`. The first image of that subject is text-only, not an edit. Ground its description in the current graph and preserve the plan's route, prompt, aspect and association.

### State or invariant reference edit

Use the edit path for a later age, wardrobe, condition, prop mode, sublocation or place tour. Read the target and its current references, then call `plan_plate` with the corresponding plate and slug. The planner chooses the required base or prior state image and refuses a missing base. Never create a state change as a fresh text-only base or substitute an unrelated input image. After generation, link the persisted asset to the target and returned association, then inspect the graph before planning dependent media.

## Director board image skill

Require the confirmed story, current style reference, required ingredient plates and saved cut. Plan one Director Board per cut block with `plan_board`. Use the returned six-cell checks, story moments, route and exact reference inputs; do not invent a new route or prompt. Inspect a completed board against the returned checks and allow at most one targeted tune. A planning result is not a rendered board.

## Video skill

Require a rendered and linked Director Board for the cut block. Call `plan_clip` with explicit start condition, end condition, camera motion and performance. Keep the board first in the returned image inputs and preserve the planner's ingredient order and route. Inspect the completed clip against the returned checks; allow at most one targeted retake when it fails to follow the board. A planning result is not a rendered or persisted clip.

## Provider, approval and recovery

`plan_moodboard`, `plan_plate`, `plan_board` and `plan_clip` prepare requests; they do not render media. Do not report an asset until a provider job completes, its output is ingested, and the asset is persisted and linked. If a provider is connected and the exact plan is supported, use the provider-job tools and configured approval flow. Provider connection alone is not permission to spend. Never bypass approval, infer a price, or spend credits without the person's explicit authorization. If dispatch is disabled or an approval path is unavailable, report the exact blocker and leave the plan unexecuted.

Treat prepared, approved, dispatching, response-received, ingested, inspected and stage-complete as distinct states. Never automatically resubmit an ambiguous dispatch. Reconcile through the server's job and event records. Complete a stage only through the server's transition tool, after all required outputs and invariants are verified, then reread the project state.

## Acceptance and smoke checks

- Stage transitions respect the server contract, dependencies and current project state.
- Interrupted work resumes without duplicate graph writes, jobs or charges.
- Invalid graph references and stale writes are rejected and reconciled safely.
- Missing tools, permissions, doctrine, provider execution or persisted outputs produce a blocked result, not fictional completion.
- The final report distinguishes verified, blocked and unverified states and identifies the evidence for each.
- For a smoke check, use an explicitly selected test project, read its state and graph, run non-mutating verification, and simulate eligibility without writes or media generation.
