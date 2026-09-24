---
aliases: [media layer, handlers, renderer, spend gate]
tags: [type/concept, area/media, project/morpheus-wire]
updated: 2026-09-10
source: pipeline/media/* · pipeline/storyatom/packages/* · pipeline/handlers/* · pipeline/ensemble/spend.py · pipeline/directing/* · pipeline/production/*
---
# Media Layer

Story Atom authors, Morpheus directs, handlers render. Handlers read the
packaged leaves Story Atom wrote and spend money to turn them into pixels,
sound and video; they never patch prose. If a leaf is wrong, the fix is in
Story Atom's package. What Morpheus may do, per unit and between renders, is
turn the authored leaf plus the media that already exists into the render
instruction actually sent, with the leaf untouched and both texts stamped
([[ADR-009 Director agents steer prompts on the Morpheus side]]; see the director layer below).

The packaged-media/reference path is:

```text
generation_packages.<scope>.json  (Story Atom)
        │  picture → media_ → image_ · sound_ · video_   + cast/location/prop leaves
        ▼
pipeline/storyatom/packages/{reader,registry,resolver,planner}.py
        │  what to render · inputs per item · provider_ready · authoring_revision
        ▼
pipeline/ensemble/spend.py  ──▶ MediaSpendPlan (item count, provider, worst-case USD, authoring hash)
        │  authorize: durable authorization row for THIS authoring revision, or refuse
        ▼
pipeline/media/{reference_workflow,workflow,restyle,export}.py  ──▶ packages/execute.py
        │  one provider call per item, billed per item as it lands
        ▼
pipeline/handlers/{cast_image,location_grid,frame,video_clip,restyle_image,xai_image}.py
        │  Replicate / xAI transports, model routes, circuit breaker
        ▼
production_state.json  (stamp per cid)  +  Supabase Storage  +  morpheuswire_project_assets
```

## Renderer entry point

`python -m pipeline.media.cli --project-dir … --render {references|frames|clips|pages|export|restyle}`
is spawned by the worker bridge after the authoring stage. It hydrates the
project's durable files, builds the plan, authorizes it, renders, stamps, and
syncs. `_render` is private and takes an already-authorized plan as a required
argument, so no ordering a caller can choose reaches a provider without one.

An active opt-in MS production run uses a separate claimed entry point:
`python -m pipeline.directing.runtime --project-dir …`. Studio authorizes the
numerical budget and each preparation/frame/clip stage; the worker re-reads
the exact run and live Supabase fence before starting disposable scratch.
Those jobs do not fall through to the packaged-media command. Accepted cloud
frame/clip records feed the existing Studio and export surfaces, with no legacy
output substituted for missing current acceptances. See [[MS Production Run Approval]].

## Leaf → handler binding

| Handler | Reads | Writes |
|---|---|---|
| `cast_image` | cast identity + age/state leaves; uploaded base still is identity truth; states **edit** the base plate (outfit preset) | `cast/…` plates → `image_artifact_id` on the cast/age/state cid |
| `location_grid` | location + sublocation leaves | multi-view grids and split cells → location cids |
| prop plates | prop identity + mode leaves; an **uploaded prop plate is the object itself** — frames bind it directly (`resolver._prop_artifact_pointer`, WP-11 O9) and the mode grid edits it; a generated prop binds its mode cell | `props/…` plates and grids → prop / mode cids |
| `frame` | `image_<picture>.prompt`; resolved location still, cast state plates and sequential frame references | `frames/composed/<frame>.png` → picture cid |
| `frame` (pages, **legacy**) | whole-page image from page layout leaves | `pages/<page>.png` → page cid. Superseded by [[ADR-012 Comic panel and page direction]]: generate **panels**, then Page Composer. |
| comic Panel Director | `PanelIntent` + references + comic style | panel image → panel cid; lettering is not this call |
| comic Page Composer | accepted panel images + `PagePlan` | composed `pages/<page>.png` + lettering; PDF/CBZ via export |
| `video_clip` | `video_<picture>.video_prompt` (else `.prompt`), movements/durations; for video v2 Morpheus assembles prose from the motion and acting fields | `clips/<picture>.mp4` → video cid |
| `restyle_image` | media style change | re-stamped plates and frames |
| export | production state | `exports/*.mp4 | .pdf | .zip` → `export_<scope>` |

Sound (`sound_<picture>.prompt`) is packaged but unmapped; it is WP-9.

## Director layer ([[ADR-009 Director agents steer prompts on the Morpheus side]])

[[WP-10 Director Agents and Callsheet]] records the earlier advisory proposal.
The implemented MS production contract uses source-owner preparation, image
and video directors, observers and ordered take acceptance under a whole-run
budget. Its model route and prices come from the verified server executor
registry. [[MS Production Workflow Proof]] records the merged deployment and
actual native request; accepted full-story quality remains unfinished.

Every logical frame, including the opening and reuse, receives exact typed
intent, approved references and available accepted-predecessor evidence. Its
paid director chooses generate/edit/reuse and explains the visual inputs.
Missing required context or an unusable paid response prevents new rendering;
there is no automatic fallback to the original prompt. The next dependent
frame waits for durable observation and acceptance.

The video director receives the installed finite renderer profiles and their
input contracts, chooses a rendering tool and explains how its selected visual
inputs should be used. Metered clip planning/performance preparation precedes
rendering when the lane is absent. A sampled video observer cannot manufacture
full clip/audio inspection or human approval. See [[MS Video Renderer Profiles]],
[[MS Paid Director]] and [[MS Paid Media and Output]].

Comics do not use the clip director. After accepted panels, [[MS Comic Panel and Page Direction]]
runs Page Director → PagePlan → Page Composer. Default pages are assembled from
accepted panel images plus editable lettering, not regenerated as one model
image. Splash and spread pages may take an explicit page-level generation step.

Story Atom remains the only authoring model. Owner-approved framing/timing
policy constrains its typed preparation, and exact source, intent, direction,
request, response and acceptance references stay in Supabase. Annotated
analysis boards retain their role and cannot be relabeled as clean provider
references or accepted predecessors.

## Providers and routes (`pipeline/handlers/models.py`)

This table describes the legacy handler defaults. Active MS production uses
the verified executor registry and the explicit renderer choice described in
[[MS Video Renderer Profiles]]; it does not infer its video route from style.

| Unit | Model | Fallback |
|---|---|---|
| images (references, frames, **comic panels**) | `google/nano-banana-2-lite` | `google/nano-banana-pro` |
| comic pages (whole-page image) | GPT Image 2 (`openai/gpt-image-2`) | **none — locked** |
| comic composed pages | Page Composer (no image model by default); splash/spread may use the image route | — |
| clips | xAI `grok-imagine-video-1.5` reference mode, 480p | none (no Replicate fallback) |
| clip extension | `grok-imagine-video` | — |
| transcription (advisory) | `incredibly-fast-whisper` | — |
| text | xAI Grok (`pipeline/llm/xai_client.py`) | — |

xAI video is resolution-tiered; the 480p rate is the one billed. Upscale is
deliberately disabled (`route.upscale` unset).

### Comic page provider lock (comics Slice 0)

A comic page is the only output a reader looks at directly, so the model
choice is the product. The lock is enforced, not documented:

- `MODEL_ROUTES["comic_page"].fallback == []`. `_run_model_chain` continues to
  the next model on **any** terminal failure, not only transient ones, so a
  non-empty chain meant one content or capacity rejection shipped a nano page.
- `FrameHandler.generate` refuses both paths that reach around the chain for
  this lane: the capacity rescue (nano-banana-pro) and the Grok Imagine rescue.
  A page GPT Image 2 will not draw is a failed page.
- Both page call sites — `pipeline/media/workflow.py` `_render_pages` and the
  `comic_page` branch of `pipeline/storyatom/packages/execute.py` — call
  `assert_comic_page_model(output.model_used)` before accepting the artifact,
  and the executor stamps full `_provider_observability` evidence (plus `model`
  and `provider_model_lock`) exactly as the `frame` branch does.
- The page reference pack is bounded to `PAGE_MAX_INPUT_IMAGES` with an
  explicit drop order (`PAGE_DROP_ORDER`), and every dropped ref is recorded in
  the pack provenance with `drop_reason="page_provider_image_limit"`. It used
  to warn and ship over-limit, which the provider rejected — straight into the
  fallback chain above.

**Geometry is 2:3 only.** GPT Image 2's `aspect_ratio` accepts `1:1`, `3:2` and
`2:3` and nothing else, so the 3:4 US comic trim the Goal Lock originally
offered as an alternative is not reachable on the locked provider. This is a
lock amendment: 2:3 stands and the provider does not move. `resolution="4K"` on
that spec is inert (GPT Image 2 has no `resolution`; `adapt_input_for_model`
drops it) and remains only as the tier the lane reports for itself.

## Money safety (never relax these)

For Morpheus Director frame/video production, the current decision and
postpaid-settlement model is specified in [[MS Frame Director Runtime]] and
[[ADR-013 Sequential Director production without creative budget plans]]. It
does not use the legacy MS maximum-tariff reservation or acceptance pause below.
The generic per-item media debit remains authoritative and must not be charged
again when included in a combined progressive cost summary.

1. **No provider call without an authorized plan** for the current authoring
   revision. Stale or underfunded authorizations fail closed.
2. **Per-item post-paid billing.** `economy_reserve_media_item` takes only an
   idempotency lease; `economy_settle_media_item` debits once against the
   durable artifact hash. No credit holds on the media path.
3. **`--only <ids>` is a hard ceiling**, never a hint.
4. **Validate ids before marking anything dirty**; a wrong id must not spend.
5. **Paid work is durable before verification.** Record the artifact, stamp it,
   upload it, then run Whisper/continuity checks as annotations.
6. **`provider_ready: false` on a variant** (state, age, prop mode, location
   variant) defers the item; a non-renderable **base** identity blocks.
7. **Never overwrite an object key with different bytes**; new render → new key.
8. **A provider response is durable from the moment it returns.** After
   `generate()` yields an artifact, nothing may release the item's lease,
   pop its stamp or mark it failed: copy, trim, tag, state-save, download
   and cancellation errors annotate and settle with `delivered_with_warnings`.
   The output carries `provider_url` and `prediction_id` so a download is
   retried, never the render.

### Replicate create outcomes

A failed prediction-create HTTP response is not proof that Replicate rejected
the request. On 2026-09-24, a 502 for a film reference hid a prediction that
later succeeded; the former automatic POST retry created a second prediction
for the same input. The common handler now reconciles the exact model and
canonical input against the provider's prediction list from the durable
media-item reservation window, then refreshes each candidate by ID because
the list can lag terminal status. A unique delivered answer or live attempt is
reused. Multiple paid answers, an unreadable provider history, or an earlier
create without a known outcome fails closed and retains the item lease. A
content-free create intent is persisted before each paid POST. Create audit
rows record the input digest, media item ID and accepted provider ID. If an
intent exists and the provider history cannot prove a terminal outcome,
recovery waits rather than submitting another paid request.
The reservation frontier includes a released charge's original creation time
because release clears `reserved_at`. A later signed URL or other input drift
for the same media item must fail closed against its earlier create intent;
it cannot turn the item into a fresh purchase.
Poll timeout and poll-read failures confirm the original prediction by ID
after cancellation before a fallback model can run. A succeeded prediction
that races with cancellation is reused. A still-active or unreadable one
keeps the reservation for reconciliation. A single accepted POST with a
durably saved prediction ID can be recovered by direct GET even if the list
endpoint is unavailable; ambiguous legacy creates still require the full
history scan. Provider output retention is assessed from the prediction's
terminal record rather than the age of the media reservation.
Recovery must finish from that accepted prediction; it must not POST a fresh
prediction merely because the original worker or HTTP connection disappeared.

> [!warning] Historical legacy findings ([[2026-09-04 Production Audit]] D-16 … D-20, D-23; fix: [[WP-12 Production Readiness]] Part H)
> The following locations describe that audited revision. The current MS paid
> lifecycle persists provider identity, response, artifact and cost evidence
> and prevents warning-bearing media from acceptance; see [[MS Paid Media and Output]].
> This historical list does not establish that every legacy path is repaired.
> `pipeline/storyatom/packages/execute.py:2525-2560` releases the lease and
> pops the stamp on any post-provider failure including `CancelledError`;
> the overflow-window failure at `:2302` raises after the primary clip was
> written; every handler downloads the paid artifact unguarded after the
> cost row (`video_clip.py:1108`, `cast_image.py:305`, `frame.py:571`,
> `location_grid.py:2498`); the canonical copy at `execute.py:1035, 2329`
> is not atomic and `billing.py:83` treats any non-empty file as durable; a
> read timeout on the `Prefer: wait` create is neither retried nor recorded
> (`handlers/base.py:865`); the assistant's add-frame deletes a paid render
> on splice failure. Settlement with lagging usage rows bills the reserved
> ceiling and never reconciles (`billing.py:339-358`).

## Reference lanes

- **No-reference build**: first plate for an identity is generated from the
  package prose in the project's media style.
- **Reference build**: every later plate of that identity (age, state) edits the
  existing base still. An uploaded still *is* the base and is never regenerated
  (`{still}.operator-upload.json` lock). Missing input still → refuse, never
  invent.

## Verification is advisory ([[ADR-004 Verifiers are advisory]])

Whisper dialogue checks and continuity validators annotate the delivered item
(`status = complete_with_dialogue_verification_warning`, `dialogue_warning`)
and offer a per-item re-roll. They never fail a job or hold a project at
`generating_*` in that legacy flow. MS production separately tracks purchased
delivery and accepted output. It retains and accounts for paid artifacts even
when observation is uncertain, a contract check fails or the owner rejects the
take. Those outcomes can pause acceptance and the next dependent frame/clip;
they cannot erase the purchased result or silently submit a replacement.

## Concurrency

Reference, frame and page renders fan out with `MORPHEUSWIRE_REFERENCE_CONCURRENCY`,
`_FRAME_CONCURRENCY`, `_PAGE_CONCURRENCY`; provider breakers
(`core/circuit_breaker.py`) are per process, modulated by the shared
`worker_health_signals` table. Uploads run with `MORPHEUSWIRE_SYNC_CONCURRENCY`.
MS production advances dependent frames/clips through ordered cloud lanes;
parallel upload or provider capacity never authorizes reading an unaccepted
predecessor.

Related: [[Story Atom Runner]] · [[Storage and CDN]] · [[Financial Reconciliation]] · [[Reliability Contract]] · [[ADR-009 Director agents steer prompts on the Morpheus side]] · [[WP-10 Director Agents and Callsheet]]
