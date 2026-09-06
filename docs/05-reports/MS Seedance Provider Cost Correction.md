---
tags: [type/report, area/billing, project/morpheus-wire]
updated: 2026-09-06
---
# MS Seedance Provider Cost Correction

The reviewed append-only correction was applied on 2026-09-06 at 04:51 UTC.
It preserves the original paid attempt, terminal receipt, usage row, wallet
settlement, duration counters, budget holds and media diagnostics. The normal
generation path does not call this service. Applying it requires explicit
operator review of the exact immutable proposal.

The [Replicate model page](https://replicate.com/bytedance/seedance-2.5), read
on 2026-09-06, exposes a `non_video_in` / `480p` billing tier priced at
$0.1028 per `video_output_duration_seconds`. The same named metric in the
immutable authenticated receipt is 4. This establishes a provider tariff
calculation of 411,200 micro-USD. It is not a provider invoice. The old
settlement was 417,780 micro-USD because it priced the 4,064 ms decoded
container duration. The applied adjustment is therefore −6,580 micro-USD.
Both costs map to the same original 12 wallet credits; this operation cannot
debit, refund, mint or resettle credits.

The original motion duration is 4,041.667 ms (97 frames); the audio/container
duration is 4,064 ms. Correcting the billing quantity does not resolve those
timing differences or qualify the video for acceptance. The original
`billing_discrepancy` state remains untouched.

Exact evidence:

- Run `48f2c8cb-42cc-4e54-9ddd-e921b4a45f6d`, attempt
  `1cf329aa-460b-5ebb-b0b0-64278889b628`, provider prediction
  `jsb0y7z3knrmw0d0ekab9hw67w`.
- Receipt artifact `5ca5ab6b-279d-5c10-928e-41f354dc4bf8`, SHA-256
  `4f588ebbd631e4187222e766d7bd84f30a25bf20819cd1c8f9dc91ee2418e3ad`.
- Billing proof artifact `62396ef8-b7f7-5dcc-a7ce-7d4974239d95`, SHA-256
  `80e23dd843a28bd8d705118d0afe5245b1d60cb765313ed282e43f6405ac3474`.
- Central evidence file `20260905-seedance-billing-metric-proof.json` in the
  project log directory. The cloud references remain the durable authority.

`ProviderCostAdjustments.prepare` only reads. It rehashes the complete receipt,
compiled request and primary billing proof from Storage, matches the receipt's
input to the exact compiled input, selects the named billing tier and compares
its unit price with the original fee-inclusive tariff. The only optional
additional meter is the original zero-priced `input_images` meter. Changed
prices, unaccounted fees, provider invoices and credit-changing corrections are
refused. The proposal ID is derived from the attempt ID, receipt SHA and
canonical billing-config SHA.

The actual receipt replaces the 1,512,162-character PNG data URI with the exact
observed placeholder `data:image/png;base64,...`. Only that placeholder is
allowed to differ: all other input fields must match. The original compiled
request digest and complete decoded image bytes must match the retained input
reference hash. An arbitrary changed image or URL is refused. The proposal
records this as redacted receipt evidence, not a full pixel echo from the provider.

`persist_proposal` writes only a content-addressed review artifact. After review,
`apply(project_id, user_id, proposal_reference)` rehydrates it, repeats the
calculation and rejects any changed source row. The additive
`20260906210000_ms_provider_cost_adjustments.sql` RPC locks and compares the
original run, attempt, wallet and usage identities before appending one record.
It hashes the exact submitted canonical proposal text in Postgres and requires
the reviewed proposal reference SHA before parsing that same body. Paired
quantity/cost edits cannot reuse an unchanged review artifact.
Its immutable cloud references must still match the registered project assets.
The service role can read the adjustment table but cannot directly insert,
update or delete rows; only the guarded append function can insert. Browser
roles cannot invoke either accounting function. A different proof cannot append
a second correction to the same attempt in this version.

`effective_costs` returns the original committed amount, explicit adjustment and
effective accounting total alongside the unchanged budget state and held amount.
It does not alter the current reserve policy or make new spending available.
Existing consumers continue to see original settlement amounts until they
explicitly adopt this accounting projection.

Validation: 16 focused Python checks and 8 actual-migration PGlite checks passed
after independent review. Python checks discard the service instance and
rehydrate immutable bytes through a synthetic Storage adapter; SQL checks
exercise replay, original-row conflicts, ownership, no credit movement, immutable
history and discrepancy preservation. These are offline tests. They do not
claim hosted financial mutation, independent-session race proof or generated
video quality. A read-only preparation against the real owned cloud rows and
rehash-verified evidence succeeded with proposal ID
`3825c2f1-37b9-57d1-853e-326a4a9dab47`, canonical SHA-256
`6c2d980e758546201ec753e65744d601321794db836c12bc1537703f40aa9c04`.
The central `20260906-seedance-adjustment-readonly-proposal.json` is a local
review copy; no proposal or correction was published to cloud during this check.
That read-only check was followed by the explicitly authorized operations below.

## Hosted validation and applied correction

The actual `210000` migration and exact real paid-row append ran first inside a
forced-rollback transaction on the hosted database. The service-role append
succeeded, exact replay returned `appended=false`, and the budget, attempt,
wallet and usage rows compared equal before and after. Rollback removed the new
table and correction. The immutable proposal remained available in Storage.

The guarded Supabase CLI dry run then listed exactly `210000` and the separately
reviewed `220000` reasoning-replacement migration. Both applied successfully;
the follow-up dry run reported the remote database up to date. The applied
`210000` file SHA-256 was
`9c853a74859f35a7ee0f334cec52897fca671f3bd57873c579c339df8ffa98b2`.

The service rehydrated the unchanged proposal and all original cloud evidence
before appending adjustment `3825c2f1-37b9-57d1-853e-326a4a9dab47` once.
An immediate replay returned `appended=false`. All four original rows again
compared equal. Effective accounting is 411,200 micro-USD; original committed
cost remains 417,780 micro-USD, held cost remains zero for this run, the original
12-credit debit is unchanged, and `billing_discrepancy` remains recorded.
No new spending headroom, provider request or wallet mutation was produced.

Durable proof:

- Proposal artifact `d2520e97-5c9d-5a0d-af88-9fc7051ede39`, SHA-256
  `6c2d980e758546201ec753e65744d601321794db836c12bc1537703f40aa9c04`.
- Hosted rollback audit `e84da552-1c27-5465-865b-f334123885ca`, SHA-256
  `b288b5378f56994a8459455e2dc3c00b67d610f568ad40ca82ef3ce46e7a7f99`.
- Applied correction audit `09046bd9-a608-5ba8-aaac-272f20d2fd41`, SHA-256
  `c9caab48079d981cd9738d304998691dc9883174a7167e98820feda6907beb3d`.

Local audit copies are `20260906-cost-adjustment-rollback.json`,
`20260906-cost-adjustment-apply.json` and
`20260906-accounting-replacement-production-migrations.json` in the central
project logs. The rollback and application audits were reread and rehashed from
Storage; these local copies are not required for recovery.
