---
tags: [type/runbook, project/morpheus-wire, media, observation]
updated: 2026-09-06
---

# MS Full Audiovisual Audit

This is a finite operator observation service, isolated from automatic production
acceptance. Implementation and offline tests do not establish provider quality,
audible dialogue correctness, or successful public wallet billing. No paid call
was made while preparing this change. The source for its first live audit must
be an exact generated Brass Key clip selected by the operator.

## Approved pair and cost limits

| Profile | Complete input | Provider request | Maximum reservation |
| --- | --- | --- | --- |
| `gemini31_av_24fps_v1` | Original MP4 with its original audio, complete authored context, up to ten original image references | Replicate `google/gemini-3.1-pro`, video FPS24, explicit output4096, high thinking | $5.80 |
| `whisper_diarization_120s_v1` | Complete sole audio stream decoded to PCM, without trimming, resampling, remixing or gain changes | Replicate pinned `thomasmol/whisper-diarization`, no expected-script prompt, no forced speaker count, `Cancel-After: 120s` | $0.20 |

The dedicated public production budget permits exactly two agent attempts, zero
image/video attempts, zero repair/replan calls, and at most $6 total. Each profile
has a single immutable authorization slot. Canceling a proven unsubmitted attempt
does not permit a new attempt for that profile under the same run.

Gemini's request asks for4096 output tokens, but its reservation prices the full
65,536 billed output ceiling and1,048,576 input tokens. At the long-context rate,
that is $5.373952 plus $0.426048 finite additional allowance. Successful receipt
metrics use the actual200,000-token tier boundary: $2/$12 per million input/output
tokens at or below that boundary, $4/$18 above it. Named provider output metrics
are the billed output quantity; separate reasoning tokens are not fabricated.

The pinned Whisper version runs on one L40S at $0.000975 per processing second.
The120-second creation-to-deadline limit is conservative for its billed processing
time: processing is a subset of that elapsed interval. The base maximum is
$0.117, with $0.083 finite additional allowance. Replicate documents that canceled
predictions are charged for processing before cancellation, and aborted predictions
never started processing. This service conservatively retains non-successful
attempt holds for reconciliation; it does not infer a zero charge from no output.
A receipt reporting more than120 processing seconds contradicts the approved
bound and cannot settle automatically.

These are observed quantities at the authorized rate card, not provider invoices.
`estimated_cost_usd` and `rate_card_estimate_usd` retain that basis; provider invoice
and tick fields remain null. Additional allowances are authorization ceilings,
not claims of observed fees. The operator must reconcile any independently billed
fee against the same aggregate approval. No automatic headroom or replacement
call is created by this adapter.

The exact authenticated schema/version metadata and published billing evidence
are in [the frozen primary evidence](../01-architecture/ms-full-av-primary-evidence.json),
canonical JSON SHA256 `dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8`.
The finite code checks current model version/schema with a read-only API request
before a first POST. Changed or unavailable metadata leaves the request unsubmitted.

## Operator integration

1. Use an owned isolated project, a real public production budget, a real
   `morpheuswire_pipeline_jobs` claim and its matching running usage job. The
   budget's actual user/project/job binding is checked again in SQL at submission.
   Do not use a synthetic wallet or isolated SQL test schema for paid evidence.
2. Copy or select the exact cloud source, context and every required image,
   retaining original owned references and hash-verified copy provenance. Do not
   substitute screenshots, thumbnails, composites, shortened context, or three
   temporal samples. Inputs exceeding the finite limits stop before reservation.
3. Call `prepare_av_inputs` with `CloudArtifacts`, the project/owner, exact source
   reference, context reference and ordered image references. It verifies every
   motion/audio packet, records all source frame timestamps and frame durations,
   and requires the final motion endpoint to cover the container duration within
   one millisecond of timestamp rounding. A short picture track accompanied by
   longer audio is rejected before reservation. Complete derived PCM and evidence
   are persisted to Supabase; scratch is removed before return.
4. Persist the exact primary evidence JSON and an `ms.operator_av_approval/v1`
   manifest in the same project. The approval includes source reference,
   `[gemini31_av_24fps_v1, whisper_diarization_120s_v1]`, maximum6000000 micro-USD,
   evidence hash/reference, revision stamp, owner/project/run, a concrete reason,
   `operator_authorized:true`, `automatic_acceptance:false`, and explicit recorded/
   expiry timestamps at most24 hours apart. Both profiles share this exact approval.
   The source flag records a separately obtained operator authorization; it is
   never produced by a reasoning model.
