-- Migration: claim RPC worker_origin filter (2026-04-29)
--
-- Context: the shared `screenwire_pipeline_jobs` queue is polled by the
-- Railway prod worker AND by local-dev workers (`bin/local-dev.sh` with
-- `MORPHEUSWIRE_LOCAL_ALLOW_QUEUE_CLAIMS=1`) against the *same* Supabase
-- project. Whichever worker wins the poll race claims the row, which
-- meant a laptop-queued job (project files under
-- `/home/ubuntu/.morpheuswire-local-data/projects/...`) could be claimed by
-- the Railway prod worker. The prod worker has no access to the laptop's
-- filesystem, so the pipeline subprocess failed immediately at startup,
-- wrote nothing to stderr, and the row landed as
-- `exit 1, failure_cause=unknown, stderr_signature=""`. Observed twice
-- during the 2026-04-29 10-frame E2E session on
-- `10_frame_e2e_1777428370837` at 02:30:58 and 02:44:25 UTC.
--
-- Fix: stamp `payload.worker_origin = 'local-dev' | 'deploy'` on every
-- queued row (server.py `_resolve_worker_origin()`), and teach the claim
-- RPC to filter on it via a new optional `p_worker_origin` arg:
--
--   claim_screenwire_pipeline_job(target_worker, p_worker_origin default null)
--
-- When `p_worker_origin` is null (default) the RPC behaves exactly as
-- before — nothing downstream has to be updated atomically. When
-- non-null, rows are filtered by
-- `coalesce(payload->>'worker_origin', 'deploy') = p_worker_origin`, so:
--
--   * deploy workers pass `p_worker_origin='deploy'` and claim
--     deploy-tagged rows AND untagged legacy rows (backwards compat —
--     every historical queue entry pre-dates this migration and has no
--     worker_origin key).
--   * local-dev workers pass `p_worker_origin='local-dev'` and claim
--     only local-dev-tagged rows.
--
-- All other guards from the prior migration
-- (20260424093054_phase3_claim_rpc_dead_lettered_guard.sql) are
-- preserved verbatim: dead-letter skip, queued-branch attempt cap,
-- reclaim branch, backoff calc.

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
      -- Phase-3 loop guard (1): never claim a dead-lettered row. The
      -- operator must call /clear-failure first, which resets this flag.
      and coalesce(
        nullif((payload->>'dead_lettered')::text, '')::boolean,
        false
      ) = false
      -- worker_origin filter (2026-04-29): keep local-dev workers and
      -- Railway prod workers out of each other's queues. Null arg =
      -- legacy unfiltered behaviour; non-null arg matches only rows
      -- whose payload tag agrees (untagged rows default to 'deploy').
      and (
        p_worker_origin is null
        or coalesce(payload->>'worker_origin', 'deploy') = p_worker_origin
      )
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
