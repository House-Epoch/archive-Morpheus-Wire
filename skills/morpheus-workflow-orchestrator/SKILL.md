---
name: morpheus-workflow-orchestrator
description: Execute Morpheus Wire's ordered production workflow through cloud MCP tools with explicit gates, revision-safe persistence and resumability. No media generation unless authorized.
---

# Morpheus Wire workflow orchestration

## Authority
The host agent reasons and directs. The MCP service owns canonical state, stage validation, persistence, provider routing and recovery. This skill is instructions, not a background worker or authorization grant. The repository's pinned workflow doctrine and stage contracts are authoritative. Never infer stage completion from a chat message, UI, file presence, or provider receipt.

## Start or resume
1. Confirm the selected project; never silently create or switch projects.
2. Call `get_workflow_contract`, `get_project_state` and `list_workflow_instructions`. Read applicable complete stage doctrine with `get_stage_doctrine` and relevant pinned files using `read_workflow_instruction`, following pagination. Reject missing or conflicting doctrine.
3. Read project context, graph, documents and existing plan. Record current revisions and authoritative stage status.
4. Propose or persist a revision-checked plan using `create_workflow_plan`; a plan is not an approval.
5. Determine the next eligible stage from server state and dependencies. Never hard-code stage names or assume that eight stages means eight unconditional transitions.

## Stage loop
For each eligible stage:
1. Resolve stage input contract, authoritative sources, dependencies and required outputs from pinned doctrine.
2. Check permissions and budgets. No provider dispatch, credits, or external side effects without a valid backend authorization path. In a no-media run, skip media dispatch entirely.
3. Invoke only exposed MCP tools. For graph mutations use expected revisions/versions and idempotency keys where required. On conflict, reload state and reconcile, never blindly overwrite.
4. Verify with `verify_workspace` after each graph/media change. Check required outputs, graph relationships, references, scope, and provenance.
5. Complete a stage only via the server's guided transition tool, if available, and only after all stage-specific invariants pass. Persist the resulting revision and re-read state before proceeding.
6. On failure, preserve evidence, mark blocked where supported, and stop advancing. Report the precise missing tool, authorization, contract or artifact.

## Recovery and execution
Treat prepared, approved, dispatching, response_received, ingested, inspected, and stage-complete as distinct states. Never equate provider acknowledgement with delivered media. Do not automatically resubmit ambiguous dispatches. Use server-backed execution events and job state to reconcile. Honor project-specific revision checks and immutable handoffs. Do not assume the agent can stay running after the conversation ends.

## Acceptance checks
- All stage transitions occur in the server-prescribed order and respect dependencies.
- Interrupted execution resumes without duplicate nodes, edges, jobs, or charges.
- Invalid graph references and stale writes are rejected.
- Missing authorization or unavailable provider execution produces a blocked result, not a fictional completion.
- The final report identifies each stage's verified state and evidence.

## Safe smoke test
Use an existing explicitly selected test project. Read contracts and graph, verify workspace, simulate eligibility decisions without writes, and report blockers. Never generate media or spend credits in this test.
