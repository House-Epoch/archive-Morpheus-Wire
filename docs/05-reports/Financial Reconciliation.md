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

## The rate card (verified against list prices 2026-09-04)

The runtime authority is `FALLBACK_PRICING` in `core/usage_tracking.py`.
`core/financials.MODEL_COSTS` mirrors its media rows (pinned equal by
`tests/test_financials.py`), and `morpheuswire_model_pricing` — what the
database trigger and the admin console read — is generated from it:

- `scripts/generate_rate_card_migration.py --effective YYYY-MM-DD` renders the
  full card as one migration (`*_rate_card_sync_YYYY_MM_DD.sql`); every row is
  inserted with that `effective_at`, so the newest row wins and history stays.
- `tests/test_rate_card_migration_matches_code.py` fails whenever the code's
  card changes without a regenerated migration. The 2026-09-04 sync is
  `supabase/migrations/20260904120000_rate_card_sync_2026_09_04.sql` and must
  be applied by the owner like every migration ([[Deploy]]).

Text is priced per 1M tokens (input / cached input / output; reasoning at
the output rate; <200k context): the pinned default
`core.financials.DEFAULT_TEXT_MODEL = grok-4.6` at $2.00 / $0.50 / $6.00
(`grok-latest` resolves to it through the pricing aliases), grok-4.3 at
$1.25 / $0.20 / $2.50 for the Phase-2 specialists and Story Atom's default,
deepseek-v4-flash at $0.14 / $0.0028 / $0.28 for Story Atom waves 5–6, and
Story Atom's OpenAI `gpt-5.6-sol` at $4.00 / $0.40 / $20.00 (the vendor's
own calculator reported it at $0; Morpheus now re-prices every harvested
row from this card and keeps the vendor figure as metadata).

Media: nano-banana-2-lite $0.034/image, nano-banana-2 $0.039, nano-banana-pro
$0.15 ($0.30 at 4K), gpt-image-2 $0.25 (declared ceiling; Replicate publishes
none), grok-imagine-image-pro $0.05, grok-imagine-video-1.5 $0.08/s at 480p
(720p ×1.75, 1080p ×3.125) **plus $0.01 per reference image handed to the
call**, recorded as its own `…:image-input` row since 2026-09-04,
grok-imagine-video $0.05/s, seedance-2.5 $0.1028/s (720p ×2.25),
seedance-2.0-fast $0.022/s, incredibly-fast-whisper $0.001/call, p-image
$0.005, p-image-edit $0.01.

> [!todo] Still open after WP-12 Part D
> - **Tier seeds (M-7).** `morpheuswire_subscription_tiers` was seeded at
>   $24.99 / $44.99 / $69.99 with markups 0.50 / 0.35 / 0.25 and a 5-credit
>   trial; `core/financials.py` says $29 / $59 / $99, 1.632 / 1.500 / 1.439
>   and 75. The API serves the database rows, so the live ladder is the seed.
>   Which set is the product decision; it changes what users pay and is not
>   reconciled here.
> - **Invoice reconciliation (M-9).** `scripts/reconcile_provider_billing.py`
>   has never been scheduled; `invoice_reconciled_cost_usd` stays null.
> - **Story Atom's calculator (M-3)** still prices every Grok call at the
>   env-configured model; Morpheus ignores its figure, but the vendor fix is a
>   story-atom PR ([[Vendor Pin Bump]]).
> - Replicate list prices for the Nano Banana and Seedance rows were not
>   verifiable (the pages render prices client-side); Google's own list is
>   $0.067 for nano-banana-2 and $0.134 / $0.24 for pro, so those rows may be
>   under- and over-stated respectively.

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
