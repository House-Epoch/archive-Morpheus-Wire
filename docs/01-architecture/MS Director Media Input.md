# MS Director Media Input

> [!warning] Frame and video loop superseded
> This note records the earlier accepted-slot frame and clip media contract.
> The current Morpheus Frame Director and selected-moment Video Director
> persist their decisions and generated-media facts in Supabase; see
> [[MS Frame Director Runtime]]. The input-integrity and cloud-artifact
> constraints below remain applicable where those paths are used.

The current frame/video progression does not wait for creative acceptance or
observer approval between paid operations. Each exact Director decision is
persisted before its renderer call; each completed output is a generated-media
fact. Completed token usage is settled before the next paid operation. A
positive current balance permits that next operation even when it is below the
provider's maximum tariff; actual settlement may take the balance below zero,
after which no following paid operation may start. The completed purchase is
still retained and accounted for.

Model routing belongs to the Video Director. It receives project settings and
the selected visual context and should choose Seedance for suitable animation,
3D, or shots without live-action people; it should choose xAI when live-action
people are present or Seedance is otherwise unsuitable. The project-wide style
is context, not a replacement for inspecting the actual shot. There is no
separate runtime people-detection rule; the Director's route selection remains
subject to the existing capability, tariff, access, budget and policy checks.

New frame, clip, observer and owner calls use xAI model id `grok-4.7`. Morpheus Wire writes the painter prompt (`renderer_prompt` for a still, `selection.visual_guidance` for a clip) and assembles the selected reference images. Story Atom still checks story identity, locks and chronology. A stored reservation keeps the model it was paid under.

The opt-in adaptive runtime directs **every logical frame**. Generate, edit and
reuse are decisions made at that frame's turn. For a continuous sequence, the
next frame is directed after the prior take has been persisted, observed and
accepted. The opening frame uses approved references with an explicit absence
of a predecessor. Existing static frame descriptions and selected reuse-image
bindings do not satisfy this requirement.

Studio run/stage approval now reaches `pipeline.directing.runtime` through the
claimed Railway worker. The runtime builds typed context from immutable source,
coverage, catalog, looks, accepted predecessors and observations, then invokes
this boundary before paid direction. [[MS Production Run Approval]] describes
that connection. [[MS Production Workflow Proof]] distinguishes the deployed
native preparation request from the still-unfinished accepted-frame/film proof.

## Implemented input boundary

`pipeline/directing/media.py` prepares and restores the image director's exact
multimodal input without calling a provider. It uses the pinned Story Atom SDK
for ContextManifest, FrameIntent and ArtifactObservation validation, and retains
the supplied director instruction leaves byte-for-byte in their required order.

Provider user content is three labeled text parts, then attachments:

1. `CACHED_STORY_CONTEXT` — graph-reading contract, complete Story Atom graph,
   catalog and project identity. Bound to `story_revision` / `graph_sha256`.
2. `CACHED_SCENE_CONTEXT` — resolved look for the current scene.
3. `LIVE_DIRECTOR_CALL` — `TARGET_SLICE`, intent, continuity, boards, media,
   execution and notes. This is the only part that must change per frame.

The durable `task_json` still contains the full `STORY_SLICE` for compilers and
cloud restore. The provider prefix is what caching sees.

- Load each selected image by immutable Supabase artifact identity, with project
  ownership, hash, MIME, byte and decoded-pixel checks. No local file lookup or
  fallback predecessor is allowed. Limits reject oversized selections instead
  of trimming references; per-object byte limits apply before download.
- Always require every predecessor in the context manifest, in addition to the
  scheduler's explicit required visual IDs. Pair each predecessor with a durable
  observation of that exact image and source frame. Record actual availability
  and provide the actual image as a multimodal input.
- Preserve image order, frame/variant source mappings and allowed reference
  roles. Annotated analysis boards remain distinguishable and cannot become a
  clean predecessor or provider reference by relabeling the input.
- Store the exact instruction, task JSON, image/observation references and
  `input_digest` as an immutable cloud manifest. A fresh process can rebuild
  identical multimodal input using only this cloud identity. It refuses changed
  instructions, hashes or mappings. No data URL is persisted in this manifest.

