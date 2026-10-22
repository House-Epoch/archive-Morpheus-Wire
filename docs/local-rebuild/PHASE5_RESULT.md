# Phase 5: persistent project chat

Date: 2026-10-22. Business domain. Single implementation writer; separate read-only GPT-6.1 Sol validation.

Baseline: `7dfb3443ca108b84c24440178a18aeb353275abf`, branch `codex/morpheus-local-rebuild-r0-20261021`.
The operational report records the resulting commit and remote readback:
`D:\Luna Portal\Tools\state\NK-Onyx\morpheus-phase5-report.md`.

## Implementation

The Electron chat now invokes the project conversation runtime through its thin Python host. `chat:open` automatically reconciles queued/running tasks and unfinished native Story Atom jobs. The first message of a newly created project waits for this open operation, avoiding two competing turns. Explicit model selections are honored; changing the model starts a native session with durable transcript replay rather than silently changing providers.

Each project keeps `chat/transcript.jsonl`, `chat/session.json`, and `chat/tools.jsonl`. The session contains its project binding, selected provider/model/effort, native provider session ID/history, active turn and task statuses. Task completion and block reasons are durable. Tool intent/result/error records allow reconciliation after interruption. Transcript appends are locked/fsynced, state files are replaced atomically, and torn Unicode/journal tails preserve prior history. A process-owned conversation lock refuses a concurrent chat writer. Windows Job Objects bind CLI descendants to the host lifetime; the existing native graph revisions, workflow leases and coordinator lease checks remain authoritative for writes.

All model calls use the Phase 1 `cli_route_client` and existing cli-route SDK, with `autoGrantPermissions:false`. The client uses SDK conversational session restore for native continuity and the existing authenticated loopback boundary. Codex and Claude receive a per-call, project-confined stdio MCP registration; no user CLI config is edited. Codex shell/unified execution, web search and subagents are disabled and its sandbox remains read-only. Its tool permission setting applies only to this local MCP server. This configuration uses the documented [`mcp_servers.<id>.default_tools_approval_mode`](https://developers.openai.com/codex/config-reference/); it does not create a media approval.

Other supported read-only adapters use a bounded structured tool exchange with the same local dispatcher. Missing native session IDs replay the durable conversation and tool exchanges; tool errors are returned for repair. CLI authentication/resume failures remain explicit with unfinished work saved. Kimi has no verified read-only tool policy here and fails closed rather than receiving unrestricted execution. Live cross-provider parity is not claimed.

The MCP exposes the existing Phase 2-4 Story Atom/Morpheus operations and ported skills, plus chat/task/history/form helpers. Directed edits read the actual pinned form and live reference options through `chat_graph_form`, then use the existing `story_atom_change`; workflow jobs continue through next/submit. No pinned source module was changed. The local bridge adds only this read operation. The older cloud skill's picker/widget and chat-spend language is explicitly superseded by the local host contract. No approval-confirmation tool or desktop capability is exposed to the chat agent. Paid execution still requires the exact Phase 4 approval card.

## Live Harbor Light proof

Original Harbor Light was preserved. This run used a separate local project containing its original 22-word source and the Phase 3 native graph:
`D:\Luna Portal\Tools\state\NK-Onyx\phase5\harbor-light`.

- Provider/model/effort: **Codex / gpt-6-luna / low**, the cheapest-ranked connected lightweight CLI in the available inventory. The CLI does not expose comparative billing rates; no price comparison is invented.
- Transcript: `D:\Luna Portal\Tools\state\NK-Onyx\phase5\harbor-light\chat\transcript.jsonl`.
- Native session: `01a1644e-d30f-72b0-bff8-b6a12fd8a6af`, retained across all five turns. A later turn recalled `HARBOR-EMBER-51` without the marker being included in that turn's input.
- The agent queued `task-caa5ebc4f914479f96853df898dc4207`. A real Electron launch at `app://studio/index.html` picked it up without a new user message, read the skill/source/form, wrote and read back `location_dark_sea`, and completed the task with its actual node ID.
- The agent also picked up the unfinished native L5/living workflow. Final native next returned SATISFIED. Revision advanced **1 -> 10**, with **nine new story nodes** and 15 historical review flags. The final native count is 14 story nodes and one time point. The exact added node IDs are in `evidence/phase5/live-result.json`.
- During that actual live agent turn, a second process attempted to open the same chat and received `This project chat already has an active writer.` It made no provider call.
- A fresh Electron launch displayed the completed transcript. Another reopen made no model call and no graph mutation: native turns **5 -> 5**, revision **10 -> 10**.
- **Zero paid media calls; zero approval confirmations.** The tool journal has no prepare/execute/press media calls.

Evidence includes actual before/after graph exports, transcript, tool journal, provider/session receipts, concurrent refusal, no-duplicate readback, gate logs and the native renderer receipt. The visually inspected screenshot is `output/playwright/phase5/chat-reopened.png`; the browser/app profile stays local and excluded from Git.

## Retained failures and limitations

The first call lacked the scoped MCP tool permission, so it could not queue work. The first reopen then exposed Windows Unicode output closing the MCP process; explicit UTF-8/ASCII-safe JSON fixed it. The next attempt blocked on misleading stage-form guidance; the native form-read endpoint fixed that. These failed/blocked receipts and transcript entries are retained. The initial 150-second UI observer ended before the repaired 179-second agent turn finished; a later fresh Electron launch verified its completed durable result. The observer timeout is retained and is not called a successful end-to-end run.

Six optional-field review flags and three stale native story nodes remain visible. The project has no workspace for rebase. They do not negate the proven chat persistence/task/node-write behavior, and no claim of full narrative cleanup, media acceptance, Phase 6 Graph Navigator UI, all-provider native parity or packaged distribution is made. The current graph canvas still shows its legacy projection; chat completion is visible and canonical nodes are verified from the real native store.

## Validation

**Independent scoped Pass.** Final gates: pytest **797 passed, 5 skipped**; npm test **64 passed**; both TypeScript checks and Vite build exit 0. The validator independently ran 49 chat/router and 94 native-contract tests successfully.

Final automated gate results and exact commands are in `evidence/phase5/gates.json`. Offline CLI fixtures are labeled in tests and are not presented as live provider results. Tests exercise real files, separate processes, MCP transport, native forms, graph leases, task persistence, replay/error repair and torn-record recovery. The renderer regression verifies first-message ordering against a deferred host response.

Independent review and its scoped verdict are recorded in `evidence/phase5/validation.json`. Historical Phase 0-4 limits remain as documented in their reports. No weaker criterion or media approval is attributed to Nik.
