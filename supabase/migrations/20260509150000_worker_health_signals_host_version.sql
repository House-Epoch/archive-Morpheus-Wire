-- Add host_id and version columns to worker_health_signals for Admin Console v2
-- Worker Fleet and Deployments tabs.

alter table public.worker_health_signals
    add column if not exists host_id text,
    add column if not exists version text;

create index if not exists idx_worker_health_host_id
    on public.worker_health_signals (host_id)
    where host_id is not null;

create index if not exists idx_worker_health_version
    on public.worker_health_signals (version)
    where version is not null;
