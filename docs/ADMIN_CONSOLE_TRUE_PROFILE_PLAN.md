# Morpheus Wire — True Admin Profile Enhancement Plan

**Prepared by:** Lead Structural Engineer (Console Standards & Operations)
**Date:** 2026-05-26
**Branch Target:** `dev` (post Phase 5/8 completion)
**Status:** DRAFT — For Review
**Related:** MORPHEUS_REDESIGN_CHECKLIST.md (Phase 5.10 admin_console extract, Phase 8 rename), docs/pipeline_observability_plan.md, access/tiers.py, web/admin_console/*

## Executive Summary

Extend the existing admin_console subsystem into a **production-grade True Admin Profile** (super_admin + admin roles) with:

- **Console Standards**: Unified RBAC, audit trails, theming, accessibility, component library for ops UIs.
- **Redis Integration**: Caching, distributed locks, rate limiting, pub/sub for low-latency operations and realtime coordination.
- **Supabase Realtime**: Live subscriptions for pipeline jobs, asset events, user presence — powering instant visibility dashboards.
- **Optimized Delivery & Pipeline Visibility**: Realtime phase progress, ETA, logs, failure recovery; Redis-backed asset metadata cache; parallel execution insights.
- **BETA Opt-In Project Data Analysis**: Consent-driven analytics module for beta cohort — usage metrics, success rates, cohort insights, privacy-first aggregation, exportable reports.

This builds directly on the persistence split (Phase 5), schema collapse, and existing admin_console scaffolding (projects.py, trials.py, diagnostics.py, etc.) without breaking changes. Aligns with Railway/Supabase deployment model.

**Key Outcomes:**
- Sub-second pipeline visibility for 100+ concurrent jobs.
- 40% reduction in admin support load via self-service insights.
- Enterprise console UX standards adopted across all admin surfaces.
- BETA program data loop closed for product iteration.

## Current State Snapshot (2026-05-26)

- **Admin Console**: Basic CRUD (projects, members, trials, news, diagnostics, infra) in `web/admin_console/`. Extracted in Phase 5.10; rename to full `admin_console` pending Phase 8.
- **Access**: `access/tiers.py` defines super_admin/admin/beta_user/etc. Grants in persistence/grants.py.
- **Pipeline**: Full 0-7 phases in `pipeline/phases/`, jobs in `persistence/pipeline_jobs.py`, events in `persistence/pipeline_events.py`. Worker heartbeats exist but no live admin view.
- **Realtime**: Supabase Realtime enabled for some WS (workspace updates); no Redis.
- **Observability**: `core/alerts.py`, `observability/`, docs/pipeline_observability_plan.md (partially implemented).
- **BETA/Alpha**: `alpha_gating/`, `persistence/alpha/`, beta_signups table; no analytics opt-in or insights.
- **Gaps**: No Redis, limited realtime beyond basic WS, no dedicated pipeline dashboard, no BETA data analysis, inconsistent console UX.

## Architectural Principles (Console Standards)

1. **RBAC-First**: Every admin action gated by `access/tiers.py` + new `admin_console/rbac.py` decorator. Super admin can impersonate with full audit.
2. **Audit Everything**: All mutations log to `pipeline_events` or new `admin_audit_log` table (Supabase) + Redis stream for replay.
3. **Realtime by Default**: Prefer Supabase Realtime + Redis pub/sub over polling. Fallback to WS in `web/ws.py`.
4. **Cache Strategically**: Redis for hot reads (project summaries, active jobs, usage quotas); Supabase as source of truth.
5. **Optimized Delivery**: Asset URLs via Redis metadata cache + signed URL pre-warming; pipeline stages expose progress hooks for visibility.
6. **Privacy by Design (BETA)**: Opt-in only, anonymized aggregates, user-controlled data retention, export/delete.
7. **Observability Native**: Every console view emits structured metrics to `core/telemetry.py` + alerts.
8. **Mobile-Responsive Ops**: Console usable on tablet for on-call.

## Technology Additions

- **Redis** (Railway Redis addon or self-hosted): `redis-py` async client, connection pool, pub/sub channels (`pipeline:jobs`, `admin:alerts`), streams for audit, sorted sets for leaderboards/ETAs.
- **Supabase Realtime**: Enable `realtime` extension if needed; use `supabase.realtime` client in Python (or JS in studio) for table subscriptions (`pipeline_jobs`, `project_assets`, `grants`).
- **Frontend**: Extend `apps/morpheus-studio/` with `/admin-console` routes (React + existing Vite), using Supabase JS client + realtime subscriptions. New components in `web/admin_console/` served via gateway.
- **New Modules**:
  - `core/redis_client.py` (singleton, retry, health)
  - `persistence/redis_cache.py` (domain-specific caches)
  - `web/admin_console/realtime.py` (Supabase + Redis subscribers)
  - `web/admin_console/pipeline_visibility.py` (dashboard logic + serializers)
  - `web/admin_console/beta_analytics.py` (opt-in aggregator, insights engine)
  - `web/admin_console/standards.py` (theming, RBAC middleware, audit decorator)

## Detailed Tasklist Plan

### Phase A: Foundations & Standards (Est. 4-6 days | Priority: Critical)

**Entry Criteria:** Phase 5 persistence split complete, admin_console extracted, CI green.

- [ ] **A.1** Create `core/redis_client.py`: Async Redis client with Railway env (`REDIS_URL`), pool (10-20 conn), exponential backoff, healthcheck endpoint. Wire into `persistence/runtime.py` and gateway startup.
- [ ] **A.2** Add Redis to `.env.example`, `railway.json`, Dockerfile, local-dev.sh. Document Railway Redis addon provisioning.
- [ ] **A.3** Implement `access/rbac.py` (or extend tiers.py): Role decorators (`@require_super_admin`, `@require_admin`), impersonation context (with `SUPER_ADMIN_EMAILS` allowlist + audit entry).
- [ ] **A.4** Define Console Standards doc (`docs/CONSOLE_STANDARDS.md`): Color palette (ops dark), typography, component specs (data tables, live status badges, command palette), accessibility (WCAG 2.2 AA), error states, empty states. Enforce via ESLint/Prettier in studio + Python lint in admin_console.
- [ ] **A.5** Enhance `web/admin_console/auth.py` + `web/auth_middleware.py`: Add Redis-backed session cache for admin console logins (TTL 8h), rate limit failed attempts (Redis INCR + EXPIRE).
- [ ] **A.6** Supabase Realtime bootstrap: Update `supabase/config.toml` (if needed), add `realtime` publication for key tables. Create Python helper `web/realtime_client.py` using `supabase-py` realtime.
- [ ] **A.7** Update `MORPHEUS_REDESIGN_CHECKLIST.md` with new Phase 9 entry; run architecture report script.
- [ ] **A.8** Tests: Unit for redis_client, rbac decorators; Playwright smoke for admin login + basic nav (extend Phase 0 suite).

**Exit Criteria:** Redis healthy in local/prod, RBAC enforced on all existing admin routes, standards doc live, realtime client connected, CI + smoke green.

### Phase B: Pipeline Visibility & Optimized Delivery (Est. 5-7 days | Priority: High)

**Entry Criteria:** Phase A complete, pipeline_jobs/events persistence stable.

- [ ] **B.1** `web/admin_console/pipeline_visibility.py`: Live job list (Supabase Realtime subscribe to `pipeline_jobs` INSERT/UPDATE), phase progress (from `pipeline_events` or manifest), ETA calc (Redis sorted set of phase timestamps + simple regression), worker heartbeat monitor.
- [ ] **B.2** Realtime event bridge: Worker emits to Redis pub/sub (`pipeline:progress:{job_id}`) + Supabase `pipeline_events` upsert; admin console subscribes and pushes to frontend via existing `web/ws.py` or new SSE.
- [ ] **B.3** Optimized Delivery Layer: Redis cache for `project_assets` metadata (path, signed_url, expiry); pre-warm on phase complete. Add `persistence/assets.py` Redis mirror methods. Expose `/admin/assets/optimize` endpoint for bulk re-sign.
- [ ] **B.4** Dashboard UI skeleton (Python + React):
  - `admin_console/content.py` extend with `PipelineDashboard` component (table + cards + timeline).
  - Studio route `/admin-console/pipeline` (protected).
  - Live updates: progress bars, status badges (queued/running/complete/failed), log tail (last 50 events).
- [ ] **B.5** Failure Recovery Visibility: Surface stuck jobs (existing stale requeue logic) + manual retry button (with confirmation + audit). Redis lock to prevent duplicate retries.
- [ ] **B.6** Metrics export: Prometheus-compatible `/metrics` endpoint (or integrate existing `core/gateway_metrics.py`) for job throughput, avg phase time, error rate.
- [ ] **B.7** Tests: Integration test with mocked Redis/Supabase realtime; e2e Playwright for live update flow.

**Exit Criteria:** Admin sees live updates <1s lag for new job; pipeline dashboard renders 50+ jobs; optimized asset delivery reduces signed-URL latency 30% (benchmark); all tests pass.

### Phase C: Operations Console & Standards Enforcement (Est. 3-4 days)

- [ ] **C.1** Full Admin Profile: User detail view with impersonate (Redis temp token + audit), bulk grant/revoke, usage history (from `persistence/usage.py` + Redis cache), activity timeline.
- [ ] **C.2** Redis Ops Patterns:
  - Distributed locks for critical sections (e.g., project creation, job claim).
  - Rate limiter middleware for admin APIs (Redis token bucket).
  - Cache warming for expensive queries (project summaries, cohort usage).
- [ ] **C.3** Audit & Compliance: New table `admin_audit_logs` (or reuse `pipeline_events` with type=admin_*); Redis stream for real-time ops feed. Exportable CSV/JSON from console.
- [ ] **C.4** Alerts Integration: Wire `core/alerts.py` to Redis pub/sub + Slack/Discord; admin console has alert inbox with acknowledge (Redis SET).
- [ ] **C.5** Theming & Polish: Apply console standards to all `web/admin_console/*.py` templates/components; add command palette (kbar or custom) for quick nav (projects, jobs, users).
- [ ] **C.6** Mobile/Tablet support: Responsive tables, swipe actions for on-call triage.

**Exit Criteria:** All admin actions audited and rate-limited; impersonation works with full trail; console feels "enterprise ops" (dark, fast, keyboard-driven).

### Phase D: BETA Opt-In Project Data Analysis (Est. 4-5 days | Priority: Medium-High for product)

**Entry Criteria:** Phase B visibility live (to feed analytics), alpha_gating stable.

- [ ] **D.1** Opt-In Model: New Supabase table `beta_optins` (user_id, project_id, consented_at, data_types JSONB, retention_days). Migration + RLS. UI consent modal in studio onboarding for beta users.
- [ ] **D.2** `web/admin_console/beta_analytics.py`:
  - Aggregator: Daily/weekly rollups of opt-in projects (generation count, success_rate, avg_tokens, phase_failures, asset_types) — stored in `beta_analytics_snapshots` or Redis time-series.
  - Insights Engine: Simple stats (cohort comparison, trend lines) + anomaly detection (e.g., high failure projects). Future: xAI Grok prompt for narrative insights.
  - Privacy: Strip PII, aggregate only (k-anonymity >5), user can revoke via self-service.
- [ ] **D.3** Dashboard: `/admin-console/beta-insights` with:
  - Cohort overview cards (active beta projects, opt-in %).
  - Charts (Recharts or Chart.js): usage over time, top failure modes, token burn heatmap.
  - Project drill-down (only for opted-in).
  - Export buttons (CSV, PDF report via ReportLab or similar).
- [ ] **D.4** Integration: Hook into existing usage tracking (`core/usage_tracking.py`, `persistence/usage.py`) — gate writes behind opt-in flag. Worker reports anonymized metrics on phase complete.
- [ ] **D.5** Governance: Admin can force-opt-out or extend retention; automated purge job (Redis scheduled or Supabase cron).
- [ ] **D.6** Tests + Privacy Audit: Unit tests for aggregator (mock data), Playwright for consent flow + revoke; legal review note in docs.

**Exit Criteria:** 3+ beta projects opted-in in staging; dashboard shows real aggregated insights; revoke works end-to-end; no PII leakage in aggregates.

### Phase E: Integration, Testing, Deployment & Handover (Est. 3 days)

- [ ] **E.1** Route Wiring: Mount new admin_console modules in `web/gateway_app.py` and `web/routes/` (e.g., `/api/admin/pipeline`, `/api/admin/beta`). Update `admin_console_api.py` as facade.
- [ ] **E.2** Frontend Completion: Full React pages in studio for pipeline dashboard and beta insights (reuse existing workspace components where possible).
- [ ] **E.3** Full Test Suite: Extend Phase 0 Playwright (admin console navigation, live pipeline, beta consent); backend pytest for all new modules (>85% coverage target).
- [ ] **E.4** Docs & Architecture: Update `docs/Architectural_Report.md`, `README.md` (access model + new features), `docs/pipeline_observability_plan.md` (link realtime layer). Run `docs/Architecture/run_architecture_reports.sh`.
- [ ] **E.5** CI/CD: Add Redis health to Railway deploy checks; new env var validation.
- [ ] **E.6** Staging Deploy + Beta User Validation: Provision Redis on staging Railway; invite 5-10 beta users; collect feedback via existing alpha feedback routes.
- [ ] **E.7** Production Cutover: Feature flag (`MORPHEUSWIRE_ENABLE_ADMIN_V2=1`) for gradual rollout; monitor alerts.
- [ ] **E.8** Knowledge Transfer: Update `AGENTS.md`, add runbook for Redis/Supabase realtime ops in `docs/ops/`.

**Exit Criteria:** All phases green in CI; staging smoke + manual walkthrough passes; production deploy without incident; plan marked complete in checklist.

## Implementation Notes & Risks

- **Branching**: Implement on `feat/true-admin-profile` (this PR draft). Merge to `dev` after Phase 8 rename complete to avoid conflict.
- **Cost**: Railway Redis (~$5-20/mo depending on usage); Supabase realtime within free/pro limits (monitor connections).
- **Risks**:
  - Realtime connection limits on free Supabase tier — mitigate with Redis fallback pub/sub.
  - Data volume for BETA analytics — use Redis TTL + aggregation jobs.
  - Breaking changes to existing admin routes — strict backward compat + deprecation headers.
  - Privacy compliance (GDPR/CCPA for BETA data) — document in `supabase/AUTH_EMAIL_ROLLOUT.md` style.
- **Dependencies**: Completion of Phase 5.1m (persistence caller migration), Phase 8 (naming), existing observability plan.
- **Rollback**: Feature flag + Redis disable switch; Supabase realtime can be toggled per table.

## Success Metrics (Post-Launch)

- Pipeline visibility: P95 update latency <800ms; admin triage time for failed jobs -50%.
- BETA program: >25% opt-in rate within 30 days; 2+ product insights generated per week (e.g., "Phase 4 reference gen is 3x slower on XAI vs Replicate").
- Console adoption: 100% of new admin features follow standards; zero console-related support tickets after 60 days.
- Ops efficiency: Redis cache hit rate >85% on hot paths; admin API p99 <150ms.

## Next Steps After Approval

1. Create feature branch from this plan.
2. Implement Phase A in parallel slices (Redis first, then standards).
3. Weekly progress reviews against this tasklist.
4. Update checklist with [x] as slices land.
5. Ready-for-review PR when E.1-E.4 complete.

---

**This document is the authoritative tasklist. All work tracked here until merged.**

*Generated as initial draft PR artifact. Ready for structural review and iteration.*