---
aliases: [financials, credit ratio, pricing, reconciliation]
tags: [type/reference, area/economy, project/morpheus-wire]
updated: 2026-09-04
source: core/financials.py · core/cost_router.py · pipeline/media/billing.py · persistence/economy.py
---
# Financial Reconciliation

The math lives in `core/financials.py`; this note explains it. Re-read the
constants before quoting them — they have moved before.

## The ratio (as in code on 2026-09-03)

| Constant | Value |
|---|---|
| `USD_PER_CREDIT_PAYG` | **$0.10 per credit** |
| `BASE_MARKUP` | 0.65 / 0.35 ≈ 1.857 (65 % gross margin) |
| Tier markups | payg 1.857 · trial 1.500 · starter 1.632 · creator 1.500 · pro 1.439 |
| Tier prices | starter $29 · creator $59 · pro $99 monthly |
| `TRIAL_CREDITS` | 75 (signup bonus) |
| `RESTYLE_CREDITS_PER_IMAGE` | 0.05 (deliberate loss-leader) |
| 1-credit floor | `job_credits_billed = max(1, ceil(raw_usd × (1 + markup) / 0.10))` |
| Credit packs | flame $9.99 · blaze $24.99 · inferno $49.99 · supernova $99.99 |

Provider list prices (`MODEL_COSTS`): nano-banana-2-lite $0.034/image,
nano-banana-pro $0.15 ($0.30 at 4K), grok-imagine-video-1.5 $0.08/s at 480p
(tiered by resolution — the repo once believed it flat and under-billed 720p),
seedance-2.5 $0.1028/s, incredibly-fast-whisper $0.0062/call, p-image $0.005.

> [!danger] Rate-card drift measured on 2026-09-04 ([[2026-09-04 Production Audit]] § Pricing; fix: [[WP-12 Production Readiness]] Part D)
> The runtime authority is `FALLBACK_PRICING` in `core/usage_tracking.py`,
> not this note's figures nor `morpheuswire_model_pricing` (read only by the
> DB trigger and the admin console). Against current list prices: the
> default text model `grok-latest` is priced as grok-4.3 while xAI aliases it
> to grok-4.6 ($2.00 / $0.50 cached / $6.00 per 1M), so every default call
> and assistant turn is estimated at 62% of input and 42% of output cost
> (M-1); Story Atom's OpenAI `gpt-5.6-sol` calls are recorded at $0 and
> treated as priced (M-2); Story Atom prices every Grok call at the
> env-configured model's rate (M-3); assistant turns are never settled
> (M-4); the $0.01 video reference-image charge is never recorded (M-5);
> the DB rate card and the tier seeds disagree with code (M-6, M-7);
> transcription is over-billed about six times (M-8); invoice reconciliation
> has never been scheduled (M-9). The figures in the table above are the
> code's belief on 2026-09-03, not verified list prices.

## Cost truth precedence

`morpheuswire_token_usage.canonical_cost_usd` is the only cost that may drive
settlement, in this order: `invoice_reconciled_cost_usd` →
`provider_reported_cost_usd` → `rate_card_estimate_usd`; the source is exposed
as `canonical_cost_source`. Weaker records are never overwritten when stronger
truth arrives (they are the audit trail). An invoice line updates a request
only when provider + request id resolve to exactly one usage row; aggregate
invoice lines are control totals and are never allocated across projects.

xAI text and image responses carry `usage.cost_in_usd_ticks` (10¹⁰ ticks =
$1) and are recorded immediately. **xAI video returns no usage object**, so a
clip's canonical cost is the rate-card estimate: published per-second rate ×
the *delivered* duration the poll reports (a 10 s request can return 8 s; bill
the 8). The open vendor ask is for `usage.cost_in_usd_ticks` on
`GET /v1/videos/{id}`.

## Billing model: post-paid per item

- Media: `economy_reserve_media_item` takes an idempotency lease only
  (`reserved_credits = 0`); `economy_settle_media_item` debits once against the
  durable artifact hash. A failed attempt may charge only provider calls whose
  output exists as a durable asset; everything else is platform loss.
- Text/LLM: usage rows settle through `core/cost_router.py` per job.
- `route_incremental` charges per frame/clip/wave as work lands; never route a
  single unit, the 1-credit floor lands per unit.
- Credit holds are being removed; `morpheuswire_credit_holds` remains only for
  the LLM path until WP-7 finishes.

## Wallet attribution

The immutable `morpheuswire_credit_transactions` ledger is the authority for a
project's running total: sum every row attributed to the project (generated
`project_id`), negative rows increase use, positive rows decrease it. Never
reconstruct it from usage jobs, provider manifests or the newest hold.
`morpheuswire_project_credit_spend(user, project)` aggregates the complete
ledger. A gateway with no durable persistence returns a recoverable error, never
a false zero.

## Invariants to keep true

1. Wallets move in whole credits.
2. `sum(debits) == sum(credits)` across the ledger for any closed period
   (control totals; the 2026-08 canary settled 538/538).
3. A project's ledger total equals the Studio's displayed spend.
4. Overdraft floor: one function, `resolve_overdraft_floor(tier)`; the schema
   check and Python default agree with it (WP-7 — today they do not).
5. No media provider call without an authorization for the current authoring
   revision.

## Where it is enforced

`core/financials.py` (constants, conversions) · `core/economy.py` (preflight,
open fee, signup bonus) · `pipeline/media/billing.py` (per-item lease and
settle) · `core/cost_router.py`, `core/cost_tracking.py`, `core/usage_tracking.py`
(usage → credits) · `persistence/economy.py` (RPCs) · `web/economy_api.py`
(balance, estimate, packs, Stripe) · `web/admin_console/rates.py` (operator
rate table, read-only for billing until the router is flipped).

Related: [[Media Layer]] · [[Data Model]] · [[Environment Variables]]
