-- Exempt the stale-running rescue from the global attempt cap.
--
-- claim_morpheuswire_pipeline_job applies
--
--     job.attempt_count IS NULL OR job.attempt_count < 5
--
-- as an UNCONDITIONAL filter, so it gates every branch -- including the
-- stale_running rescue that exists specifically to recover a row whose worker
-- died mid-phase. A row that burns 5 claims while `running` becomes
-- unreclaimable by any worker through the RPC and stays pinned in `running`
-- forever.
--
-- That is strictly worse than allowing the claim. The worker's own reclaim
-- policy (_enforce_reclaim_policy_on_claim) already enforces the same cap in
-- Python and, on reaching it, writes status='error' with
-- payload.dead_lettered=true and failure_cause='attempts_exhausted' -- a
-- terminal, diagnosable row that /clear-failure + /retry can recover. Blocking
-- the claim in SQL prevents the row from ever reaching that code.
--
-- The cap still applies in full to both queued branches, where it does its real
-- job of stopping an endless re-claim loop.
--
-- Body is otherwise byte-identical to
-- 20260527100000_morpheuswire_queue_graph_renames.sql: signature,
-- SECURITY DEFINER, id-based update and rescue audit keys all preserved.

BEGIN;

CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job(
  target_worker text,
  p_worker_origin text DEFAULT NULL,
  p_worker_revision text DEFAULT NULL
)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
  claimed_id uuid;
  normalized_worker_revision text := left(coalesce(nullif(p_worker_revision, ''), 'dev'), 12);
BEGIN
  WITH next_job AS (
    SELECT
      job.id,
      left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) AS prior_dispatch_revision,
      CASE
        WHEN job.status = 'queued'
          AND (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            OR (
              normalized_worker_revision <> 'dev'
              AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
          THEN 'strict_queued'
        WHEN job.status = 'queued'
          AND normalized_worker_revision <> 'dev'
          AND coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
          AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
          AND coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          THEN 'stale_queued_revision'
        ELSE 'stale_running'
      END AS claim_kind,
      job.created_at
    FROM public.morpheuswire_pipeline_jobs job
    WHERE job.cancel_requested = false
      AND coalesce(
        nullif((job.payload->>'dead_lettered')::text, '')::boolean,
        false
      ) = false
      AND (
        p_worker_origin IS NULL
        OR coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'deploy-hermetic-v2') = p_worker_origin
        OR (
          p_worker_origin IN ('deploy', 'deploy-hermetic-v2')
          AND coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'deploy-hermetic-v2') IN ('deploy', 'deploy-hermetic-v2')
        )
      )
      AND (
        job.attempt_count IS NULL
        OR job.attempt_count < 5
        -- A stale `running` row has no live owner by definition. Gating its
        -- reclaim on the attempt cap pins it in `running` forever: it never
        -- completes, never errors, never dead-letters, and never surfaces as
        -- a failure anyone can act on. Let it be claimed so the worker's
        -- reclaim policy can apply the SAME cap in Python and dead-letter it
        -- into a terminal, /clear-failure-recoverable row instead.
        OR (
          job.status = 'running'
          AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
        )
      )
      AND (
        job.next_eligible_at IS NULL
        OR job.next_eligible_at <= timezone('utc', now())
      )
      AND (
        (
          job.status = 'queued'
          AND (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            OR (
              normalized_worker_revision <> 'dev'
              AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
        )
        OR
        (
          job.status = 'queued'
          AND normalized_worker_revision <> 'dev'
          AND coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
          AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
          AND coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
        )
        OR
        (
          job.status = 'running'
          AND normalized_worker_revision <> 'dev'
          AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
        )
      )
    ORDER BY
      CASE
        WHEN job.status = 'queued'
          AND (
            coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
            OR (
              normalized_worker_revision <> 'dev'
              AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
            )
          )
          THEN 0
        WHEN job.status = 'queued' THEN 1
        ELSE 2
      END,
      job.created_at ASC
    FOR UPDATE SKIP LOCKED
    LIMIT 1
  )
  UPDATE public.morpheuswire_pipeline_jobs job
  SET status = 'running',
      claimed_by = target_worker,
      worker_name = target_worker,
      started_at = coalesce(job.started_at, timezone('utc', now())),
      updated_at = timezone('utc', now()),
      attempt_count = coalesce(job.attempt_count, 0) + 1,
      next_eligible_at = timezone('utc', now()) + interval '1 second' * least(300, 30 * power(2, coalesce(job.attempt_count, 0))),
      payload = CASE
        WHEN next_job.claim_kind = 'stale_queued_revision' THEN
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
        ELSE job.payload
      END
  FROM next_job
  WHERE job.id = next_job.id
  RETURNING job.id INTO claimed_id;

  IF claimed_id IS NULL THEN
    RETURN;
  END IF;

  RETURN QUERY
  SELECT *
  FROM public.morpheuswire_pipeline_jobs
  WHERE id = claimed_id;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) FROM public;
REVOKE EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) FROM anon;
REVOKE EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) FROM authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) TO service_role;

COMMIT;
