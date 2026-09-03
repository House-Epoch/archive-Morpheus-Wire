---
aliases: [storage, cdn, signed urls, media delivery]
tags: [type/concept, area/media, project/morpheus-wire]
updated: 2026-09-03
source: media/mirror.py · web/routes/gateway_bridge_media.py · web/routes/gateway_static.py · apps/morpheus-studio/src/services/api.ts · persistence/assets/core.py
---
# Storage and CDN

All media bytes live in Supabase Storage and reach the browser from Supabase's
CDN via signed URLs. The Python services never stream media to users; they
sign, redirect, or transform.

## Buckets

| Bucket | Env | Holds |
|---|---|---|
| `project-assets` (private, 512 MiB limit) | `SUPABASE_PROJECT_ASSET_BUCKET` | every generated or uploaded artifact: references, frames, clips, pages, covers, Story Atom graph package and `store.db`, production state |
| `project-exports` (private) | `SUPABASE_PROJECT_EXPORT_BUCKET` | final MP4, PDF and ZIP bundles |
| `user-media` (private) | `SUPABASE_USER_MEDIA_BUCKET` | per-user uploads: `{user}/{project}/{kind}/{file}` |
| `avatars` (public) | — | profile avatars |

Object keys in `project-assets` are `{project_id}/{relative project path}`.
The authoritative index of what exists is `morpheuswire_project_assets`
(kind, path, size, checksum) — an object that is not indexed does not exist as
far as the product is concerned ([[Data Model]]).

## Read path (browser)

```text
component ─▶ resolveProjectMediaUrl(key, transform)
          ─▶ mediaUrlCache hit?  yes → <img src>
          ─▶ enqueue (16 ms debounce, ≤80 keys) ─▶ POST /bridge/projects/{id}/media/signed-urls
gateway  ─▶ ownership check (user_projects) ─▶ asset index (20 s TTL, single-flight, LRU 50 projects)
          ─▶ Storage sign: /storage/v1/render/image/sign (transform) or /object/sign
          ─▶ { url, ttlSeconds }  (TTL clamped 60 s … 86 400 s)
browser  ─▶ GET https://<supabase>/storage/v1/render/image/…  (Supabase Smart CDN)
```

Transforms are centralized in `api.ts`: thumbnail 320×180 q70 webp, entity
thumb 320×320, cast thumb 320×568 contain, preview 960×540 q80, entity preview
640×640, cast preview 576×1024. Covers and thumbnails may also be cached in
IndexedDB (`imageBlobCache.ts`, 24 h, 100 entries); frame composites are not.

Fallback redirects (`307` to a signed URL) exist at
`GET /api/projects/{id}/thumbnail/{path}` and the cover routes; they are
`private, max-age=300`. Export downloads are `no-store`.

## Write path (worker)

Handlers write the artifact to the job's working directory, upload it to
`project-assets`, then **upsert the index row and stamp the pointer into
production state before** deleting any local copy. The order matters: the
2026-08 "37 → 20 references" incident came from unlinking before stamping.
Uploads set `Cache-Control` from `SUPABASE_ASSET_CACHE_CONTROL` (default one
year immutable — keys are content-addressed by cid and revision).

> [!danger] Never overwrite an object key with different bytes. New render →
> new key. Immutable caching at the CDN depends on it.

## Static app assets

The gateway serves the SPA with correct headers already: `index.html`
`no-cache`; `assets/*` one year immutable; the rest one hour with
stale-while-revalidate. Two improvements, both invisible to users (WP-6):

1. **Put a CDN in front of the origin.** Railway has no edge cache. Cloudflare
   (proxied DNS for `app.morpheuswire.io`, cache `/assets/*`, bypass
   `/api /bridge /runtime /auth /ws /share`) removes the Python process from
   every static hit and terminates TLS at the edge. Configuration only.
2. **Move `public/` demo media to Storage** and reference it through the
   signed-URL path, or give it hashed filenames so it becomes immutable.

## Latency budget (targets, verified in [[Execution Plan]] WP-6)

| Request | Target p95 |
|---|---|
| SPA shell (cached at edge) | < 100 ms TTFB |
| `GET /bridge/projects` (list) | < 400 ms |
| `GET /bridge/projects/{id}/workspace` | < 800 ms cold, < 300 ms warm |
| `POST …/media/signed-urls` (80 keys) | < 250 ms |
| First frame thumbnail visible after open | < 1.5 s |

Related: [[Studio Frontend]] · [[Data Model]] · [[Media Layer]]
