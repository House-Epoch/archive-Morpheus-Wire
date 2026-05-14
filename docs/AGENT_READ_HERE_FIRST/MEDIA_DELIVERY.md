# Media Delivery — architecture, performance, Railway volume retirement

Priority 0 reference. Read before touching asset-serving, thumbnail, or
rehydration code, and before debating whether the Railway volume should
stay mounted.

---

## Operational Halt Policy

The pipeline applies a cost-aware boundary policy that halts on unresolved
correctness issues. This replaced the previous "never halt permanently" rule
(DEPRECATED as of 2026-04-23; see ADR-001-cost-aware-halt-policy.md for
architectural context).

### Policy Summary

**Hard halt on ERROR-severity validation issues (exit 87).** If Phase 2C
continuity validation detects any unresolved ERROR-severity issue after all
re-enrichment passes, the pipeline:

1. Writes an alert to `screenwire_usage_alerts` with `alert_kind='continuity_halt'`
   and `severity='critical'`, capturing the top 10 unresolved issues.
2. Exits with code 87 (`EXIT_CODE_CONTINUITY_HALTED`). This signals to
   orchestrators and CI that a continuity gate failed, not a generic crash.
3. The operator sees the quarantine alert in `#morpheus-ops` (via `core/alerts.py`
   webhook) and follows the runbook at `docs/runbooks/phase_2c_halt_response.md`.

**Rationale.** The media-generation pipeline (Replicate frames + xAI Grok video)
was burning ~$200/week on broken graphs: frames with missing cast/location
references, dialogue off-timeline, staging consistency gaps. ERROR-severity
validation catches these *before* expensive model calls. The halt forces
engineering to acknowledge and fix the graph, rather than generating bad
video and burning compute on post-hoc re-renders.

### Continuity Score Gate (exit 88)

Before Phase 3, the pipeline checks the project's continuity score (stored in
`screenwire_projects.continuity_score`, updated by Phase 2C validator).

- **Below threshold (default `MORPHEUSWIRE_CONTINUITY_SCORE_THRESHOLD=95.0`):**
  Pipeline writes a `continuity_score_below_threshold` alert and exits 88
  (`EXIT_CODE_PREFLIGHT_FAILURE`), blocking Phase 3 (composition), Phase 4
  (video assembly), and Phase 5 (final export).
- **Above threshold:** Proceeds normally.
- **Rationale.** Continuity score measures spatial/temporal consistency,
  dialogue coverage, and staging compliance as percentages. A score below 95
  means >5% of the graph has non-ERROR issues (warnings: position drift,
  dialogue spillage, etc.). The pipeline doesn't halt on warnings, but a low
  score flags projects that will need re-review before final export.

### Alert Routing & Operator Dashboard

Both `continuity_halt` and `continuity_score_below_threshold` alerts are
visible in:

- `screenwire_usage_alerts` table (queryable via SQL)
- Slack `#morpheus-ops` (via the `core/alerts.py` webhook, triggered on
  `severity >= 'critical'`)
- Operator dashboard (`apps/morpheus-studio/src/pages/OpsConsole.tsx`)
  showing alert severity, project_id, timestamp, and issue summary.

### Soft Fallback Path (Backwards-Compat for Legacy Tests)

Set `MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR=soft` to suppress the hard halt.
The pipeline logs a WARNING and continues into Phase 3. **Use this ONLY for:**

- Recovery runs where data quality is known to be degraded.
- Legacy test fixtures that haven't been updated to graph schema v2.
- Demo environments where broken graphs are acceptable.

**Never set this in production.** Hard halt is the policy.

### Implementation Details

The Phase 2C hard halt is implemented in `graph/continuity_quarantine.py`.
The Phase 3 preflight gate is implemented in `graph/preflight_gate.py`.
Exit codes are defined in `run_pipeline.py`:

| Exit Code | Constant | Meaning |
|---|---|---|
| 87 | `EXIT_CODE_CONTINUITY_HALTED` | ERROR-severity issues unresolved after all re-enrichment passes (Phase 2C hard halt) |
| 88 | `EXIT_CODE_PREFLIGHT_BLOCKED` | Continuity score below `MORPHEUSWIRE_CONTINUITY_SCORE_THRESHOLD` before Phase 3 |

**No external API calls (Replicate / xAI) are made when the preflight gate
fires.** The gate runs entirely in Python before `advance_phase(2, 3)` is
called.  Exit code 88 fires and the process terminates before any generation
work begins.

### Preflight Gate — Modules

| Module | Role |
|---|---|
| `graph/continuity_scorer.py` | Computes 0–100 score from validation issues (pure Python, no I/O) |
| `graph/cost_estimator.py` | Walks the graph to estimate Phase 3/4/5 USD cost (pure Python, no I/O) |
| `graph/preflight_gate.py` | Orchestrates scorer + estimator, fires alerts, returns `PreflightResult` |

### Preflight Gate — Env Vars

| Variable | Default | Purpose |
|---|---|---|
| `MORPHEUSWIRE_CONTINUITY_SCORE_THRESHOLD` | `95.0` | Score floor for Phase 3 entry.  Scores below this value block the pipeline (exit 88). |
| `MORPHEUSWIRE_COST_PER_UNIT_JSON` | see defaults below | JSON object overriding per-unit costs for the cost estimator. |
| `MORPHEUSWIRE_ALERTS_WEBHOOK_URL` | `""` | Slack/Discord webhook URL read by `core.alerts.dispatch_alert`.  No channel is hardcoded. |

Default per-unit costs (USD):

| Unit type | Default cost |
|---|---|
| `frame_image` | $0.006 |
| `video_clip` | $0.040 |
| `cast_asset` | $0.012 |
| `location_asset` | $0.012 |
| `prop_asset` | $0.012 |

### Preflight Gate — Alert Kinds (Migration)

