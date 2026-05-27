# Ops Panel Redis Metrics Work Plan Checklist

Date opened: 2026-05-27
Base branch: `dev`
Status: planning checklist for implementation PRs

## Canonical Naming Guardrails

- UI, route labels, and documentation should say **Admin Console**.
- Runtime data tables, ledgers, and RPCs should use `morpheuswire_*`, including `claim_morpheuswire_pipeline_job`.
- `/api/team` is compatibility-only. New internal operations routes should use `/api/admin` or an explicit Admin Console namespace behind a feature flag.
- Use `adminconsole_*` only for Admin Console-owned projections or control-plane tables.
- Do not reintroduce retired pre-rename identifiers in new code, docs, comments, migrations, tests, or PR text.

## Goals

- Evolve the existing Admin Console into the primary operations control panel for humans and AI diagnostic agents.
- Add Redis as an optional server-side control plane for caches, rate limits, leases, gauges, and internal pub/sub.
- Deepen durable Supabase observability with frame-level runs, cost velocity, failure rollups, and trace IDs.
- Improve live project status with targeted Supabase Realtime subscriptions while keeping custom WebSockets for true runtime interaction.
- Raise test realism around diagnostics, Redis degradation, multi-process coordination, and AI-agent-facing contracts.

## Phase 0 - Foundations, Admin Console Baseline, And Tests

- [ ] Add lightweight feature flags for new Admin Console routes, Redis paths, and live subscription rollout.
- [ ] Add `web/admin_console/ops.py` or equivalent Admin Console-owned operations module.
- [ ] Register new internal ops routes through `web/admin_console_api.py` or a sub-router included from `web/admin_console/api.py`.
- [ ] Preserve compatibility routes only where existing clients still require them.
- [ ] Seed a Global Error Tickets Queue from existing diagnostic report and error aggregation primitives.
- [ ] Add initial Service Health Cards for version/build, Supabase/PostgREST latency, worker heartbeat freshness, and gateway health.
- [ ] Add read-only AI Agent Shared Budget gauge backed by `morpheuswire_token_usage` attribution.
- [ ] Enhance worker heartbeat payloads with slot, queue depth, backoff, and ETA inputs.
- [ ] Emit structured `circuit_breaker_quarantined` events.
- [ ] Audit and wire `trace_id` propagation across gateway, worker, events, usage, and diagnostics.
- [ ] Add a minimal `/metrics` Prometheus text endpoint from current collectors.
- [ ] Add diagnostic token round-trip tests for Markdown and JSON responses.
- [ ] Add contract tests for new Admin Console ops JSON shapes.
- [ ] Add a Redis-absent degradation profile to the live probe or test harness.
- [ ] Refresh architecture reports with `bash docs/Architecture/run_architecture_reports.sh`.

## Phase 1 - Redis Control Plane

- [ ] Add Redis client dependency and optional configuration through `REDIS_URL`.
- [ ] Implement `persistence/redis_client.py` with async connection management, health checks, retries, and graceful fallback.
- [ ] Add hybrid cache behavior for hot Supabase reads with memory -> Redis -> DB lookup.
- [ ] Move Admin Console snapshot cache to the hybrid cache path.
- [ ] Move diagnostic rate limiting to Redis when available.
- [ ] Add distributed lease primitives for write fencing and idempotency support.
- [ ] Publish worker heartbeat and cache invalidation signals through Redis pub/sub.
- [ ] Surface Redis reachability and latency in `/ready` and Admin Console diagnostics.
- [ ] Load test claim, cache, and lease paths with simulated multi-replica behavior.

## Phase 2 - Live Status Enhancements

- [ ] Add targeted Supabase Realtime subscriptions in the studio for `morpheuswire_pipeline_jobs`.
- [ ] Add targeted subscriptions or aggregated views for `morpheuswire_pipeline_events` where churn and RLS allow it.
- [ ] Add project graph snapshot live updates where RLS allows.
- [ ] Reduce polling on surfaces covered by Realtime or Redis-relayed updates.
- [ ] Keep custom WebSockets for bidirectional runtime needs such as timeline, chat, and sidecar interaction.
- [ ] Measure Supabase read QPS and UI freshness before and after rollout.

## Phase 3 - Deep Metrics And Dashboards

- [ ] Add `morpheuswire_frame_runs` migration.
- [ ] Write frame-run records from worker and Phase 5/6 generation paths.
- [ ] Add cost velocity RPC or materialized projection.
- [ ] Add failure signature rollups such as `morpheuswire_failure_signatures_24h`.
- [ ] Add data-quality checks for project graph snapshots.
- [ ] Build Admin Console dashboard surfaces for worker utilization, top failures, data quality, cost velocity, AI shared token budget, and Railway health.
- [ ] Complete OTel coverage for custom Supabase requests, LLM calls, media operations, and worker lifecycle.
- [ ] Wire first-pass in-app and Slack alerts for cost velocity, failure spikes, and worker degradation.

## Phase 4 - Performance And Hardening

- [ ] Profile parser, prompt assembly, and media paths under realistic project load.
- [ ] Add or tune JSONB indexes for graph snapshot and data-quality queries.
- [ ] Validate two gateway replicas plus one worker without duplicate claims, lost leases, or stale cache reads.
- [ ] Define SLOs for queue wait, frame generation, diagnostics availability, and Admin Console freshness.
- [ ] Document rollback for Redis, Realtime subscriptions, and new Admin Console routes.
- [ ] Update `docs/API_REFERENCE.md`, `docs/AGENT_READ_HERE_FIRST/`, and `docs/PROJECT_STATUS/ACTIVE_OBJECTS.md`.
- [ ] Refresh architecture reports after substantial implementation changes.

## PR Gates

- [ ] Naming scan passes for retired identifiers in newly touched source and docs.
- [ ] Targeted unit tests pass.
- [ ] Live probe covers Redis-disabled behavior before Redis rollout is enabled.
- [ ] Architecture report refresh is included when architecture or workflow changes.
- [ ] Railway and Supabase smoke validation is run before marking implementation PRs ready for review.
