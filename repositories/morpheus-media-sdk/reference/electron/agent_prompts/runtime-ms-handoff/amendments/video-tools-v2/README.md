# Video tool selection, visual storyboards, and implementation review

Research and source review: 2026-09-05. Status: implementation specification, not an installed runtime or a successful media evaluation.

This amendment extends the earlier handoff. The required frame and video feedback loops remain unchanged. The new video prompt release is `ms.video-tools/2.0.0`; it replaces the video-only output/assembly path when implemented. The original `ms.directors/1.0.0` frame release remains intact. Do not mix the two video emit contracts. Full replacement video leaves and a self-contained output schema accompany this document in `amendments/video-tools-v2/` in the handoff ZIP.

## 1. What the repositories actually do

The freshly checked main branches are still Morpheus `52048324a38297bbb9a029e30a7e99e5f23837fc` and Story Atom `32b33f65e5167cab3c58b4fc9c4b25bb9379a417`. The changes are in draft PRs: Morpheus #675 at `1999e9f4f40ca4cb07a9d49b46c4400df8927a42`, Story Atom #101 at `ff7eb98206c8b4e3dbe826b30cac376db2019794`. Findings below are pinned to those revisions, not a claim about later edits or production deployment.

| Area | Verified source finding | Consequence |
|---|---|---|
| Frame execution | The existing package executor remains outside the PR's changed files. It uses authored prompts and reuse bindings. | Sequential rendering is still not the required integrated visual feedback loop. |
| Multimodal image director | `pipeline/directing/media.py` now hydrates exact cloud images, validates their bytes, attaches them, and pairs prior accepted images with observations. | Real progress beyond the earlier text-only assembler. The caller must still produce valid context. |
| Frame acceptance | `pipeline/production/board.py` provides cloud-backed acceptance and ordered state transactions. | Acceptance records are useful infrastructure; this module is not a visual contact-sheet renderer or an observer. |
| Paid director | `pipeline/directing/paid.py` adds durable budgeted image-director dispatch and response recovery. | A callable service exists; the PR explicitly says it is not wired into the live worker/Studio frame loop. |
| Video director | The new media/decision boundaries use `PreparedImageDirector`, `FrameIntent`, and still observations. | They do not establish a video-specific preparation, observation, acceptance, or dependent clip loop. |
| Provider routing | `video_model_for_media_style()` chooses Seedance for listed animation styles and xAI otherwise. | It cannot choose per-shot on available resources, required controls, actual subjects, or observed route reliability. |
| Seedance transport | `seedance_video_payload()` uses `image`; dispatch passes `reference_uris[0]`. | Other prepared image references are not carried in that Seedance payload. No reference-video/editing suite is exposed here. |
| Prompt completeness | `_seedance_video_prompt()` clips UTF-8 bytes to the local 2,000 limit. | The tail can lose identity, event, speech, or board interpretation instructions; byte length and character length differ. |
| Retry behavior | Existing Seedance handler retries transient failures and can retry a generated-audio copyright rejection with `generate_audio=False`. | Every submission needs a separately authorized recorded attempt. Audio changes must agree with the authored finishing plan. |
| Live proof | PR reports intercepted-provider cloud tests; the real director canary did not pass. | No successful complete adaptive image or video generation sequence is demonstrated by these reports. |