`supabase/migrations/20260424080000_continuity_gate_schema.sql` widens the
`screenwire_usage_alerts.alert_kind` CHECK constraint with:
- `'continuity_halt'`
- `'continuity_score_below_threshold'` — fired when the preflight gate blocks
- `'preflight_estimate'` — fired when the preflight gate passes (cost estimate)
- `'pipeline_stall'` — fired when pipeline heartbeat/stall detection trips

Apply that migration before deploying any code that uses the circuit breaker,
preflight gate, or stall alerts.

---

## Phase 2C — Self-Recovering Continuity Validation Circuit Breaker

### What happens

After each of the `MAX_FIX_PASSES` (currently 2) re-enrichment loops in
Step 2C, the validator re-checks all frames.  If **any unresolved
`ERROR`-severity issue** remains after all passes, the pipeline enters the
circuit-breaker path instead of proceeding to Phase 3.

### Hard halt (default)

By default (`MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR` not set, or set to any
value other than `soft`):

1. `graph/continuity_quarantine.quarantine_job()` is called.  It writes a row
   to `screenwire_usage_alerts` with:
   - `alert_kind = 'continuity_halt'`
   - `severity   = 'critical'`
   - `details.phase = '2C'`
   - `details.issues` — top 10 unresolved issues (truncated for JSONB safety)
2. `sys.exit(87)` is called.

**Exit code 87** (`EXIT_CODE_CONTINUITY_HALTED` in `run_pipeline.py`) is
distinct from the generic failure code `1` so orchestrators and CI pipelines
can identify continuity-validation halts without parsing stdout.

### Soft mode (backwards-compat escape hatch)

Set `MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR=soft` to suppress the hard halt.
The pipeline logs warnings and continues into Phase 3.  Use this only for
demo / recovery runs where data quality is known to be degraded.  **Never
set this in production.**

### Env var summary

| Variable | Default | Behaviour |
|---|---|---|
| `MORPHEUSWIRE_CONTINUITY_HALT_ON_ERROR` | `hard` | `hard` → quarantine + exit 87; `soft` → log warn and continue |
| `MORPHEUSWIRE_TEAM_ID` | `""` | UUID written to `screenwire_usage_alerts.team_id` |

### Schema dependency

The `continuity_halt` value is added to the `screenwire_usage_alerts.alert_kind`
CHECK constraint by
`supabase/migrations/20260424080000_continuity_gate_schema.sql`.
Apply that migration before deploying any code that uses the circuit breaker.

---

The short version: **Supabase Storage + its image transformation gateway
is the source of truth and the CDN. The Railway `/data` volume is a
legacy cache that should be retired.** The bulk of the infrastructure to
get there already exists; this doc is the map from here to zero-volume.

---

## 0. Framing: one system, one cleanup rule

Before the section-by-section mechanics, read the system the way it's
actually designed: **web and worker are one system with one rule,
applied twice.** Treating them as two independent services is the
single biggest source of drift between what's documented and what ships.

### The restaurant analogy

- **Web service = Front of House.** Greets the customer (auth,
  bridge/API, UI delivery). Takes orders (create project, dispatch
  job). Plates the result (signed URLs, thumbnails, streamed video).
  Never cooks the food.
- **Worker service = Back of House.** The kitchen. Runs the pipeline,
  composes frames, generates video, writes to Supabase. The customer
  never sees the counters, the prep surfaces, or the temporary scratch
  space.
- **Shared cleanup protocols = Ephemeral storage discipline.** Both
  sides of the house follow the same rule: *stage work on the local
  counter, push the finished dish to the shared pantry (Supabase
  Storage + Postgres), then wipe the counter.* The moment the shared
  pantry has the authoritative copy, the local scratch becomes a
  liability.

### Side-by-side comparison (web vs. worker)

| Dimension | Web Service (Front of House) | Worker Service (Back of House) |
|---|---|---|
| **Role** | Gateway: auth, API requests, user-facing delivery | Heavy-lifter: pipeline runs, video generation, asset composition |
| **Storage Threat** | Massive temp files fill disk → container crash | Massive temp files fill disk → container crash |
| **Ephemeral Strategy** | Move `/data` to the ephemeral overlay (retire persistent volume) | `unlink()` each local file immediately after Supabase Storage write confirms |
| **Bounded Local Usage** | **Detach Railway volume on web** (see §6 Step 4) | **Delete-after-sync worker mechanism** (see §6 Step 3) |
| **Network Dependency** | Supabase + Cloudflare CDN brings assets back on demand | Supabase + Cloudflare CDN brings assets back on demand |
| **Authoritative Store** | Supabase Storage + Postgres | Supabase Storage + Postgres |

### Shared engineering philosophy

> **One rule applied in two different contexts.**
>
> *Local disk is a staging counter, never a pantry.* Durable state
> lives in Supabase (Storage for bytes, Postgres for structure). Local
> copies exist only as long as a job needs them. The moment the
> authoritative write lands, the local copy is a liability.
>
> Web applies this rule by retiring its persistent volume. Worker
> applies it by unlinking after sync. **Different mechanism, same
> philosophy.** A change to one side's storage model is a change to the
> whole system's storage model — design reviews for `/data` changes
> must cover both services.

See also: [`docs/Architecture/00_architecture_summary.md`](../docs/Architecture/00_architecture_summary.md)
for the repo-wide framing and [`OBSERVABILITY.md §0`](OBSERVABILITY.md)
for how the shared pantry applies to logs too.

---

## 1. Current state of the two services

| Service | `RAILWAY_VOLUME_MOUNT_PATH` | `/data` is | Today's usage |
|---|---|---|---|
| `web` | `/data` | **Persistent 4.6 GB ext4 volume** (`/dev/zd11328`) | **3.4 G used · 76% full** |
| `worker` | *unset* | Ephemeral overlay, wiped on deploy | 2.6 G — doesn't count against any quota |

`worker` writes every pipeline-generated byte to an ephemeral disk, mirrors
to Supabase via `sync_project_tree`, and the bytes vanish on next deploy.
This works correctly.

`web` historically hydrates full project trees into its volume
(`hydrate_project_tree`, `download_project_tree`) and never evicts. Three
projects for one user currently occupy 3.4 GB.

