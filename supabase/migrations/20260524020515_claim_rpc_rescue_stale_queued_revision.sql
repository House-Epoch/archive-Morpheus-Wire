-- Migration: rescue stale queued jobs pinned to dead deploy revisions (2026-05-24)
--
-- Jobs queued by the web service carry payload.dispatch_revision so stale
-- workers from an older rolling deploy cannot claim newer work. The existing
-- claim RPC only relaxed that pin for stale *running* jobs. If a deploy
-- happened after a job was queued but before any worker claimed it, the row
-- stayed queued forever: current workers filtered it out by revision, and old
-- workers no longer existed.
--
-- Fix: after a short grace window, a same-origin worker with a concrete build
-- revision can rescue a queued row whose concrete dispatch_revision does not
-- match the current worker. The RPC clears the dead dispatch pin before
-- returning the row, stamps audit metadata, and keeps the legacy dev overloads
-- from mutating concrete deploy-pinned rows.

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
    select
      job.id,
      left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) as prior_dispatch_revision,
      case
        when job.status = 'queued'
          and (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            or (
              normalized_worker_revision <> 'dev'
              and left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
          then 'strict_queued'
        when job.status = 'queued'
          and normalized_worker_revision <> 'dev'
          and coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
          and left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
          and coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          then 'stale_queued_revision'
        else 'stale_running'
      end as claim_kind,
      job.created_at
    from public.screenwire_pipeline_jobs job
    where job.cancel_requested = false
      and coalesce(
        nullif((job.payload->>'dead_lettered')::text, '')::boolean,
        false
      ) = false
      -- Origin lane filter (deploy vs local-dev).
      and (
        p_worker_origin is null
        or coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'deploy-hermetic-v2') = p_worker_origin
        or (
          p_worker_origin in ('deploy', 'deploy-hermetic-v2')
          and coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'deploy-hermetic-v2') in ('deploy', 'deploy-hermetic-v2')
        )
      )
      and (
        job.attempt_count is null
        or job.attempt_count < 5
      )
      and (
        job.next_eligible_at is null
        or job.next_eligible_at <= timezone('utc', now())
      )
      and (
        (
          job.status = 'queued'
          and (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            or (
              normalized_worker_revision <> 'dev'
              and left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
        )
        or
        (
          job.status = 'queued'
          and normalized_worker_revision <> 'dev'
          and coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
          and left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
          and coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
        )
        or
        (
          job.status = 'running'
          and normalized_worker_revision <> 'dev'
          and job.updated_at < timezone('utc', now()) - interval '30 minutes'
        )
      )
    order by
      case
        when job.status = 'queued'
          and (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            or (
              normalized_worker_revision <> 'dev'
              and left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
          then 0
        when job.status = 'queued' then 1
        else 2
      end,
      job.created_at asc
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
      next_eligible_at = timezone('utc', now()) + interval '1 second' * least(300, 30 * power(2, coalesce(job.attempt_count, 0))),
      payload = case
        when next_job.claim_kind = 'stale_queued_revision' then
          (
            coalesce(job.payload, '{}'::jsonb)
            - 'dispatch_revision'
            - 'dispatchRevision'
            - 'required_worker_revision'
            - 'requiredWorkerRevision'
          ) || jsonb_build_object(
            'queued_revision_rescue_claimed_at', timezone('utc', now())::text,
            'queued_revision_rescue_claimed_by', target_worker,
            'queued_revision_rescue_prior_dispatch_revision', nullif(next_job.prior_dispatch_revision, ''),
            'queued_revision_rescue_worker_revision', normalized_worker_revision
          )
        else job.payload
      end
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