Primary code and evidence: [Morpheus PR #675](https://github.com/houseepoch/morpheuse-wire/pull/675), [Story Atom PR #101](https://github.com/houseepoch/story-atom/pull/101), [image media preparation](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/pipeline/directing/media.py), [acceptance service](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/pipeline/production/board.py), [paid director](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/pipeline/directing/paid.py), [model routing](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/pipeline/handlers/models.py), [video handler](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/pipeline/handlers/video_clip.py), [canary report](https://github.com/houseepoch/morpheuse-wire/blob/1999e9f4f40ca4cb07a9d49b46c4400df8927a42/docs/05-reports/MS%20Live%20Director%20Canary.md).

## 2. Provider facts and verification limits

The verified Replicate identifier is `bytedance/seedance-2.5`, which also appears in your code. A model named `seedance-2.5-lite` was not verified. Do not silently alias it to Seedance 1 Lite, Seedream 5 Lite, or Seedance 2.0 Fast. The user's preference is recorded as a preference for the verified Seedance route, pending any different exact model URL.

| Provider operation | Documented capability | Implementation consequence |
|---|---|---|
| xAI image-to-video | Animate an opening image; 1.5 supports 1080p. | Use a clean single-frame composition when the opening must match. |
| xAI reference-to-video | Up to 7 images; does not lock the first frame; up to 15 seconds and 720p on 1.5. | Suitable candidate for semantic references and a storyboard interpreted as guidance. Do not promise native ordered panel timing. |
| xAI editing | MP4 input at most 8.7 seconds; preserves input duration/aspect, output capped at 720p. | A distinct operation, not a generation request with arbitrary output duration. |
| xAI extension | MP4 input 2–15 seconds; extension 2–10 seconds; result includes source plus continuation; output capped at 720p. | Track source, newly generated interval, returned interval, and delivered interval separately. |
| Seedance 2.5 | First/last-frame generation; multimodal references; editing and extension described through video references. 4–30 second generation; optional automatic duration. | Expose separate validated operation profiles instead of a universal single-image payload. |

xAI sources: [image-to-video](https://docs.x.ai/developers/model-capabilities/video/image-to-video), [reference-to-video](https://docs.x.ai/developers/model-capabilities/video/reference-to-video), [editing](https://docs.x.ai/developers/model-capabilities/video/editing), [extension](https://docs.x.ai/developers/model-capabilities/video/extension). Seedance source: [Replicate model documentation](https://replicate.com/bytedance/seedance-2.5).

Seedance documents up to 30 image, 10 video, and 10 audio references; uses `[Image1]`, `[Video1]`, `[Audio1]` prompt references. Its indexed input schema says video references have a combined 30-second cap and the prompt has a 2,000-character limit. Reference images cannot combine with first/last-frame inputs; the last-frame field requires a first frame and excludes reference images/videos/audios. [Replicate schema](https://replicate.com/bytedance/seedance-2.5/api/schema)

The schema page's full interactive field payload was not readable through the available public fetch, although specific indexed field descriptions were retrievable. Consequently, exact remaining enum values, upload-size limits, allowed combinations, resolution choices, pricing and rejection rules must be captured from the authenticated model schema before an adapter profile becomes enabled. The README is capability evidence, not proof that every combination is accepted. No live provider calls were made for this review.

xAI generation modes are mutually exclusive: the opening `image` and `reference_images` cannot be mixed. Generated output URLs are temporary and must be persisted promptly. [xAI generation API guide](https://docs.x.ai/developers/model-capabilities/video/generation)

The user's reported rejection of realistic people and copyright-like material is an operational observation, not a verified universal rule for every Seedance version. Record actual rejection codes by model version, mode, media and date. Prefer Seedance for eligible original animation and suitable people-free environment/product/establishing shots, including those within live-action projects. Do not guarantee acceptance for anime. Do not disguise rejected content or move instructions into image pixels to evade moderation. Route to another independently eligible service only when the task, provider policy and authorized fallback budget permit it.

## 3. Give the director a real tool inventory

Separate the reasoning model from the video renderer. The LLM chooses a registered renderer profile; it never invents endpoints or calls a provider directly. Do not make it infer tools from model names in prose.

Replace the video input's one-option-per-operation restriction with unique `route_id` entries under `EXECUTION.operation_options`. Multiple providers can implement the same operation. Each entry carries the following explicit fields; unknowns are recorded as unknown and required unknowns make the option ineligible:

| Field | Required meaning |
|---|---|
| `route_id`, `request_profile_id` | Immutable runtime-assigned IDs for the exact provider/model/version, operation, settings and adapter version. |
| `capability` | Existing ProviderCapability object; keep its IDs, timestamp and evidence. |
| `enabled`, `eligibility`, `exclusion_reasons` | Actual account access, integration state, permission and per-shot availability. |
| `input_slots` | Actual API field, media type, semantic role, minimum/maximum count, size/dimensions/duration, and allowed combinations. |
| `output_contract` | Resolution/aspect/FPS options and whether output is a new clip, edited source, source-plus-extension, or continuation only. |
| `timing_profile` | Supplied generation-duration interpretation, returned timeline, source segment, dialogue offset and delivery mapping. Never let the LLM invent these transforms. |
| `prompt_contract` | Length unit and cap, image/video/audio alias syntax, and whether annotated boards have passed this route's evaluation. |
| `audio_plan` | Native/off/preserve/replace behavior and approved voice/audio bindings or finishing dependency. |
| `budget_assessment` | Current affordability, authorized attempt, tariff revision, cost ceiling including inputs, and allowed fallback behavior. |
| `evidence` | Official schema snapshot plus separate transport-canary and media-quality evidence. Documentation is not a passed canary. |
| `preference` | User preference and measured shot-class suitability, with explanation; no automatic override of eligibility. |

Profiles are finite immutable options, not a new arbitrary parameter-writing language. Where several resolutions/audio settings are legitimate choices, expose separate profiles. The selected profile is bound into the request digest and revalidated against budget and branch revision before submission. Validate input slots against the complete direction reference list: no dropped references, reordering, guessed cropping, audio changes or model substitution.

For this release the project remains image-grounded: every clip has selected accepted frames, even if a video-edit/extension request only transports a source video. Text-only generation may exist in the provider catalog but is not an eligible production route under this contract. Adding text-only production requires a separate explicit authored-intent change; it is not a reason to fabricate a frame.

## 4. Make visual instructions first-class

Keep three distinct artifacts:

1. **Clean stills:** actual accepted images, usable as opening/closing anchors.
2. **Analysis board and full roll call:** tagged, searchable director context with frame IDs, scene/chronology mapping, entity/state IDs and annotations. This is not an opening image.
3. **Provider guidance board:** a purpose-built selection of clip events, optionally with minimal labels when the specific route permits and has validated them. It is supplied as semantic reference material, not asserted to be the literal opening frame.

The full project roll call belongs in director context. Send the video provider only the relevant identities/events. Labels outside the image content can identify canonical entity, display name and state. The prompt must explicitly map a name to its pictured subject; a name alone carries no visual identity. Never invent a public-person identity or assume a fictional name is known to the model.

The board manifest must record immutable board artifact/hash, branch and board revision, purpose, annotation mode, reading order, and each cell's ID, accepted source artifact/hash, frame ID, `chr_` IDs, entity/state IDs and normalized bounding box. Cell time hints are guidance unless the route offers verified temporal anchors. Build board pixels deterministically from these exact accepted sources and save them to cloud storage. The actual director attachment set must contain the board, with full-resolution sources when small cells lose relevant detail. A URL in JSON is not a visual attachment.

Use one clean image for a simple hold, single action or exact opener. Use a selected board or separate event references when several moments materially guide the clip. Keep camera, blocking, palette, materials and animation grammar consistent across cells. Do not force a montage or camera change just because the board has multiple panels. For precise cuts, generate separately under an authored shot plan and assemble deterministically.

### Exact provider-facing instruction pattern

The following is an authored pattern, not a claim that any model guarantees compliance. Bind its placeholders through the selected route's real input aliases and board manifest:

> The supplied storyboard is a visual production brief for one film clip. Its cells depict successive moments in the same story, read in the supplied order. Generate a new full-frame moving scene that realizes these events. The layout, borders, labels and captions are reference instructions, not objects or graphics in the film. Do not display or pan across the sheet, preserve a split screen, animate the page, or reproduce its text. Use the pictured people, wardrobe, props and setting as visual identity and continuity evidence. Interpolate motivated action between the events rather than morphing one panel into another. Follow the specified camera and performance progression, and end in the requested state.

Example bound creative passage:

> In the reference board, the woman wearing the indigo coat is Mira (`cast_mira`, state `state_raincoat`); the small brass object is her key (`prop_key`). Cell A shows her noticing the key on the sill. Cell B shows her right hand closing around it. Cell C shows her looking toward the unlit doorway, still holding it. Create one continuous medium shot. Begin with her attention on the sill, let recognition precede the hand movement, then let her gaze lead the final turn. Preserve the room geography and the approved cool window light against muted amber interiors. In this 2D scene, use deliberate key poses, restrained in-betweens, stable line weight and consistent cel-shadow shapes. No dialogue. The cell labels and cast names are production metadata and must not appear in the output.

These example IDs are fictional; production copies only supplied IDs. Entity count is optional: an empty room, landscape or prop can be the entire shot. For a clean single opening image, omit board instructions entirely and describe only the temporal action, continuity, camera and sound behavior relevant to that clip.

## 5. Preserve the two feedback loops

**Images:** pinned authored slot → director with current accepted board and actual references → validated frame decision → budgeted single image submission → cloud persistence → observation → acceptance transaction → rebuild cloud board → next dependent frame. The first frame also receives direction, using available references and story context without an invented predecessor.

**Videos:** pinned clip intent and eligible profiles → director with selected accepted frames/board, actual previous accepted video or explicitly limited evidence, and exit-state observation → route/profile and direction validation → one budgeted submission → durable receipt and result → temporal/audio observation → clip acceptance and delivered-range update → next dependent clip. Edit and extend are explicit operations. An extension that returns its source must not duplicate that source on the timeline. An end-frame sample cannot certify the whole previous performance or spoken line.

Acceptance is not a demand for a user click after every image. The run's approved acceptance policy determines automation and review gates; every dependent progression still needs a durable acceptance decision. Rejected or unknown results never become the predecessor.

For xAI extension, a profile distinguishes newly requested extension duration from total returned duration and supplied dialogue offsets. The legacy VideoDirection timeline semantics remain intact in this amendment; disable any profile that cannot map them mechanically. Long source windows, trimming and chunking need explicit derived cloud artifacts and delivered-range accounting, not hidden handler edits.

## 6. Coordinated implementation tasks and proof

1. **Shared contracts owner:** register VideoToolDecision wrapper schema and keep the existing inner VideoDirection/ClipIntent definitions unchanged. Validate copied IDs, route/profile identity, exact selection, locks, board-cell provenance and reference roles. Generate emit documentation from the canonical schema. No routing instructions hidden in free-text fields.
2. **Morpheus capability owner:** snapshot the exact provider input schemas and create separate xAI generation/reference/edit/extend and Seedance opening/anchors/reference/edit/extend profiles. Verify combinations, alias indexing, retrieval and duration semantics. Document unknowns instead of enabling guessed behavior.
3. **Context/boards owner:** produce the complete tagged catalog, approved look, clip-local boards and full-size references; build video-specific multimodal input. Pair observations with exact source artifacts. Expose deterministic cloud board preparation as a read/derive tool or precompute eligible boards; never require a paid generation merely to obtain a board.
4. **Directors/compiler owner:** install the full v2 video leaves as one registered release. Pass all eligible profiles in one decision call. Compile native aliases and required story/dialogue/look/visual guidance without truncation. If the prompt does not fit, return a precise validation diagnostic for an authorized bounded rewrite; never drop the tail. Preserve versioned prepared requests.
5. **Worker owner:** wire image and video services into actual generation dispatch and acceptance, including restart recovery, leases, independent attempt reservations and the next-context rebuild. Remove unaccounted provider retries; an authorized silent-audio fallback is a distinct recorded request and must preserve the approved final audio plan.
6. **Studio/evaluation owner:** show selected route, its reason, actual input board/refs, accepted predecessor, generated result and budget. Prove three consecutive frames and two consecutive clips from the UI with requests and artifacts. Do not report a service probe as UI integration.

Required tests include two eligible providers for the same operation, single-image/no-cast success, anime preference, people-free shot inside live-action project, known ineligible route exclusion, unavailable preferred route, board sent through opening-image rejection, stale/incorrect board cell rejection, image alias mapping, Seedance first/last-plus-reference incompatibility, xAI mixed-mode rejection, prompt overflow without truncation, rejection without hidden resubmission, edit duration constraints, extension source duplication prevention, previous-clip evidence limits, and fresh-instance recovery.

A paid canary must inspect the actual resulting video for unwanted board layout/text, omitted or reordered events, identity/prop drift, camera/grade consistency, animation artifacts and audio correctness. Compare single-image versus board guidance only within an authorized evaluation budget; no default duplicate generation in production. Route quality evidence is versioned and separate from transport success. This review made no paid calls, ran no localhost session, and changed no repository branches or PRs.


## Validation performed for this amendment

All 14 illustrative output-schema and route/board boundary checks passed. The handoff fixture/link checker also passed. These checks do not validate the full runtime, every provider parameter, actual board interpretation, or generated media quality.
