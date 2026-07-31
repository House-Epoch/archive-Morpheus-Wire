# Financial Reconciliation and Pricing

## Cost truth

`morpheuswire_token_usage.canonical_cost_usd` is the only cost field that may
drive settlement and financial reporting. Its precedence is:

1. `invoice_reconciled_cost_usd`
2. `provider_reported_cost_usd`
3. `rate_card_estimate_usd`

The source is exposed by `canonical_cost_source`. Never overwrite the weaker
records when stronger truth arrives; they are the reconciliation audit trail.
Invoice lines may update a request only when provider plus request ID resolves
to exactly one usage row. Aggregate invoice lines are control totals and must
not be allocated across projects.

xAI responses expose exact cost as `usage.cost_in_usd_ticks` where
10,000,000,000 ticks is one USD. The runtime records that value immediately.
xAI invoices are fetched from its Management API using a separate management
key.

Replicate's public API does not expose invoices. Download JSON from
Billing -> Monthly usage and put it in the configured import directory. The
reconciler requires an explicit `cost_usd`, `amount_usd`, or `total_usd` on a
request line; it will not guess the currency or units of an ambiguous field.
Prediction IDs match `token_usage.request_id`.

Railway and Supabase invoices are fixed/infra control totals. Export normalized
JSON into the generic provider directory with `provider`, `period_start`,
`period_end`, `total_usd`, and request rows only when real request IDs exist.
Do not allocate fixed platform invoices to customer jobs.

The global monthly expense report preserves request/model attribution and adds
an explicit provider-invoice reconciliation adjustment so its provider total
equals the imported invoice. Team-scoped reports do not allocate a global
provider invoice; they retain canonical request-level costs.

## Daily job

Run after the financial migration is applied:

```powershell
python scripts\reconcile_provider_billing.py
```

Configure a Railway Cron service to run that command daily. Required keys:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

For xAI:

- `XAI_MANAGEMENT_API_KEY`
- `XAI_TEAM_ID`

For downloaded exports:

- `MORPHEUSWIRE_REPLICATE_BILLING_EXPORT_DIR`
- `MORPHEUSWIRE_PROVIDER_INVOICE_EXPORT_DIR`

For actual payment-processor fees:

- `STRIPE_SECRET_KEY`

The job also revisits succeeded Stripe orders without a reconciled balance
transaction and records actual fee and net revenue. The job is idempotent on
provider/document ID and line ID. Every invocation
writes `morpheuswire_provider_reconciliation_runs`, including invoice,
provider-reported, estimate, and variance totals. A source fetch failure
produces `partial` only when another provider was reconciled; otherwise it
fails.

## Commercial policy

- PAYG is $0.10 per credit at a 65% provider-cost gross-margin target.
- Starter is $29 / 315 credits at 62%.
- Creator is $59 / 674 credits at 60%.
- Pro is $99 / 1,160 credits at 59%.
- Trial/welcome allocation is capped at 75 mutually exclusive credits, or
  $2.625 maximum provider COGS at the current $0.035 credit cost basis.
  Previously granted credits are grandfathered; this migration does not claw
  back an existing wallet.
- The $4.99 Spark pack is inactive. The minimum top-up is $9.99 / 100 credits.
- Current, active Starter/Creator/Pro subscriptions buy top-ups at their
  modeled tier credit rate. Checkout prices remain fixed at $9.99 or higher;
  subscribers receive additional credits, preserving the minimum charge while
  lowering effective cost per credit. Eligibility and awarded credits are
  snapshotted into the payment order before Stripe checkout.
- Media and text settle from aggregate canonical job cost. Per-request
  rounding is forbidden because it makes realized margin drift from the model.
- A pipeline hold reserves the full current media plan ceiling. Image plans
  include the explicit retry headroom defined by the versioned rate card.
- Unlimited provider generation is not a supported product.

Stripe card fees are a payment cost, not provider COGS. Financial reporting
must show both provider gross margin and contribution margin after actual
Stripe balance-transaction fees; do not relabel one as the other.
PAYG projections batch processing fees at the $9.99 minimum checkout rather
than charging a fictional $0.30 fee on every generation. Reconciled reporting
still replaces that conservative assumption with Stripe's actual fee.
