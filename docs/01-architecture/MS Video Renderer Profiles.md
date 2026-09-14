---
tags: [type/contract, area/media, project/morpheus-wire]
updated: 2026-09-14
---
# MS Video Renderer Profiles

`pipeline/directing/video_routes.py` exposes twelve finite renderer profiles for
`ms.video-tools/2.0.0`. The director selects registered IDs; the compiler never
accepts arbitrary endpoints or provider settings. The catalog defaults every
option to ineligible until the execution service supplies durable account,
authorization, tariff, capability and transport-canary evidence. Documentation
does not count as a successful paid canary or media-quality evaluation.

| Profile | Shape | Current compiler status |
| --- | --- | --- |
| `xai_i2v_480p_native_v2` | Grok 1.5, one clean `image`, 480p, native audio; inherit input aspect | Implemented; runtime evidence required |
| `xai_r2v_480p_native_v2` | Grok 1.5, ordered `reference_images`, 480p, 16:9, native audio | Implemented; runtime evidence required |
| `xai_i2v_1080p_native_v3` | Grok 1.5, one clean opening image, inherited source aspect, native audio | Implemented with source-bound geometry, 24 fps and full-stream decode requirements; **not default-eligible** — requires `explicit_resolution_authorized` (product lock 2026-09-14: default clip output is 480p) |
| `xai_r2v_720p_native_v3` | Grok 1.5, ordered `reference_images`, 720p, 16:9, native audio | Implemented with fixed 1280×720 geometry; **not default-eligible** — requires `explicit_resolution_authorized` (default is `xai_r2v_480p_native_v2`) |
| `xai_edit_inherit_v2` | `/videos/edits`, Grok video, source `video`; inherit source format | Disabled: source audio and finishing contract unverified |
| `xai_extend_inherit_v2` | `/videos/extensions`, Grok video, source `video` | Disabled: exact source limits, audio and legacy dialogue mapping unverified |
| `seedance_i2v_v2` | Historical Seedance 2.5 opening input with fixed 16:9 | Retired for new submissions: current first-frame schema requires adaptive; immutable paid requests still restore for GET recovery |
| `seedance_i2v_adaptive_480p_v3` | One original wide opening image, adaptive aspect, 480p, native audio | Candidate only; explicit source-bound raster, full decode, 24 fps, track timing and named billing metric checks; absent from active registry |
| `seedance_anchors_v2` | `input.image` then `input.last_frame_image`, 480p, adaptive aspect, native audio | Implemented; exact schema and runtime evidence required |
| `seedance_references_v2` | Up to 30 ordered `input.reference_images`, 480p, 16:9, native audio | Implemented for image references; exact schema and runtime evidence required |
| `seedance_edit_v2` | Source-video editing through reference videos | Disabled: source audio, editing and delivered-timeline contract unverified |
| `seedance_extend_v2` | Source-video extension through reference videos | Disabled: source audio, extension and delivered-timeline contract unverified |

## Default production resolution (480p)

As of 2026-09-14, automatic_clear / default clip generation selects **480p**
profiles for every live provider (xAI and Replicate/Seedance). Catalogued
higher-resolution profiles (`xai_i2v_1080p_native_v3`, `xai_r2v_720p_native_v3`)
remain recoverable and compile when an executor entry sets
`explicit_resolution_authorized: true`, but they are ineligible for ordinary
route selection. Upscale remains a later pipeline, not the generation default.

Primary sources checked on 2026-09-05:

- [xAI image-to-video](https://docs.x.ai/developers/model-capabilities/video/image-to-video): native `image: {url}` on `/videos/generations`; opening image conditioning.
- [xAI reference-to-video](https://docs.x.ai/developers/model-capabilities/video/reference-to-video): native `reference_images: [{url}]`, at most seven images; no first-frame lock or native ordered panel timing. Maximum 15 seconds, 720p.
- [xAI generation](https://docs.x.ai/developers/model-capabilities/video/generation): 1–15 seconds; overriding opening-image aspect stretches the input, so the opening profile omits aspect. Native audio is the default. A silent option requires its own approved profile.
- [Grok video 1.5 pricing](https://docs.x.ai/developers/models/grok-imagine-video-1.5): $0.08 per output second at 480p, $0.14 at 720p, $0.25 at 1080p, plus $0.01 per input image. Image-to-video supports 1080p; reference-to-video is capped at 720p.
- [xAI editing](https://docs.x.ai/developers/model-capabilities/video/editing) and [REST endpoints](https://docs.x.ai/developers/rest-api-reference/inference/videos): edits use `/videos/edits`; source duration and aspect are inherited, resolution capped at 720p.
- [xAI extension](https://docs.x.ai/developers/model-capabilities/video/extension): request duration describes new material; returned video contains source plus continuation. The inner direction's target duration must retain generation-duration semantics. Delivery must begin after the source and dialogue offsets require an explicit mechanical transform.
- [Seedance schema](https://replicate.com/bytedance/seedance-2.5/api/schema): the native browser rendered the full current schema after static and authenticated API retrieval had returned HTTP 403. The captured schema SHA-256 is `fb6db78b297b61a8871f10117b687b418271d43bee3b59b4b6756522a399f4db`. First-frame/last-frame inputs exclude reference media; a last frame requires a first frame. Reference images have a 30-image limit and documented `[Image1]`, `[Image2]` aliases. The full model also describes up to ten reference videos and ten reference audios, with 30-second aggregate limits; those modalities do not belong to the installed image-reference profile.
- [Seedance HTTP API](https://replicate.com/bytedance/seedance-2.5/api): the official named-model endpoint accepts `POST /v1/models/bytedance/seedance-2.5/predictions` with an `input` object and plain image URI strings. The basic profiles use fixed whole-second durations 4–30, 480p, MP4, synchronized audio and no watermark. The schema's intelligent `duration=-1` and editing semantics are excluded. First/last-frame mode requires `aspect_ratio=adaptive`.
- [Seedance pricing and README](https://replicate.com/bytedance/seedance-2.5): the rendered page lists non-video-input pricing of $0.1028 per output second at 480p and $0.2312 at 720p; video-input pricing is $0.4304 and $0.9676 respectively. These observed public rates are research, not an installed account tariff or authorization including fees and taxes. Current finite profiles use only the non-video-input 480p shape.

The compiler preserves the complete ordered direction reference list and its
verified cloud artifact hashes. The exact profile, payload, full branch revision,
visual mode, references, selected frame IDs and timing are bound into the request
digest and mechanically reconstructed at dispatch. It rejects unsupported roles,
extra inputs, overlong prompts, implicit duration clamping, source-video inputs
on generation routes, hidden trimming, annotation boards and changed digests.
xAI opening images inherit their original aspect; this path does not resize or
crop any provider input. Seedance profiles specify their exact aspect settings.
Data-URI bytes must hash to the selected artifact's SHA-256 before reservation
or dispatch. Exact source image order is preserved.
The conservative local xAI prompt ceiling is 4096 Unicode characters. Seedance
retains the handoff's conservative 2000-character ceiling: the newly rendered
schema has no `maxLength`, which does not prove that larger prompts are accepted.
The prompt must fit whole; no tail is removed or moved into image pixels.
New prepared inputs can pin [[MS Named Renderer Projection]]: explicit
source-owned subject/state labels in the prompt, complete canonical bindings
in the immutable request, and exact historical prompt restoration.

The 2026-09-06 adaptive Seedance candidate preserves the original PNG/JPEG
opening bytes. Its local requirement is a wide source (ratio 1.7–1.85) producing
864×480, 24 fps, one audio stream, complete decode, motion from the requested
duration through +42 ms, and full container/audio through +64 ms. These are
explicit operator acceptance limits, not a claimed provider raster or padding
guarantee. Upstream [Seedance 2.5 documentation](https://docs.byteplus.com/en/docs/Byteplus_LAS/video_gen_enhanced)
states that adaptive mode chooses the closest aspect to the first image, but
does not establish an exact 2.5 raster table. The candidate remains ineligible
until its actual output and billing are audited.

Replicate's current public `billingConfig` explicitly prices
`video_output_duration_seconds`, selected by `non_video_in` and `480p`.
The candidate binds that policy and the configuration SHA
`4d0df17803a6ba52ab467569b6c63ace20282c7baf1e7aa119ec8dac5e19d869`.
Its reservation conservatively prices the full media upper bound, while actual
settlement uses the exact receipt metric after independent motion decode.
AAC/container padding is preserved in the delivery interval and never silently
substituted for the provider's billed seconds. Missing metrics, mismatched tiers
or missing decoded motion retain a reconciliation hold. This is a provider
tariff calculation, not an invoice claim. Historical settled rows are unchanged;
the separate [[MS Seedance Provider Cost Correction]] proposes an append-only
correction for the earlier neutral canary.

The authorized adaptive canary later returned 856×478 with a shorter audio
track and correctly failed these provisional v3 limits. Exact paid evidence,
cleanup and a separate area-based contract proposal are recorded in
[[MS Seedance Adaptive Canary]]. No Seedance profile was enabled.

Seedance's documented official endpoint names a mutable provider model. A later
authenticated model GET on 2026-09-05 succeeded and identified current schema
version `ca38262bae0952bf80a7f10eda58af860a0eae7d48957a099e32632792b8f116`;
the complete response is retained in central logs
`20260905-live-canary-read-evidence.json`. This read is account/schema evidence,
not a generation request or immutable named-endpoint guarantee. The local profile binds the
captured schema hash. Executor and operation evidence must match that installed
hash, alongside current account access, capability, tariff, transport canary and
expiry checks. A known schema change invalidates the older evidence. The raw
prediction retains any provider `version` and metrics supplied in the response.
No canary, account eligibility, larger prompt limit or generated quality was
inferred from the public documentation.

The separate real-wallet quality canaries requested four seconds and settled
actual xAI invoices of $1.01 for 1080p opening conditioning and $0.58 for two
720p references. Both returned 4042 ms at 24 fps with audio. The opening source
was 1376×768 and the returned raster was **1920×1088**, not an exact 1920×1080
claim; the reference output was exactly 1280×720. Cloud rereads and fresh-scratch
full FFmpeg decoding verified both complete motion and audio streams. Decoding
audio does not establish correct dialogue or artistic quality.

New quality requests pin a separate local output geometry policy into their
digest. The opening policy scales the exact source dimensions to a nominal
1080-pixel short edge and permits an explicitly operator-approved 16-pixel
error per axis, with nominal 1080 or 16-aligned raster dimensions. This bounds
the observed padding; it is not a provider-wide rounding promise. The reference
policy requires exactly 1280×720. Both require 24/1 FPS, an audio stream and
full-stream decoding. Wrong geometry, FPS, absent audio or corrupt packets
produce durable contract warnings while retaining bought bytes and settling
only observed costs. A warning cannot be accepted as a clean take.

The original quality canary requests preceded the stricter geometry guard.
Their paid envelopes and verdicts remain immutable and recovery-only; no
replacement request was submitted. `scripts/ms_quality_canary_audit.py` creates
a separate prospective contract and audit against those exact bought bytes,
proving the provider payload is unchanged. Existing 480p request and sample
manifests retain their original shape. See [[MS Executor Renewal]] for registry
status and exact cloud evidence. A two-reference canary establishes transport
for two inputs; it does not establish fidelity for seven references.

The xAI reference-to-video page is internally inconsistent about special image
aliases: its examples number images from `<IMAGE_1>`, while its reference-audio
prose starts at `<IMAGE_0>`. Neither convention has been verified by an account
canary here. The compiler uses explicit input ordering and provider input paths;
it does not invent a magic alias mapping or change reference order to match an
example. This ambiguity must be tested before enabling alias-dependent prompts.

`VideoClipInput.selected_profile_request` enters the explicit path before legacy
style routing. `authorized_request_digest` is bound by the execution service
after its durable budget begin-submission transaction. The mandatory
`on_provider_receipt(request_id, receipt)` callback stores the submitted receipt
before polling and the completed response before download. `recover_request_id`
uses GET only. A POST timeout requires reconciliation and never authorizes a
second POST. Download and usage-annotation failures retain the paid provider URL
and receipt as `delivered_with_warnings`. Unknown submitted jobs remain
`provider_pending`; upstream callers must recover their recorded IDs.
If completed receipt persistence itself fails, the adapter retains its URL and
raw response as `receipt_pending` and pauses before download or usage annotation.
The claimed runtime uses the shared paid lifecycle described in
[[MS Paid Media and Output]], including strict transports, cloud artifacts and
the existing per-item wallet.
`VideoTransportSuite` selects xAI or Replicate from the immutable paid attempt's
provider. Replicate recovery GETs the saved prediction; it does not consult a
new mutable director choice. Its asynchronous selected-handler path returns a
pending receipt and continues that same ID. Provider compute time is never
treated as billed output duration: Seedance's fee-inclusive duration tariff uses
independently decoded output duration, while xAI also checks its reported video
duration. Missing fee or invoice evidence still retains the hold.

The older caller path remains available for compatibility and retains its older
style-based behavior. It does not inherit the stronger v2 contract merely by
existing beside this adapter. Tests intercept transport; they demonstrate
compilation and dispatch boundaries, not live generation quality or cloud
recovery. End-to-end deployment and paid evaluation remain separate gates.
