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

## Project wallet attribution

The immutable credit-transaction ledger is the authority for the running
credit total shown on a project. Sum every transaction attributed to the
project: negative reservation/charge rows increase use, and positive release
or refund rows decrease it. Do not reconstruct this value from usage jobs,
provider manifests, a page-limited API response, or the newest hold sharing a
`project_id:run_id` key; retries make all of those views incomplete.

`morpheuswire_credit_transactions.project_id` is a generated attribution field
derived from explicit metadata or the canonical project/pipeline reference.
`morpheuswire_project_credit_spend` aggregates the complete ledger for one user
and project. Gateways rolling ahead of that migration must page the ledger to
exhaustion and return a recoverable error when no durable persistence is
available; displaying a false zero is forbidden.

Workers stamp the exact billing-meter ID into each usage attempt. New meters
use `billing_mode=postpaid_meter` and move no wallet credits when work starts.
A successful attempt atomically debits the canonical request cost through
`core.cost_router` when the completed work settles. A failed attempt may charge
only provider calls whose declared output path exists as a durable project
asset in Supabase Object Storage; all other spend is platform loss and the
meter closes without a wallet transaction. Legacy prepaid holds retain their
refund behavior until drained. Historical balance correction is a separate,
audited operation and must never be inferred from a UI rollout.

### xAI video has no rung-2 source (open vendor ask)

The text and image endpoints carry `usage.cost_in_usd_ticks`; **the video
endpoints (`/v1/videos/generations`, `/v1/videos/{id}`) return no `usage`
object and no cost field** — verified against docs.x.ai on 2026-08-04. Nor can
rung 1 close the gap: `parse_xai_invoice` records that xAI's invoice lines are
aggregate (model/unit) control totals, and aggregate lines must never be
allocated across projects.

So a video job cannot reach `provider_reported_cost_usd` or
`invoice_reconciled_cost_usd`, and its canonical cost stays
`rate_card_estimate_usd`. What makes that estimate trustworthy rather than a
guess is that both of its factors are the provider's own: the flat published
rate ($0.080/sec, no resolution or mode tier) and the duration the provider
reports it delivered. `handlers/base._provider_reported_video_seconds` prefers
that delivered duration over the requested one — xAI's docs show a 10s request
answered with `"duration": 8`, and pricing the request overstates every
truncated clip.

Nothing on our side can synthesise a cost the provider does not return. Closing
this properly requires xAI to expose `usage.cost_in_usd_ticks` on the video
endpoints as it already does elsewhere.

#### The ask to send xAI

> We generate video through `POST /v1/videos/generations` and poll
> `GET /v1/videos/{request_id}` with `grok-imagine-video-1.5` in
> reference-to-video mode.
>
> Please include the same `usage` object with `cost_in_usd_ticks` on the video
> endpoints that the text and image endpoints already return.
>
> We attribute provider cost per customer job. Your chat and image responses let
> us record the exact charge at the moment of the call, which is what we settle
> against. The video responses carry no `usage` object, so a video job is the
> only spend in our system we cannot price from the provider's own answer. The
> Management API invoice does not close the gap either: its lines are aggregate
> per model/unit, so they are a control total rather than something we can
> attribute back to the job that incurred them.
>
> Today we multiply the published flat rate ($0.080/sec) by the `video.duration`
> your polling response reports — which works because the rate has no resolution
> or mode tier, and because you return the duration actually delivered (a 10s
> request can come back as 8s, and we bill the 8). But it is an inference from
> two published facts rather than your figure, and it breaks silently the day
> pricing gains a tier or a promotional rate.
>
> Either would fully resolve it: (1) `usage.cost_in_usd_ticks` on the
> `GET /v1/videos/{request_id}` response when `status` is `done` — ideal, and
> consistent with your other endpoints; or (2) request-level invoice lines keyed
> by `request_id`. Option 1 is the one we would use.
>
> Smaller adjacent request: the video docs do not state pricing. We had to take
> $0.080/sec from the models/pricing pages and confirm separately that it does
> not vary by resolution or mode. Stating that on the video generation page
> would remove a real ambiguity — several of our assumptions were wrong before
> we checked, including that 480p would be cheaper than 1080p.

This is live, not prospective: `pipeline/handlers/video_clip.py` calls those
endpoints as of 2026-08-05 (`MODEL_ROUTES["video_clip"].primary` is the bare
`grok-imagine-video-1.5`, with the Replicate proxy behind it as fallback). Note
the direction of the move — native is DEARER than the proxy it replaced,
$0.080/sec flat against $0.05/sec scaled 1.4x at 720p, so anything that
restates video cost must not keep quoting the Replicate row.

If xAI ships option 1 the work here is small: route the native video handler's
completed response through `core/cost_tracking.py`, which already harvests
`usage.cost_in_usd_ticks` into `provider_reported_cost_usd`. Option 2 would
instead need request-level line support in `parse_xai_invoice`; the precedence
policy above already permits a per-request update when provider plus request id
resolves to exactly one usage row.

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

The production checkout web service uses that same server-side key together
with `STRIPE_PUBLISHABLE_KEY` and `STRIPE_WEBHOOK_SECRET`. The publishable and
secret keys must both be test-mode or both be live-mode; a mixed pair disables
checkout. Production fulfillment subscribes
`POST /api/economy/webhooks/stripe` to `checkout.session.completed` so a
customer closing the browser cannot strand a paid order.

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
- Paid pipeline work uses a one-credit solvency doorway and a non-financial
  execution meter. It never reserves the media-plan ceiling or reduces the
  displayed wallet before completed work exists.
- Unlimited provider generation is not a supported product.

Stripe card fees are a payment cost, not provider COGS. Financial reporting
must show both provider gross margin and contribution margin after actual
Stripe balance-transaction fees; do not relabel one as the other.
PAYG projections batch processing fees at the $9.99 minimum checkout rather
than charging a fictional $0.30 fee on every generation. Reconciled reporting
still replaces that conservative assumption with Stripe's actual fee.
