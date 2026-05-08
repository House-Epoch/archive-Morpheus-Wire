-- Migration: legacy claim RPC revision guard (2026-05-08)
--
-- The three-argument claim RPC filters rows by worker build revision. Older
-- worker deployments still call the one/two-argument signatures, so provide
-- compatibility overloads that can only claim legacy rows with no concrete
-- dispatch revision. This stops stale workers from repeatedly claiming and
-- releasing jobs queued by a newer web build.

drop function if exists public.claim_screenwire_pipeline_job(target_worker text);
drop function if exists public.claim_screenwire_pipeline_job(target_worker text, p_worker_origin text);
drop function if exists public.claim_screenwire_pipeline_job(target_worker text, p_worker_origin text, p_worker_revision text);

create or replace function public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text,
  p_worker_revision text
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
      and (
        p_worker_origin is null
        or coalesce(payload->>'worker_origin', payload->>'workerOrigin', 'deploy-hermetic-v2') = p_worker_origin
        or (
          p_worker_origin in ('deploy', 'deploy-hermetic-v2')
          and coalesce(payload->>'worker_origin', payload->>'workerOrigin', 'deploy-hermetic-v2') in ('deploy', 'deploy-hermetic-v2')
        )
      )
      and (
        coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
        or (
          normalized_worker_revision <> 'dev'
          and left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
        )
      )
      and (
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
        )
        or (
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

create or replace function public.claim_screenwire_pipeline_job(target_worker text)
returns setof public.screenwire_pipeline_jobs
language sql
security definer
as $$
  select *
  from public.claim_screenwire_pipeline_job(target_worker, null, 'dev')
  where coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev';
$$;
