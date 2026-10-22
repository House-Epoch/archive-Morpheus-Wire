# R0 acceptance gate

Request: `morpheus-local-rebuild-build-20261021-r2`  
Task: `morpheus-r0-contract-closure-20261022-01`  
Worktree: `D:\Luna Portal\Repos\Morpheus\Morpheuswire\morpheuswire-local-r0-recovery`  
Baseline: `edf6cda24534339607fe3bac3a36d067bf6a66f9`  
Plan SHA-256: `f780f227b8101f94c63e52bf1948a4ae279c83fc0e913ba1600dd2bcd767eee8`

## Current R0 gate (2026-10-22 continuation)

**Full-R0 acceptance is decided by the external validator's receipt on this cohort.** Worker evidence records implementation and checks only.

| Criterion | Current status | Evidence / limits |
|---|---|---|
| Four-source freeze identity and source freeze checks | BLOCKED for historical sibling content proof | Target baseline and all three dependency commits/branches match pinned values; dependency worktrees clean. No pre-task content hashes exist for the dirty sibling checkout, so this gap cannot be closed from the present baseline. External blocker: the source owner must provide a contemporaneous earlier hash manifest or explicitly attest that historical content is unverifiable; supervisor records that evidence in the freeze decision. `SOURCE_FREEZE.json`. |
| Story Atom/Morpheus source registration normalization | BLOCKED; semantic parity OPEN | `PARITY_DIFF.json` inventories 19 Story Atom core tools, 17 SDK aliases, 28 dynamic native-media names, and 42 Morpheus cloud names. It records absent handlers and adapters; this is name inventory, not semantic parity. External blocker: the plan owner must decide whether R0 requires porting/semantically accepting these missing operations now or accepts a staged parity gate. Exact gap: the versioned local runtime has zero production handlers and the 42 Morpheus names remain unimplemented. Resolve through a plan decision by Nik (plan owner), with the supervisor specifying the approved parity scope. |
| Contract validation and recovery/approval/lease invariants | WORKER PASS; full-R0 acceptance is decided by the external validator's receipt on this cohort; Phase 0 is gated on that receipt | `python -m pytest -q tests/test_local_mcp_contract_runtime.py` — 12 passed. Test cases cover valid/invalid schema payloads, stale revisions, idempotency, lease/source/project binding, concurrent writer serialization and release, approval payload/expiry/reuse/restart, media queue persistence/offline rejection/reconciliation/terminal states/artifact hashes, PREGRAPH effort/retries/import receipt, file-first recovery, confinement and real loopback HTTP authorization. Test provider/media data is fixture-only. |
| Four local MCP schemas | WORKER PASS | Draft 2020-12 meta-validation: four schemas valid. JSON/schema validation only supplements runtime tests. |
| File-first/SQLite recovery decision | WORKER PASS in harness | Canonical graph JSON; same-directory temp write, flush/fsync, atomic replacement; rebuildable SQLite index and durable lease/approval ledgers. Legacy project migration and application wiring remain open. |
| Local transport/authentication | WORKER PASS in test harness; production integration OPEN | Ephemeral real HTTP server bound to `127.0.0.1`, generated random bearer test token, peer/Host/auth checks; success plus missing/wrong token/non-loopback Host rejections. Production listener, token lifecycle/IPC handoff, and Electron wiring remain open. |
| Offline/network/Higgsfield boundary | DECISION RECORDED; runtime egress proof OPEN | Offline local work remains available and a durable SQLite media queue persists without dispatch; reconciliation candidates survive restart. `cli-route` is sole LLM route; Higgsfield is sole paid media exception after one-use payload approval. No paid media job or OS-level egress capture. |
| Provider/model mapping | BLOCKED for full R0; provider-specific evidence and unavailable fields remain explicit | `MODEL_REGISTRY.json` contains only observed catalog/status/response evidence. Exact blockers: Haiku has no verified plan model ID (Nik, plan owner, must confirm the intended Haiku mapping or authorize a no-cost model probe); Gemini catalog IDs exist but Agy authenticated effective access is unverified (user must authenticate Agy or confirm it is unavailable); Grok catalog IDs exist but CLI reports unauthenticated (user must authenticate Grok or confirm unavailable); Kimi exposes only alias `kimi-code/kimi-for-coding`, not a provider-reported canonical ID (user/plan owner must provide authenticated canonical model evidence or resolve the mapping by plan decision). No safe, free, no-tool real probe was available for these gaps in this run; no mapping is inferred. Existing Codex catalog and Claude Opus response evidence remain provider-specific and do not close those gaps. Unknown fields remain unavailable in `MODEL_REGISTRY.json`. Claude CLI emitted a $6.039415 list-cost metric; existing auth metadata classifies the prior probe as subscription-backed, not API-key billed. |
| Dirty state and legacy preservation | BLOCKED for historical sibling proof; current baseline preserved | `PRESERVATION_BASELINE.json` records HEAD, full `git status --porcelain=v1 -uall`, binary diff hashes, and SHA-256 for every modified/untracked path plus dirty sibling checkout files. These hashes start now and cannot vouch for historical content. Compare current status/path and file hashes to this baseline for preservation from this point forward; legacy module paths remain present. |
| External full-R0 acceptance | BLOCKED pending complete receipt and closure of named external blockers | Full-R0 acceptance is decided by the external validator's receipt on this cohort, which must separately assess evidence correction, contract harness, and the complete R0 gate. The task-supplied pointer names `outbox:morpheus-r0-contract-closure-20261022-01#validationReceipt.responseRecord` (SHA-256 prefix `32abecec (prefix)`), but the full response record was not supplied and no outbox reader is available in this execution environment. Do not treat this worker report as a validator verdict. |

