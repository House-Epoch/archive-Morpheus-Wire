# R0 scope boundary

Request: `morpheus-local-rebuild-build-20261021-r2`  
Worker task: `surface-morpheus-local-rebuild-build-20261021-r2-1792642510998-orchestrator-worker-01`  
Domain: Business  
Worktree: `D:/Luna Portal/Repos/Morpheus/Morpheuswire/morpheuswire-local-r0-recovery`  
Figma context retained: file `BKy3xQMQcZ7bjM9f197yai`, page `Morpheus Local` (no board edit in this task).

## Authorized now

This continuation additionally authorizes the minimal runtime/fixture harness and safe probes needed to exercise contracts, storage recovery, project-root confinement and local authentication. It does not authorize app integration, later phases, or provider dispatch.

- Phase 0 prerequisite closure only: source freeze, scope, parity, ownership, threat and model records; initial local-MCP contract README and four schemas; R0 acceptance checklist and worker evidence.
- Read the four frozen source commits listed in `SOURCE_FREEZE.json` and the scoped Business plan/handoff sources.
- Keep the existing recovery worktree and branch. Preserve all pre-existing changes in sibling worktrees and legacy modules.
- Local metadata and schema checks needed to report artifact existence and JSON validity.

## Out of scope

No phases 1–8 app implementation, legacy teardown, migration, unrelated refactor, app runtime launch, paid media job, deployment, publishing, commit, push, merge, or new worker dispatch. The bounded R0 runtime/fixture harness is authorized by the 2026-10-22 continuation. No Supabase authority or sync, cloud MCP endpoints as runtime dependencies, Railway, Replicate, Stripe, wallet, markup, or accelerated queue. No production or external account changes.

## Runtime and network boundary

Continuation decisions: graph JSON is canonical; SQLite is a rebuildable index and durable lease/approval/media-job ledger. Access point A uses HTTP bound only to `127.0.0.1` on an OS-assigned port, with a cryptographically random per-process bearer token, strict Host and peer checks, and no CORS. Access points B/C use the same local runtime boundary; Electron integration remains for the later approved phase. This transport decision was exercised with a real ephemeral loopback HTTP harness and generated test token, not a production listener. `cli-route` is the only LLM route. Higgsfield is the only permitted media egress exception and requires exact one-use approval plus durable reconciliation; no provider call was made.

Offline decision: file/SQLite operations remain available; provider dispatch is disabled and media jobs persist as `queued` until an explicit retry. A restart reads the durable job ledger and returns known remote IDs as reconciliation candidates before any retry; `unknown` jobs cannot transition back to `submitted`. No automatic paid retry is allowed. A fixture-only SQLite ledger test exercises offline queue persistence and restart readback; no remote provider job was created.

Storage commit protocol: write the canonical graph to a same-directory temporary file, flush and `fsync`, atomically replace the graph file, then commit the derived SQLite index and ledgers under a single-writer transaction. Release the coordinator lease on a successful import; an explicit owner-checked release is available after the supervisor confirms the owner process has stopped. On restart, rebuild the index from canonical graph JSON before serving reads. A crash after file replacement but before SQLite commit therefore recovers from the file. This was exercised in the contract harness; Electron/project-legacy migration is still not integrated.

Network allowlist decision: application runtime makes no direct cloud MCP, Supabase, Railway, Replicate, Stripe, wallet, or generic HTTP calls. LLM provider network access is delegated only to the user-installed CLI process through `cli-route`; outbound media is only to Higgsfield after the bound approval check. This R0 harness has no outbound path and did not inspect credential values.

## Preservation rules

- Do not edit the sibling `morpheuswire-local-electron` dirty checkout, the dirty Story Atom submodule, or the dirty Morpheus cloud checkout.
- Keep current local pipeline, embedded Story Atom engine, and legacy MCP modules intact until a separately accepted later phase provides a reversible migration path.
- The original processed Surface request is immutable. This worker did not edit it or any Surface ledger.

## Decisions still requiring implementation evidence

The transport, file/SQLite recovery and network allowlist decisions above are recorded and exercised in the focused harness. Production listener/Electron wiring, protected credential-store integration, provider model/capability coverage, Higgsfield cancellation/reconciliation against a real remote provider, and migration authority for existing project formats remain open. No visual widget resource is required for the local-only MCP boundary; the approved UI phase owns any local renderer.
