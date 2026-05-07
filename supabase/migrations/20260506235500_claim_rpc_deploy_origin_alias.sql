-- Migration: claim RPC deploy-origin alias (2026-05-06)
--
-- Production workers now default to SCREENWIRE_WORKER_ORIGIN =
-- "deploy-hermetic-v2", but historical production queue rows may have no
-- payload.worker_origin because they predate the origin filter. The previous
-- RPC treated missing origin as "deploy", so current workers could not reclaim
-- stale running legacy rows. Treat "deploy" and "deploy-hermetic-v2" as the
-- same deploy lane while keeping "local-dev" isolated. Accept both
-- worker_origin and older workerOrigin payload casing.

drop function if exists public.claim_screenwire_pipeline_job(target_worker text);
drop function if exists public.claim_screenwire_pipeline_job(target_worker text, p_worker_origin text);

create or replace function public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text default null
)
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
