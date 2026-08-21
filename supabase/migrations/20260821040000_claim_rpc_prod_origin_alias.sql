-- Unify production worker_origin aliases for multi-fleet claim.
--
-- Live Orchid E2E (2026-08-21): video_generation stayed queued forever because
-- the row was stamped worker_origin=deploy-hermetic-v2 + dispatch_revision
-- matching railway-prod, while:
--   * railway-prod workers matched the revision but not the origin
--   * hermetic workers matched the origin but not the revision
--
-- Production must be one logical lane for scale/multi-user. Keep local-dev
-- isolated. Alias railway-prod with the historical deploy / deploy-hermetic-v2
-- names so mixed fleets and legacy rows claim each other. Untagged rows now
-- default to railway-prod (canonical hosted stamp).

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
        OR coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'railway-prod') = p_worker_origin
        OR (
          p_worker_origin IN ('deploy', 'deploy-hermetic-v2', 'railway-prod')
          AND coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'railway-prod')
            IN ('deploy', 'deploy-hermetic-v2', 'railway-prod')
        )
      )
      AND (
        job.attempt_count IS NULL
        OR job.attempt_count < 5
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
