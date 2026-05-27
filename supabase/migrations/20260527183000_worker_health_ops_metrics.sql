-- Add Admin Console operations metrics to worker heartbeats.

alter table public.worker_health_signals
    add column if not exists slots_active int,
    add column if not exists slots_free int,
    add column if not exists slots_backoff int,
    add column if not exists queue_depth int,
    add column if not exists avg_wait_seconds numeric,
    add column if not exists eta_seconds numeric,
    add column if not exists heartbeat_metadata jsonb not null default '{}'::jsonb;

create index if not exists idx_worker_health_queue_depth
    on public.worker_health_signals (queue_depth)
    where queue_depth is not null;
