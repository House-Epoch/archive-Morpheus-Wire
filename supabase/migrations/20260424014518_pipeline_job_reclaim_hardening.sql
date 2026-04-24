-- Migration: M5 Reclaim Hardening (graph_state_persistence 2026-04-23 Fix 6)
-- Adds attempt_count + next_eligible_at columns and updates the claim RPC
-- to enforce capped retries with exponential backoff.

alter table public.screenwire_pipeline_jobs
    add column if not exists attempt_count int not null default 0,
    add column if not exists next_eligible_at timestamptz;

create index if not exists idx_screenwire_pipeline_jobs_next_eligible
    on public.screenwire_pipeline_jobs(next_eligible_at)
    where status = 'running';

-- Drop the old claim function so we can replace it with the hardened version.
drop function if exists public.claim_screenwire_pipeline_job(target_worker text);

create or replace function public.claim_screenwire_pipeline_job(target_worker text)
returns setof public.screenwire_pipeline_jobs
language plpgsql
security definer
as $$
declare
  claimed_id uuid;
begin
  with next_job as (
    select id
    from public.screenwire_pipeline_jobs
    where cancel_requested = false
      and (
        status = 'queued'
        or (
          status = 'running'
          and updated_at < timezone('utc', now()) - interval '5 minutes'
          and (
            attempt_count is null
            or attempt_count < 5
          )
          and (
            next_eligible_at is null
            or next_eligible_at <= timezone('utc', now())
          )
        )
      )
    order by created_at asc
    for update skip locked
    limit 1
  )
  update public.screenwire_pipeline_jobs job
  set status = 'running',
      claimed_by = target_worker,
      worker_name = target_worker,
      started_at = coalesce(job.started_at, timezone('utc', now())),
      updated_at = timezone('utc', now()),
      attempt_count = coalesce(job.attempt_count, 0) + 1,
      next_eligible_at = timezone('utc', now()) + interval '1 second' * least(300, 30 * power(2, coalesce(job.attempt_count, 0)))
  from next_job
  where job.id = next_job.id
  returning job.id into claimed_id;

  if claimed_id is null then
    return;
  end if;

  return query
  select *
  from public.screenwire_pipeline_jobs
  where id = claimed_id;
end;
$$;