## Commands and results

- `python -m pytest -q tests/test_local_mcp_contract_runtime.py` — **12 passed** (latest timing recorded in `R0_CONTRACT_RESULT.md`).
- `python contracts/validate_r0_artifacts.py` — validates four Draft 2020-12 schemas, provider registry completeness and parity inventory counts; latest output recorded in `R0_CONTRACT_RESULT.md`.
- `node dist/cli/index.js doctor --json` in frozen cli-route — exit 0; five executable/version discoveries only.
- `codex debug models` — exit 0; JSON parsed, 9 model entries. `codex login status` — exit 0, logged-in status.
- `claude auth status --json` - exit 0; non-secret metadata reports `authMethod=claude.ai`, `apiProvider=firstParty`, `subscriptionType=max`. `ANTHROPIC_API_KEY` presence check: false. `claude --print --tools="" --output-format json "Return only the exact model identifier serving this request. Do not call tools."` - exit 0, minimal no-tool response reports `claude-opus-5-5`, context 1,000,000 and max output 128,000; CLI printed list-cost metric 6.039415 USD. The 06:36:11Z probe is classified subscription-backed, not API-key billed; no secret values read.
- `agy models` — exit 0, 13 catalog entries. `grok models` — exit 0, not authenticated, catalog includes `grok-4.6` and `grok-4.5`. `kimi provider list` — exit 0, one configured OAuth provider and alias `kimi-code/kimi-for-coding`.
- Frozen source readback: Story Atom `7daa83ce17c476923e1b1dbf39bd0765e1af859b` (`samo_build_sa1`); Morpheus cloud `83d73be9a99d84e2d70b49838d70aa1565026f98` (`samo_build_mw1`); cli-route `6dbf8e6042c88dda64ebabf1230ceb207dac7641` (`main`); each dependency worktree clean. Target branch and baseline remain pinned.

Exact evidence hashes, command details, limitations and result authority are in `R0_CONTRACT_RESULT.md` and `MODEL_REGISTRY.json`. Preservation baseline: `PRESERVATION_BASELINE.json`; content hashes begin at its capture and do not establish earlier content.

## Historical independent receipts and correction trail


- A later focused review reported evidence-correction PASS and harness PASS (8 tests), while explicitly leaving full R0 NOT ACCEPTED/BLOCKED. It predates the current provider probes, normalized parity diff and ninth transport test; it is not the requested fresh assessment of this current cohort.
- Full-R0 acceptance is decided by the external validator's receipt on this cohort.

No Phase 0 baseline/porting or later phase may start unless the fresh independent assessment records full R0 **PASS**. Existing authorization covers later approved phases only after their acceptance gates. No new permission request is implied by this gate.