5. For each distinct profile/attempt, call `PaidAVObservation.reserve` with the
   input evidence reference, approval reference and actual usage-job ID. The
   immutable request includes all original24-hour signed object URLs, source,
   complete context, exact payload, tariff, schema and request hashes. URLs are
   never renewed under an existing paid identity.
6. Call `execute` with the exact attempt and live job fence. It performs one
   asynchronous POST or one GET of a known prediction ID. A valid returned ID is
   persisted before model/output checks. A subsequent invocation reads only a
   cloud terminal receipt when one is already saved. Poll the same attempt while
   maintaining the real job heartbeat; do not create another attempt on timeout.
7. Only finish the operator job through the existing real postpaid usage/wallet
   completion path after both attempts have known settled costs. A
   `quality_report_ready` result establishes stored advisory output and attributed
   rate-card usage; it does not by itself prove wallet settlement. Audit that
   settlement separately. Unknown transport/metrics remain held and need explicit
   reconciliation, not job success with fabricated zero usage.
8. Discard local scratch, construct a fresh service, and invoke the same IDs.
   Verify exact cloud request, raw response, report and single usage row without
   another POST or wallet debit. Archive actual receipt/model/version, metrics,
   timestamps and measured source/PCM hashes before claiming live audit evidence.

An approval or URL expiring blocks only a new POST. Retrieval and settlement of
a known paid ID remain available with the immutable request even if the authoring
inputs disappeared. Replicate's API prediction inputs/outputs/logs normally expire
after one hour, so terminal bytes must be archived promptly in Supabase.

## What the report can establish

The current source contract accepts a complete, valid MP4 up to15,064ms with one
motion stream, one mono/stereo audio stream, and an actual constant24fps timeline
starting at zero. All original bytes remain in Storage. Audio conversion records
its original timeline origin, sample rate/count and16-bit quantization. Diarization
times are relative to that complete derived PCM; the exact source-origin mapping
is explicit. Nothing silently shifts, shortens or normalizes a transcript.

Gemini receives the full video and audio with24fps requested. That is stronger
input evidence than sparse screenshots, but it cannot prove internal attention
to every frame. Speaker labels are anonymous voice clusters; a proposed match to
a named character remains a hypothesis. Offscreen speech, overlap, mouth timing,
mispronunciation and ambiguous audible words need visible uncertainty. Expected
dialogue is comparison context and never proof that it was spoken.

The output is an advisory `ms.operator_av_report/v1`, never an accepted
`ArtifactObservation`. No acceptance RPC or Studio approval control is connected.
Existing sample evidence, including `audio_inspected:false`, remains unchanged.
Native browser screenshots do not establish direct hearing.

## Validation and release status

The focused Python suite has34 passing checks, including real FFmpeg full-stream
decoding/corruption, full PCM extraction, intercepted HTTP receipts and cold cloud
artifact replay. Its packaging check uses Docker's pinned Moby ignore matcher
and imports the copied runtime artifact from disposable scratch. It is not a
Docker image build; the Dockerfile independently imports both profiles during an
actual build. No extra runtime dependency was added for this verification.

The additive230000 SQL suite has34 passing tests against the actual migrations
with synthetic rows. Its composition includes the separate221000 reasoning
replacement reservation migration, which must land before running that composed
suite. Existing xAI director function definitions remain byte-identical across
230000. These checks are not a hosted concurrency proof or a paid canary.
The operator service is not connected to automatic production or acceptance.
Migration230000 and the subsequent run-purpose guard233000 were applied to public
production in that order at06:10:47UTC on2026-09-06. Hosted rollback and installed
postchecks confirmed the function/ACL composition and unchanged existing run,
review, attempt, hold and wallet facts. No AV authorization or paid audit was
created. Evidence is in the central logs under
`20260906-av-purpose-{hosted-migration-preflight,production-migrations,production-postcheck}.json`.

## Primary sources

- [Gemini3.1 schema](https://replicate.com/google/gemini-3.1-pro/api/schema),
  [published rates](https://replicate.com/google/gemini-3.1-pro), and
  [Google model limits](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-pro-preview).
- [Video understanding and sampling](https://ai.google.dev/gemini-api/docs/video-understanding).
- [Pinned Whisper diarization model](https://replicate.com/thomasmol/whisper-diarization)
  and [hardware rates](https://replicate.com/pricing).
- [Prediction deadlines](https://replicate.com/docs/reference/http),
  [lifecycle and cancellation charges](https://replicate.com/docs/topics/predictions/lifecycle),
  [billing](https://replicate.com/docs/topics/billing), and
  [one-hour API data retention](https://replicate.com/docs/topics/predictions/data-retention).
