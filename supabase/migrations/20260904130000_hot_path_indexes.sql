-- Hot-path indexes (2026-09-04 Production Audit § Latency, index-gap list;
-- docs/02-redesign/WP-12 Production Readiness.md Part E).
--
-- Each of these queries runs on a poll or a sweep and had no index leading
-- with its filter column:
--   * the sidecar worker feed reads pipeline_jobs by status every 2 s and
--     the gateway's stalled-project sweep by status + updated_at;
--   * the staff outbox publisher selects unpublished rows every 2 s from a
--     PK-only table;
--   * the worker feed reads worker_health_signals by service_name + updated_at;
--   * every settlement sums usage_jobs by project + run;
--   * the payment reconcile loop scans pending/processing orders by updated_at.
-- morpheuswire_project_assets (project_id, logical_path) already has a unique
-- constraint, which serves the signed-URL route's ordered read.

create index if not exists idx_morpheuswire_pipeline_jobs_status_created
    on public.morpheuswire_pipeline_jobs (status, created_at);

create index if not exists idx_morpheuswire_pipeline_jobs_status_updated
    on public.morpheuswire_pipeline_jobs (status, updated_at);

create index if not exists idx_morpheuswire_outbox_events_unpublished
    on public.morpheuswire_outbox_events (created_at)
    where published_at is null;

create index if not exists idx_worker_health_signals_service_updated
    on public.worker_health_signals (service_name, updated_at desc);

create index if not exists idx_morpheuswire_usage_jobs_project_run_created
    on public.morpheuswire_usage_jobs (project_id, run_id, created_at);

create index if not exists idx_morpheuswire_payment_orders_open_updated
    on public.morpheuswire_payment_orders (updated_at)
    where status in ('pending', 'processing');
