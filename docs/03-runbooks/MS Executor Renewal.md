---
tags: [type/runbook, area/media, project/morpheus-wire]
updated: 2026-09-13
---
# MS executor evidence and renewal

The production registry is a server-owned release of provider access, exact
request profiles, prices and transport evidence. Owner budget approval cannot
create that evidence. See [[MS Paid Media and Output]] and [[MS Video Renderer Profiles]].

## Installed release

Both production services now select
`ms-executor-20260913-jpeg-xai-context32-v1`, SHA
`e3eae375a7cac38608fa0a118d886f61eb2e506fbe24be6c38686cf6c6487159`.
It expires **2026-09-20 06:17:02.192803 UTC**. It retains the seven verified
transport proofs, JPEG and four xAI video profiles described below, with the
already reviewed 32-image Director context limit. Fresh authenticated metadata
and the official price/protocol comparison showed no relevant change.

In cloud project `ms-canary-876b5859f3404157`, configuration artifact
`4ff0ed27-21f7-5d43-a6a7-0c1cae8d58ad` has the registry SHA above; renewal review
`7c622e0c-fd0f-5a9b-b7af-051343675751` has SHA
`d9444679b07ff7e306e4cf831ca44fa0aa4589de6d66e05677f90f2dd6d5082b`.
Renewal reread all paid attempts, input/output manifests, usage and settled
ledger entries. It made no provider generation requests or wallet mutations.

## Historical base release

`MORPHEUSWIRE_MS_EXECUTOR_REVISION=ms-executor-20260905-jpeg-xai-v1` selects
the active Supabase row with SHA-256
`d369a9e5ef891862446add2355ada2fda613b2c166e6951c3aba7b022e2e40c8`.
It expires **2026-09-13 02:51:22 UTC** (September 12, 19:51:22 Phoenix).
Seven days bounds stale account/schema/tariff evidence without a daily outage.
Expiry blocks new requests; recovery of an already recorded provider ID remains
available without renewing its spending permission.

| Enabled capability | Exact installed identity | Evidence |
| --- | --- | --- |
| Image generation and image edits | `replicate_nano_banana_2_lite_16x9_jpeg_v3` | Two actual JPEG canaries, independently decoded output count, $0.034 each at the explicitly authorized API unit tariff |
| Opening-image video | `xai_i2v_480p_native_v2` | Actual provider receipt and $0.33 invoice |
| Ordered image-reference video | `xai_r2v_480p_native_v2` | Actual provider receipt and $0.34 invoice |
| Complete-context director reasoning | `grok-4.6`, streaming Responses | Actual complete request, validated SDK direction and $0.069698 invoice |

The original PNG request returned JPEG and remains a paid contract warning;
it is not an eligible profile. The three basic Seedance requests returned no
video and have no successful transport attestation. Seedance and every
unverified edit/extension profile remain absent from this release. The xAI
canaries measured 4042 ms for 4000 ms requests; the explicit finite policy
allows at most 42 ms extra and preserves the entire measured output. This
observed tolerance is not a provider guarantee for arbitrary formats or FPS.

The configuration and attestation are immutable Storage artifacts in project
`ms-canary-876b5859f3404157`, owned by the real test account
`9835f239-5a5d-4797-a1b2-b3f8915e6e44`:

- Configuration: `71c57226-12ed-5087-896d-1bc0211e63bc`, with the registry SHA above.
- Attestation: `e0eafb06-2c3a-5fa6-8769-a5ceb4d5dc8c`, SHA
  `67f79e7919ff71c68c9f465f29b91eb3d53fd11bc830d840843fa3a5e4f72043`.

Read them with `CloudArtifacts(..., namespace='production').read`, using the
project and owner above. Each attestation proof points to the exact request,
receipt, canary report, real usage row and wallet settlement. The reasoning
proof belongs to its separate project/run. These cloud records, not local log
files or canary scratch, are the renewal authority. They prove transport and
accounting, not accepted story quality or a finished film.

## Historical quality release