---

## 2. What we already have (inventory)

### 2.0 Canonical media path registry

`media_paths.py` is the source of truth for project-relative media layout:
cast composites and variants, location primaries, prop images, frame images,
clips, exports, and the project cover. New writers and readers should import
its helpers instead of hardcoding strings such as
`cast/composites/{id}_ref.png` or `frames/composed/{id}_gen.png`.

The registry also returns candidate paths for signed-URL lookups. This matters
for assets whose browser request uses only `kind + filename`, especially cast
state variants under `cast/variants/`, which must resolve alongside base cast
composites.

### 2.1 Signed URLs + Supabase image transforms

`media_mirror.create_signed_url(object_key, ...)` ([media_mirror.py:228](../media_mirror.py)):

- Default TTL 1 hour (configurable via `SUPABASE_SIGNED_URL_TTL_SECONDS`).
- Storage calls share a pooled `httpx.AsyncClient` per event loop; do not add
  per-call `async with httpx.AsyncClient(...)` blocks for uploads, downloads,
  listings, or signing.
- If `width`/`height` are passed, signs against
  `https://{project}.supabase.co/storage/v1/render/image/sign/{bucket}/{key}`
  so the browser pulls a resized WebP/JPEG straight from Supabase's CDN.
  **Transform params are baked into the signed token** — can't be changed
  after issuance (per Supabase docs). A new URL means a new cache entry
  on the edge.
- Falls back to `/storage/v1/object/sign/{bucket}/{key}` for non-image
  types (mp4, webm, mov) — Supabase Storage serves those with **HTTP
  range request support**, so `<video>` scrubbing works directly against
  the CDN.

Bridge endpoint `GET /bridge/projects/{project_id}/media/signed-url`
([web_gateway.py:1793](../web_gateway.py)) exposes this to the browser
and backfills the `screenwire_project_assets` row on first hit.

### 2.2 Supabase image transformation gateway

From docs: `https://{project_id}.supabase.co/storage/v1/render/image/sign/{bucket}/{key}?width=…&height=…&resize=…&quality=…&format=…`

- Resize modes: `cover` (default), `contain`, `fill`. Width/height 1–2500.
- Quality 20–100 (default 80).
- Output formats: PNG, JPEG, **WebP auto-negotiated**, AVIF arriving.
- Hard constraint: **input ≤ 25 MB, ≤ 50 MP**. Our 4K nano-banana-pro
  PNGs (~19 MB at 3840×2160 ≈ 8.3 MP) are inside both limits.
- Smart CDN (Pro+) auto-invalidates when the origin file changes. ~60 s
  global propagation.
- **Transforms preserve the signed token** — the URL is cacheable.

### 2.3 Frontend media URL path (two lanes)

`apps/morpheus-studio/src/services/api.ts` holds two parallel URL
builders:

**Lane A — modern (CDN-direct)**: `ensureMediaSignedUrl(...)` with
`MEDIA_THUMBNAIL_TRANSFORM` / `MEDIA_PREVIEW_TRANSFORM`
([api.ts:322](../apps/morpheus-studio/src/services/api.ts),
[api.ts:365](../apps/morpheus-studio/src/services/api.ts)).

- Thumbnail: 320×320 WebP q70
- Preview: 960 wide WebP q80
- URL cache in-memory for the TTL (`mediaUrlCache`)
- In-flight dedup (`mediaUrlInFlight`) so concurrent requests share one fetch.
- **Browser fetches direct from Supabase CDN — the web service never sees the bytes.**

**Lane B — legacy (server-proxied)**: `buildThumbnailUrl(...)` →
`/api/projects/{id}/thumbnail/{path}` on the server.py sidecar
([api.ts:530](../apps/morpheus-studio/src/services/api.ts),
[server.py:3296](../server.py)).

- Sidecar renders a WebP in-process.
- Serves with `Cache-Control: public, max-age=31536000, immutable`
  ([server.py:1576](../server.py)) — browser caches aggressively.
- **Requires the source file in the runtime artifact mirror.** If missing,
  falls back to `mirror_remote_asset_to_cache` which downloads into
  `.cache/supabase_mirror/`. That cache is small, per-asset, TTL-able —
  not the same as the full project hydration.
- This is the path keeping the volume alive today.

Callers of Lane B today: frame strip thumbnails, entity cards, timeline
tiles, storyboard detail preview. All would work against Lane A.

### 2.4 Cache-Control posture

| Source | Header |
|---|---|
| `server.py:1576` project thumbnail | `public, max-age=31536000, immutable` ✅ |
| `server.py:1443` signed-url redirect | `no-store, no-cache, max-age=0, must-revalidate` (intentional — signed URLs change) |
| Supabase CDN (object path) | Honors the `cacheControl` set at upload time, default 1 hour |
| Supabase CDN (transform path) | Default 1 hour browser TTL; CDN caches indefinitely until origin mutates |

### 2.5 Storage-layer invariants

- Authoritative: Supabase Storage bucket `user-media/{owner_id}/{project_id}/_fs/` mirrors every file under the project tree.
- Indexed: `screenwire_project_assets` (+ `screenwire_project_exports`) tracks every mirrored asset so `hydrate_project_tree` and `mirror_remote_asset_to_cache` can translate `{project_id, rel_path}` → `{bucket, object_path}` without a list call.
- Graph authoritative: `screenwire_project_graph_snapshots` — the narrative graph JSON is in Postgres, not only in the runtime artifact mirror.

---

## 3. Research findings — Supabase performance knobs

