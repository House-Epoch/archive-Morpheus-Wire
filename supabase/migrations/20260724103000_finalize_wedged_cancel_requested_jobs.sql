-- Finalize pipeline jobs wedged in `cancel_requested`.
--
-- `cancel_requested` is a request addressed to a worker, not a terminal
-- status. The owning worker is expected to observe the flag, stop its
-- subprocess and write the terminal shape (status='error' +
-- cancel_requested=true). When nobody owns the row — it was cancelled before
-- any claim, or the claiming worker died mid-cancel — that transition never
-- happens and the row becomes unrecoverable:
--   * claim_morpheuswire_pipeline_job filters `cancel_requested = false`, so
--     no worker will ever pick it up and run the mid-run cancel handler;
--   * the worker's stale-running repair only looks at `status = 'running'`;
--   * /retry requires status='error' and /cancel requires queued|running, so
--     both 409;
--   * the (project_id, job_key) primary key then blocks that job key from
--     being re-enqueued for the project at all.
--
-- Live rows observed wedged since 2026-06-11 and 2026-07-02 (video_generation
-- and frame_generation, both messaged "Stopped by user").
--
-- Scope is deliberately narrow: only rows that have been sitting in
-- `cancel_requested` for over 30 minutes AND whose claiming worker has no
-- fresh `worker_health_signals` heartbeat, so a cancel a healthy worker is
-- still draining is never stolen. Safe to re-run: finalized rows no longer
-- match `status = 'cancel_requested'`.
--
-- The forward code fix (web/sidecar_queue_jobs.py finalizing unclaimed
-- cancels inline, plus workers/supabase_pipeline_worker.py's
-- repair_wedged_cancel_requested_jobs sweeper) prevents new rows from landing
-- here; this migration only clears the existing backlog.

BEGIN;

DO $$
DECLARE
  finalized integer := 0;
BEGIN
  -- Both relations are created by earlier migrations
  -- (20260415180000_screenwire_persistence + the queue rename pass, and
  -- 20260426090000_worker_health_signals). Guard anyway so a partially
  -- migrated environment skips instead of aborting the whole batch; plpgsql
  -- only plans the UPDATE when the branch actually runs.
  IF to_regclass('public.morpheuswire_pipeline_jobs') IS NULL
     OR to_regclass('public.worker_health_signals') IS NULL THEN
    RAISE NOTICE 'queue or worker-health relation missing; nothing to finalize';
    RETURN;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs job
  SET status = 'error',
      cancel_requested = true,
      worker_name = NULL,
      claimed_by = NULL,
      attempt_count = 0,
      next_eligible_at = NULL,
      completed_at = coalesce(job.completed_at, timezone('utc', now())),
      updated_at = timezone('utc', now()),
      message = coalesce(nullif(btrim(job.message), ''), 'Stopped by user'),
      -- Drop the build pin so the operator's follow-up /retry (or a fresh
      -- catch-up enqueue) is claimable by whatever worker revision is live.
      payload = (
        coalesce(job.payload, '{}'::jsonb)
        - 'dispatch_revision'
        - 'dispatchRevision'
        - 'required_worker_revision'
        - 'requiredWorkerRevision'
      ) || jsonb_build_object(
        'cancelRequested', true,
        'cancel_finalized_at', timezone('utc', now())::text,
        'cancel_finalized_by', 'migration_20260724103000',
        'cancel_finalized_reason', 'cancel_requested_without_worker_heartbeat',
        'cancel_prior_worker_name', coalesce(
          nullif(btrim(job.worker_name), ''),
          nullif(btrim(job.claimed_by), '')
        ),
        'cancel_prior_updated_at', job.updated_at::text
      )
  WHERE job.status = 'cancel_requested'
    AND coalesce(job.updated_at, job.created_at)
        < timezone('utc', now()) - interval '30 minutes'
    AND NOT EXISTS (
      SELECT 1
      FROM public.worker_health_signals health
      WHERE health.service_name = 'worker'
        AND health.worker_name = coalesce(
          nullif(btrim(job.worker_name), ''),
          nullif(btrim(job.claimed_by), '')
        )
        AND health.updated_at
            >= timezone('utc', now()) - interval '5 minutes'
    );

  GET DIAGNOSTICS finalized = ROW_COUNT;
  RAISE NOTICE 'finalized % wedged cancel_requested pipeline job(s)', finalized;
END $$;

COMMIT;