`ms-executor-20260905-jpeg-xai-quality-v2` was installed and has now expired.
Its immutable evidence supplies the additional quality profiles retained in
the renewed release. Do not select this expired revision for new requests.

- Registry SHA: `1467054f3c99f4d7b05c1e0d0b636fc17f6dfd0c088c2f6339817ed75f73e5cf`.
- Expiry: **2026-09-13 03:38:39.333600 UTC**, with the same seven-day renewal rules.
- Cloud project: `ms-canary-2f2515ea52fc48f0`; owner is the same test account above.
- Configuration: `0b6d29d4-df38-5a38-9820-be388c1d10df`, SHA equals the registry SHA.
- Attestation: `1fb0a18a-adb7-5ff6-8b8a-ad6bd7be77e8`, SHA `992fe451558970c61fd2a72296c22d2cca41136587aee801fd473cebb9c0d378`.
- 1080p audit: `74dda092-25d5-50ed-9fcc-bfbf5e22e850`, SHA `9b020c1233cb378b76f270dc9488b3d33019b76f4522a6ba3bb0eccc094fe247`.
- 720p audit: `e7d92f6c-01f1-5f0c-b97c-90e61651d8f5`, SHA `58a643904b5aa306b914e9e941c6b2c363c82635dc62735af11d97c0176ceb03`.

The release retains JPEG, Grok 4.6 and both 480p profiles, and adds
`xai_i2v_1080p_native_v3` and `xai_r2v_720p_native_v3`. Seedance remains excluded.
The two four-second requests cost **$1.59 total** from actual xAI invoice ticks
and 46 settled wallet credits, with zero remaining holds in their separate
$3 run. Fresh-cloud full motion/audio decode measured 1920×1088 and 1280×720,
both at 24/1 FPS and 4042 ms. These results are transport evidence, not human
acceptance or dialogue/fidelity approval.

The paid canaries preceded the final geometry guard. Their original request
bytes and immutable diagnostic rows are preserved. Each audit above binds a
separate prospective request with the unchanged provider payload to those
same bought outputs, invoice, wallet and usage. New submissions require the
source-bound geometry/full-decode contract; geometryless historical requests
remain recoverable without another POST. The opening raster allowance is an
explicit local operator bound, not a provider-wide rounding guarantee. See
[[MS Video Renderer Profiles]] for exact bounds and the two-reference scope.

To repeat that audit without provider calls or debit, use the committed
cloud-only operator command with the exact original report artifact, for example:

```powershell
python -m scripts.ms_quality_canary_audit --project-id ms-canary-2f2515ea52fc48f0 --user-id 9835f239-5a5d-4797-a1b2-b3f8915e6e44 --report-artifact-id 7ca5b963-04bc-576d-9b0c-4ee7622cedbe
```

The other original report is `7314563d-3843-5644-9ec8-561dea9c12f5`. The command
records a new audit manifest and never rewrites old paid requests or verdicts.

## Review before renewal

Use the committed Python 3.12 environment and read only the labeled
`MORPHEUS_WIRE_IO_PRODUCTION` environment block. Never log credentials. With
that environment loaded, this committed command performs authenticated GETs
only; the report path is disposable review scratch:

```powershell
python -m scripts.ms_provider_evidence --report <absolute-scratch-report.json>
```

1. Read the current exact active registry row and every referenced cloud
   attestation/report. Verify each SHA, provider ID, complete attempt, one
   attributed usage row and settled wallet. Image/video proof must also pass
   `require_clean_media_contract`; a generic owner review cannot waive a
   warning. A missing or changed proof blocks reuse.
2. Compare the fresh account principal, available model IDs, full image
   OpenAPI schema/version, reasoning model limits/prices and installed
   request adapters with the attested evidence. The image schema must still
   equal the installed `SCHEMA_SHA256`. A GET 200 alone is insufficient.
