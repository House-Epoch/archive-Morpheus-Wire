---
aliases: [media layer, handlers, renderer, spend gate]
tags: [type/concept, area/media, project/morpheus-wire]
updated: 2026-09-03
source: pipeline/media/* · pipeline/storyatom/packages/* · pipeline/handlers/* · pipeline/ensemble/spend.py
---
# Media Layer

Handlers do not author story. They read the packaged leaves Story Atom wrote
and spend money to turn them into pixels, sound and video. If a prompt is
wrong, the fix is in Story Atom's package, never a string in a handler.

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

## Leaf → handler binding

| Handler | Reads | Writes |
|---|---|---|
| `cast_image` | cast identity + age/state leaves; uploaded base still is identity truth; states **edit** the base plate (outfit preset) | `cast/…` plates → `image_artifact_id` on the cast/age/state cid |
| `location_grid` | location + sublocation leaves | multi-view grids and split cells → location cids |
| prop plates | prop identity + mode leaves; an **uploaded prop plate is the object itself** — frames bind it directly (`resolver._prop_artifact_pointer`, WP-11 O9) and the mode grid edits it; a generated prop binds its mode cell | `props/…` plates and grids → prop / mode cids |
| `frame` | `image_<picture>.prompt`, inputs: location still, cast state plates, prior frame | `frames/composed/<frame>.png` → picture cid |
| `frame` (pages) | page layout leaves (comic) | `pages/<page>.png` → page cid |
| `video_clip` | `video_<picture>.video_prompt` (else `.prompt`), movements/durations | `clips/<picture>.mp4` → video cid |
| `restyle_image` | media style change | re-stamped plates and frames |
| export | production state | `exports/*.mp4 | .pdf | .zip` → `export_<scope>` |

Sound (`sound_<picture>.prompt`) is packaged but unmapped; it is WP-9.

## Providers and routes (`pipeline/handlers/models.py`)

| Unit | Model | Fallback |
|---|---|---|
| images (references, frames) | `google/nano-banana-2-lite` | `google/nano-banana-pro` |
| comic pages | GPT Image 2 | nano-banana |
| clips | xAI `grok-imagine-video-1.5` reference mode, 480p | none (no Replicate fallback) |
| clip extension | `grok-imagine-video` | — |
| transcription (advisory) | `incredibly-fast-whisper` | — |
| text | xAI Grok (`pipeline/llm/xai_client.py`) | — |

xAI video is resolution-tiered; the 480p rate is the one billed. Upscale is
deliberately disabled (`route.upscale` unset).

## Money safety (never relax these)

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
`generating_*`.

## Concurrency

Reference, frame and page renders fan out with `MORPHEUSWIRE_REFERENCE_CONCURRENCY`,
`_FRAME_CONCURRENCY`, `_PAGE_CONCURRENCY`; provider breakers
(`core/circuit_breaker.py`) are per process, modulated by the shared
`worker_health_signals` table. Uploads run with `MORPHEUSWIRE_SYNC_CONCURRENCY`.

Related: [[Story Atom Runner]] · [[Storage and CDN]] · [[Financial Reconciliation]] · [[Reliability Contract]]