The paid transport may send those verified full bytes as data URIs or use its
explicit cloud-image URL policy. The latter records the exact original object,
ordered manifest, signed URL and expiry in the private paid-request record;
replay does not renew access or substitute a smaller image. This input boundary
still verifies the original pixels and retains all required references. See
[[MS Paid Director]] for submission checks and the live storage-limit incident
that motivated the URL transport. [[MS Reasoning Cloud Image Transport]] records
the successful full fourteen-image request and its stored-response recovery,
separate from Studio visual approval and accepted-story proof.

`input_digest` identifies the director input, **not** a complete billed provider
request. [[MS Paid Director]] binds model, route, parameters and token limits
into the budget service's `request_digest` and performs its fence/revision check.
Restoring a historical input does not make its board current.

Before reserving a still director call, the worker checks that its exact prepared
image context leaves one image slot for the generated frame in the observer's
authorized limit. Previous accepted frames already count in that context. With
a fourteen-image observer limit, thirteen distinct director images fit; fourteen
stop with an actionable capacity error before paid dispatch. References and the
immutable executor configuration are never trimmed or changed to pass this check.
This count guard does not establish a current story's actual frame selection or
replace the observer's byte, provenance and decoding checks.

Clips validate every required and eligible accepted frame but transport only
deliberate opening, closing or action anchors, at most one Chronicle contact
sheet, and the optional exact previous frame. All accepted panels, observations
and lineage remain in the Chronicle JSON. Prior clip samples remain the only
temporal clip continuity. The automatic-clear path derives the complete runtime
sample plan after rendering for durable evidence and measured duration; it does
not submit those samples to a paid observer. Sample timestamps, historical
evidence, required-frame validation and `audio_inspected:false` are unchanged.

The runtime view uses `TARGET_FRAME.intent` for the canonical FrameIntent.
`CONTINUITY.observations` and `observation_artifacts` are populated from verified
cloud observation records. `MEDIA.artifacts` is populated from the bytes actually
loaded. Other canonical sections remain supplied by the pinned context builder;
this media boundary does not invent or certify their producer/approval state.

The same preflight also accounts for image bytes before a new director or renderer submission. It sums the exact bytes of each unique original attachment and leaves the full configured per-image allowance for one generated still or all three future clip samples. With the current 20,000,000-byte per-image and 100,000,000-byte total limits, original context must use at most 80,000,000 bytes for a still or 40,000,000 bytes for a clip. This is a conservative bound on allowed output bytes, not an image-compression or token estimate. It does not change the 32-image executor allowance, resize sources, alter originals, or reserve money. If that bound does not fit, new spending fails before POST. Already-submitted and completed outputs retain the existing recovery path: their actual saved pixels and exact deduplication determine whether the unchanged observer builder fits.

## Verification and current integration

The initial 39 focused media, artifact, prompt-release and tariff tests passed. Cases cover
missing predecessor/observer, mismatched observation source, stale selection,
wrong project, corrupt bytes, hash drift, excessive bytes/reference count,
annotated-reference misuse, unchanged instruction text and exact recovery.

All five real cloud probe assertions passed after a new Python process restored
the input solely from Supabase: matching input digest, matching complete
multimodal transport digest, exact image bytes, paired observation and full-media
representation. See
[MS Director Media Evidence.json](../05-reports/MS%20Director%20Media%20Evidence.json).
The image and observation are explicitly synthetic evaluation fixtures. No LLM
or image provider was called; this is not cinematic-quality evidence.

The implemented worker flow calls the boundary for each frame, including the
opening frame and reuse. Source-owner preparation produces typed coverage and
intents; approved visual development supplies the catalog and per-scene looks.
Paid direction, image rendering, observation and ordered acceptance use durable
attempts and cloud artifacts. Acceptance must commit before the next dependent
frame is directed; unavailable inputs, uncertain observation or a pending owner
review stop advancement explicitly. [[MS Frame Acceptance]] defines that commit,
and [[MS Paid Media and Output]] defines accepted output projection and export.

The live native run has proved Studio authorization, real worker invocation,
cloud source/catalog hydration and a paid visual-owner request carrying all
fourteen original reference images. It stopped at a provider response-storage
limit before visual approval or frame execution. A successful image-provider
canary, structural context validation or a passing deployment probe does not
prove the complete ordered story loop. Reviewed looks, every accepted frame,
video direction and full clip/audio review remain to be recorded in
[[MS Production Workflow Proof]]. The original synthetic evidence and
[[MS Authoring Refusal Proof]] retain their narrower historical scope.
