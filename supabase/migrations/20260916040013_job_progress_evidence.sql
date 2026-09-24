create table if not exists public.morpheuswire_job_progress_evidence (
    job_id uuid not null references public.morpheuswire_pipeline_jobs(id) on delete cascade,
    attempt_id text not null,
    worker_id text not null,
    phase integer,
    wave text,
    operation text,
    last_heartbeat_at timestamptz not null default timezone('utc', now()),
    last_progress_at timestamptz not null default timezone('utc', now()),
    last_checkpoint_at timestamptz,
    checkpoint_version bigint not null default 0,
    progress_sequence bigint not null default 0,
    provider_request_state text,
    provider_last_activity_at timestamptz,
    output_count bigint not null default 0,
    usage_event_count bigint not null default 0,
    progress_signature text,
    evidence jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default timezone('utc', now()),
    updated_at timestamptz not null default timezone('utc', now()),
    primary key (job_id, attempt_id)
);
create index if not exists idx_morpheuswire_job_progress_evidence_heartbeat on public.morpheuswire_job_progress_evidence (last_heartbeat_at);
create index if not exists idx_morpheuswire_job_progress_evidence_progress on public.morpheuswire_job_progress_evidence (last_progress_at);
alter table public.morpheuswire_job_progress_evidence enable row level security;
grant all on table public.morpheuswire_job_progress_evidence to service_role;
comment on table public.morpheuswire_job_progress_evidence is 'Durable heartbeat and semantic progress evidence per pipeline job attempt; elapsed runtime alone never determines failure.';
