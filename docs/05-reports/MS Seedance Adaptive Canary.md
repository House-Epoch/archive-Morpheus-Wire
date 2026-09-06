---
tags: [type/report, area/media, project/morpheus-wire]
updated: 2026-09-06
---
# MS Seedance Adaptive Canary

One real-wallet, four-second adaptive opening canary delivered valid media and
settled **$0.411200 / 12 credits**. It failed its provisional geometry and audio
duration requirements and remains ineligible. No second POST was issued, no
active executor registry changed, and no story take was accepted.

The isolated implementation is `1fee03d4` on
`codex/seedance-adaptive-proof-20260906`. The frozen installed-SDK MS suite passed
372 tests in 146.35 seconds; 84 focused tests and Ruff also passed. These tests
establish software behavior; the cloud records below establish the paid result.

## Exact request and result

The owner authorized a separate canary capped at $0.75. The original primary
location plate was selected from the current owned asset index and production
ledger, then viewed at full size in the native browser: an empty harbor interior
with a counter, windows and lamps, with no visible people. Its original
1376×768 PNG bytes were copied to the canary project without modification.

| Identity | Value |
| --- | --- |
| Owner | `9835f239-5a5d-4797-a1b2-b3f8915e6e44` |
| Canary project | `ms-canary-6a0e127b0e9a4b67` |
| Run | `6a0e127b-0e9a-4b67-b849-cbd412e88b9a` |
| Attempt | `5c693f1e-906f-5e56-a9e2-e15003fbb028` |
| Provider prediction | `0pxjswrm55rmt0d0ekv9jp9rv8` |
| Source asset | `6b6ccf71-ae71-48af-92c6-d44109b9fdfd` |
| Source SHA-256 | `a8c1aa61c976629346e77dc4277b515ac0b1eb9ea1a577d7495510497e7ade52` |
| Output artifact | `8560a3a6-c6b7-5584-a0ed-bef421fd0961` |
| Output SHA-256 | `bbfe62bc20fee7484174267abc5cba1cb5ce378158b5a88bf2ca4fc933128611` |
| Immutable response | `184d11ef-24c0-5327-990d-c9caae09dc66` |
| Original warning diagnostic | `f1b19232-d35c-58c3-bcf1-b9e57649590a` |
| Settled wallet item | `85c654d6-176b-4fec-9547-707ddcae5b5b` |

The `seedance_i2v_adaptive_480p_v3` request uses the exact original opening image,
`aspect_ratio=adaptive`, fixed duration 4 seconds, provider resolution label
`480p`, MP4 and native audio. The response was 856×478 at 24 fps with 97 motion
frames. Motion/container duration was 4042 ms and audio duration was 3968 ms.
Every motion and audio packet decoded successfully. Storage bytes were read
again into fresh disposable scratch and fully decoded a second time.

The three durable warnings record a short edge below the candidate's literal
480-pixel requirement, a raster different from its provisional 864×480, and an
audio duration below 4000 ms. Audio duration alone establishes neither missing
dialogue nor correct dialogue. This fixture had room ambience and no speech;
it is not an audiovisual story-quality acceptance.

The response's named `metrics.video_output_duration_seconds` was 4.
Replicate's [public model billing configuration](https://replicate.com/bytedance/seedance-2.5)
selects that exact metric for `non_video_in` / `480p`, at $0.1028 per unit.
The current configuration hash was verified immediately before the single POST.
The conservative reservation was $0.417780 against 4064 ms of possible delivered
media. Actual settlement used the provider's four-second metric, independently
checked against decoded motion, and released the unused reservation. It is a
tariff-derived provider cost, not an invoice claim. The original earlier
$0.006580 discrepancy is unchanged; see [[MS Seedance Provider Cost Correction]].

## Durable audits and cleanup

All references below belong to the canary project and resolve through the
normal owned `CloudArtifacts` API. Local files under central logs are evidence
copies; they are not recovery authority.

| Record | Artifact ID | SHA-256 |
| --- | --- | --- |
| Complete exact audit | `f23140d3-249b-5eab-a474-63397d87b3c7` | `14f8c8818d4f6817b5226c5a4ad24cdcb15d6e5d07e21ae7639100a7d0b2e872` |
| Cleanup | `ffad5a95-52a3-5e4f-aafe-b6e596067111` | `d403120d3244c2d0614de1b3cc6e009a5009b09945430e5587025a151f8074b4` |
| Prospective contract proposal | `779cded4-be5f-5dde-9ee3-c9dac8346972` | `a4e94ec5f00cb60e9173eba893a103cb1a6a4c843b4027175d652410a2d2f074` |

The finite operator job and usage job completed; the production run closed and
its budget paused with $0.411200 committed and zero held. Its completed status
means the authorized transport test finished, not that the failed profile passed.
No running helper or new provider request remains. This provider-work allocation
now totals $12.289190 including $9.028512 of earlier unresolved holds. That total
does not include the separate story workflow's budget. The separately reviewed
−$0.006580 historical correction was subsequently appended; effective accounting
is $12.282610, while the original $12.289190 remains the conservative spending
allocation used for future authorization. No headroom was restored. See
[[MS Seedance Provider Cost Correction]] for the exact applied audit.

## Proposed separate profile, not enabled

The two neutral outputs suggest an area-based interpretation of nominal `480p`:
the square source produced 640×640, and the 1376×768 source produced 856×478.
Both fit a target pixel area of 409600 with each ideal source-aspect dimension
rounded down to an even integer:

`width = 2 × floor(sqrt(409600 × source_width/source_height) / 2)`

`height = 2 × floor(sqrt(409600 × source_height/source_width) / 2)`

This is an inference from two purchased outputs, not a documented Seedance 2.5
raster guarantee. [Upstream documentation](https://docs.byteplus.com/en/docs/Byteplus_LAS/video_gen_enhanced)
states that adaptive generation chooses the closest aspect to the first image.
Its current 2.5 material does not provide an exact output raster table. A
Seedance 1.0 table must not be represented as a 2.5 guarantee.

A proposed distinct `seedance_i2v_adaptive_area_480p_v4` would bind original
source dimensions/hash, this finite geometry requirement, 24 fps, complete
stream decode, full delivered duration up to requested +64 ms and motion up to
requested +42 ms. Audio end offsets would be recorded separately and require
an explicit review/finishing policy. The two observed offsets are −74 ms and
+22 ms relative to motion; they do not establish audible content completeness.

The proposal is an immutable evidence artifact only. A future approval must
define the audio review policy and validate a distinct prospective profile
against the same bought adaptive bytes. The earlier square request used the
retired fixed-aspect payload, so it cannot attest adaptive square transport.
The v3 paid request, failed verdict and diagnostic must never be overwritten or
retrospectively declared clean. See [[MS Video Renderer Profiles]].
