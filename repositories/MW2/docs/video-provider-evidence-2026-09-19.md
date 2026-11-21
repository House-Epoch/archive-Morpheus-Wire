# Video provider evidence — 2026-09-19

This records documentation, read-only account probes, and isolated contract tests. It does not claim a paid video generation or a passing creative-output validation.

> **Superseded for the synthetic route on 2026-09-20.** The owner chose `bytedance/seedance-2.0-fast` on Replicate (DECISIONS.md, D-SEEDANCE amendment). Probe, live rejection (3 s, E006) and the first generated clip are recorded in `verification/reviews/seedance-2-0-fast-probe.json`, `verification/reviews/seedance-live-*-20260920.json`, `CAPABILITY-EVIDENCE.md` and `BUILD-NOTES.md`. The xAI section below still stands.

## Requested identities and inputs

- Requested synthetic route: **Seedance 2.5 Lite through Replicate**. The configured account's `GET /v1/models/bytedance/seedance-2.5-lite` returned **404**. The neighboring `seedance-2.5` model returned **200**, version `ca38262bae0952bf80a7f10eda58af860a0eae7d48957a099e32632792b8f116`. This rules out the tested Lite slug at the time of the probe; it does not prove the variant is absent everywhere. The neighboring model is not substituted. [Replicate model page](https://replicate.com/bytedance/seedance-2.5)
- Requested person-visible live-action route: **grok-imagine-video-1.5**. A read-only configured-account `GET /v1/models` returned **200** and included this exact ID. Official reference-to-video documentation supports up to seven images, at most fifteen seconds, and at most 720p. That mode explicitly cannot be combined with video editing. [xAI reference-to-video](https://docs.x.ai/developers/model-capabilities/video/reference-to-video)
- The extension documentation describes one predecessor video and a prompt, with a full extended output. It does not establish the required simultaneous predecessor video, next animatic, and complete identity reference inputs for the requested exact model. [xAI extension](https://docs.x.ai/developers/model-capabilities/video/extension)
- The adapter preserves the exact 1.5 model and exposes reference-only previews as a separate acknowledged plan mode. Those outputs are never marked animatic-conditioned, continuation-conditioned, or eligible for continuation.

## Implemented preparation

`video_plans` pins the full master artifact/hash/revision, current storyboard/style revisions, complete source revision set, timed expected appearances, Event identities, canonical Dialogue revisions, prompt components and exact flattened prompt. Preparation creates real clean MP4 derivatives on the 24,000-tick timeline with a durable local worker. Unknown coverage, missing references, spoken cues crossing segment boundaries, unsupported exact models, and unsupported combined inputs remain explicit issues. No reference or late entrance is silently dropped to meet a provider limit.

Sequential dispatch remains blocked by the provider input contract. A saved segment or successful local preparation is not generated production video.

## Separate reference-only preview adapter

The optional mode requires an explicit acknowledgement that it omits animatic and predecessor conditioning, a distinct preview plan, and an approved USD allowance. The worker journals dispatch before one POST, polls only a known task ID, retains received provider evidence, downloads the original native-audio MP4 into private storage, decodes it, and checks duration and audio presence. Missing usage remains unknown. `cost_in_usd_ticks / 1e10` records actual provider-reported request cost, separately from invoice reconciliation. [xAI cost tracking](https://docs.x.ai/developers/advanced-api-usage/cost-tracking)

Dialogue correctness, performance, exact cue timing, and absence of music remain semantic-review requirements. Structural video validation does not assert those qualities.

## Validation performed

- Six isolated contract tests: complete segmentation, late-entry coverage, deterministic routing with unknowns, exact capability gates, literal attributed dialogue/prompt order, and explicit coverage-review requirements.
- Three isolated adapter tests: exact model and modality constraints, actual USD-tick conversion, unsafe output-host rejection.
- Three isolated HTTP/PostgreSQL tests: idempotent plan/local-job creation, owner and revision fencing, changed-source invalidation. No live fixture records or provider responses were created.
- Full additive migration chain through `20260919201109_video_segment_plans.sql` applied in embedded PostgreSQL with RLS enabled for every application table.

Native-browser preparation/output checks and paid provider probes are performed separately by the main build task and must be reported with their actual outcomes.
