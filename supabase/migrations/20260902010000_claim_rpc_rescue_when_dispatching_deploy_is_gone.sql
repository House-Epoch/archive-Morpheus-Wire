-- Rescue a queued row the moment its dispatching deploy is gone.
--
-- Fresh web enqueues stamp payload.dispatch_revision with the web build. A
-- worker of another build refuses those rows, and the stale_queued_revision
-- rescue branch only took them after 10 minutes. During a rolling deploy the
-- outgoing web pod keeps serving for a minute or two after the new worker is
-- up, so every job approved in that window sat unclaimed for ten minutes
-- while the worker logged "Queued rows exist that this worker cannot claim".
-- Live 2026-09-02 00:44Z: script_generation for dialogue_stress_0901 was
-- enqueued by b114098623da eighty seconds after 32d26106703c replaced it.
--
-- The 10-minute wait was a proxy for "the dispatching deploy is dead". The
-- worker health table knows that directly: every worker heartbeats its
-- build in worker_health_signals.version. Rescue the row when either the
-- old window has passed or no worker of the dispatching build has
-- heartbeated in the last three minutes. Everything else in the function is
-- identical to single_prod_origin_and_restore_execution_fence.

CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job(
  target_worker text,
  p_worker_origin text DEFAULT NULL,
  p_worker_revision text DEFAULT NULL
)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  claimed_id uuid;
  candidate_project_id text;
  candidate_prior_dispatch_revision text;
  candidate_claim_kind text;
  acquired_token uuid := gen_random_uuid();
  acquired_version bigint;
  acquired_expiry timestamptz := timezone('utc', now()) + interval '5 minutes';
  normalized_worker_revision text := left(coalesce(nullif(p_worker_revision, ''), 'dev'), 12);
