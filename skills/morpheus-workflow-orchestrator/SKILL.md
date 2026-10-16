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

## Skills and stage routing

For each new piece of story information, invoke the callable `morpheus_story_atom` prompt. That skill owns the six cloud level prompts, graphing operations, level ordering, note representation and story-stage approval. Do not replace it with Electron prompts or duplicate its level procedure here.

Only route to media skills after the Story Atom skill has completed all six passes and the person has approved the complete graph for media work (or the server reports the legacy story stage complete). Fetch the specific callable prompt for the requested stage:

- `morpheus_moodboard` for a style moodboard.
- `morpheus_reference_plates` for an initial base reference or a state/invariant edit.
- `morpheus_director_boards` for shot-planning boards.
- `morpheus_video` for board-led clips.
- `morpheus_audio_and_assembly` for voice, audio and final assembly.

Each media skill owns its exact operation sequence, required inputs, checks and recovery. Do not replace its instructions with a generic workflow or infer that a planned operation has rendered or persisted an asset.

## Cross-stage coordination and recovery

`plan_moodboard`, `plan_plate`, `plan_board` and `plan_clip` prepare requests; they do not render media. Do not report an asset until a provider job completes, its output is ingested, and the asset is persisted and linked. Provider connection alone is not permission to spend. Never bypass the configured approval flow, infer a price, or spend credits without the person's explicit authorization. If dispatch is disabled or approval is unavailable, report the concrete blocker and leave the plan unexecuted.

Treat prepared, approved, dispatching, response-received, ingested, inspected and stage-complete as distinct states. Never automatically resubmit an ambiguous dispatch. Reconcile through the server's job and event records. Complete a stage only through the server's transition tool, after all required outputs and invariants are verified, then reread the project state.

## Acceptance and smoke checks

- Stage transitions respect the server contract, dependencies and current project state.
- Interrupted work resumes without duplicate graph writes, jobs or charges.
- Invalid graph references and stale writes are rejected and reconciled safely.
- Missing tools, permissions, doctrine, provider execution or persisted outputs produce a blocked result, not fictional completion.
- The final report distinguishes verified, blocked and unverified states and identifies the evidence for each.
- For a smoke check, use an explicitly selected test project, read its state and graph, run non-mutating verification, and simulate eligibility without writes or media generation.
