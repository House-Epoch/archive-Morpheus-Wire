---
aliases: [security, tenancy, multi-tenant, authorization]
tags: [type/concept, area/security, project/morpheus-wire]
updated: 2026-09-03
source: web/auth_middleware.py · web/gateway_app.py · persistence/client.py · supabase/migrations
---
# Security and Multi-tenancy

## Identity

- Users authenticate with Supabase Auth (email link). The browser holds a JWT
  and the anon key only.
- The gateway verifies the bearer token. Today: GoTrue `GET /auth/v1/user`
  (three retries, `503 Retry-After: 2` on a blip). Design: verify the JWT
  signature locally against the project JWKS with a cached key set, and call
  GoTrue only for revocation-sensitive routes (account deletion, payments).
- Token carriers: `Authorization: Bearer`, WebSocket subprotocol
  `morpheuswire-bearer.<jwt>`, `?access_token=` for media redirects.
- Share links (`X-Share-Token`) grant read-only observer access to one project;
  every mutating verb is rejected before it reaches project code.
- Staff roles come from `access_grants` (`current_app_role()`); super admins
  from `SUPER_ADMIN_EMAILS`.
- The Admin console is restricted to `admin` and `super_admin`. Non-admin
  roles, including `promoter`, receive no console navigation capability and
  are denied by the console API boundary. Custom permissions do not override
  this role requirement. Direct console links return non-admin users to Studio.
- An administrator without a team can use account-wide wallet and health
  tools. Team-dependent pages report the missing team instead of waiting
  indefinitely; this does not grant additional server permissions.

## Tenancy model

| Layer | Mechanism | Status |
|---|---|---|
| Postgres (browser) | RLS on every table, `auth.uid()` owner policies | in place; only Auth and one staff channel use it |
| Postgres (services) | **service-role key bypasses RLS**; ownership enforced in code via `resolve_authorized_project_dir(owner_user_id, project_id)` → `user_projects` row or 404 | in place on every gateway project route |
| Storage | private buckets; signed URLs minted only after the ownership check; object keys prefixed by owner and project | in place |
| Job queue | rows carry `owner_user_id`; the worker acts as the system, not the user; spend is attributed to the actor who approved the gate | in place |
| Internal APIs | `MORPHEUSWIRE_INTERNAL_SHARED_SECRET` on `/internal/*`; never exposed to the browser | in place |

> [!danger] `resolve_project_dir(project_id)` without an owner scans every owner
> directory and relies on slug unguessability. It exists only for the per-project
> runtime proxy that has no auth context. It must never authorize a write, and
> it is deleted with the sidecar ([[Sidecar Retirement]]).

## Multi-pod correctness (what "production ready" requires)

| Hazard today | Fix |
|---|---|
| Write leases are in-memory (`web/gateway_write_leases.py`) — two web pods both grant a lease | move to `morpheuswire_write_leases` rows with expiry ([[Durable State Migration]]) |
| Per-project sidecar is a child of one pod; `/runtime/*` needs sticky routing nothing provides | retire the sidecar |
| Circuit-breaker state per process | acceptable for provider breakers; job quarantine is already on the row |
| Gate approvals and spend vouchers on pod disk | durable rows; vouchers uploaded synchronously before the gate returns |
| `_PROJECT_ROWS_CACHE` and snapshot caches per process | TTL ≤ 20 s and invalidated by the writer's own pod; acceptable |

## Secrets and headers

- Secrets live in Railway service variables; `.env.example` documents names only.
- Error bodies never contain ports, paths or stack text; every error carries a
  correlation id (`core/correlation.py`).
- Security headers middleware sets CSP, HSTS, `X-Frame-Options`,
  `X-Content-Type-Options`, referrer and permissions policies.
- Body size is bounded (`MORPHEUSWIRE_MAX_BODY_BYTES`); rate limits protect
  project creation, cover upload, beta signup and contact.
- Provider content is never captured without a current consent row
  (`morpheuswire_improvement_consent_events`); the flag is process-local and
  rechecked at insert.

## Data lifecycle

Account export and deletion are gateway routes (`/api/account/export`,
`DELETE /api/account`) with an audit row per delete. Legal documents are
served from `legal/` and gated by the consent screen.

Related: [[Gateway]] · [[Data Model]] · [[Sidecar Retirement]]
