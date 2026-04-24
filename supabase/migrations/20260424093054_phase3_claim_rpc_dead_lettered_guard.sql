-- Migration: Phase-3 loop fix — claim RPC dead_lettered guard (2026-04-24)
--
-- Context: Between 08:59 and 09:11 UTC on 2026-04-24 the `interknotted_*`
-- project produced three `worker_job_dead_lettered` events within 13
-- minutes. Root cause: the web runtime's `_spawn_pipeline_phase_job`
-- (and /retry endpoint) flipped `status='error'` → `status='queued'`
-- via an upsert that left `attempt_count=5` and
-- `payload.dead_lettered=true` intact. The previous claim RPC
-- (20260424014518_pipeline_job_reclaim_hardening.sql) then claimed the
-- queued row, bumped attempt_count to 6, and the worker's
-- `_enforce_reclaim_policy_on_claim` immediately re-dead-lettered it
-- without running the pipeline subprocess. Net effect: the loop the
-- user observed — "Phase 3 refuses to end and restarts in a loop".
--
-- This migration hardens the claim RPC with two guards:
--   1. Skip rows where `payload->>'dead_lettered' = 'true'`. Even if a
--      buggy writer flips status back to 'queued' without clearing
--      the flag, the claim will refuse them until the operator calls
--      `POST /api/projects/{id}/workers/{worker_id}/clear-failure`
--      (introduced in the accompanying server.py change) which wipes
--      the flag + resets attempt_count atomically.
--   2. Enforce the attempt_count cap on `status='queued'` rows too,
--      not just the reclaim branch. Previously a queued row with
--      attempt_count=5 would be claimed without cap enforcement; the
--      cap kicked in only inside the worker's reclaim policy, which
--      still cost one claim cycle per loop iteration.
--
-- Scoped to the claim RPC: no column changes, no data migration needed.
-- The accompanying server.py fix uses `update_pipeline_job(
-- attempt_count=0, next_eligible_at=None)` to reset these fields on
-- every fresh enqueue and on /clear-failure, so rows dead-lettered
-- before this migration will clear naturally on the next operator
-- action.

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
      -- Phase-3 loop guard (1): never claim a dead-lettered row. The
      -- operator must call /clear-failure first, which resets this flag.
      and coalesce(
        nullif((payload->>'dead_lettered')::text, '')::boolean,
        false
      ) = false
      and (
        (
          status = 'queued'
          -- Phase-3 loop guard (2): cap queued claims at the same 5
          -- threshold as the reclaim branch, matching
          -- WORKER_MAX_ATTEMPTS in workers/supabase_pipeline_worker.py.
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
