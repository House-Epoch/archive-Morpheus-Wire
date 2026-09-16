---
tags: [type/report, area/security, area/database]
updated: 2026-09-13
---
# 2026-09-13 Backend Privilege Correction

## Boundary and evidence

PR: [#782](https://github.com/House-Epoch/morpheus-wire/pull/782).
Implementation base: `e1351953e29e6c6bce6c6350c41782829f359eba`.
Initial implementation commit: `453118cdcd3fd6233ce41752c73ad22a389f8147`.
Story Atom pin: `f609fbcd5a1379746f35a9912668bff075060bf5`, unchanged.

Live catalog inspection confirmed SECURITY DEFINER and explicit client EXECUTE
for reserve/settle/release media, settle postpaid meter, telemetry prune and staff
outbox publish. Their signatures match the tracked privilege migration. Backend
callers use the service client. The historical phase backup had RLS disabled and
explicit client table grants. Only catalog/dependency metadata was read; exposure
was not demonstrated by reading customer records or invoking financial mutations.

The migration changes grants and backup RLS only. It preserves functions, owner
checks, financial history, unresolved liabilities and audit rows. Application
rollback must never undo the restriction. Any correction is a forward migration.

## Local verification

All **541 PostgreSQL contract tests passed**. The new suite uses the actual
financial function migrations including postpaid media, with synthetic supporting
tables and a synthetic realtime sink. It reproduces hosted explicit default
grants before testing the correction twice. Function definitions and financial/
backup rows remain identical across migration replay. Actual client calls fail
with SQLSTATE 42501; service calls retain owner/lease checks and idempotency.
Postpaid settlement rejects reinterpretation of a prepaid hold. Retention and
outbox publishing still work. This is not live provider or cold Storage proof.

## Hosted staging verification

Project `srnruvuqzwnqlrwjivmq` had zero queued/running jobs before this probe.
The migration was applied through the Management API as version
`20260913023943`, name `restrict_backend_financial_and_maintenance_privileges`.
The repository file is `20260913023502_restrict_backend_financial_and_maintenance_privileges.sql`.
These represent the same SQL, not separate desired changes.

`tests/postgres/hosted-backend-privileges.sql` passed against the actual composed
schema and database roles. It creates synthetic users only inside one rolled-back
transaction, then verifies public-client denial, wrong-owner reservation denial,
wrong-lease settlement/release denial, duplicate reservation/settlement/release,
meter replay, prepaid-mode rejection, unchanged foreign wallet, and backend
publisher access. No provider request or persistent fixture debit occurs.

The first rehearsal correctly failed the existing positive `hold_credits`
constraint because its synthetic meter used zero. The fixture now uses the
existing nominal-one meter convention. No schema or production constraint was
weakened. The second rehearsal passed and rolled back all fixture writes.

Readback confirms anon/authenticated EXECUTE false and service EXECUTE true for
all six signatures. Function hashes remain unchanged across the migration.
Staging/live bodies match modulo whitespace, except the existing release
function's search path (staging public, production empty); billing bodies agree.
That existing environment difference was not silently overwritten.

The advisor now reports the backup as RLS enabled with no policy. This is an
intentional maintenance-only boundary, not a reason to grant browser access.
[Supabase explanation](https://supabase.com/docs/guides/database/database-linter?lint=0008_rls_enabled_no_policy).
Other advisor findings require separate reachability triage; this scoped fix
does not certify the entire database.

## Remaining gates

The owner subsequently directed production-only work. No further dev/staging
operations are authorized for this task; the preceding evidence is retained as
history and is not production proof. Staging restoration is no longer an active
dependency. Production verification remains required.

Hosted CI on the final PR head, production installation, live grant/advisor
readback and unchanged-definition verification are outstanding. Full staging
migration-chain repair remains WP0: both branches still report migration failure.
Production was not changed by this package at this checkpoint. Film, comic,
export and cloud-restart acceptance remain independent obligations.

Related: [[Implementation Handoff Execution]] · [[Security and Multi-tenancy]]


## Imported historical release evidence

The following dated record is preserved from PR #784 (`260a7a48c649ee1300c7d4dca03c9de7c52a950c`); it is not a fresh production verification or a new operational authorization.

# Production readback - 2026-09-13 03:09 UTC

The owner restricted operational work to production. Earlier dev evidence is historical only and is not production proof.

PR #782 passed all four hosted CI jobs at head `00d04a7b82314c8c938272fde66d68b40d45d4bd` (run 34733756786). The exact tracked SQL was applied to production `ecemhjaqlfzbirxwtudc` as Management API migration `20260913030608`, equivalent to repository migration `20260913023502`. Do not apply it again based solely on the differing generated timestamp.

Live catalog readback confirms all six functions deny anon/authenticated execution and retain service_role execution. Their definition hashes are unchanged. Twelve actual client-role calls were denied before function execution. The backup has RLS enabled, denies client access, and retains service SELECT. No production financial fixtures were created.

Financial before/after counts and full-row digests match: 751 holds, 13 wallets, 3,200 media charge rows, and 6,129 transactions. This proves the privilege migration did not change their contents during the observed interval; it does not reconcile historical liabilities.

PR #782 merged normally as `5cf1f70c5621ca9eed765035de5f22b6abc4340e` after resolving an already-addressed documentation review thread. Deployment and signed-in post-deploy probe 34734712671 remain pending at this checkpoint. Security correction is not film/comic readiness.

## Completed production probe - 03:11 UTC

Both web and worker deployed commit 5cf1f70c5621ca9eed765035de5f22b6abc4340e. Post-deploy probe [34734712671](https://github.com/House-Epoch/morpheus-wire/actions/runs/34734712671) passed: three signed-in smoke checks, zero gateway stalls in 194 scanned lines, maximum endpoint p95 352 ms against the 1500 ms budget. This supersedes the pending probe status above. The six-RPC/backup security correction is live verified; remaining advisor triage and product output/recovery acceptance remain open.
