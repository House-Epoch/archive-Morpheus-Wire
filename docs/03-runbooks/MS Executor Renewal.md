---
tags: [type/runbook, area/media, project/morpheus-wire]
updated: 2026-09-05
---
# MS executor evidence and renewal

The production registry is a server-owned release of provider access, exact
request profiles, prices and transport evidence. Owner budget approval cannot
create that evidence. See [[MS Paid Media and Output]] and [[MS Video Renderer Profiles]].

## Installed release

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

Renewal is currently a manual service-role operation. There is **no committed
one-command renewal/publish CLI and no automatic scheduler**. The initial
installer was an operator script; that temporary file is not a production
dependency. Use these committed APIs for a repeatable reviewed publication:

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

The September 5 canary worker claims were released after evidence publication.
The reasoning run is closed with zero holds. The media run remains in
`billing_discrepancy`, with $0.772 committed and $1.2336 of unresolved Seedance
holds; its pipeline job is parked as `error` / `needs_input`. Its usage remains
unsettled pending those invoices. Three older unknown reasoning submissions
have a further $7.794912 held and no supported GET identity. No renewal action
may release those holds, invent an ID, repeat their POST or claim human media
acceptance.