Sourced from [docs.supabase.com/storage/cdn/fundamentals](https://supabase.com/docs/guides/storage/cdn/fundamentals),
[/storage/cdn/smart-cdn](https://supabase.com/docs/guides/storage/cdn/smart-cdn),
[/storage/serving/image-transformations](https://supabase.com/docs/guides/storage/serving/image-transformations),
and [/reference/javascript/storage-from-createsignedurl](https://supabase.com/docs/reference/javascript/storage-from-createsignedurl).
Cross-check once a year; pricing and limits drift.

| Knob | Behaviour | Practical note |
|---|---|---|
| **Smart CDN (Pro+)** | Detects file mutation at origin, invalidates edge cache within ~60 s globally. Standard CDN does not. | Our bucket should confirm it's on the Smart CDN tier (dashboard → Storage → settings). If not, mutating assets require path rotation or short TTLs. |
| **`cf-cache-status`** header | `HIT`, `MISS`, or `REVALIDATED`. | Add to a dev-tools check — if frames are `MISS`-ing consistently, the public/private distinction is hurting. |
| **Public vs private buckets** | Public = one cache entry per object globally. Private = per-user authorization check, worse hit rate. | `user-media` is private because of RLS. Acceptable trade-off, but means signed URLs are the right delivery vehicle. |
| **`cacheControl` at upload** | Overrides CDN default TTL. | We don't set it today. Setting it to `31536000` for immutable artifacts (frames, video clips) lets the CDN hold them longer. |
| **Image transform quota** | Pro+: 100 transformations / mo included, then billed per 1000 origin images. | A transform is billed once per distinct `{origin, transform_params}` pair — cached afterward. Keep the transform presets narrow (2–3 sizes max) so we don't explode the bill. |
| **Signed-URL TTL** | Any duration via `expiresIn`; no hard upper bound documented. | 1 h default is fine; bump to 24 h for thumbnails that rarely change, keep 1 h for full-res previews. |
| **`createSignedUrls` (plural)** | One round trip for N URLs. | We don't use it today — the gateway fetches one at a time. Batching on project-open would collapse 100 requests to 1. |
| **Range requests** | Supabase Storage honors `Range:` headers for video. | `<video src="signed-url">` will seek/scrub without downloading the full clip. Don't proxy video through the server. |
| **HTTP/3** | Supabase Storage is behind Cloudflare, so HTTP/3 is negotiated automatically. | No action. Browsers get it for free. |

---

## 4. Performance techniques catalog

Prioritised by `(impact × ease)`. Items marked ✅ are already in place.

### Tier 1 — should-be-obvious wins

1. **✅ Serve images via Supabase image transforms, not full-res PNGs**
   — a 19 MB 4K PNG becomes a ~30 KB 320×320 WebP. Already wired for the
   signed-URL path.
2. **✅ `Cache-Control: public, max-age=31536000, immutable` on
   thumbnails.** Browser reuses forever. Already set on `server.py:1576`.
   Also set it on Supabase uploads (`cacheControl` param) so the
   CDN-direct path enjoys it too.
3. **✅ WebP by default, JPEG fallback.** Already the thumbnail preset.
4. **Use `createSignedUrls` (plural) on project open.** We currently
   hit `/bridge/projects/{id}/media/signed-url` N times; batching cuts
   N round-trips to 1. Small frontend change.
5. **Retire the per-project-sidecar thumbnail endpoint where possible.**
   Migrate remaining `buildThumbnailUrl` callers to
   `ensureMediaSignedUrl`. This kills the last reason the web service
   needs `/data`.

### Tier 2 — bigger structural gains

6. **Detach the Railway volume on web.** `/data` becomes ephemeral
   (matches worker). Cold starts re-fetch only what's needed. Section 6
   spells out the prerequisite steps.
7. **Drop full-tree hydration on project open.** Replace the
   `download_project_tree` call in `/bridge/projects/{id}/select`
   ([web_gateway.py:1738](../web_gateway.py)) with a selective hydrate of
   only the scaffold files the backend actually reads:
   - `project_manifest.json`
   - `source_files/onboarding_config.json`
   - `graph/narrative_graph.json` (load from
     `screenwire_project_graph_snapshots` instead — already in
     Postgres!)
   - `logs/workspace/*.json` if needed
   Typical scaffold < 500 KB per project vs. current multi-GB pull.
8. **Delete-after-upload in `sync_project_tree`.** Once the worker has
   mirrored an asset to Supabase, `unlink()` the local copy. Turns
   `/data` into a strict staging area. Pairs with (6) and (7).
9. **Stream video with range requests, not server proxy.** Every
   `<video>` tag should point at a Supabase signed URL, not
   `/api/projects/.../file/...`. Scrubbing already works without
   downloading the whole clip.
10. **Preload the next 2 frames when the user is on frame N.** Browser
    preload (`<link rel="preload" as="image">`) over the existing
    thumbnail URLs is free.

### Tier 3 — worth doing for polish

11. **Use `<img loading="lazy">` for off-screen frames.** Native browser
    lazy loading.
12. **Intersection Observer-based full-res swap.** Show the thumbnail
    first, swap to the 960-wide preview only when the frame is on-screen
    > 300 ms. Cuts first-paint bandwidth dramatically on the timeline.
13. **Progressive image decoding (blurhash / LQIP).** Store an 8×8 base64
    blurhash in `screenwire_project_assets.metadata`. Render it while
    the real thumbnail loads.
14. **Short-TTL in-memory cache of signed URLs on the server.** The
    bridge endpoint re-signs on every request; caching the response
    for 30 s in an `lru_cache` (or Redis if multi-pod) avoids burning
    Supabase capacity on hot reloads.
15. **Asset versioning via `updated_at` suffix.** Signed URLs invalidate
    on TTL, but `<img src>` in a client's existing DOM tree might hold
    an old URL. Appending `?v={updated_at_epoch}` to the signed URL
    gives the browser an immediate cache-bust when the file changes —
    aligns the browser cache lifetime with the artifact lifetime.
16. **Service worker asset cache.** For the studio experience, a
    service worker that caches thumbnail WebPs keyed by `{object_key,
    transform_hash}` eliminates the second-visit signed-URL fetch entirely.
    Medium effort, only worth it if we go PWA.

### Tier 4 — don't do these

17. ~~Run our own CDN on top of Supabase~~ — Supabase already sits behind
    Cloudflare; fronting it with another layer costs money without
    benefit.
18. ~~Move Storage to S3 + CloudFront~~ — plausible for enterprise but a
    giant migration for a single-tenant beta. Revisit if we hit egress
    limits.
19. ~~Client-side image resizing~~ — we already have server-side
    transforms with an LRU cache on the CDN. The browser doing it burns
    user device CPU for nothing.

---

## 5. The bottlenecks keeping `/data` alive today

If any of these still depend on on-disk files, the volume can't be
retired without breaking them. Audit before detaching.

| Dependency | Source | What it reads from `/data` | Can it stop? |
|---|---|---|---|
| Legacy thumbnail proxy | [server.py:3296](../server.py) | full-res asset under `project_dir` | **Yes** — migrate `buildThumbnailUrl` callers to `ensureMediaSignedUrl` (Tier 1 item 5). |
| `/runtime/{id}/api/projects/.../file/{path}` | server.py | any file in the project tree | **Yes** — the bridge endpoint redirects to a signed URL when Supabase is configured ([server.py:1422](../server.py)). Verify all callers use the redirect path. |
| `_workspace_snapshot_async` | server.py | `project_manifest.json`, graph snapshot, per-frame JSONs | Partial — graph is in Postgres already. Manifest + workspace state can rehydrate into `.cache` on demand. |
| `ensure_runtime_backend` bootstrap | web_gateway.py | scaffold files before runtime starts | **Yes** — replace full-tree download with scaffold-only hydrate (Tier 2 item 7). |
| Pipeline subprocess | run_pipeline.py | everything under `project_dir` | **N/A** — runs on worker, which already has no volume. |

---

## 6. Path to zero-volume

Ordered by risk (low → high). Each step ships on its own.

### Step 0 — immediate disk reclaim (no code)
```bash
railway ssh --service web "rm -rf /data/projects/*"
```
Reclaims ~3 G. Next user action rehydrates on demand. No data loss —
Supabase is authoritative.

### Step 1 — migrate remaining thumbnail callers (frontend only)
Replace every `buildThumbnailUrl(…)` call in `apps/morpheus-studio/src/`
with `ensureMediaSignedUrl(…, MEDIA_THUMBNAIL_TRANSFORM)`. Caller list
is short: frame strip, entity cards, timeline tiles, detail preview
(all in `services/api.ts`).

Verify in browser dev-tools: zero requests to
`/api/projects/.../thumbnail/…`, all thumbnail requests go to
`{supabase_project}.supabase.co/storage/v1/render/image/sign/…` with
`cf-cache-status: HIT` after the first load.

### Step 2 — slim the project-open hydrate
Change [`/bridge/projects/{id}/select`](../web_gateway.py#L1724) and the
`_hydrate_project_assets_for_replica` helper so they fetch only:
- `project_manifest.json`
- `source_files/onboarding_config.json`
- `logs/workspace/*.json` (small)

Load `graph/narrative_graph.json` from
`screenwire_project_graph_snapshots` row instead of disk.

All other files load on demand via `mirror_remote_asset_to_cache` (→
`.cache/supabase_mirror/`) when a server endpoint actually needs the
bytes. The `.cache` subdir is small enough to live on the ephemeral
overlay.

### Steps 3 + 4 — Symmetric bounded local usage *(one rule, both services)*

Steps 3 and 4 are intentionally presented together: they are **the same
engineering rule applied to the two sides of the house.** Do not ship
one without the other — the asymmetry is what made the volume grow to
76% in the first place.

**The shared rule:** the runtime filesystem is a staging counter, not a pantry.
Once Supabase Storage has the authoritative copy, the mirrored file is a
liability. Web and worker just implement the rule with different
mechanisms.

#### Step 3 (Back of House) — delete-after-sync on the worker
In `persistence.assets.Assets.sync_project_tree`, track successful uploads
and `unlink()` the local file after the Supabase Storage write
confirms. Keeps the worker ephemeral usage bounded during a long
pipeline run (phase 5 video writes can briefly hit 1 GB).

- **Mechanism:** explicit `unlink()` after the Storage `.upload()`
  response returns 200/201 and the `screenwire_project_assets` row is
  indexed.
- **Invariant:** at any point in a pipeline run, the worker holds only
  the files actively being read/written *right now*. Everything else
  lives in Supabase.
- **Failure mode:** if Supabase write fails, **do not** unlink — the
  local file is the only surviving copy until the next retry succeeds.

#### Step 4 (Front of House) — detach the Railway volume on `web`
Once Steps 1–3 are in prod and the volume is no longer growing, retire
the persistent volume. Web now follows the same cleanup discipline as
worker — stage in the ephemeral overlay, fetch from Supabase on
demand, never accumulate.

- Railway dashboard → `web` service → Volumes → detach.
- Remove `RAILWAY_VOLUME_MOUNT_PATH` env var.
- `/data` now resolves to the ephemeral overlay (matches worker behavior).
- First cold deploy pulls scaffolds on demand.
- `.cache/supabase_mirror/` continues to hold on-demand fetches, but
  it's small (per-asset, TTL-able) and wiped on deploy.

#### Why they belong together

| Symptom if you ship only Step 4 | Symptom if you ship only Step 3 |
|---|---|
| Web volume detached, but worker still accumulates 1 GB/run on its ephemeral overlay — risk of mid-run OOM during phase 5 video composition | Worker cleans up nicely, but the web volume still fills to 76% because project hydrations never shrink the persistent disk |
| Shipped half the system | Shipped half the system |

Ship 3 and 4 as a matched pair (behind a feature flag if you want a
rollback path). After both land, **web and worker have symmetric
storage lifecycles**: stage → sync → purge. Different house, same
cleanup.

### Step 5 — optional: add transform-aware Cache-Control on uploads
In `media_mirror.mirror_project_tree` (the upload path), pass
`cacheControl: "31536000, immutable"` for filename patterns that never
change once written:
- `frames/composed/f_*_gen.png`
- `video/clips/f_*.mp4`
- `cast/composites/*_ref.png`
- `locations/grids/*/*.png`

This extends the Supabase CDN cache window to a year for immutable
artifacts. Mutating files (graph, manifest) stay at default 1h.

---

## 7. Measurement plan

Before Step 4, run these three checks. If all green, detach the volume.

1. **Dev-tools network tab**: open a 100-frame project → every thumbnail
   request goes to `supabase.co/storage/v1/render/image/sign/…`. Zero
   hits to `/api/projects/*/thumbnail/*`.
2. **Volume growth**: after a pipeline run, `railway ssh --service web
   "du -sh /data"` should *not* grow proportionally to the number of new
   frames. If it does, something still hydrates full-res.
3. **Supabase egress**: dashboard → Reports → Storage egress. Compare
   week-over-week. Expect a rise (moving traffic from web volume
   serving to CDN serving) but the numbers should be small — thumbnails
   are ~30 KB, not 19 MB.

---

## 8. CDN Asset Delivery — Fallback Paths & Edge Cases

Implements Pillar 1.2 of `docs/operational_symmetry_and_observability_plan.md`.
The earlier sections describe the happy path (CF cache HIT, signed URL
resolves, image transform served). This section codifies what the
system does when that happy path *doesn't* hold.

### Asset lifecycle with failure branches (at a glance)

```
┌────────────────────────────────────────────────────────────┐
│ Client asks for an asset by logical path (frame / cast …)  │
└────────────────────────────────────────────────────────────┘
                │
                ▼
     ┌─────────────────────────┐
     │ Signed URL available?   │── no ──▶ 8.1 Cache-Control
     └─────────────────────────┘          failure fallback
                │ yes                     (origin fetch, never halt)
                ▼
     ┌─────────────────────────┐
     │ CDN / origin responds?  │── 404 ─▶ 8.2 Universal 404
     └─────────────────────────┘          placeholder standard
                │ 200                     (serve_missing_asset_placeholder)
                ▼
     ┌──────────────────────────┐
     │ Bytes arrive intact?     │── no ─▶ 8.3 Corrupted-partial
     └──────────────────────────┘         handling (wipe + retry +
                │ yes                     AssetCacheCorruption)
                ▼
       serve to pipeline / UI
```

Every branch logs a structured event. The Wave 2 logging shadow
auto-stamps `correlation_id` onto each record so operators can jump
from a UI breadcrumb straight to the Railway stdout trace —
`grep <correlation_id> <railway_stdout_log>`. See
[`OBSERVABILITY.md §1.3`](OBSERVABILITY.md) for the correlation-id
operator drill.

### 8.1 Cache-Control failure behavior

Uploads (`media_mirror.mirror_project_tree`) pass
`cacheControl="31536000, immutable"` for artifacts that never change
once written (frames, video clips, cast composites, location grids —
see §6 Step 5). If Supabase Storage **fails to apply the header** —
for example, because a new `cacheControl` keyword hasn't shipped yet,
or the SDK silently drops the parameter on an upgrade — the CDN falls
back to its default 1-hour browser TTL.

**The system does not halt.** We fall back to origin fetching: every
browser hit past the 1-hour mark round-trips to Supabase Storage
instead of being served from the edge. The artifact is still
correct; the delivery is just more expensive.

**Expected metric signal.** The early-warning indicator is an
unexpected spike in Supabase egress for a specific asset pattern.
Dashboard → Reports → Storage egress, broken down by object prefix:

| Prefix | Expected egress pattern | Alarm if |
|---|---|---|
| `frames/composed/` | Near-zero after first load (immutable) | Repeat egress for the same path within 24 h — header didn't stick |
| `video/clips/` | Near-zero after first load (immutable) | Same |
| `cast/composites/` | Near-zero after first load (immutable) | Same |
| `locations/grids/` | Near-zero after first load (immutable) | Same |

**Fallback decision block:**

```
1. cacheControl upload failure detected (or suspected via egress)
2. Immutable artifacts continue to serve correctly (content-stable)
3. Browser TTL defaults to 1h instead of 1y — more origin hits
4. Operator action: re-upload affected prefix with correct header,
   OR extend the origin cache at Supabase default; DO NOT halt the
   pipeline.
```

No application-level guard fires for a cache-control miss — it is a
performance regression, not a correctness failure. Correctness is
guarded by §8.3's checksum layer.

### 8.2 Universal 404 placeholder standard

The original 404 handler (`GET /bridge/projects/{id}/cover` in
[`web_gateway.py:3335`](../web_gateway.py)) falls back to a signed-URL
redirect on the home-screen project-cover path, and only raises a
genuine 404 after that fails. This behavior is now the **universal
standard** for every asset type loaded on demand via
`mirror_remote_asset_to_cache`.

**Helper:** `handlers/_placeholders.py`.

```python
from pipeline.handlers._placeholders import serve_missing_asset_placeholder

@app.get("/api/.../thumbnail/{path:path}")
async def thumbnail(...):
    try:
        ...  # normal fetch
    except FileNotFoundError:
        return serve_missing_asset_placeholder(
            "thumbnail",
            extra_meta={"project_id": project_id, "path": path},
            reason="supabase_404",
        )
```

**Helper surfaces:**

| Function | Use when | Returns |
|---|---|---|
| `serve_missing_asset_placeholder(asset_type, ...)` | HTTP endpoint hits 404 on asset fetch | FastAPI `Response` (always 200) |
| `ensure_local_placeholder_asset(asset_type, path, ...)` | Worker-side handler needs an on-disk stand-in (generator expects a file path) | `Path` — placeholder file written via temp+rename |
| `log_missing_reference(asset_type, path, ...)` | Handler is safely **dropping** a ref rather than substituting (placeholders would confuse the generator) | None — structured log only |
| `render_placeholder_png_bytes(asset_type, ...)` | Raw bytes (tests, alternate surfaces) | `bytes` — deterministic PNG |

**Which handlers participate today:**

| Handler / endpoint | Integration |
|---|---|
| `GET /bridge/projects/{id}/cover` | Existing signed-URL-redirect fallback; upgrade path is to route the final 404 through `serve_missing_asset_placeholder("project_cover")` |
| `handlers/frame.py` | Missing storyboard / reference images routed through `log_missing_reference`; final generation failure optionally writes `ensure_local_placeholder_asset("frame", output_path)` when caller opts in via `emit_placeholder_on_failure` |
| `handlers/reference_pack.py` | Missing storyboard / references structurally logged; deliberately **not** substituted (a placeholder image inside a reference pack would pollute the generator's visual priors) |
| Thumbnail / preview endpoints in `server.py` | Opt-in: wrap existing 404 branches in `serve_missing_asset_placeholder("thumbnail")` as part of the Pillar 2 rollout |

**Response-header contract (enforced by the helper):**

| Header | Value | Purpose |
|---|---|---|
| `Content-Type` | `image/png` | Browsers render the placeholder even if the tag expected WebP / JPEG |
| `x-morpheuswire-asset-status` | `missing_placeholder` | UI hook — cards can render a "placeholder" badge / re-fetch timer |
| `x-morpheuswire-asset-type` | `frame` / `cast` / `thumbnail` / … | UI telemetry — which asset family hit a 404 |
| `Cache-Control` | `private, max-age=60` | Short TTL — next real asset shows up within ~1 minute |

The placeholder helper **never bubbles a 5xx** for a missing asset.
Fail-safe for the HTTP layer is the rule: every missing-asset code
path returns a 200 with a distinct visual + header, so the UI is
never broken by an operational gap.

Each placeholder served logs a structured `missing_asset_placeholder_served`
event at INFO. The correlation_id is auto-stamped by the Wave 2
`core.logging.log_event` shadow — grep the event in the pipeline
event stream to count placeholder serves per project.

### 8.3 Corrupted partial download handling

**Scenario (from the plan):** the worker composes a 19 MB 4K frame.
The Supabase mirror cache fetches it on demand. A packet drops at
18 MB. Without guards, the truncated PNG lands in
`.cache/supabase_mirror/frames/composed/f_023_gen.png` and gets piped
into the video compositor, which produces garbled output the UI never
flags.

**Guard — implemented in `SupabasePersistence.mirror_remote_asset_to_cache`
([`persistence/runtime.py`](../persistence/runtime.py)):**

1. **Atomic writes.** Downloads land at `<path>.partial`, then
   `os.replace()` promotes them to the final cache path. A crash
   before the rename leaves a `.partial` file behind — the next read
   detects it and treats the entry as corrupted.
2. **sha256 sidecar.** Every cached file has a sibling `.sha256` file
   with the hex-encoded digest of the bytes as written. Sidecar
   writes are also temp-then-rename.
3. **Read-path validation.** Before serving a cached file the mirror
   recomputes sha256 and compares against the sidecar. Mismatch →
   wipe + refetch.
4. **In-flight validation.** When the remote asset row carries a
   `checksum_sha256`, the downloaded bytes are validated before they
   ever touch disk. Mismatch → wipe + retry.
5. **Single retry with exponential backoff.** Base 1 s, max 10 s
   (the current config uses 1 s with a bounded ceiling for forward
   compatibility). Total attempts = 2.
6. **Structured escalation.** A second failure raises
   `persistence.assets.AssetCacheCorruption`, carrying
   `rel_path`, `expected_sha`, `actual_sha`, `attempts`, and the
   underlying network exception if any. The worker's caller classifies
   the failure (Pillar 2.4) and surfaces it to the pipeline event
   stream — it **never** hands the poisoned bytes to the compositor.

**Events emitted:**

| Event | Level | Fields |
|---|---|---|
| `asset_cache_corruption_detected` | WARNING | `rel_path`, `cache_path`, `expected_sha`, `actual_sha`, `detection` (`sidecar_mismatch` / `in_flight_mismatch`), `attempt` |
| `asset_cache_entry_wiped` | WARNING | `rel_path`, `cache_path`, `reason` (`orphan_partial_file` / `missing_sidecar` / `sidecar_checksum_mismatch` / `in_flight_checksum_mismatch` / `cache_read_error` / `cache_write_error`) |
| `asset_cache_fetch_failed` | WARNING | `rel_path`, `cache_path`, `attempt`, `error_type`, `error` |
| `asset_cache_read_failed` | WARNING | `rel_path`, `cache_path`, `error_type`, `error` |
| `asset_cache_write_failed` | WARNING | `rel_path`, `cache_path`, `error_type`, `error` |

All events carry the auto-stamped `correlation_id`. The operator
playbook is the same as every other Pillar 2 event:

```
grep <correlation_id> <railway_stdout_log>
```

See [`OBSERVABILITY.md §1.3`](OBSERVABILITY.md) for the full
correlation-id ops drill.

**Invariant:** the worker cache never serves bytes whose checksum
doesn't match the sidecar. Placeholders are an HTTP-layer concern
only — the worker layer escalates via `AssetCacheCorruption` so the
caller explicitly chooses whether to fail the job or degrade.

### 8.4 Summary — one-page operator matrix

| Edge case | Who guards | Fail-open? | Signal |
|---|---|---|---|
| Signed URL expires mid-session | Browser refetches from `/bridge/.../signed-url`; server re-signs | Yes | Normal; 401 on stale URL → client retries |
| cacheControl header doesn't stick on upload | None application-side | Yes (correctness intact, cost ↑) | Supabase egress spike for immutable prefix |
| Asset missing on Supabase (404) | `serve_missing_asset_placeholder` | Yes — always 200 with placeholder | `missing_asset_placeholder_served` event |
| Cached file corrupted in the runtime mirror | Sidecar check in `mirror_remote_asset_to_cache` | Partial — wipes + retries once, then raises | `asset_cache_corruption_detected` event |
| Download truncated in flight | Remote-checksum validation pre-write | Partial — wipes + retries once, then raises | `asset_cache_corruption_detected` event |
| Worker crashes mid-write | `.partial` orphan + missing sidecar detection on next read | Yes — refetches | `asset_cache_entry_wiped` event |
| Generation fully fails | Opt-in `ensure_local_placeholder_asset("frame", …)` | Yes when opted-in | `missing_asset_placeholder_written` event |

---

## 9. Related references

- [OBSERVABILITY.md](OBSERVABILITY.md) — where to read the logs when one
  of these endpoints misbehaves.
- [replicate_nano-banana-pro.md](replicate_nano-banana-pro.md) — why
  frames are 19 MB at 4K (`resolution=4K` → $0.30 + large PNG).
- [API_grok-4.20-spec-sheet.md](API_grok-4.20-spec-sheet.md) — video clip
  size depends on duration; `xai/grok-imagine-video` produces 720p MP4s.

---

## 10. OS-level background cleanup daemon

**Added 2026-04-24.** Resolves the primary ephemeral-file leak identified
in ground-truth recon: `handlers/video_clip.py` writes JPEG conditioning
images to `projects/*/video/_inputs/*.jpg` before each Grok video call and
never cleans them up after the call completes.

### What it sweeps

| Pattern | Leak source | Notes |
|---|---|---|
| `projects/*/video/_inputs/*.jpg` | `VideoClipHandler._prepare_video_input_frame` | Primary leak. Files grow at ~120 KB/frame; a 100-frame project = ~12 MB that persists indefinitely. |
| `projects/**/*.tmp` | Any handler using a `.tmp` suffix during generation | Secondary sweep, catches any future orphan writes. |

### Architecture decision: external daemon, NOT in-process

The daemon runs as a **separate OS process** — systemd oneshot, Railway
cron container, or `python3 scripts/cleanup_daemon.py`. It is deliberately
decoupled from the in-process asyncio loop in `web_gateway.py` (which
already has a stalled-sweep alert loop at lines 1906-1932) because:

1. **Crash isolation** — a bug in the cleanup loop cannot take down the
   application worker.
2. **Zero coupling** — the daemon has no import dependency on any handler,
   `persistence/runtime.py`, or `run_pipeline.py`. It only imports
   `core/logging.py` from the project.
3. **Deployability** — Railway cron, systemd, and Docker are all supported
   with the same `--once` flag. The in-process asyncio scheduler is not
   accessible from all deployment environments.

### No `os.unlink()` needed in application code

The application layer (`handlers/video_clip.py`, `persistence/runtime.py`,
etc.) does **not** need to call `os.unlink()` for `_inputs/` files. The
daemon handles reclamation externally. The `_UNLINK_AFTER_SYNC_KINDS`
mechanism in `persistence/runtime.py` (lines 1003-1011, 1219-1222)
handles pipeline output sync; it does not and should not touch `_inputs/`.

### Files

| File | Purpose |
|---|---|
| `scripts/cleanup_daemon.py` | Main daemon — standalone Python entry point |
| `scripts/cleanup_daemon_cron.sh` | Shell wrapper for Railway/cron environments |
| `deploy/systemd/morpheuswire-cleanup.service` | Systemd `Type=oneshot` service unit |
| `deploy/systemd/morpheuswire-cleanup.timer` | Systemd timer (`OnUnitInactiveSec=300s`) |
| `deploy/cleanup-daemon.Dockerfile` | Slim Python image for Docker-based scheduling |
| `tests/test_cleanup_daemon.py` | Pytest suite — 22 tests, all green |

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `MORPHEUSWIRE_CLEANUP_INTERVAL_SEC` | `300` | Seconds between sweeps in daemon loop mode |
| `MORPHEUSWIRE_CLEANUP_MAX_AGE_SEC` | `3600` | Files older than this are eligible for deletion |
| `MORPHEUSWIRE_PROJECT_ROOT` | Auto-detected (script parent dir) | Override repo root |
| `MORPHEUSWIRE_DRY_RUN` | `0` | Set to `1` in cron wrapper for dry-run mode |
| `SCREENWIRE_LOG_JSON` | `1` | Inherited from stack — structured JSON output |
| `SCREENWIRE_LOG_LEVEL` | `INFO` | Inherited from stack |

### Quick-start

```bash
# Dry-run single sweep (safe to run any time)
python3 scripts/cleanup_daemon.py --dry-run --once

# Production single sweep (for cron / systemd oneshot)
python3 scripts/cleanup_daemon.py --once

# Continuous daemon loop (5-minute interval, 1-hour max age)
python3 scripts/cleanup_daemon.py

# Systemd deployment
sudo cp deploy/systemd/morpheuswire-cleanup.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now morpheuswire-cleanup.timer

# Railway cron (add to railway.json "cron" key)
# "cron": "*/5 * * * * bash /app/scripts/cleanup_daemon_cron.sh"
```

### Log events emitted

All events are structured JSON via `core.logging.log_event`:

| Event key | Level | Meaning |
|---|---|---|
| `cleanup.startup` | INFO | Daemon started — logs config |
| `cleanup.cycle_complete` | INFO | Sweep finished — logs scanned/deleted counts |
| `cleanup.deleted` | INFO | File removed |
| `cleanup.dry_run_would_delete` | INFO | File would be removed (dry-run) |
| `cleanup.skip_young` | DEBUG | File below age threshold |
| `cleanup.skip_non_file` | WARNING | Glob matched a non-regular file |
| `cleanup.stat_error` | WARNING | `OSError` on stat — skipped |
| `cleanup.delete_error` | WARNING | `OSError` on unlink — skipped |
| `cleanup.file_vanished` | DEBUG | File disappeared between glob and stat (race) |
| `cleanup.sweep_error` | ERROR | Unexpected exception in sweep — daemon continues |
| `cleanup.shutdown` | INFO | Clean shutdown on SIGTERM/SIGINT |

---

*Keep this doc honest — if you wire a new asset-serving path, update
sections 2 and 5. If Supabase publishes new pricing or limits, update
section 3.*
