# References purchase boundary

Scope: production `reference_build`, one Nano Banana 2 Lite primary request per
existing `MediaItemLease`. Current cast/state/crowd/location routes use that
primary and have upscale disabled. A route that requires paid upscale fails
before its primary POST. Automatic model/provider fallback is closed here.
Stage 1/3 semantic submissions and modern production attempts retain their
existing owners and APIs.

`morpheuswire_media_item_charges` remains the sole item/wallet owner and
`morpheuswire_token_usage` the sole observed-cost ledger. The new child table
`morpheuswire_reference_purchases` owns only the irreversible submission facts.
A charge's replaceable lease and settlement-time request ID cannot represent
the one-way POST boundary, raw response, or original transport owner. This
table adds no production run, wallet, rate card, or second cost ledger.

Each real charge supplies one stable primary slot. Its deterministic UUID is
`md5(canonical_charge_uuid + ':primary')`, independent of worker, lease, batch
order and retry. SQL binds the owned project, actual reference item/input,
current source revision, canonical usage job, running `reference_build`, charge
lease and project fence. It verifies the immutable exact-body artifact's hash
and current reviewed media authority before a new purchase.

The RPC is the only table writer. The service role can read the table and call
the RPC, but cannot directly insert/update/delete it. Public/client roles have
no table or RPC access. `prepare -> submitting` has one winner. Any lost POST
or begin acknowledgment remains unknown; it never authorizes a second POST.
The original transport job/fence may append the returned provider ID after
Stop/expiry, then save the immutable terminal provider response before download.
Late writes cannot change source, request, wallet or checkpoint pointers.

On restart, an exact replay reads saved raw response or GETs that provider ID.
`recover_original` permits purchase-facts-only GET recovery when current source
has changed. Current execution rejects changed body/model/source. A server-side
ContextVar grants the HTTP hook exception only for that exact prediction GET;
headers cannot grant it. Output download and checkpoint publication retain
current claim/approval checks. Provider records with missing IDs, expired media,
HTTP errors or unknown outcomes do not authorize fallback or repurchase.

References usage carries `reference_purchase_id` and the existing
`prediction_id` metadata. A SQL trigger requires its exact successful purchase;
a partial unique index rejects repeat observed-cost rows from recovery. Pricing
and customer credit calculation remain unchanged. Settlement reads existing
usage and checks purchase identity. Missing usage keeps the item unsettled;
neither a reserved ceiling nor a caller-supplied guessed actual is accepted.
An interrupted References lease is retained, and release refuses to erase a
started purchase. A settled item with missing scratch output runs through the
same saved purchase, with no new provider call or wallet debit.

The sidecar allowlist is generate-image/location-grid and their batch siblings.
Single requests require the real billing-item header. Batch requests require a
distinct `billing_item_id` in every raw `items` entry; each child receives that
lease and primary slot before the handler runs. Missing/duplicate identities
fail before provider sends. Unrelated registered paid routes remain closed.
The raw batch envelope's item order is matched to the existing typed handler
inputs; the journal identity is the charge, never the positional index.

`reference-purchase-sidecar-integration.patch` contains narrow hunks for the
observer-owned guard and HTTP hook. It is an integration artifact, not an
applied guard change in this branch. Existing observer source must be reviewed
and tested after applying those hunks. No producer policy is enabled here.

Local verification: Python uses actual CastImageHandler/LocationGridHandler and
mock HTTP transports to prove request shape, before-poll/download persistence,
restart, loss of receipt acknowledgment, source drift, batch child bindings and
billing behavior. PGlite executes the actual new SQL against explicit historical
dependency fixtures. Its media-authority helper is stubbed; joined real
checkpoint migrations and independent PostgreSQL verification remain required
before enabling production References. No cloud or real provider proof is
claimed.

## Settled callback correction after fd6f061

The first integration patch could not recover a settled single-item callback:
the generic registered claim RPC requires a reserved charge and running usage.
That RPC remains unchanged. `resolve_reference_or_registered_claim` delegates
ordinary requests to it and uses a separate read-only References RPC only for
settled recovery. It verifies the supplied original usage header, never drops
it or replaces it with a newly running usage ID.

`morpheuswire_validate_reference_recovery_claim` requires the current registered
References job, enabled References policy, exact fence/revision, current
consumed pre-assets approval and source vector. Separately, it binds the settled
charge to its original usage, stable primary purchase, successful immutable raw
response, original provider ID and original observed cost. The returned mode
is `settled_recovery` with `may_submit=false`. The callback lease is closed so
settle/release cannot debit or reserve again. A changed body still fails the
existing exact-request check; generic routes retain the original guard. A batch
cannot mix settled recovery and reserved new-spend items.

The patch also uses this same recovery authority when the HTTP hook and final
middleware readback recheck output writes. Only the existing exact prediction
GET exception permits late purchase-facts recovery; publication remains under
the current claim and checkpoint transaction.

Follow-up local validation executes the patched production guard, real usage
middleware and actual CastImageHandler with a mocked provider and explicitly
modeled RPC replies: settled missing-output recovery, unjournaled/foreign
settled items, forged usage, mixed batches, stale claim, changed body and closed
generic routes. These are integration boundary tests, not real SQL positive
authority proof. The actual joined PostgreSQL migration installation and
invalid-identity/claim/privilege denials were verified with all six policies
disabled. A positive registered recovery transaction remains unmeasured until
the genuine consumed-publication fixture is available; no stubbed approval is
used to substitute for that proof. Independent follow-up review and root-owned
real worker verification are still required before activation.
