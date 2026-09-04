---
aliases: [gateway, web service, API edge]
tags: [type/concept, area/web, project/morpheus-wire]
updated: 2026-09-04
source: web/gateway_app.py · web/routes/* · web/auth_middleware.py · web/proxy.py
---
# Gateway

The gateway (`web.gateway_app`, run by `python -m web.gateway`) is the only
process users talk to. It authenticates, authorizes per project, reads
Postgres and Storage, enqueues jobs, signs media URLs and serves the SPA.

## Responsibilities

| Concern | Where | Rule |
|---|---|---|
| Auth | `web/auth_middleware.py` | Supabase JWT bearer (header, WS subprotocol `morpheuswire-bearer.<jwt>`, or `?access_token=`). Share tokens grant read-only observer access. `/internal/*` requires `MORPHEUSWIRE_INTERNAL_SHARED_SECRET`. |
| Tenancy | `resolve_authorized_project_dir(owner_user_id, project_id)` | Every project route resolves the `user_projects` row for **this** user first; a miss is `404`; an `archived_v5` row is `410`. The backend uses the service-role key, so **RLS does not protect these routes — this function does.** |
| Projects | `web/routes/gateway_bridge_projects.py` | list (archived rows filtered out) / create / rename / delete / select / workspace / notify |
| Jobs | `gateway_bridge_jobs.py`, `sidecar_pipeline_jobs.py` (to move) | enqueue rows in `morpheuswire_pipeline_jobs`; cancel |
| Media | `gateway_bridge_media.py`, `gateway_bridge_covers.py`, `media_tools.py` | signed URLs, covers, frame/clip tools |
| Economy | `web/economy_api.py` | balance, estimates, packs, Stripe checkout and webhook |
| Account | `gateway_profile.py`, `gateway_privacy.py` | profile, consent, export, delete, legal docs from `legal/` |
| Static | `gateway_static.py` | SPA shell + hashed assets with correct cache headers |
| Health | `gateway_health.py` | `/health /healthz /ready /readyz /version /metrics` |
| Admin | `web/admin_console_api.py`, `web/admin_console/` | ~110 staff routes under `/{team_id}/…`, role-gated |

## Route families

- `/auth/*` — config, bootstrap, lookup, trial-invite redeem.
- `/bridge/projects…` — the Studio's project API (gateway-native).
- `/api/economy/*`, `/api/profile`, `/api/account/*`, `/api/legal/{doc}`.
- `/api/projects/{id}/{path}` and `/runtime/{id}/{path}` — **proxied to a
  per-project sidecar process today**; under the redesign these become ordinary
  gateway routers ([[Sidecar Retirement]]).
- `WS /runtime/{id}/ws/projects/{id}` — project event feed.
- `/share/projects/{token}` — read-only observer entry.
- `/{path}` — SPA fallback (registered last).

## Auth details that matter

- Tokens are verified by calling GoTrue `GET /auth/v1/user` with three retries.
  A GoTrue blip becomes `503 Retry-After: 2` for the user. Design: verify
  signatures locally against the project JWKS (`/auth/v1/.well-known/jwks.json`,
  cached), fall back to GoTrue only for revocation-sensitive routes (account
  delete, payments). This removes a whole class of retry screens (WP-6).
- `resolve_project_dir(project_id)` (no owner) scans every owner directory and
  is justified in code by slug unguessability. It exists only because the
  runtime proxy is reached without auth context. It disappears with the proxy.
  Until then it must not be used for any write.

## The sidecar today (to be retired)

`RuntimeManager` in `gateway_app.py` spawns `uvicorn web.sidecar_app` on a
loopback port per project (cap `MORPHEUSWIRE_RUNTIME_MAX_BACKENDS`=8, idle TTL
900 s), hydrates the project's files from Storage into `/data/projects/...`,
then proxies. Consequences: cold-start seconds on first chat or mutation,
process churn under load, pod-local state that other pods cannot see, and the
`502/503/504` "runtime starting / busy / restarted" responses. The replacement
is described in [[Sidecar Retirement]].

## Invariants

1. No route writes to pod disk anything that must survive the request.
2. Every project route authorizes through `user_projects` before touching
   Storage or jobs.
3. Every enqueue is idempotent on `(project_id, job_key, authoring_revision)`;
   a double click never creates two jobs.
4. Errors return problem details with a correlation id; the body never
   contains ports, paths or stack text.
5. Nothing blocks the event loop on a request path: no Story Atom graph open,
   file read, JSON decode of a file, `rglob`, `subprocess`, `time.sleep`,
   hashing of file bytes or advisory lock outside `asyncio.to_thread`
   (`AGENTS.md` rule 7; lint rule MW002 once WP-12 Part G lands).
6. Every request leaves one structured `gateway_request` log line: method,
   route template, status, duration, correlation id, user id, graph opens.

> [!todo] Gaps found by [[2026-09-04 Production Audit]] (fixes: [[WP-12 Production Readiness]])
> - Invariant 5 is still violated by hydrate and mirror disk I/O plus a
>   `time.sleep` lock poll on `/select`, list and workspace open (S-2), by
>   the media-tools routes' graph opens and `rglob` (S-3), and by the
>   gateway's own REST helper decoding any body size on the loop (S-9).
> - Closed 2026-09-04 (the same audit's LoopWatchdog stalls): the UI route
>   audit middleware rebuilt the whole UI phase report on the loop for every
>   Studio request (~1 s each), and the asset-index overlay resolved every
>   asset row against the decoded Story Atom graph on the loop inside the
>   project websocket refresh. Both now run in worker threads, the audit
>   coalesced per project (`web/ui_route_audit.py`,
>   `web/sidecar_asset_overlay.py`, `web/routes/reports.py`).
> - Invariant 6 does not exist yet: uvicorn runs with `access_log=False` and
>   there is no request-log middleware (O-1); the 2026-09-04 session-loss
>   incident could not be reconstructed server-side.
> - `/auth/lookup` is unauthenticated, reveals whether an email has an
>   account, and pages the whole GoTrue user list on the loop (A-3).
> - `/ready` probes PostgREST only; a rotated anon key stays green (S-7).
> - The Studio's sign-out uses supabase-js's global scope, which revokes every
>   session of the user on every device (S-1).

Related: [[Security and Multi-tenancy]] · [[Studio Frontend]] · [[Worker and Job Lifecycle]]
