---
tags: [type/proposal, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# Multivideo audiovisual audit

This is an operator-only integration under review, separate from the installed
`gemini31_av_24fps_v1` single-video audit. Its original disabled request
prototype remains disabled. The distinct paid request, control and SQL grant
below require an explicit new selection; they have no automatic acceptance
authority or quality registry entry. Existing single-video requests and their
recovery remain unchanged. No multi-video paid canary or production installation
has been performed by this change.

The prospective `gemini31_av_24fps_three_sources_v1` sends the current full MP4
first, its exact accepted predecessor second when present, and one exact
owner-rejected take of the current target last when present. It permits at most
three videos and ten remaining original stills. The original director archive
has a finite 32-image bound; every image remains archived at its original size.
Each source retains the existing 100 MB, 15,064 ms, sole-motion/sole-audio,
zero-origin 24 CFR decoder contract. The combined duration must be at most
45,000 ms. Three maximum-length sources therefore do not fit; no source is
trimmed to make it fit. Full motion must cover the complete source interval,
and unsupported audio tails, corrupt streams or variable frame timing fail
preparation before any reservation.

The [Replicate model documentation](https://replicate.com/google/gemini-3.1-pro)
allows ten images of up to 7 MB and ten videos of up to 45 minutes each.
The authenticated schema archived in
[the primary evidence record](ms-full-av-primary-evidence.json) permits
`video_fps` from 0.1 to 60; this profile explicitly requests 24. The wrapper
exposes no exact per-video spatial sampling guarantee. Supplying whole files
at 24 fps is evidence of the submitted inputs, not proof that the provider
attended to every frame, decoded identical pixels, or heard the audio correctly.

## Exact representation and archives

`pipeline.production.av_multivideo.inspect_multivideo_source` reads owned
Supabase rows and hash-verified Storage originals. It checks the current
candidate, exact complete renderer attempt, wallet settlement and clean media
contract; joins the predecessor by the current candidate's accepted take ID;
and requires the exact owner-rejected target review. It performs no writes,
reservation or RPC. Production FFmpeg preparation runs only inside the
recognized claimed cloud worker. The operator CLI remains metadata-only.

`project_archive` preserves the original director task/instruction, direction,
candidate, current historical observation/sample evidence, board provenance,
complete named renderer projection, compiled request bytes, every original
image/sample PNG, every full source MP4, and the source authority rows. Only
declared binary image URI fields in the prompt projection become hash-bound
references; canonical story text is never shortened. The raw original compiled
request stays separately byte-for-byte available. The entire prospective
request must fit four MB or preparation refuses it without truncation.

Every original attachment receives exactly one provider representation:

- Original still, retaining its full-resolution bytes and provider image index.
- Verified sample binding to a full source video, retaining its original image
  index, PNG reference/SHA, requested timestamp, actual rational source PTS,
  frame index, motion stream/time base, dimensions and decoded RGB pixel SHA.

The pixel proof reproduces the historical first decoded frame at or after the
requested time, then independently selects the actual frame number. Both must
match the archived PNG pixels. For example, a 4,800 ms request in 24 CFR selects
frame 116 at 29/6 seconds; this does not relabel it as a 4,800 ms source frame.
PNG encoding can differ while decoded pixels match; transparency and higher
bit-depth samples are refused rather than silently flattened or quantized.

An independently selected, required, annotated or compiled-renderer input
cannot silently become only a video sample. Compiled image indices continue
to resolve against the entire original attachment list; the partition records
their separate provider image indices. Any extra source, ambiguous source
scope, missing byte, mismatched PNG, or more than ten remaining stills refuses
preparation. Historical `audio_inspected:false` evidence is never rewritten.

Before spending, all originals, authority rows, proof, selection and
control must be copied into the isolated audit project's immutable cloud
archive, checked byte-for-byte and indexed by original provenance. A fresh
worker restores only those copies. `ms.multivideo_av_cloud_archive/v1` includes
the original current paid attempt, wallet and clean-contract rows, diagnostic
and raw terminal receipt. First control attachment checks the actual source
rows and original/copy indices. Each predecessor video must match its actual
accepted record's exact artifact and clip ID, and that record must be the
predecessor named in the current candidate's hash-verified original JSON.
The same candidate must bind the selected current video, target and exact
director input, direction and compiled request. A rejected video must match the
original candidate JSON whose SHA is pinned by the actual owner-review row,
including its target, revision and both artifact pointers. The original JSON
bytes are retained in the projection and in the complete copied archive; a
valid authority row placed beside an unrelated video is insufficient.
Once that exact archive hash is attached,
reservation checks the registered copies without depending on current source
project availability. A new submission reproduces full pixels, actual PTS and
complete PCM; known paid GET/terminal recovery does not re-run mutable source
preparation or require fresh provider configuration for cloud-only settlement.

`ms.operator_multivideo_av_selection/v1` extends the original selection with
the exact ordered `request_profile_ids` pair and an explicit nullable
`rejected_review_id`. It records the entire original image list, not only the
remaining provider stills. The queue retains `operator_av_audit`, with operation
format `ms.operator_multivideo_av_dispatch/v1` and capability
`operator_multivideo_av_audit/v1`. The immutable dispatch selects the fixed
paid slots; a legacy, v1-only, null-origin or local worker cannot claim them.

The real worker archives, creates the finite budget, attaches
`ms.operator_multivideo_av_control/v1` and attributed usage, and calls the dedicated reserve,
begin and settle RPCs in migration `20260907050000`. A developer can inspect or
explicitly dispatch/resume the exact cloud artifact with `scripts/ms_av_operator.py`;
there is no local execution mode. Both selection and source approval expire
after at most 24 hours for new submissions. Existing paid identities remain
recoverable after expiry. Operator dispatch still requires a reviewed deployed
worker revision; this document does not authorize a provider call.

## Accounting and reports

The proposed Gemini ceiling remains $5.80, plus the current-only Whisper
companion's $0.20. Gemini explicitly requests 4,096 output tokens but reserves
the full researched 1,048,576 input and 65,536 billed output/reasoning maximum:
$5.373952 at the worst $4/$18 per million tier, plus $0.426048 authorized
additional-cost headroom. The model's [published pricing](https://replicate.com/google/gemini-3.1-pro)
uses $2/$12 per million through 200,000 input tokens and $4/$18 above it.
No per-frame token estimate or canary at a smaller context replaces this bound.
Provider-reported actual inclusive token quantities select the exact tariff
tier; missing or contradictory billing evidence retains the hold. The pure
prototype cost inspector never settles a wallet or writes usage.

The cloud operation retains the installed guarantees: a real owned usage/job
binding, exclusive live cloud fence, one POST, durable provider ID before
polling, immutable raw terminal receipt before parsing, exact ID-only GET
recovery, no retry of unknown submissions, Stop without fabricated usages,
and exactly once wallet completion after all required slot outcomes are known.
The provider's [deadline documentation](https://replicate.com/docs/topics/predictions/lifecycle)
and the existing Whisper hardware/timing proof remain authoritative; a timeout
is not evidence of zero cost. Missing or contradictory quantities remain held.
The shared Stop sweep derives this pair from immutable dispatch, records only
proven unsubmitted cancellations, and preserves every unknown or submitted
identity. A missing provider report yields a partial/canceled audit; an entirely
canceled pair records zero credits without fabricating provider usage.

Advisory findings must name video index, role, source SHA and a bounded local
time interval. Cross-video continuity cites both intervals; current dialogue
cannot borrow words from a predecessor or rejected take. The independent blind
Whisper input remains the current video's complete PCM only. Speaker labels
are perceived voices, not verified identities. Native screenshots cannot
establish direct hearing. Malformed or non-finite reports retain a warning
instead of usable findings; no report automatically accepts a clip.

Validation is offline: real FFmpeg pixel/PTS and full decode tests, exact
lineage/partition negatives, original-byte reconstruction after discarded
scratch, finite request/tariff and source-local report tests, actual PostgreSQL
function composition, and intercepted worker/Storage/HTTP recovery with two
real-shaped usage rows before a single wallet settlement. These are not
hosted recovery, paid provider, visual-fidelity, or semantic-audio proof.
