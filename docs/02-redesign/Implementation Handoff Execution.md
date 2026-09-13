---
tags: [type/plan, area/release, area/security]
updated: 2026-09-13
---
# Implementation Handoff Execution

This note tracks the owner's WP0–WP10 handoff, separately from historical
[[Execution Plan]] numbering. Film and comic readiness remain unproven.

## Owner correction: production only

The owner explicitly directed this task to work only against production after
the initial dev probe. Do not perform further dev/staging operations or treat
that probe as production evidence. The earlier dev mutation and rolled-back
fixture test remain historical facts. Production catalog verification, reviewed
additive migrations and safe production readback are the operational path.
Local isolated contract tests do not establish live behavior. Staging restoration
is removed from this task's active scope by this later owner instruction.

## Refreshed baseline and ownership

At the initial read on September 13, main was
`e1351953e29e6c6bce6c6350c41782829f359eba` (#779). Railway production reported
web deployment `37cbf781-fa52-45da-a040-83f80b990933` and worker deployment
`190a51d9-f7f1-4cc7-bd08-6145a466ef96` successful. Deployment summaries alone
do not establish the signed-in probe or output proof. The base vendor pin is
`f609fbcd5a1379746f35a9912668bff075060bf5`.

The existing task “Fix Morpheus Wire journey issues” owns #781 and clean Orchid
recovery. Its checkout is active; this implementation uses the isolated
`fix/backend-database-privileges` worktree. No Orchid retry or paid request was
performed by this work package. #781 has advanced to
`a1a0936cae848fcdae3857f2b8147a52b30b294e`, incorporating published upstream
Story Atom #132 (`df2a148f4ed392f03664b559bf53633aac0eaf31`). Hosted run
34732960977 had SQL, Frontend and E2E green with Backend running. These are dated
observations, not permission to promote a later head without checking it.

## Package ledger

| Package | Status | Dependency and next action |
|---|---|---|
| WP0 baseline/release | Implemented (release controls); proof pending | Production only by owner direction. Staging restoration removed from active scope. Retain one operator per recovery. |
| WP1 privilege isolation | Deployed (database); application probe pending | [PR #782](https://github.com/House-Epoch/morpheus-wire/pull/782) merged; production grants, role denials and unchanged financial hashes verified. |
| WP2 recovery frontier | Not started (review underway) | Reconcile active #781 owner and independently prove cloud recovery without accepted sibling purchases. |
| WP3 Viewer validity | Blocked (semantic output invalid; current recovery owned by existing operator) | Original and replacement retained responses independently replayed; both reject invalid string indices. No new retry issued here. |
| WP4 Director ownership | Implemented (isolated upstream draft); locally verified | Explicit summary composition prototype; publication, consumer integration and live recovery remain open. |
| WP5 publication/admission | Not started | Depends on WP3/WP4; bind exact accepted publication before spending. |
| WP6 film/export | Not started | Reconcile #762/#692/#708; accepted sequential frames, AV clip, authenticated export and cold recovery. |
| WP7 comic workflow | Not started | ADR-012 panel/page production, lettering, export and targeted cloud recovery. |
| WP8 execution view | Not started | Minimum incident evidence first; canonical read-only dimensions and rendered proof. |
| WP9 release evidence | Not started | Exact versions, complete CI/probe, separate output and recovery evidence. |
| WP10 cleanup/history | Not started | Only after replacement parity and fresh reachability evidence. |

## WP1 boundary and release policy

Read-only live catalog inspection confirmed explicit anonymous/authenticated
EXECUTE on all six handoff functions. All are backend-only: economy callers
use `persistence/economy.py`, the publisher uses `persistence/outbox_publisher.py`,
and telemetry retention is scheduled maintenance. Existing service ownership,
authorization and lease checks remain necessary and unchanged.

The historical phase backup also had client SELECT/INSERT and other table grants
with RLS disabled. Catalog dependency inspection found only its own type, toast,
primary key and timestamp default. Contents were not read to establish exposure.

CLI-generated migration
`20260913023502_restrict_backend_financial_and_maintenance_privileges.sql`
revokes PUBLIC and explicit client access, retains service execution and enables
backup RLS without client policies. It does not update any financial or historical
rows or replace a function body. Existing application versions remain compatible.
Rollback must retain restrictions; any correction is a forward migration.

All 541 local PostgreSQL tests passed, including six new privilege/billing checks.
The exact migration applied to staging `srnruvuqzwnqlrwjivmq` under Management API
version `20260913023943` (repository version `20260913023502`). Record that
equivalence during migration-history reconciliation; do not rerun SQL blindly.
Hosted role and financial replay proof passed in a rolled-back transaction with
synthetic users. All six functions deny anon/authenticated and retain service
execution. Backup RLS is enabled. See [[2026-09-13 Backend Privilege Correction]].

Both development branches still report `MIGRATIONS_FAILED`. The persistent dev
database has 185 earlier migration records through build provenance; the rebuild
branch has only 59 through August 21 and lacks these media functions. A passing
WP1 staging test is not proof of a clean full migration chain. WP0 remains open.

The push-triggered probe currently waits for the pushed SHA on Railway. It must
not become a pre-deploy check under a Wait-for-CI rule. Pre-deploy CI and the
post-deploy probe must remain distinct gates; no Railway setting was changed.

## 03:09 UTC production release update

All four pre-deploy checks passed on reviewed head `00d04a7b82314c8c938272fde66d68b40d45d4bd`. Production migration `20260913030608` applied the exact tracked privilege SQL. PR #782 merged as `5cf1f70c5621ca9eed765035de5f22b6abc4340e`. Both Railway services are deploying that revision; post-deploy probe 34734712671 remains pending.

Main branch protection now requires the four named pre-deploy CI checks, an up-to-date branch, conversation resolution, and administrator enforcement. Existing force-push/deletion prohibitions remain. Railway `checkSuites:false` was not changed: the push-triggered post-deploy probe waits for the deployed SHA and is intentionally excluded from pre-deploy requirements to avoid a circular gate. Config-as-code uses Dockerfile despite the service summary builder label.

Remaining security advisor entries require reachability-based triage. The six corrected RPC findings and disabled-RLS error disappeared. `prune_idempotency_cache` is an additional backend maintenance function requiring a focused follow-up. Four trigger functions and three membership helpers require dependency review; do not blanket-convert their security model. The backup's no-policy INFO is intentional service-only isolation. See [Supabase advisor guidance](https://supabase.com/docs/guides/database/database-linter?lint=0028_anon_security_definer_function_executable).

No film or comic readiness is claimed.

## Incident replay and upstream draft evidence

Authenticated Storage reads verified original Viewer response hash `a128e85104531afc8f3eb07c02555886c9ba68a321c6906ab6f0a80de0a29317` and replacement hash `32393c2c26b67102a1a92c65046bc63c5f75a12f2a251d04e86be00969ccc4ae`. The installed subprocess decoder rejects both. The original has 864 invalid references across 288 rows; the replacement has 410 across 205. Both contain 375 unique event IDs, which alone does not prove authoritative ordering or complete meaning. The existing operator owns clean Orchid continuation; this investigation made no submission or state repair.

Lamp response hash `3111859895784092bfa78d4f394f4ffadfcf1d0adc07e45e190aa26ace8978b3` reproduces `STALE_CONTEXT` at `/decision_summary`. A scratch-only compatibility composition passes the direction validator while a changed decision identity still fails. This is deterministic replay evidence, not permission to mutate its settled attempt.

The isolated Story Atom summary-composition draft adds eight tests: all 153 MS contract tests pass. Full upstream discovery has the same 167 failures and 20 errors as exact baseline `df2a148f4ed392f03664b559bf53633aac0eaf31`, with identical failing test identities (1,866 tests versus 1,858 baseline). Baseline parity is not a clean upstream suite or publication approval. The draft is neither published nor consumed by production. A compatible explicit recovery policy and accepted-derivative lineage remain required.

Related: [[Security and Multi-tenancy]] · [[Deploy]] · [[Definition of Done]]

## Completed production probe — 03:11 UTC

Both web and worker deployed commit 5cf1f70c5621ca9eed765035de5f22b6abc4340e. Post-deploy probe [34734712671](https://github.com/House-Epoch/morpheus-wire/actions/runs/34734712671) passed: three signed-in smoke checks, zero gateway stalls in 194 scanned lines, maximum endpoint p95 352 ms against the 1500 ms budget. This supersedes the pending probe status above. The six-RPC/backup security correction is live verified; remaining advisor triage and product output/recovery acceptance remain open.

