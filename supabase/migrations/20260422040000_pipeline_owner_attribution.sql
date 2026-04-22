-- Auth architecture phase 2 (plan A3 in CONCURRENCY_ROADMAP.md).
--
-- Stamp pipeline writes with the requesting user's id + email so the
-- audit trail in screenwire_pipeline_jobs / screenwire_pipeline_events
-- shows who triggered each row instead of being anonymous.
--
-- The columns are nullable + free-text (no FK to auth.users) on purpose:
-- a worker subprocess writing without a forwarded user context (cron
-- catchup, supabase_pipeline_worker fallback) should still succeed and
-- just leave them blank. The constraint we want is "stamp it when we
-- have it", not "fail if we don't".

alter table public.screenwire_pipeline_jobs
    add column if not exists owner_user_id uuid,
    add column if not exists owner_email citext;

alter table public.screenwire_pipeline_events
    add column if not exists owner_user_id uuid,
    add column if not exists owner_email citext;

create index if not exists idx_screenwire_pipeline_jobs_owner_user
    on public.screenwire_pipeline_jobs (owner_user_id)
    where owner_user_id is not null;

create index if not exists idx_screenwire_pipeline_events_owner_user
    on public.screenwire_pipeline_events (owner_user_id)
    where owner_user_id is not null;

comment on column public.screenwire_pipeline_jobs.owner_user_id is
    'Set by sidecar from X-Screenwire-User-Id header (CONCURRENCY_ROADMAP A3). Null for worker-initiated rows.';
comment on column public.screenwire_pipeline_jobs.owner_email is
    'Set by sidecar from X-Screenwire-User-Email header (CONCURRENCY_ROADMAP A3). Null for worker-initiated rows.';
comment on column public.screenwire_pipeline_events.owner_user_id is
    'Set by sidecar from X-Screenwire-User-Id header (CONCURRENCY_ROADMAP A3). Null for worker-initiated rows.';
comment on column public.screenwire_pipeline_events.owner_email is
    'Set by sidecar from X-Screenwire-User-Email header (CONCURRENCY_ROADMAP A3). Null for worker-initiated rows.';
