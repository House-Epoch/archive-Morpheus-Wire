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
| WP0 baseline/staging/release | Not started (baseline investigation underway) | Verify staging migration failures and release graph; retain one operator per recovery. |
| WP1 privilege isolation | Staging verified | [PR #782](https://github.com/House-Epoch/morpheus-wire/pull/782); hosted CI, then production migration and grant readback. |
| WP2 recovery frontier | Not started (review underway) | Reconcile active #781 owner and independently prove cloud recovery without accepted sibling purchases. |
| WP3 Viewer validity | Not started | Verify retained bytes and exact installed decoder before selecting semantic correction. |
| WP4 Director ownership | Not started | Replay retained Lamp response; preserve real identity validation and original contract. |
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

Full hosted CI and production installation remain outstanding. No film or comic
readiness is claimed.

Related: [[Security and Multi-tenancy]] · [[Deploy]] · [[Definition of Done]]
