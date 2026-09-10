---
aliases: [env vars, configuration, settings]
tags: [type/runbook, area/ops, project/morpheus-wire]
updated: 2026-09-10
source: .env.example · railway variables (names only)
---
# Environment Variables

`.env.example` is the annotated template and stays in the repo. This note is
the reference by concern. Values are never written here. The code reads ~370
distinct names today; WP-2 shrinks that to the ones below and introduces a
single typed settings module.

## Required in production (both services)

| Variable | Purpose |
|---|---|
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | Postgres/PostgREST, Auth, Storage. Service key is server-only. |
| `SUPABASE_PROJECT_ASSET_BUCKET` = `project-assets`, `SUPABASE_PROJECT_EXPORT_BUCKET` = `project-exports` | buckets |
| `SUPABASE_SIGNED_URL_TTL_SECONDS` (3600), `SUPABASE_ASSET_CACHE_CONTROL`, `SUPABASE_ASSET_PUBLIC_URLS` | delivery ([[Storage and CDN]]) |
| `MORPHEUSWIRE_SERVICE_ROLE` = `web` or `worker` | boot branch in `bin/start-service.sh` |
| `PORT` | 8000 on web; **8080 on worker** so the health check reaches the worker health server |
| `MORPHEUSWIRE_INTERNAL_SHARED_SECRET`, `MORPHEUSWIRE_REQUIRE_INTERNAL_SHARED_SECRET=1` | `/internal/*` guard; same value on every service; never a `VITE_` var |
| `MORPHEUSWIRE_ALLOWED_ORIGINS` | CORS allowlist |
| `MORPHEUSWIRE_PUBLIC_APP_URL` / `PUBLIC_APP_URL` | links in emails |
| `GITHUB_TOKEN` | build-time clone of the private Story Atom repo |
| `XAI_API_KEY`, `OPENAI_API`, `REPLICATE_API_TOKEN`, `ELEVENLABS_API_KEY` | providers; `OPENAI_API` serves only Story Atom wave 0.5 prompt expansion ([[Media Layer]]) |
| `OPENAI_REQUEST_TIMEOUT_SECONDS` | optional, forwarded to Story Atom; per-attempt window for the `openai-sol` tier (default 540 s), after which the vendor falls back to `grok-4.6` ([[Story Atom Runner]]) |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET` | payments |
| `SUPER_ADMIN_EMAILS`, `SUPPORT_EMAIL` | staff and contact |

## Worker tuning

| Variable | Default | Meaning |
|---|---|---|
| `WORKER_POLL_INTERVAL_MS` / `MORPHEUSWIRE_WORKER_POLL_SECONDS` | 2 s | claim loop cadence |
| `MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS` | 4 | jobs per worker process |
| `WORKER_STALE_JOB_SECONDS` / `MORPHEUSWIRE_WORKER_STALE_RUNNING_REQUEUE_SECONDS` | 600 | heartbeat age after which a running job is requeued |
| `MORPHEUSWIRE_WORKER_SYNC_INTERVAL_SECONDS` | 30 | mid-phase asset sync |
| `MORPHEUSWIRE_SYNC_CONCURRENCY`, `MORPHEUSWIRE_REFERENCE_CONCURRENCY`, `_FRAME_CONCURRENCY`, `_PAGE_CONCURRENCY` | | upload / render parallelism |
| `MORPHEUSWIRE_WORKER_ORIGIN` | `railway-prod` when hosted | stamps rows so local workers never claim hosted jobs |
| `MORPHEUSWIRE_WORKER_MAX_SAME_FAILURES`, `_MAX_TOTAL_FAILURES`, `_MAX_DISTINCT_SIGNATURES` | | circuit breaker thresholds |

## Economy

`MORPHEUSWIRE_ECONOMY_ENABLED` (true), `MORPHEUSWIRE_MEDIA_BILLING_MODE`,
`MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS` (5), `MORPHEUSWIRE_TRIAL_FRAME_CAP` (30),
`MORPHEUSWIRE_SIGNUP_BONUS_CREDITS` (75), `MORPHEUSWIRE_CREDIT_OVERDRAFT_FLOOR`.
The credit ↔ USD ratio is a constant in `core/financials.py`, not an env var —
see [[Financial Reconciliation]].

## Logging and observability

`MORPHEUSWIRE_LOG_LEVEL` (INFO), `MORPHEUSWIRE_LOG_JSON` (1),
`MORPHEUSWIRE_LOG_DIR` (unset in prod: stdout only), `MORPHEUSWIRE_BUILD_REVISION`
(from `RAILWAY_GIT_COMMIT_SHA`), `MORPHEUSWIRE_ALERTS_WEBHOOK_URL`,
`MORPHEUSWIRE_ALERTS_STALLED_THRESHOLD_MIN`, `OTEL_EXPORTER_OTLP_ENDPOINT`.
`MORPHEUSWIRE_METRICS_TOKEN` (unset: `/metrics` is public; set: the scraper sends it as a bearer),
`MORPHEUSWIRE_EXPOSE_API_DOCS` (`1` serves `/docs`, `/redoc`, `/openapi.json`; off by default).
Rate limits: `PROJECT_CREATE_RATE_LIMIT_*`, `COVER_UPLOAD_RATE_LIMIT_*`,
`BETA_SIGNUP_RATE_LIMIT_*`, `CONTACT_RATE_LIMIT_*`,
`MORPHEUSWIRE_AUTH_LOOKUP_RATE_LIMIT` (per-address `/auth/lookup` calls per minute, default 30).
Email: `RESEND_API_KEY`, `MORPHEUSWIRE_NOTIFY_FROM_EMAIL`, `MORPHEUSWIRE_APP_URL`,
`MORPHEUSWIRE_NOTIFY_DEDUP_TTL_SECONDS`, `MORPHEUSWIRE_GATE_REMINDER_SWEEP_SECONDS` (worker, default 1800).

## Story engine and vendor

`MORPHEUSWIRE_STORY_ENGINE` = `storyatom` (the only valid value),
`STORY_ATOM_REF` (Railway override of the pin file — **must stay unset**),
`vendors/STORY_ATOM_REF` (the pin, a file not a variable).

## Flags being retired (present in Railway today, remove with WP-2)

Dead since the 2026-09-03 cutover (v5 engine and spatial lane removed):
`MORPHEUSWIRE_GRAPH_SCHEMA`, `MORPHEUSWIRE_GRAPH_SOURCE`,
`MORPHEUSWIRE_MANIFEST_AUTHORING_FORMAT`, `MORPHEUSWIRE_MANIFEST_SKELETON_MAX_OUTPUT_TOKENS`,
`MORPHEUSWIRE_STAGE1_MODE`, `MORPHEUSWIRE_STAGE_CONTRACTS_REQUIRED`,
`MORPHEUSWIRE_WORKFLOW_LEDGER`, `MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE`,
`MORPHEUSWIRE_PREFERRED_SPATIAL`, `MORPHEUSWIRE_SPATIAL_BACKEND`,
`MORPHEUSWIRE_NATIVE3D_REQUIRED`, `MORPHEUSWIRE_FRAME_SPATIAL_REFERENCE`,
`MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE`, `MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE`,
`MORPHEUSWIRE_MAPCOG_URL`, `MORPHEUSWIRE_MAPCOG_TOKEN`,
`MORPHEUSWIRE_FULL_PIPELINE_OBSERVABILITY`, `MORPHEUSWIRE_FULL_PIPELINE_OUTPUTS_REPORTS`,
`MORPHEUSWIRE_IMPROVEMENT_CAPTURE` (worker-internal only), `MORPHEUSWIRE_LLM_PROVIDER`,
`DEEPSEEK_API`, `DEEPSEEK_API_KEY`, `MORPHEUSWIRE_DEEPSEEK_MIN_MAX_TOKENS`,
`ENABLE_INLINE_WORKER`, `SERVICE_MODE`, `MORPHEUSWIRE_RUNTIME_MAX_BACKENDS`,
`MORPHEUSWIRE_RUNTIME_IDLE_TTL_SECONDS` (with the sidecar).

**Legacy duplicates to delete now** (the `SCREENWIRE_*` prefix is dead code):
`SCREENWIRE_ALLOWED_ORIGINS`, `SCREENWIRE_EXECUTION_MODE`, `SCREENWIRE_LOG_DIR`,
`SCREENWIRE_LOG_JSON`, `SCREENWIRE_LOG_LEVEL`, `SCREENWIRE_PROJECTS_ROOT`,
`SCREENWIRE_SERVICE_ROLE`, `SCREENWIRE_WEB_DIST_DIR`, and the duplicated
`SUPABASE_MORPHEUSWIRE_PROJECT_*` / `MORPHEUSWIRE_SUPABASE_*` key copies once
code reads only the canonical `SUPABASE_*` names.

## Media steering (live flag, plus WP-10)

`MORPHEUSWIRE_PRIOR_FRAME_REF` (worker pins `0`): the global prior-frame
reference ladder in `pipeline/handlers/reference_pack.py`; **kept**, it is
live media behaviour ([[WP-2 Configuration and Schema Hygiene]] part B).
Planned with [[WP-10 Director Agents and Callsheet]]: `MORPHEUSWIRE_FRAME_DIRECTOR` and
`MORPHEUSWIRE_CLIP_DIRECTOR` (default `0` until the canary prices the calls),
read by the media CLI process; with both off the submitted prompts are
byte-identical to today ([[ADR-009 Director agents steer prompts on the Morpheus side]]).

## GitHub Actions (CI and post-deploy probe)

These are **repository secrets**, not Railway variables. Missing any of them
fails the job before product tests run. Names and purpose: [[Deploy]].

| Secret | Job |
|---|---|
| `STORY_ATOM_READ_TOKEN` | CI backend (private Story Atom pin checkout) |
| `RAILWAY_TOKEN` | Post-deploy probe (`railway logs`) |
| `TEST_ACCOUNT_USER` / `TEST_ACCOUNT_PASSWORD` | Post-deploy Playwright smoke (dedicated account) |

`GITHUB_TOKEN` on Railway is build-time clone of Story Atom. It is not a
substitute for `STORY_ATOM_READ_TOKEN` in GitHub Actions.

## Local placement (same architecture)

Loopback bind, `VITE_API_URL`, scratch `MORPHEUSWIRE_PROJECTS_ROOT` /
`MORPHEUSWIRE_LOG_DIR`, and `MORPHEUSWIRE_WORKER_ORIGIN=local-dev`. See
[[Local Development]] and [[ADR-011 One runtime architecture]].

`MORPHEUSWIRE_LOCAL_DEV` is not a workflow switch (do not set).
`MORPHEUSWIRE_LOCAL_DEV_AUTH` is emergency fake login on loopback, default off.
`MORPHEUSWIRE_DENY_QUEUE_CLAIMS` is an emergency claim stop.
`MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE` and `MORPHEUSWIRE_ENABLE_PACKAGE_SMOKE`
are CI fixtures, not local operation mode.
`MORPHEUSWIRE_ALLOW_NETWORK_TESTS`.

Related: [[Topology and Deployment]] · [[Deploy]] · [[Local Development]]