BEGIN
  SELECT
    job.id,
    job.project_id,
    left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12),
    CASE
      WHEN job.status = 'queued'
        AND (
          coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev'
          OR (
            normalized_worker_revision <> 'dev'
            AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) = normalized_worker_revision
          )
        ) THEN 'strict_queued'
      WHEN job.status = 'queued'
        AND normalized_worker_revision <> 'dev'
        AND coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
        AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
        AND (
          coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          OR NOT EXISTS (
            SELECT 1
            FROM public.worker_health_signals live_worker
            WHERE live_worker.service_name = 'worker'
              AND left(coalesce(live_worker.version, ''), 12)
                = left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12)
              AND live_worker.updated_at >= timezone('utc', now()) - interval '3 minutes'
          )
        )
        THEN 'stale_queued_revision'
      ELSE 'stale_running'
    END
  INTO claimed_id, candidate_project_id, candidate_prior_dispatch_revision, candidate_claim_kind
  FROM public.morpheuswire_pipeline_jobs job
  WHERE job.cancel_requested = false
    AND coalesce(nullif((job.payload->>'dead_lettered')::text, '')::boolean, false) = false
    AND coalesce(
      nullif((job.payload->>'prelaunch_pending')::text, '')::boolean,
      nullif((job.payload->>'prelaunchPending')::text, '')::boolean,
      false
    ) = false
    -- One name per lane. An untagged row is production because that is what
    -- the web service stamps when it has no explicit origin.
    AND (
      p_worker_origin IS NULL
      OR coalesce(job.payload->>'worker_origin', job.payload->>'workerOrigin', 'railway-prod') = p_worker_origin
    )
    AND (
      job.attempt_count IS NULL
      OR job.attempt_count < 5
      OR (
        job.status = 'running'
        AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
      )
    )
    AND (job.next_eligible_at IS NULL OR job.next_eligible_at <= timezone('utc', now()))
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
      OR (
        job.status = 'queued'
        AND normalized_worker_revision <> 'dev'
        AND coalesce(nullif(left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12), ''), 'dev') <> 'dev'
        AND left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12) <> normalized_worker_revision
        AND (
          coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
          OR NOT EXISTS (
            SELECT 1
            FROM public.worker_health_signals live_worker
            WHERE live_worker.service_name = 'worker'
              AND left(coalesce(live_worker.version, ''), 12)
                = left(coalesce(job.payload->>'dispatch_revision', job.payload->>'dispatchRevision', ''), 12)
              AND live_worker.updated_at >= timezone('utc', now()) - interval '3 minutes'
          )
        )
      )
      OR (
        job.status = 'running'
        AND normalized_worker_revision <> 'dev'
        AND job.updated_at < timezone('utc', now()) - interval '30 minutes'
      )
    )
    -- A queued sibling never leapfrogs any running operation for the project,
    -- even if that operation predates the fence and has no lease row.
    AND (
      job.status = 'running'
      OR NOT EXISTS (
        SELECT 1
        FROM public.morpheuswire_pipeline_jobs running
        WHERE running.project_id = job.project_id
          AND running.status IN ('running', 'cancel_requested')
      )
    )
    -- Where the fence-less window left multiple running rows, reclaim at most
    -- one stale row and never race a still-heartbeating sibling.
    AND (
      job.status <> 'running'
      OR NOT EXISTS (
        SELECT 1
        FROM public.morpheuswire_pipeline_jobs sibling
        WHERE sibling.project_id = job.project_id
          AND sibling.id <> job.id
          AND sibling.status IN ('running', 'cancel_requested')
          AND (
            sibling.updated_at >= timezone('utc', now()) - interval '30 minutes'
            OR (
              sibling.updated_at < timezone('utc', now()) - interval '30 minutes'
              AND (coalesce(sibling.updated_at, sibling.created_at), sibling.id)
                  < (coalesce(job.updated_at, job.created_at), job.id)
            )
          )
      )
    )
    AND NOT EXISTS (
      SELECT 1
      FROM public.morpheuswire_project_execution_fences fence
      WHERE fence.project_id = job.project_id
        AND fence.status = 'held'
        AND fence.expires_at > timezone('utc', now())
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
        ) THEN 0
      WHEN job.status = 'queued' THEN 1
      ELSE 2
    END,
    job.created_at ASC
  FOR UPDATE OF job SKIP LOCKED
  LIMIT 1;

  IF claimed_id IS NULL THEN
    RETURN;
  END IF;

  -- Two workers can row-lock two sibling job keys. The project advisory lock
  -- makes only one of them eligible to upsert the unique lease row this poll.
  IF NOT pg_try_advisory_xact_lock(hashtextextended(candidate_project_id, 0)) THEN
    RETURN;
  END IF;

  INSERT INTO public.morpheuswire_project_execution_fences AS fence (
    project_id, fence_version, lease_token, owner_job_id, owner_job_key,
    owner_worker_name, status, acquired_at, heartbeat_at, expires_at,
    released_at, updated_at
  )
  SELECT
    candidate_project_id, 1, acquired_token, claimed_id, job.job_key,
    target_worker, 'held', timezone('utc', now()), timezone('utc', now()),
    acquired_expiry, NULL, timezone('utc', now())
  FROM public.morpheuswire_pipeline_jobs job
  WHERE job.id = claimed_id
  ON CONFLICT (project_id) DO UPDATE
  SET fence_version = fence.fence_version + 1,
      lease_token = EXCLUDED.lease_token,
      owner_job_id = EXCLUDED.owner_job_id,
      owner_job_key = EXCLUDED.owner_job_key,
      owner_worker_name = EXCLUDED.owner_worker_name,
      status = 'held',
      acquired_at = EXCLUDED.acquired_at,
      heartbeat_at = EXCLUDED.heartbeat_at,
      expires_at = EXCLUDED.expires_at,
      released_at = NULL,
      updated_at = EXCLUDED.updated_at
  WHERE fence.status <> 'held'
     OR fence.expires_at <= timezone('utc', now())
  RETURNING fence_version INTO acquired_version;

  IF acquired_version IS NULL THEN
    RETURN;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs job
  SET status = 'running',
      claimed_by = target_worker,
      worker_name = target_worker,
      started_at = coalesce(job.started_at, timezone('utc', now())),
      updated_at = timezone('utc', now()),
      attempt_count = coalesce(job.attempt_count, 0) + 1,
      next_eligible_at = timezone('utc', now()) + interval '1 second' * least(300, 30 * power(2, coalesce(job.attempt_count, 0))),
      project_fence_token = acquired_token,
      project_fence_version = acquired_version,
      project_fence_expires_at = acquired_expiry,
      payload = CASE
        WHEN candidate_claim_kind = 'stale_queued_revision' THEN
          (
            coalesce(job.payload, '{}'::jsonb)
            - 'dispatch_revision'
            - 'dispatchRevision'
            - 'required_worker_revision'
            - 'requiredWorkerRevision'
          ) || jsonb_build_object(
            'queued_revision_rescue_claimed_at', timezone('utc', now())::text,
            'queued_revision_rescue_claimed_by', target_worker,
            'queued_revision_rescue_prior_dispatch_revision', nullif(candidate_prior_dispatch_revision, ''),
            'queued_revision_rescue_worker_revision', normalized_worker_revision
          )
        ELSE job.payload
      END
  WHERE job.id = claimed_id;

  RETURN QUERY
  SELECT * FROM public.morpheuswire_pipeline_jobs WHERE id = claimed_id;
END;
$$;
