---
tags: [type/contract, project/morpheus-wire, area/observability]
updated: 2026-09-06
---
# MS Worker Outcomes

The director worker emits `worker_director_outcome` after parsing its subprocess
result and checking the corresponding cloud run, review, attempt or acceptance.
Its log fields are a closed vocabulary:

| Field | Meaning |
| --- | --- |
| `run_id` | Validated production UUID, or null for an invalid claim identity |
| `stage` | `prepare`, `frames`, `clips`, or `unknown` |
| `status` | Actual typed runtime result; `fault` for protocol/verification failure |
| `outcome_class` | `complete`, `controlled_pending`, `needs_input`, or `fault` |
| `error_code` | Fixed operational code or an explicitly allowed SQL application code |
| `diagnostic_artifact_id` | Exact owned cloud diagnostic UUID, only after reference verification |
| `database_code` | Explicitly allowed SQLSTATE, otherwise null |
| `location` | Fixed result, runtime, paid-request, paid-recovery, protocol or verification location |

Owner review and an existing provider wait are controlled pending outcomes. A
failed recovery may return runtime `needs_input` while its operational class is
`fault`; this distinction prevents an accounting failure from looking like an
ordinary owner review. These observations do not change job transitions, paid
identities, retry permissions or accounting. A verified subprocess result is
not a claim that the later queue transition or wallet reconciliation finished.

For example, a saved-media attribution failure logs
`status=needs_input`, `outcome_class=fault`,
`error_code=production_media_usage_attribution_required`, and the diagnostic
UUID. An operator can retrieve that exact private artifact with existing owned
cloud access. No new browser endpoint or public artifact access is added.

Private runtime and paid-recovery diagnostics retain exact allowed PostgREST
application codes and SQLSTATEs. Unknown error bodies, messages and identifiers
never become log fields. Existing diagnostics that only record
`SupabaseRequestError` produce `cloud_state_operation_failed`; missing detail is
not invented. Protocol and verification failures publish fixed codes without an
unverified artifact ID.

A settled observer response that fails validation records
`observation_validation_failed`; other reasoning responses use
`paid_response_validation_failed`. A mismatched provider model records
`provider_model_mismatch`. These fixed reasons flow through the existing private
pending diagnostic. Original response/output bytes and settlement remain intact;
classification never approves an invalid output or starts a replacement request.

Operational stdout continues to fingerprint arbitrary subprocess text. In MS
director mode, arbitrary progress-marker labels are also kept private; they
cannot bypass redaction through debug events. The safe structured outcome gives
operators the result without emitting prompts, URLs, provider bodies, fence
tokens, source text or complete diagnostic documents.

Validation on the isolated implementation: 106 focused checks passed, including
the actual child-process pipe, worker stream reader, typed parser, cloud-reference
verifier and structured logger; injected private text remains absent. Cloud
authority is represented by test doubles in these checks. This is not a hosted
worker/deployment verification or a production provider request.

Related: [[Reliability Contract]] · [[Observability]] · [[MS Saved Request Recovery Display]]
