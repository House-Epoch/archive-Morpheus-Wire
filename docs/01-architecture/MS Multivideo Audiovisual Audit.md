---
tags: [type/proposal, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# Multivideo audiovisual audit

This is a disabled prototype, separate from the installed
`gemini31_av_24fps_v1` single-video audit. It has no provider submit method,
worker operation, SQL authorization, registry entry, or acceptance authority.
Existing single-video requests and their recovery remain unchanged. The next
reviewed integration must install a distinct worker/control and financial
authorization revision before a real canary can run.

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
reservation or RPC. FFmpeg runs only as a pure preparation step; a future
production invocation must run on the recognized cloud worker.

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

Before future spending, all originals, authority rows, proof, selection and
control must be copied into the isolated audit project's immutable cloud
archive, checked byte-for-byte and indexed by original provenance. A fresh
worker must restore only those copies. The prototype's returned in-memory
archive is explicitly unpublished and is not resumable production authority.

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

Future dispatch must retain the installed guarantees: a real owned usage/job
binding, exclusive live cloud fence, one POST, durable provider ID before
polling, immutable raw terminal receipt before parsing, exact ID-only GET
recovery, no retry of unknown submissions, Stop without fabricated usages,
and exactly once wallet completion after all required slot outcomes are known.
The provider's [deadline documentation](https://replicate.com/docs/topics/predictions/lifecycle)
and the existing Whisper hardware/timing proof remain authoritative; a timeout
is not evidence of zero cost. None of that new-profile integration is installed
by the prototype.

Advisory findings must name video index, role, source SHA and a bounded local
time interval. Cross-video continuity cites both intervals; current dialogue
cannot borrow words from a predecessor or rejected take. The independent blind
Whisper input remains the current video's complete PCM only. Speaker labels
are perceived voices, not verified identities. Native screenshots cannot
establish direct hearing. Malformed or non-finite reports retain a warning
instead of usable findings; no report automatically accepts a clip.

Validation is offline: real FFmpeg pixel/PTS and full decode tests, exact
lineage/partition negatives, original-byte reconstruction after discarded
scratch, finite request/tariff and source-local report tests. These are not
hosted recovery, paid provider, visual-fidelity, or semantic-audio proof.
