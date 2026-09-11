---
tags: [type/concept, area/economy, project/morpheus-wire]
updated: 2026-09-11
superseded_by: ADR-013
---
# MS production budget — historical financial RPC surface

> [!warning] Superseded as creative production authority by [[ADR-013 Sequential Director production without creative budget plans]]. Studio must not present these fields as a production-budget form.

`pipeline/production/budget.py` calls Supabase transactions defined by
`20260905120000_ms_production_budget.sql`. This service is not yet connected
to the production worker/provider dispatcher. It must not be treated as an
active run spending cap until that integration and live tests are complete.

The run limit is integer micro-USD. It is separate from user credit billing:
the existing per-item wallet settlement remains authoritative for credit
charges, and this service creates no wallet credit holds.

## Current transaction boundary

> [!note] Current financial JSON is `ms.spend_authorization/v1`. Historical
> BudgetPlan-shaped `plan` rows remain readable through SQL helpers. Python
> create/revise mint only the current format. Named assert failures are
> `production_plan_missing`, `production_plan_current_invalid`,
> `production_plan_legacy_invalid`, and `production_plan_unsupported_format`.

- Creation validates spend authorization (or a legacy in-flight BudgetPlan) and
  RevisionStamp, verifies the project owner, and stores an immutable initial
  authorization.
- Reservation locks the run, checks remaining money, then the canonical
  retry fuse (`max_attempts` = 4) and a runaway request fuse. Repair-hold
  allotments do not apply to spend-authorization runs. Current-run contract
  repair uses the same authorized envelope; Python must not treat a missing
  `repair_hold_micro_usd` key as exhaustion. One attempt identity
  yields one durable reservation and one outbox event.
- Submission requires the existing project's current job lease token, fence
  version and expiry. Only the first transition returns `may_submit: true`.
- The provider request identity and sanitized receipt are stored before
  download. A repeated identical receipt is harmless; a changed identity fails.
  Raw bodies and expiring output URLs are excluded from receipt metadata.
- An unknown submission outcome becomes `reconcile_required` and retains its
  reservation. Recovery with a request ID refers to that same request. It
  never purchases a replacement merely because a worker lease expired.
  A new attempt for the same unresolved target is also refused, even with a
  different attempt ID or agent repair classification.
- Cancellation before submission releases the reservation and capacity once.
  After submission it records cancellation intent and retains unresolved funds.
- Settlement releases the confirmed unused bound, retains actual spend and
  consumed attempts/duration, and preserves artifacts. A provider exceeding its
  documented bound records the actual bill and stops new reservations.
  A separate terminal receipt binds the final request status and charge. A
  successful provider result cannot be relabeled failed or canceled to skip
  preserving its artifact.
- Delivered artifact settlement uses the immutable artifact service to read
  and verify Storage bytes first. The SQL row must belong to the same project.
- Snapshot reads do not enqueue work or perform recovery.
- Numeric cap revisions use compare-and-swap against the current complete
  revision stamp. Immutable authorization history and one outbox event record
  each revision; delayed replay acknowledges history without restoring an older
  cap. Limits cannot fall below committed plus held money, retained repair
  capacity, consumed counters or per-target attempts. Unsubmitted old-revision
  attempts cannot dispatch and recovery identifies their stale reservation;
  submitted results can still reconcile. Coverage,
  frame allocation and tariff changes require their separate revision workflow.

Tariff snapshots explicitly identify provider, model, operation, revision,
recording time, every billed meter, bounded fees and taxes. Input/output meters
round upward separately. Unpriced dimensions, invalid integers, an absent fee
bound, and overflowing totals fail before a reservation RPC.

## Validation and remaining work

Ten Python tariff tests and the ephemeral PostgreSQL SQL contract tests pass,
including `spend-authorization.test.mjs` for current vs legacy plan
classification. The SQL tests execute the migration/functions against
minimal prerequisite tables, including service/browser roles, receipt
loss, cancellation, duplicate calls and billing discrepancy cases. They do
**not** prove the complete existing Supabase schema, two independent worker
connections, actual provider behavior, cloud persistence, or a full
application restart.

Run the SQL tests with `npm ci && npm test` in `tests/postgres`; run the
spend-shape tests with `python -m pytest tests/test_spend_plan_compat.py -q`;
run the pricing tests with `python -m pytest tests/test_ms_tariffs.py -q`.
The SQL check has a
separate CI job; the existing account-level GitHub Actions restriction is not
bypassed or considered cleared by local success.

[[MS Main Production Proof]] adds an actual production-schema rehearsal: the
unshipped migration compiled, and service-role create/reserve/outbox/cancel
operations passed inside a transaction that was completely rolled back.
This does not apply the migration or prove provider dispatch/concurrency.

The hosted PostgreSQL probe adds four races through separate database sessions:
last available money, duplicate submission permission, competing cap revisions,
and cap reduction versus reservation. It also reconnects after losing a
submission outcome and retains the unresolved hold. All six assertions passed,
including cleanup. Its synthetic prerequisite tables live in a uniquely named
Supabase schema; application tables are untouched. This proves database
contention and reconnect semantics, not a real provider's idempotency or a
running worker integration. Reproduce with the explicit private
`MS_POSTGRES_TEST_DSN` and `scripts/ms_budget_postgres_probe.py --output <path>`;
its optional client dependency is in `tests/postgres/requirements.txt`.

[[MS Frame Acceptance]] adds the initial coverage slot index, accepted-take
history and board revision CAS, with cloud byte recovery and an independent
connection race. Adaptive coverage/branch revision remains separate work.

Still required: apply and validate against the isolated dev Supabase; atomic
worker/outbox scheduling and every paid provider/agent call site;
adaptive branch/coverage revision; worker-integrated contention;
actual provider request reconciliation; whole-run
cost and recovery evidence. No MS release gate is complete from these helpers
and tests alone. Keep adaptive scheduling disabled until those conditions hold.

Rollback disables new scheduling and preserves budgets, attempts, receipts,
artifacts and outbox history. Do not drop these tables or refund an uncertain
request merely to return to an older application revision.
