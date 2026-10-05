-- Patch heartbeat lease renewal and terminal completion fence grace
-- Fixes:
-- 1. heartbeat_morpheuswire_pipeline_job extends expires_at on held fence and project_fence_expires_at on job
-- 2. guard_morpheuswire_project_execution_fence allows owning worker to record terminal complete/error when no competitor has claimed
-- 3. transition_morpheuswire_pipeline_job allows terminal transition by the matching owner even if fence lease barely lapsed

BEGIN;

CREATE OR REPLACE FUNCTION public.heartbeat_morpheuswire_pipeline_job(
  p_project_id text,
  p_job_key text,
  p_worker_name text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_progress integer DEFAULT NULL,
  p_message text DEFAULT NULL,
  p_active_phase integer DEFAULT NULL,
  p_target_phase integer DEFAULT NULL,
  p_payload jsonb DEFAULT NULL
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  touched_id uuid;
  new_expiry timestamptz := timezone('utc', now()) + interval '300 seconds';
BEGIN
  UPDATE public.morpheuswire_project_execution_fences
  SET heartbeat_at = timezone('utc', now()),
      expires_at = new_expiry,
      updated_at = timezone('utc', now())
  WHERE project_id = p_project_id
    AND status = 'held'
    AND lease_token = p_lease_token
    AND fence_version = p_fence_version
    AND owner_job_key = p_job_key
    AND owner_worker_name = p_worker_name
    AND expires_at > timezone('utc', now());

  IF NOT FOUND THEN
    RETURN false;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs
  SET progress = coalesce(p_progress, progress),
      message = coalesce(p_message, message),
      active_phase = coalesce(p_active_phase, active_phase),
      target_phase = coalesce(p_target_phase, target_phase),
      payload = coalesce(p_payload, payload),
      project_fence_expires_at = new_expiry,
      updated_at = timezone('utc', now())
  WHERE project_id = p_project_id
    AND job_key = p_job_key
    AND status IN ('running', 'cancel_requested')
    AND worker_name = p_worker_name
    AND project_fence_token = p_lease_token
    AND project_fence_version = p_fence_version
  RETURNING id INTO touched_id;
  RETURN touched_id IS NOT NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.guard_morpheuswire_project_execution_fence()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  held public.morpheuswire_project_execution_fences%ROWTYPE;
  writer_name text;
BEGIN
  SELECT * INTO held
  FROM public.morpheuswire_project_execution_fences
  WHERE project_id = NEW.project_id
    AND status = 'held'
    AND owner_job_id = NEW.id
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN NEW;
  END IF;

  IF held.owner_worker_name LIKE 'prelaunch:%' THEN
    IF OLD.status = 'queued'
       AND NEW.status = 'error'
       AND coalesce(NEW.cancel_requested, false)
       AND NOT coalesce(OLD.cancel_requested, false) THEN
      RETURN NEW;
    END IF;
    IF held.expires_at <= timezone('utc', now())
       OR current_setting('morpheuswire.prelaunch_lease_token', true)
            IS DISTINCT FROM held.lease_token::text
       OR current_setting('morpheuswire.prelaunch_fence_version', true)
            IS DISTINCT FROM held.fence_version::text THEN
      RAISE EXCEPTION 'prelaunch_fence_ownership_lost: project=%, job=%, version=%',
        NEW.project_id, NEW.job_key, held.fence_version
        USING ERRCODE = '40001';
    END IF;
    RETURN NEW;
  END IF;

  writer_name := coalesce(
    nullif(NEW.worker_name, ''),
    nullif(NEW.claimed_by, ''),
    nullif(NEW.payload->>'interrupted_by', ''),
    nullif(NEW.payload->>'stuck_requeued_by', ''),
    nullif(NEW.payload->>'stale_revision_claim_released_by', '')
  );

  IF held.expires_at <= timezone('utc', now()) THEN
    -- Allow user Stop or matching worker terminal complete/error when no competitor has claimed
    IF (OLD.status = 'running'
        AND NEW.status = 'cancel_requested'
        AND coalesce(NEW.cancel_requested, false)
        AND NEW.project_fence_token IS NOT DISTINCT FROM held.lease_token
        AND NEW.project_fence_version IS NOT DISTINCT FROM held.fence_version
        AND writer_name IS NOT DISTINCT FROM held.owner_worker_name)
       OR (OLD.status IN ('running', 'cancel_requested')
        AND NEW.status IN ('complete', 'error')
        AND NEW.project_fence_token IS NOT DISTINCT FROM held.lease_token
        AND NEW.project_fence_version IS NOT DISTINCT FROM held.fence_version
        AND writer_name IS NOT DISTINCT FROM held.owner_worker_name) THEN
      -- Proceed to fence release block below
      NULL;
    ELSE
      RAISE EXCEPTION 'project_fence_ownership_lost: expired project=%, job=%, version=%',
        NEW.project_id, NEW.job_key, held.fence_version
        USING ERRCODE = '40001';
    END IF;
  END IF;

  IF NEW.project_fence_token IS DISTINCT FROM held.lease_token
     OR NEW.project_fence_version IS DISTINCT FROM held.fence_version
     OR writer_name IS DISTINCT FROM held.owner_worker_name THEN
    RAISE EXCEPTION 'project_fence_ownership_lost: project=%, job=%, version=%',
      NEW.project_id, NEW.job_key, held.fence_version
      USING ERRCODE = '40001';
  END IF;

  IF NEW.status IN ('running', 'cancel_requested') THEN
    NEW.project_fence_expires_at := timezone('utc', now()) + interval '5 minutes';
    UPDATE public.morpheuswire_project_execution_fences
    SET heartbeat_at = timezone('utc', now()),
        expires_at = NEW.project_fence_expires_at,
        updated_at = timezone('utc', now())
    WHERE project_id = NEW.project_id
      AND status = 'held'
      AND lease_token = held.lease_token
      AND fence_version = held.fence_version;
    RETURN NEW;
  END IF;

  -- queued / complete / error release the fence
  UPDATE public.morpheuswire_project_execution_fences
  SET lease_token = NULL,
      owner_job_id = NULL,
      owner_job_key = NULL,
      owner_worker_name = NULL,
      status = 'released',
      heartbeat_at = timezone('utc', now()),
      expires_at = timezone('utc', now()),
      released_at = timezone('utc', now()),
      updated_at = timezone('utc', now())
  WHERE project_id = NEW.project_id
    AND status = 'held'
    AND lease_token = held.lease_token
    AND fence_version = held.fence_version;
  NEW.project_fence_token := NULL;
  NEW.project_fence_expires_at := NULL;
  IF NEW.status = 'queued' THEN
    NEW.worker_name := NULL;
    NEW.claimed_by := NULL;
  END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.transition_morpheuswire_pipeline_job(
  p_project_id text,
  p_job_key text,
  p_worker_name text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_status text,
  p_progress integer,
  p_message text,
  p_active_phase integer DEFAULT NULL,
  p_target_phase integer DEFAULT NULL,
  p_cancel_requested boolean DEFAULT NULL,
  p_payload jsonb DEFAULT NULL,
  p_result jsonb DEFAULT NULL,
  p_attempt_count integer DEFAULT NULL,
  p_next_eligible_at timestamptz DEFAULT NULL,
  p_set_next_eligible_at boolean DEFAULT false,
  p_expected_authoring_revision text DEFAULT NULL,
  p_retry_scope_revision text DEFAULT NULL
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  current_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  effective_status text := lower(coalesce(p_status, ''));
  effective_cancel boolean;
  touched_id uuid;
BEGIN
  IF effective_status NOT IN ('queued', 'complete', 'error') THEN
    RAISE EXCEPTION 'invalid fenced pipeline transition: %', p_status
      USING ERRCODE = '22023';
  END IF;

  SELECT job.* INTO current_job
  FROM public.morpheuswire_pipeline_jobs job
  JOIN public.morpheuswire_project_execution_fences fence
    ON fence.project_id = job.project_id
   AND fence.status = 'held'
   AND fence.owner_job_id = job.id
   AND fence.owner_job_key = job.job_key
   AND fence.owner_worker_name = p_worker_name
   AND fence.lease_token = p_lease_token
   AND fence.fence_version = p_fence_version
   AND (fence.expires_at > timezone('utc', now()) OR effective_status IN ('complete', 'error'))
  WHERE job.project_id = p_project_id
    AND job.job_key = p_job_key
    AND job.status IN ('running', 'cancel_requested')
    AND job.project_fence_token = p_lease_token
    AND job.project_fence_version = p_fence_version
  FOR UPDATE OF job;

  IF NOT FOUND THEN
    RETURN false;
  END IF;

  effective_cancel := coalesce(
    p_cancel_requested,
    current_job.cancel_requested,
    false
  ) OR coalesce((current_job.payload->>'cancelRequested')::boolean, false)
    OR coalesce((current_job.payload->>'cancel_requested')::boolean, false);

  IF effective_status = 'queued' AND effective_cancel THEN
    effective_status := 'error';
    effective_cancel := true;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs
  SET status = effective_status,
      progress = greatest(0, least(coalesce(p_progress, progress), 100)),
      message = coalesce(p_message, message),
      active_phase = coalesce(p_active_phase, active_phase),
      target_phase = coalesce(p_target_phase, target_phase),
      cancel_requested = CASE
        WHEN p_cancel_requested IS NOT NULL OR effective_cancel THEN effective_cancel
        ELSE cancel_requested
      END,
      payload = coalesce(p_payload, payload),
      result = coalesce(p_result, result),
      worker_name = p_worker_name,
      claimed_by = p_worker_name,
      started_at = CASE WHEN effective_status = 'queued' THEN NULL ELSE started_at END,
      completed_at = CASE
        WHEN effective_status IN ('complete', 'error') THEN timezone('utc', now())
        ELSE NULL
      END,
      attempt_count = CASE
        WHEN p_attempt_count IS NOT NULL THEN p_attempt_count
        WHEN effective_status = 'queued' THEN 0
        ELSE attempt_count
      END,
      next_eligible_at = CASE
        WHEN p_set_next_eligible_at THEN p_next_eligible_at
        WHEN effective_status = 'queued' THEN NULL
        ELSE next_eligible_at
      END,
      expected_authoring_revision = coalesce(
        nullif(p_expected_authoring_revision, ''),
        expected_authoring_revision
      ),
      retry_scope_revision = coalesce(
        nullif(p_retry_scope_revision, ''),
        retry_scope_revision
      ),
      updated_at = timezone('utc', now())
  WHERE id = current_job.id
  RETURNING id INTO touched_id;
  RETURN touched_id IS NOT NULL;
END;
$$;

COMMIT;
