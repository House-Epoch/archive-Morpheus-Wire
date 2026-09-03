---
aliases: [WP-7, economy consolidation, overdraft floor, holds retirement]
tags: [type/workpackage, area/economy, project/morpheus-wire, status/planned]
updated: 2026-09-03
depends_on: "[[WP-5 Database Cleanup]] applied; never combined with a cleanup PR"
---
# WP-7 Economy Consolidation

> [!danger] Money. Each part ships as its own PR, with a dry-run script, a
> shadow period where both old and new answers are logged, and a canary on
> production before the switch. Control totals (`sum(debits) = sum(credits)`)
> are checked before and after every step. See [[Financial Reconciliation]].

## Part A — one overdraft floor

**Today**: three floors that disagree. Schema check on
`morpheuswire_credit_wallets.balance_credits >= -100` and
`morpheuswire_overdraft_floor()` returning `-100` (used by
`economy_debit_credits` and `economy_settle_media_item`); Python
`core/credit_stops.py:52 DEFAULT_OVERDRAFT_FLOOR_CREDITS = 20.0` with env
override `MORPHEUSWIRE_CREDIT_OVERDRAFT_FLOOR`; and a per-tier table
`morpheuswire_overdraft_floors` (trial 0, others 20) seeded by
`20260813010000_charge_rates_operator_console.sql` with an unread
`resolve_overdraft_floor(tier)`.

**Target**: `resolve_overdraft_floor(tier)` is the only answer.

1. Migration: `morpheuswire_overdraft_floor(p_user_id uuid)` looks up the
   user's active tier (`morpheuswire_user_subscriptions` where status active,
   else `payg`) and returns `-1 * resolve_overdraft_floor(tier)`. Rewrite
   `economy_debit_credits`, `economy_settle_media_item`,
   `economy_apply_incremental_charge` and `economy_settle_postpaid_meter` to
   call it with the wallet's user id instead of the constant.
2. Replace the `-100` check constraint with a wide safety net
   (`balance_credits >= -1000`) — the RPCs enforce the real floor; the
   constraint only stops a runaway.
3. Python: `core/credit_stops.overdraft_floor_credits()` becomes
   `overdraft_floor_credits(tier)` reading `persistence.economy.fetch_overdraft_floor(tier)`
   (one PostgREST read, 60 s cache); delete `OVERDRAFT_FLOOR_ENV` and the
   `20.0` default; `web/admin_console/rates.py` stays the editor.
4. Test: a trial wallet at 3 credits cannot pay a 5-credit settle
   (`insufficient_credits`), a PAYG wallet at 3 can (floor 20).

## Part B — retire credit holds on the LLM path

Media is already post-paid per item (`economy_reserve_media_item` with
`reserved_credits = 0`, `economy_settle_media_item` against the artifact hash).
The text/LLM path still places holds. Call sites to change:

| Site | Today | Target |
|---|---|---|
| `web/routes/concept.py:89` `required_hold_credits_for_job` at concept submit | 402 when a hold cannot be placed | `core/spend_guard.solvent(user, estimate)` read-only check → 402 with the shortfall; no row written |
| `core/economy.py:409` hold placement in the job start path, `:580` release | hold rows | delete; job start writes a `morpheuswire_usage_jobs` row with `billing_mode = postpaid_meter` (RPC `economy_settle_postpaid_meter` exists) |
| `core/economy_settlement.py` 147–296, 448–539 (`settle_hold_atomic`, `settle_hold`, `release_hold`) | settle/release holds | settle via `economy_apply_incremental_charge` per usage row as it lands (`core/cost_router.route_incremental`) |
| worker `_economy_release_hold` (lines ~1324, 1518, 4122, 8126, 8541, 8749), `web/sidecar_app.py:5243`, `web/sidecar_queue_jobs.py:119`, `web/routes/workers.py:439` | release on cancel/fail/retry | delete; post-paid has nothing to release |
| `web/economy_api._attribute_holds_to_usage_jobs` | shows holds in the usage view | show settled charges only |
| `persistence/economy.py` 318–455, 1218–1229 | hold CRUD | delete after the drain |

Order: ship the code that stops **creating** holds first; run
`scripts/drain_credit_holds.py --dry-run` (lists every `held` row with its
job, actual usage and proposed settle/release), review, then `--apply`
(settles against actual `morpheuswire_token_usage` for completed jobs,
releases the rest, writes `admin_grant`/`unit_reconciliation` ledger rows so
control totals hold). Memory says 101 rows / 1,318 credits were stuck in
`held` on 2026-08; expect that order of magnitude. Drop
`morpheuswire_credit_holds` and `economy_settle_credit_hold` in a later
migration after 30 days with zero inserts.

## Part C — charge rates as the billing authority

**Today**: `core/cost_router.route()` converts provider USD with
`job_credits_billed(total_usd)` from `core/financials.py`; the operator table
`morpheuswire_charge_rates` and `resolve_charge_rate(slot, tier)` exist but
bill nothing (`core/charge_rates.py:1–5` says so).

1. Populate the table for all 16 `CHARGE_SLOTS` × 5 tiers from
   `core/financials.py` values (script `scripts/seed_charge_rates_from_financials.py`,
   idempotent), so table and constants agree on day one.
2. Shadow mode: `route()` computes both `credits_constants` and
   `credits_table = resolve_charge_rate(slot, tier) × units` and logs
   `cost_router_shadow_diff` when they differ. Run 7 days; the diff must be
   zero except for deliberate operator edits.
3. Flip with `MORPHEUSWIRE_CHARGE_RATES_AUTHORITY=table` (default `constants`
   until flipped); `job_credits_billed` becomes the fallback when a slot has
   no row. Keep `core/financials.py` as the documented model and the seed.
4. Every table edit already lands in `morpheuswire_charge_rate_audit`; the
   admin console shows the effective rate per slot and tier.

## Acceptance (all parts)

- `select sum(credits) from morpheuswire_credit_transactions where credits < 0` and `> 0` reconcile to the wallet balances for every user (script in [[Financial Reconciliation]]).
- 30 days with zero inserts into `morpheuswire_credit_holds`, then the table is dropped.
- A trial wallet never goes below 0; a PAYG wallet never below 20; verified by a live canary on a test account.
- `cost_router_shadow_diff` events = 0 for 7 days before the authority flip.