3. Recheck the official account pricing and current request documentation for
   [Replicate image](https://replicate.com/google/nano-banana-2-lite) and
   [xAI](https://docs.x.ai/developers/models). The collector does not expose
   every video/image tariff, tax or protocol change. Record those comparisons
   explicitly, including any additional fee basis. Image cost uses decoded
   count at an authorized tariff; xAI cost uses returned invoice ticks. Do
   not relabel a maximum hold as an invoice or infer an unknown failure cost.
4. Reuse old transport canaries only when the exact payload, account access,
   schema, pricing and transport protocol remain unchanged. Any known change
   disables the affected profile until its adapter and a separately approved
   finite real-wallet canary pass. Neither renewal nor account access grants
   permission for a generation request.
5. Persist the current metadata and a dated operator review as immutable
   `manifest` artifacts through `CloudArtifacts.put`; reread and hash-check
   them before using their references. The review records the old registry
   revision/SHA, exact reused proof references, comparison results, operator
   reason, disabled profiles and the proposed seven-day expiry. Resolve every
   difference before asserting the three verification flags.

## Publish the reviewed revision

Renewal remains an explicit operator decision; there is no automatic scheduler.
The committed command verifies the seven existing transport proofs, collects
fresh metadata, compares the account/schema/model identities, and persists its
review and candidate to Storage before a plain registry insert:

```powershell
python -m scripts.ms_executor_renewal --revision <new-unique-revision> --reviewed-prices '<dated official price and protocol comparison>' --publish
```

Omit `--publish` to create only the immutable review and candidate artifacts.
The price argument is a real operator review, never a substitute for checking
the official sources. Existing revision IDs are refused. After an uncertain
insert, inspect that exact registry revision and cloud candidate before retrying.
The command implements these publication requirements:

1. Build a new `ms.executor_config/v1` from the exact cloud registry value.
   Give it a new unique `revision`, dated `recorded_at`, and bounded
   `expires_at`. Bind the reviewed capability/tariff revisions consistently
   across all entries and retain only proven profiles. Include the new cloud
   metadata and operator-review references in `evidence_references`.
2. Call `pipeline.directing.executor_config.validate_config(candidate)` and
   compute `pipeline.production.board.digest(candidate)`. Persist the
   canonical candidate with `CloudArtifacts.put(..., role='manifest',
   media_type='application/json')`, then reread and compare exact bytes.
3. Insert a **new** row in `morpheuswire_director_executor_configs` with
   `revision`, `config`, that SHA and `active=true`. Use a plain insert with
   the primary-key uniqueness constraint; never an upsert that rewrites an
   existing release. After an uncertain insert, read that same revision:
   identical bytes are a completed replay; any difference requires attention.
4. Set `MORPHEUSWIRE_MS_EXECUTOR_REVISION` to the new revision on both Railway
   services. Reread the registry through `server_config` in the deployed
   environment and run the normal [[Deploy]] readiness and signed-in probe.
   Retain the old record and artifacts for history; do not mutate their expiry.

Changing a registry release does not revise an already approved production
plan. Runtime compares the entire immutable executor configuration and its
capability/tariff revisions. Finish or safely stop active work, recover known
paid IDs, and obtain explicit approval for a new production plan using the
new release. A run with unresolved invoices cannot be closed just to bypass
its holds. If the previous unchanged release is still valid, an operator may
select it again while resolving rollout problems; an expired or known-invalid
release must remain unavailable for new work.

The narrow [[MS Executor Resource Amendment]] is a separate explicit operation
for an idle run before media begins. It may increase only the local director
image-context count through 32, retaining the exact original expiry, protocol,
financial authority and historical paid requests. It cannot renew evidence,
change provider profiles or release unresolved holds.

The September 5 canary worker claims were released after evidence publication.
The reasoning run is closed with zero holds. The media run remains in
`billing_discrepancy`, with $0.772 committed and $1.2336 of unresolved Seedance
holds; its pipeline job is parked as `error` / `needs_input`. Its usage remains
unsettled pending those invoices. Three older unknown reasoning submissions
have a further $7.794912 held and no supported GET identity. No renewal action
may release those holds, invent an ID, repeat their POST or claim human media
acceptance.
