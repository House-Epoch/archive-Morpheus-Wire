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

The recognized queue operation is `operator_av_audit`. The operator CLI
`python -m scripts.ms_av_operator` defaults to read-only inspection and requires
explicit `--project-id`, `--user-id`, and `--artifact-id`. The artifact is an owned
immutable selection, or an existing audit control for read-only recovery status.
`--dispatch --worker-revision DEPLOYED_REVISION` explicitly enqueues the selected
pair. There is no CLI provider execution or FFmpeg preparation. The Railway worker
performs those steps in disposable scratch, using the existing project fence and
two-second heartbeat. Local execution of the worker entrypoint is refused.

Dispatch reads the original candidate, complete director context and ordered
references, settled media attempt, clean media-contract proof and original wallet
settlement. It then atomically creates an isolated owned audit project and queue
row, bound to the exact selection hash. Repeating that selection returns the same
dispatch and never resets the queue. Another selection cannot reuse the audit run
or project identity. No provider budget is reserved by the developer-side command.

For a parked error with both original attempts already submitted, pass the owned
audit control to `--resume --resume-request-id EXACT_UUID --reason REASON`. Reuse
that UUID if the dispatch response is uncertain. This atomic operation records the
reason and prior result, and requeues the same job only when each attempt has a
known provider ID or stored terminal response. It refuses active claims, extra
attempts, unsubmitted slots without Stop proof, and unidentified POST holds. Replaying a
resume cannot reset a live job. Completed responses and wallet finalization can
recover entirely from Storage without a provider credential; a known ID awaiting
GET still needs that account's credential. Neither action replaces attempts or
returns unknown charges to the budget.

Stop permanently removes first-POST authority for that audit. The generic queue
cancel records an immutable stop marker immediately. Once the current fence is
inactive, the capable worker's bounded sweep records each exact slot, cancels
only reservations with no submission/receipt facts, and requeues the same job for
recovery. A missing slot has explicit `never_reserved` evidence; it does not get
a fabricated attempt or provider usage. A generic Retry cannot restore POST
authority. Explicit resume of a stopped job may retrieve known paid IDs, with
the canceled slots remaining canceled.

Normal completion requires both real reports and both real usage rows. After
Stop, wallet completion may use only the real known-cost rows if every other
slot has durable never-submitted cancellation proof. Such an output is labeled
`partial`, or `canceled` with zero provider spend if neither call began. It never
claims a completed two-provider inspection. Unknown/submitting requests keep
their holds and cannot qualify as canceled or zero cost. The existing atomic
incremental wallet charge remains keyed to the original usage job, including a
crash after its debit. Explicit known-result resume archives the prior queue
claim count before resetting that transport counter; paid attempt counts and
cost history remain unchanged.

The selection is `ms.operator_av_selection/v1`, with these required fields:
`source_project_id`, `user_id`, `source_run_id`, `clip_id`, `media_attempt_id`,
`source_reference`, `candidate_reference`, `director_input_reference`,
`direction_reference`, `compiled_request_reference`, complete ordered
`image_references`, distinct `audit_project_id` and `audit_run_id`, `reason`,
`recorded_at`, `expires_at`, `maximum_micro_usd:6000000`,
`operator_authorized:true`, and `automatic_acceptance:false`. References are
four-field immutable cloud references. The source must be an actual clean produced
clip explicitly selected by the operator; a pending review is not human acceptance.
The helper neither invents a selection nor turns a document's flag into permission.

The complete context uses `ms.operator_av_semantic_context/v1`. Its compiled
request view replaces only the original binary image URI fields in the renderer
payload and ordered references with exact hash-bound visual-input indices. All
prompt text, catalog records, authored sources, reference roles, profile, geometry
and timing remain exact. The original compiled JSON bytes are copied separately
to immutable Storage; the context records the original/copy references and exact
replacement paths. This projection is an audit view, never a renderer request.
Raw compiled input has an explicit32MB worker resource bound; the existing4MB
complete paid-request limit still fails closed before a reservation. No text or
image is truncated to fit either bound.

A read-only cloud check measured the existing two-image720p canary request at
694,185bytes and its projected view at6,156bytes. An offline actual compiled3
fixture with the full source catalog and a valid synthetic1376×768PNG measured
8,505,899bytes before projection and39,119bytes afterward, with exact semantic
equality. These are size/copy checks, not new provider quality evidence.
Authenticated metadata on2026-09-06 still explicitly limits Replicate's Gemini
wrapper to ten images of at most7MB each; its schema/version matches the frozen
evidence. Google's direct API has a different image-count contract. This adapter
does not borrow that limit or omit references when a source clip needs eleven.

Queue safety requires migration `20260907010000_ms_av_worker.sql` **before** the
new worker build starts. It adds a capability-aware claim function preserving the
existing claim, lease and revision-rescue rules. Old callers use the unchanged
three-argument API, which passes no capabilities and cannot claim AV jobs even
with a null origin. Updated workers advertise `operator_av_audit/v1` and handle
the operation before ordinary authoring hydration and generic usage creation.
No custom-origin race or local sidecar is used. Rollback workers leave AV jobs
queued; they do not reinterpret them as an authoring stage.

The claimed worker copies full source media and each original context artifact
byte-for-byte, retaining original-to-copy hashes. It prepares full PCM and stores
an immutable control reference under its live fence before either paid attempt.
Stable attempt and usage IDs derive from the audit run. Recovery starts from the
stored control and copied inputs, so changing or removing the original authoring
inputs cannot cause a new POST. Known provider IDs use GET; unknown outcomes remain
held. Polling is bounded; unresolved accounting stops with an operator diagnostic.

Wallet completion independently rereads both exact authorization, attempt, usage,
raw receipt and report records. Named receipt metrics must reproduce the two
settled costs, and their sum must match the run with no unknown hold. Only then
does the existing idempotent postpaid wallet function debit the exact usage job.
The worker verifies the ledger and stores its completion before releasing the
queue claim. Reports with parsing/semantic warnings retain their warnings and
never become acceptance authority.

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
The recognized-worker addition passes 247 affected Python tests and 35 actual
PostgreSQL-engine tests. These cover legacy-claim exclusion,
idempotent dispatch, exact fence recovery, source copying, missing usage,
contradictory costs, an unknown POST, a crash after wallet debit, exact Stop
cancellation proofs, partial wallet replay, and full semantic-context copying. These are
synthetic PostgreSQL-engine and intercepted transport tests, not live deployment,
provider quality, hosted contention or actual wallet proof. The worker migration
is proposed and has not been applied by this change.
After rebasing onto main `5967d236`, 367 affected Python integration tests and
the same 35 PostgreSQL-engine tests pass. On 2026-09-06 at 09:13UTC, the exact worker
migration also passed seven hosted public-schema checks inside a 1.219-second
transaction that was rolled back. Installed claim logic, cancellation and wallet
signatures/grants were verified; new tables/functions disappeared and the original
definitions/grants were restored. No business row or migration ledger was written.
This is a DDL/ACL compatibility check, not hosted claim execution or contention
proof. Central evidence: `20260906-av-worker-hosted-rollback.json`.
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
