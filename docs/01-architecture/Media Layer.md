---
aliases: [media layer, handlers, renderer, spend gate]
tags: [type/concept, area/media, project/morpheus-wire]
updated: 2026-09-04
source: pipeline/media/* · pipeline/storyatom/packages/* · pipeline/handlers/* · pipeline/ensemble/spend.py
---
# Media Layer

Story Atom authors, Morpheus directs, handlers render. Handlers read the
packaged leaves Story Atom wrote and spend money to turn them into pixels,
sound and video; they never patch prose. If a leaf is wrong, the fix is in
Story Atom's package. What Morpheus may do, per unit and between renders, is
turn the authored leaf plus the media that already exists into the render
instruction actually sent, with the leaf untouched and both texts stamped
([[ADR-009 Director agents steer prompts on the Morpheus side]]; see the director layer below).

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
        │  director layer (WP-10, flag-gated): corrected prompt + prior-frame picks per unit, leaf untouched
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
| `frame` | `image_<picture>.prompt` (from the second frame on, the frame director's corrected prompt derived from it), inputs: location still, cast state plates, prior frames the director names | `frames/composed/<frame>.png` → picture cid |
| `frame` (pages) | page layout leaves (comic) | `pages/<page>.png` → page cid |
| `video_clip` | `video_<picture>.video_prompt` (else `.prompt`), movements/durations; for video v2 the prose is assembled by Morpheus from the motion and acting fields, and the clip director may rewrite that assembly under validation | `clips/<picture>.mp4` → video cid |
| `restyle_image` | media style change | re-stamped plates and frames |
| export | production state | `exports/*.mp4 | .pdf | .zip` → `export_<scope>` |

Sound (`sound_<picture>.prompt`) is packaged but unmapped; it is WP-9.

## Director layer ([[ADR-009 Director agents steer prompts on the Morpheus side]])

> [!todo] Designed, not built. Specification and seams: [[WP-10 Director Agents and Callsheet]].

Between `packages/execute.py` resolving an item and the handler receiving
its payload, two flag-gated Grok 4.3 calls may run, one per unit, inside the
item's spend lease:

- **`frame_director_agent`** — the first frame of a project renders exactly
  as authored. For every later frame it reads the authored prompt, the frame
  that just rendered, the scene's `chr_` events, the frame's position in the
  scene's timing and a callsheet of every rendered frame, and returns a
  corrected, more specialized prompt for that frame plus zero to four prior
  frames to ship through the stamped `previous` reference bucket.
- **`clip_director_agent`** — reads the previous clip's last frame and what
  was submitted for it, the opening still and the motion, acting and event
  fields, and returns one prompt under the 4096-character cap.

A mechanical validator accepts a director's prompt only if the authored
cast, prop and location ids, the shot line, every quoted dialogue line and
every timing marker survive; otherwise the authored prompt ships. The leaf
in Story Atom is never edited and stays the staleness source. Authored and
submitted prompts are stamped side by side in production state. The
directors are advisory and fail-open: never a failed job, never a second
render, never a regeneration. The callsheet is an LLM input under
`reports/` and is never a provider input (labelled images have been
reproduced in renders).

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
8. **A provider response is durable from the moment it returns.** After
   `generate()` yields an artifact, nothing may release the item's lease,
   pop its stamp or mark it failed: copy, trim, tag, state-save, download
   and cancellation errors annotate and settle with `delivered_with_warnings`.
   The output carries `provider_url` and `prediction_id` so a download is
   retried, never the render.

> [!danger] Rule 8 is violated today ([[2026-09-04 Production Audit]] D-16 … D-20, D-23; fix: [[WP-12 Production Readiness]] Part H)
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
`generating_*`. The director layer is the same class on the way in: it may
change the prompt before a render, never the outcome after it.

## Concurrency

Reference, frame and page renders fan out with `MORPHEUSWIRE_REFERENCE_CONCURRENCY`,
`_FRAME_CONCURRENCY`, `_PAGE_CONCURRENCY`; provider breakers
(`core/circuit_breaker.py`) are per process, modulated by the shared
`worker_health_signals` table. Uploads run with `MORPHEUSWIRE_SYNC_CONCURRENCY`.

Related: [[Story Atom Runner]] · [[Storage and CDN]] · [[Financial Reconciliation]] · [[Reliability Contract]] · [[ADR-009 Director agents steer prompts on the Morpheus side]] · [[WP-10 Director Agents and Callsheet]]
