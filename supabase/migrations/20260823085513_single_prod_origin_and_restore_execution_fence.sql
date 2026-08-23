-- One production lane, and the project execution fence put back.
--
-- Two regressions shipped together in claim_rpc_prod_origin_alias
-- (applied 2026-08-21 03:12) because it rewrote claim_morpheuswire_pipeline_job
-- from the pre-fence copy instead of the one storyatom_project_execution_fence
-- had installed four days earlier:
--
--   1. Fence acquisition, the project advisory lock, the running-sibling
--      guards and the prelaunch_pending filter all disappeared. Nothing has
--      held a fence since; morpheuswire_project_execution_fences last changed
--      2026-08-21 02:29 and every row is 'released'. The guard trigger still
--      exists but returns early when no row is held, so enforcement was gone
--      while every part still looked present. Two job keys were observed
--      running concurrently on one project within a day (orchids_gambit,
--      preproduction_build overlapping reference_build 2026-08-21 12:49).
--   2. SECURITY DEFINER lost `SET search_path`.
--
-- The alias set is the third problem and predates both. 'deploy' and
-- 'deploy-hermetic-v2' were folded into the prod lane so a rename could not
-- strand jobs, but the effect is that origin stops identifying a lane: any
-- container wearing any of the three names may claim production work. A
-- stable-checkpoint worker running 2026-07-17 code stayed alive for five weeks
-- (its own redeploys kept failing, so Railway held the last good container),
-- claimed live jobs as 'deploy-hermetic-v2', and could not heartbeat because
-- its copy predates the update_rows hardening. Each job it took livelocked:
-- heartbeat fails, updated_at goes stale, the 10-minute repair requeues it, it
-- claims again. Operator retry made this reachable at will, because
-- clear-failure drops the dispatch_revision pin.
--
-- Collapsing to the single canonical name is what makes origin mean something
-- again: a container claims production work only if it was deliberately
-- configured for production.

-- Retire the aliases from data first. Doing this before the function is
-- replaced is what keeps the rename from stranding anything: a row still
-- stamped with a retired name would otherwise match no worker at all.
UPDATE public.morpheuswire_pipeline_jobs
   SET payload = (coalesce(payload, '{}'::jsonb) - 'workerOrigin')
                 || jsonb_build_object('worker_origin', 'railway-prod')
 WHERE coalesce(payload->>'worker_origin', payload->>'workerOrigin') IN (
   'deploy', 'deploy-hermetic-v2'
 );

-- Release anything the retired lane was holding. These rows are claimed by a
-- worker that can no longer settle a heartbeat, so leaving them 'running'
-- would keep them out of reach of the fleet that can actually finish them.
UPDATE public.morpheuswire_pipeline_jobs
   SET status = 'queued',
       claimed_by = NULL,
       worker_name = NULL,
       attempt_count = 0,
       next_eligible_at = NULL,
       project_fence_token = NULL,
       project_fence_version = NULL,
       project_fence_expires_at = NULL,
       updated_at = timezone('utc', now()),
       message = 'Requeued: released from a retired worker lane.',
       payload = (
         coalesce(payload, '{}'::jsonb)
         - 'dispatch_revision'
         - 'dispatchRevision'
         - 'required_worker_revision'
         - 'requiredWorkerRevision'
       )
 WHERE status = 'running'
   AND coalesce(worker_name, claimed_by, '') LIKE 'worker:03863152:%';

-- Any fence still held by that lane has no live owner to release it.
UPDATE public.morpheuswire_project_execution_fences
   SET status = 'released',
       released_at = timezone('utc', now()),
       updated_at = timezone('utc', now())
 WHERE status = 'held'
   AND owner_worker_name LIKE 'worker:03863152:%';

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
        AND coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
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
        AND coalesce(job.updated_at, job.created_at) < timezone('utc', now()) - interval '10 minutes'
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

REVOKE EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) TO service_role;
