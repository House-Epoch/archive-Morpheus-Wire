-- Migration: relax revision filter for stale running jobs (2026-05-08)
--
-- The revision filter prevents stale workers from claiming jobs dispatched by
-- a newer build. However, it also prevents newer workers from reclaiming
-- orphaned running jobs that were dispatched by an older build. After a
-- deploy, any running job from the old build stays stuck forever because no
-- current worker can claim it (revision mismatch).
--
-- Fix: for running jobs that have been stale for >30 minutes, skip the
-- dispatch_revision filter entirely. If the job is that old, the worker
-- that owned it is dead and any current worker should be able to reclaim it.

drop function if exists public.claim_screenwire_pipeline_job(target_worker text);
drop function if exists public.claim_screenwire_pipeline_job(target_worker text, p_worker_origin text);
drop function if exists public.claim_screenwire_pipeline_job(target_worker text, p_worker_origin text, p_worker_revision text);

create or replace function public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text default null,
  p_worker_revision text default null
)
returns setof public.screenwire_pipeline_jobs
language plpgsql
security definer
as $$
declare
  claimed_id uuid;
  normalized_worker_revision text := left(coalesce(nullif(p_worker_revision, ''), 'dev'), 12);
begin
  with next_job as (
    select id
    from public.screenwire_pipeline_jobs
    where cancel_requested = false
      and coalesce(
        nullif((payload->>'dead_lettered')::text, '')::boolean,
        false
      ) = false
      -- Origin lane filter (deploy vs local-dev).
      and (
        p_worker_origin is null
        or coalesce(payload->>'worker_origin', payload->>'workerOrigin', 'deploy-hermetic-v2') = p_worker_origin
        or (
          p_worker_origin in ('deploy', 'deploy-hermetic-v2')
          and coalesce(payload->>'worker_origin', payload->>'workerOrigin', 'deploy-hermetic-v2') in ('deploy', 'deploy-hermetic-v2')
        )
      )
      and (
        -- QUEUED jobs: enforce revision filter so stale workers don't grab
        -- newer-build rows.
        (
          status = 'queued'
          and (
            attempt_count is null
            or attempt_count < 5
          )
          and (
            next_eligible_at is null
            or next_eligible_at <= timezone('utc', now())
          )
          and (
            coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            or (
              normalized_worker_revision <> 'dev'
              and left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
        )
        or
        -- STALE RUNNING jobs: any same-origin worker can reclaim regardless
        -- of dispatch_revision. The original worker is dead.
        (
          status = 'running'
          and updated_at < timezone('utc', now()) - interval '30 minutes'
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

-- Legacy two-argument overload: stale workers without revision awareness
-- can only claim rows with no concrete dispatch_revision (dev/empty).
create or replace function public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text
)
returns setof public.screenwire_pipeline_jobs
language sql
security definer
as $$
  select *
  from public.claim_screenwire_pipeline_job(target_worker, p_worker_origin, 'dev')
  where coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev';
$$;

-- Legacy one-argument overload.
create or replace function public.claim_screenwire_pipeline_job(target_worker text)
returns setof public.screenwire_pipeline_jobs
language sql
security definer
as $$
  select *
  from public.claim_screenwire_pipeline_job(target_worker, null, 'dev')
  where coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev';
$$;
