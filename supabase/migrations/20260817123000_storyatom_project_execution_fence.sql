-- Story Atom -> Morpheus revision-fenced queue coordination.
--
-- A pipeline job row is unique by (project_id, job_key), which prevents two
-- copies of one operation but does not prevent different operations from
-- mutating the same hydrated project tree at once.  This migration adds one
-- durable lease per project and binds every claim to a UUID token plus a
-- monotonically increasing fence version.  The token protects one attempt;
-- the version prevents an old worker from becoming authoritative again after
-- an expired lease is recovered.

BEGIN;

ALTER TABLE public.morpheuswire_pipeline_jobs
  ADD COLUMN IF NOT EXISTS expected_authoring_revision text,
  ADD COLUMN IF NOT EXISTS retry_scope_revision text,
  ADD COLUMN IF NOT EXISTS project_fence_token uuid,
  ADD COLUMN IF NOT EXISTS project_fence_version bigint,
  ADD COLUMN IF NOT EXISTS project_fence_expires_at timestamptz;

-- Financial rows are referenced by the transactional A -> B handoff below,
-- so add their nullable revision columns before compiling those functions.
ALTER TABLE public.morpheuswire_media_spend_authorizations
  ADD COLUMN IF NOT EXISTS authoring_revision text;
ALTER TABLE public.morpheuswire_credit_holds
  ADD COLUMN IF NOT EXISTS authoring_revision text;

COMMENT ON COLUMN public.morpheuswire_pipeline_jobs.expected_authoring_revision IS
  'Story Atom authored revision this job is allowed to consume.';
COMMENT ON COLUMN public.morpheuswire_pipeline_jobs.retry_scope_revision IS
  'Authored revision from which targeted retry dependencies were planned.';
COMMENT ON COLUMN public.morpheuswire_pipeline_jobs.project_fence_token IS
  'Per-claim project execution lease token. Cleared when the claim is released.';
COMMENT ON COLUMN public.morpheuswire_pipeline_jobs.project_fence_version IS
  'Monotonic project execution fence version assigned at claim time.';

CREATE TABLE IF NOT EXISTS public.morpheuswire_project_execution_fences (
  project_id text PRIMARY KEY,
  fence_version bigint NOT NULL DEFAULT 0 CHECK (fence_version >= 0),
  lease_token uuid,
  owner_job_id uuid REFERENCES public.morpheuswire_pipeline_jobs(id) ON DELETE SET NULL,
  owner_job_key text,
  owner_worker_name text,
  status text NOT NULL DEFAULT 'released' CHECK (status IN ('held', 'released')),
  acquired_at timestamptz,
  heartbeat_at timestamptz,
  expires_at timestamptz,
  released_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT timezone('utc', now()),
  CHECK (
    status <> 'held'
    OR (
      lease_token IS NOT NULL
      AND owner_job_id IS NOT NULL
      AND owner_job_key IS NOT NULL
      AND owner_worker_name IS NOT NULL
      AND expires_at IS NOT NULL
    )
  )
);

CREATE INDEX IF NOT EXISTS idx_mw_project_execution_fences_held_expiry
  ON public.morpheuswire_project_execution_fences(expires_at)
  WHERE status = 'held';

CREATE INDEX IF NOT EXISTS idx_mw_pipeline_jobs_project_running
  ON public.morpheuswire_pipeline_jobs(project_id, updated_at)
  WHERE status IN ('running', 'cancel_requested');

CREATE INDEX IF NOT EXISTS idx_mw_pipeline_jobs_expected_authoring_revision
  ON public.morpheuswire_pipeline_jobs(project_id, expected_authoring_revision)
  WHERE expected_authoring_revision IS NOT NULL;

ALTER TABLE public.morpheuswire_project_execution_fences ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS mw_project_execution_fences_service_role_all
  ON public.morpheuswire_project_execution_fences;
CREATE POLICY mw_project_execution_fences_service_role_all
  ON public.morpheuswire_project_execution_fences
  FOR ALL TO service_role USING (true) WITH CHECK (true);

REVOKE ALL ON public.morpheuswire_project_execution_fences FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE
  ON public.morpheuswire_project_execution_fences TO service_role;

-- Rolling-deploy compatibility and final database-side guard.  New workers
-- use the RPCs below.  A worker from the immediately preceding deploy still
-- PATCHes the job row directly, so a valid running heartbeat renews its lease
-- and a valid terminal/requeue write releases it.  Once a newer claim owns the
-- project, a late legacy write has a different worker identity and is rejected
-- instead of completing/requeueing the new attempt.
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

  -- Sidecar prelaunch owns the project lease while the job itself is still
  -- queued and intentionally has no worker claim token yet. Only the fenced
  -- prelaunch transition RPC may publish its result. A direct unclaimed Stop
  -- is the sole exception. It leaves the lease held briefly; the heartbeat
  -- RPC observes that the row is no longer queued, rejects renewal, and the
  -- watcher cancels local mutation before another project job can start.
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
    -- One-version rolling compatibility: the previous worker clears the
    -- claimant on requeue but leaves its unique worker identity in the
    -- recovery audit payload. A stale process cannot forge the *new* owner's
    -- identity after a later claim, so the same comparison remains fenced.
    nullif(NEW.payload->>'interrupted_by', ''),
    nullif(NEW.payload->>'stuck_requeued_by', ''),
    nullif(NEW.payload->>'stale_revision_claim_released_by', '')
  );

  IF held.expires_at <= timezone('utc', now()) THEN
    -- A user Stop may still park an expired running row. It does not renew
    -- execution authority; the old worker's next heartbeat fails and it must
    -- abort. Every worker-authored heartbeat/terminal/requeue write is fenced
    -- out once the lease expires.
    IF OLD.status = 'running'
       AND NEW.status = 'cancel_requested'
       AND coalesce(NEW.cancel_requested, false)
       AND NEW.project_fence_token IS NOT DISTINCT FROM held.lease_token
       AND NEW.project_fence_version IS NOT DISTINCT FROM held.fence_version
       AND writer_name IS NOT DISTINCT FROM held.owner_worker_name THEN
      RETURN NEW;
    END IF;
    RAISE EXCEPTION 'project_fence_ownership_lost: expired project=%, job=%, version=%',
      NEW.project_id, NEW.job_key, held.fence_version
      USING ERRCODE = '40001';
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

  -- queued / complete / error are no longer executing.  Release in this same
  -- transaction, then clear the attempt token from the job row.  Retaining the
  -- version is useful audit evidence and cannot authorize a later write by
  -- itself.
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

DROP TRIGGER IF EXISTS guard_morpheuswire_project_execution_fence
  ON public.morpheuswire_pipeline_jobs;
CREATE TRIGGER guard_morpheuswire_project_execution_fence
BEFORE UPDATE OF
  status,
  progress,
  message,
  payload,
  result,
  cancel_requested,
  worker_name,
  claimed_by,
  expected_authoring_revision,
  retry_scope_revision,
  project_fence_token,
  project_fence_version,
  project_fence_expires_at,
  updated_at
ON public.morpheuswire_pipeline_jobs
FOR EACH ROW EXECUTE FUNCTION public.guard_morpheuswire_project_execution_fence();

-- Prelaunch still applies review/entity edits in the sidecar before the queue
-- worker starts. It participates in the same project lease so it cannot race a
-- different job key. The returned JSON is an opaque release credential.
CREATE OR REPLACE FUNCTION public.acquire_morpheuswire_project_prelaunch_fence(
  p_project_id text,
  p_job_key text,
  p_owner_name text,
  p_ttl_seconds integer DEFAULT 600
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  queued_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  token uuid := gen_random_uuid();
  version bigint;
  expiry timestamptz := timezone('utc', now())
    + make_interval(secs => greatest(30, least(coalesce(p_ttl_seconds, 600), 3600)));
BEGIN
  IF NOT pg_try_advisory_xact_lock(hashtextextended(p_project_id, 0)) THEN
    RETURN NULL;
  END IF;

  SELECT * INTO queued_job
  FROM public.morpheuswire_pipeline_jobs
  WHERE project_id = p_project_id
    AND job_key = p_job_key
    AND status = 'queued'
    AND cancel_requested = false
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;

  IF EXISTS (
    SELECT 1 FROM public.morpheuswire_pipeline_jobs running
    WHERE running.project_id = p_project_id
      AND running.status IN ('running', 'cancel_requested')
  ) THEN
    RETURN NULL;
  END IF;

  INSERT INTO public.morpheuswire_project_execution_fences AS fence (
    project_id, fence_version, lease_token, owner_job_id, owner_job_key,
    owner_worker_name, status, acquired_at, heartbeat_at, expires_at,
    released_at, updated_at
  ) VALUES (
    p_project_id, 1, token, queued_job.id, p_job_key,
    'prelaunch:' || p_owner_name, 'held', timezone('utc', now()),
    timezone('utc', now()), expiry, NULL, timezone('utc', now())
  )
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
  RETURNING fence_version INTO version;

  IF version IS NULL THEN
    RETURN NULL;
  END IF;
  RETURN jsonb_build_object(
    'lease_token', token,
    'fence_version', version,
    'expires_at', expiry,
    'owner_job_key', p_job_key
  );
END;
$$;

CREATE OR REPLACE FUNCTION public.release_morpheuswire_project_prelaunch_fence(
  p_project_id text,
  p_job_key text,
  p_lease_token uuid,
  p_fence_version bigint
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  released_project text;
BEGIN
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
  WHERE project_id = p_project_id
    AND owner_job_key = p_job_key
    AND owner_worker_name LIKE 'prelaunch:%'
    AND status = 'held'
    AND lease_token = p_lease_token
    AND fence_version = p_fence_version
  RETURNING project_id INTO released_project;
  RETURN released_project IS NOT NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.heartbeat_morpheuswire_project_prelaunch_fence(
  p_project_id text,
  p_job_key text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_ttl_seconds integer DEFAULT 600
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  renewed_project text;
BEGIN
  UPDATE public.morpheuswire_project_execution_fences AS fence
  SET heartbeat_at = timezone('utc', now()),
      expires_at = timezone('utc', now())
        + make_interval(secs => greatest(30, least(coalesce(p_ttl_seconds, 600), 3600))),
      updated_at = timezone('utc', now())
  WHERE fence.project_id = p_project_id
    AND fence.owner_job_key = p_job_key
    AND fence.owner_worker_name LIKE 'prelaunch:%'
    AND fence.status = 'held'
    AND fence.lease_token = p_lease_token
    AND fence.fence_version = p_fence_version
    AND fence.expires_at > timezone('utc', now())
    AND EXISTS (
      SELECT 1
      FROM public.morpheuswire_pipeline_jobs job
      WHERE job.id = fence.owner_job_id
        AND job.project_id = p_project_id
        AND job.job_key = p_job_key
        AND job.status = 'queued'
        AND coalesce(job.cancel_requested, false) = false
    )
  RETURNING fence.project_id INTO renewed_project;
  RETURN renewed_project IS NOT NULL;
END;
$$;

-- Publish prelaunch outcome only while the exact token/version still owns the
-- project. The row update and lease release are one transaction, so a stale
-- sidecar cannot queue/error the job after another prelaunch owner takes over.
CREATE OR REPLACE FUNCTION public.transition_morpheuswire_project_prelaunch(
  p_project_id text,
  p_job_key text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_status text,
  p_progress integer,
  p_message text,
  p_active_phase integer,
  p_target_phase integer,
  p_cancel_requested boolean,
  p_payload jsonb,
  p_attempt_count integer,
  p_next_eligible_at timestamptz,
  p_expected_authoring_revision text,
  p_retry_scope_revision text
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  queued_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  effective_status text := lower(coalesce(p_status, ''));
  effective_cancel boolean;
  touched_id uuid;
BEGIN
  IF effective_status NOT IN ('queued', 'error') THEN
    RAISE EXCEPTION 'invalid prelaunch transition: %', p_status
      USING ERRCODE = '22023';
  END IF;

  SELECT job.* INTO queued_job
  FROM public.morpheuswire_pipeline_jobs job
  JOIN public.morpheuswire_project_execution_fences fence
    ON fence.project_id = job.project_id
   AND fence.owner_job_id = job.id
   AND fence.owner_job_key = job.job_key
  WHERE job.project_id = p_project_id
    AND job.job_key = p_job_key
    AND job.status = 'queued'
    AND fence.status = 'held'
    AND fence.owner_worker_name LIKE 'prelaunch:%'
    AND fence.lease_token = p_lease_token
    AND fence.fence_version = p_fence_version
    AND fence.expires_at > timezone('utc', now())
  FOR UPDATE OF job, fence;
  IF NOT FOUND THEN
    RETURN false;
  END IF;

  effective_cancel := coalesce(p_cancel_requested, false)
    OR coalesce(queued_job.cancel_requested, false)
    OR coalesce((queued_job.payload->>'cancelRequested')::boolean, false)
    OR coalesce((queued_job.payload->>'cancel_requested')::boolean, false);
  IF effective_cancel THEN
    effective_status := 'error';
  END IF;

  PERFORM set_config(
    'morpheuswire.prelaunch_lease_token', p_lease_token::text, true
  );
  PERFORM set_config(
    'morpheuswire.prelaunch_fence_version', p_fence_version::text, true
  );

  UPDATE public.morpheuswire_pipeline_jobs
  SET status = effective_status,
      progress = greatest(0, least(coalesce(p_progress, progress), 100)),
      message = CASE
        WHEN effective_cancel THEN 'Stopped by user'
        ELSE coalesce(p_message, message)
      END,
      active_phase = coalesce(p_active_phase, active_phase),
      target_phase = coalesce(p_target_phase, target_phase),
      cancel_requested = effective_cancel,
      payload = coalesce(p_payload, payload) || CASE
        WHEN effective_cancel THEN jsonb_build_object(
          'cancelRequested', true,
          'cancel_requested', true,
          'prelaunchPending', false,
          'prelaunch_pending', false
        )
        ELSE '{}'::jsonb
      END,
      worker_name = NULL,
      claimed_by = NULL,
      started_at = NULL,
      completed_at = CASE
        WHEN effective_status = 'error' THEN timezone('utc', now())
        ELSE NULL
      END,
      attempt_count = coalesce(p_attempt_count, attempt_count),
      next_eligible_at = p_next_eligible_at,
      expected_authoring_revision = coalesce(
        nullif(p_expected_authoring_revision, ''),
        expected_authoring_revision
      ),
      retry_scope_revision = coalesce(
        nullif(p_retry_scope_revision, ''),
        retry_scope_revision
      ),
      updated_at = timezone('utc', now())
  WHERE id = queued_job.id
  RETURNING id INTO touched_id;
  IF touched_id IS NULL THEN
    RETURN false;
  END IF;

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
  WHERE project_id = p_project_id
    AND status = 'held'
    AND lease_token = p_lease_token
    AND fence_version = p_fence_version;
  RETURN FOUND;
END;
$$;

CREATE OR REPLACE FUNCTION public.recover_morpheuswire_orphaned_prelaunch(
  p_project_id text,
  p_job_key text,
  p_stale_before timestamptz,
  p_message text,
  p_payload jsonb
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  queued_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  touched_id uuid;
BEGIN
  IF NOT pg_try_advisory_xact_lock(hashtextextended(p_project_id, 0)) THEN
    RETURN false;
  END IF;
  SELECT * INTO queued_job
  FROM public.morpheuswire_pipeline_jobs
  WHERE project_id = p_project_id
    AND job_key = p_job_key
    AND status = 'queued'
    AND updated_at < p_stale_before
    AND coalesce(
      nullif((payload->>'prelaunch_pending')::text, '')::boolean,
      nullif((payload->>'prelaunchPending')::text, '')::boolean,
      false
    )
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN false;
  END IF;

  PERFORM 1 FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id
  FOR UPDATE;
  IF EXISTS (
    SELECT 1 FROM public.morpheuswire_project_execution_fences
    WHERE project_id = p_project_id
      AND status = 'held'
      AND expires_at > timezone('utc', now())
  ) THEN
    RETURN false;
  END IF;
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
  WHERE project_id = p_project_id;

  UPDATE public.morpheuswire_pipeline_jobs
  SET status = 'error',
      progress = 100,
      message = p_message,
      cancel_requested = false,
      payload = p_payload,
      worker_name = NULL,
      claimed_by = NULL,
      completed_at = timezone('utc', now()),
      next_eligible_at = NULL,
      updated_at = timezone('utc', now())
  WHERE id = queued_job.id
  RETURNING id INTO touched_id;
  RETURN touched_id IS NOT NULL;
END;
$$;

CREATE OR REPLACE FUNCTION public.recover_morpheuswire_stale_pipeline_claim(
  p_project_id text,
  p_job_key text,
  p_observed_lease_token uuid,
  p_observed_fence_version bigint,
  p_stale_before timestamptz,
  p_status text,
  p_progress integer,
  p_message text,
  p_cancel_requested boolean,
  p_payload jsonb,
  p_result jsonb DEFAULT NULL
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  stale_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  held public.morpheuswire_project_execution_fences%ROWTYPE;
  touched_id uuid;
  target_status text := lower(coalesce(p_status, ''));
BEGIN
  IF target_status NOT IN ('queued', 'error') THEN
    RETURN false;
  END IF;
  IF NOT pg_try_advisory_xact_lock(hashtextextended(p_project_id, 0)) THEN
    RETURN false;
  END IF;
  SELECT * INTO stale_job
  FROM public.morpheuswire_pipeline_jobs
  WHERE project_id = p_project_id
    AND job_key = p_job_key
    AND status IN ('running', 'cancel_requested')
    AND updated_at < p_stale_before
    AND project_fence_token IS NOT DISTINCT FROM p_observed_lease_token
    AND project_fence_version IS NOT DISTINCT FROM p_observed_fence_version
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN false;
  END IF;

  SELECT * INTO held
  FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id
  FOR UPDATE;
  IF FOUND AND held.status = 'held' THEN
    IF held.lease_token IS DISTINCT FROM p_observed_lease_token
       OR held.fence_version IS DISTINCT FROM p_observed_fence_version
       OR held.owner_job_id IS DISTINCT FROM stale_job.id
       OR held.expires_at > timezone('utc', now()) THEN
      RETURN false;
    END IF;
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
    WHERE project_id = p_project_id;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs
  SET status = target_status,
      progress = greatest(0, least(coalesce(p_progress, progress), 100)),
      message = p_message,
      cancel_requested = p_cancel_requested,
      payload = p_payload,
      result = coalesce(p_result, result),
      worker_name = CASE WHEN target_status = 'queued' THEN NULL ELSE worker_name END,
      claimed_by = CASE WHEN target_status = 'queued' THEN NULL ELSE claimed_by END,
      started_at = CASE WHEN target_status = 'queued' THEN NULL ELSE started_at END,
      completed_at = CASE WHEN target_status = 'error' THEN timezone('utc', now()) ELSE NULL END,
      attempt_count = CASE WHEN target_status = 'queued' THEN 0 ELSE attempt_count END,
      next_eligible_at = NULL,
      project_fence_token = NULL,
      project_fence_expires_at = NULL,
      updated_at = timezone('utc', now())
  WHERE id = stale_job.id
  RETURNING id INTO touched_id;
  RETURN touched_id IS NOT NULL;
END;
$$;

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
      WHEN job.status = 'queued' THEN 'stale_queued_revision'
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
    -- even if that operation predates this migration and has no fence row.
    AND (
      job.status = 'running'
      OR NOT EXISTS (
        SELECT 1
        FROM public.morpheuswire_pipeline_jobs running
        WHERE running.project_id = job.project_id
          AND running.status IN ('running', 'cancel_requested')
      )
    )
    -- In the event legacy concurrency left multiple running rows, reclaim at
    -- most one stale row and never race a still-heartbeating sibling.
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

  -- Two workers can row-lock two sibling job keys.  The project advisory lock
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

-- Ownership-conditional heartbeat.  Payload merging remains in the Python
-- persistence layer; this function is the final atomic ownership check.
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
BEGIN
  PERFORM 1
  FROM public.morpheuswire_project_execution_fences
  WHERE project_id = p_project_id
    AND status = 'held'
    AND lease_token = p_lease_token
    AND fence_version = p_fence_version
    AND owner_job_key = p_job_key
    AND owner_worker_name = p_worker_name
    AND expires_at > timezone('utc', now())
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN false;
  END IF;

  UPDATE public.morpheuswire_pipeline_jobs
  SET progress = coalesce(p_progress, progress),
      message = coalesce(p_message, message),
      active_phase = coalesce(p_active_phase, active_phase),
      target_phase = coalesce(p_target_phase, target_phase),
      payload = coalesce(p_payload, payload),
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

-- Fenced terminal/requeue transition.  The trigger above releases the lease
-- in this transaction.  A Stop that raced the caller's requeue snapshot is
-- converted to the terminal paused shape instead of becoming claimable.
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
   AND fence.expires_at > timezone('utc', now())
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
      -- Keep the authenticated owner identity through the BEFORE trigger.
      -- The trigger releases the fence and clears these columns for queued
      -- rows after it has verified the writer against the held lease.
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

-- Atomic A -> B handoff after a fenced authoring child. This is deliberately
-- narrower than a general hold update: it may only move an unspent held
-- reservation, only within its already-reserved USD ceiling, and it requeues
-- the owning job to media-only B in the same transaction that releases the
-- project lease. Any failed condition rolls back the entire handoff.
CREATE OR REPLACE FUNCTION public.replan_morpheuswire_pipeline_job_revision(
  p_project_id text,
  p_job_key text,
  p_worker_name text,
  p_lease_token uuid,
  p_fence_version bigint,
  p_hold_id uuid,
  p_old_authoring_revision text,
  p_new_authoring_revision text,
  p_required_max_usd numeric,
  p_progress integer,
  p_message text,
  p_active_phase integer,
  p_target_phase integer,
  p_payload jsonb
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  current_job public.morpheuswire_pipeline_jobs%ROWTYPE;
  binding_mode text;
  hold_touched uuid;
  transitioned boolean;
BEGIN
  IF nullif(trim(p_old_authoring_revision), '') IS NULL
     OR nullif(trim(p_new_authoring_revision), '') IS NULL THEN
    RETURN false;
  END IF;

  -- Serialize against heartbeat/reclaim and prove this is the exact normal
  -- authoring claim (or an exact A -> A retry), not a targeted/media-only
  -- retry attempting to roll revision-bound authority forward.
  SELECT job.* INTO current_job
  FROM public.morpheuswire_pipeline_jobs job
  JOIN public.morpheuswire_project_execution_fences fence
    ON fence.project_id = job.project_id
   AND fence.owner_job_id = job.id
   AND fence.owner_job_key = job.job_key
  WHERE job.project_id = p_project_id
    AND job.job_key = p_job_key
    AND job.status IN ('running', 'cancel_requested')
    AND job.expected_authoring_revision = p_old_authoring_revision
    AND job.project_fence_token = p_lease_token
    AND job.project_fence_version = p_fence_version
    AND fence.status = 'held'
    AND fence.owner_worker_name = p_worker_name
    AND fence.lease_token = p_lease_token
    AND fence.fence_version = p_fence_version
    AND fence.expires_at > timezone('utc', now())
  FOR UPDATE OF job, fence;
  IF NOT FOUND THEN
    RETURN false;
  END IF;

  IF coalesce(current_job.payload->'retryTargets', current_job.payload->'retry_targets')
       IS NOT NULL
     AND jsonb_typeof(
       coalesce(current_job.payload->'retryTargets', current_job.payload->'retry_targets')
     ) = 'array'
     AND jsonb_array_length(
       coalesce(current_job.payload->'retryTargets', current_job.payload->'retry_targets')
     ) > 0 THEN
    RETURN false;
  END IF;
  IF coalesce((current_job.payload->>'mediaOnly')::boolean, false)
     OR coalesce((current_job.payload->>'media_only')::boolean, false)
     OR coalesce((current_job.payload->>'skipAuthoringOnce')::boolean, false)
     OR coalesce((current_job.payload->>'skip_authoring_once')::boolean, false) THEN
    RETURN false;
  END IF;
  binding_mode := lower(coalesce(
    nullif(current_job.payload->>'authoringSpendBinding', ''),
    nullif(current_job.payload->>'authoring_spend_binding', ''),
    ''
  ));
  IF binding_mode = 'deferred' THEN
    NULL;
  ELSIF binding_mode = 'bound'
        AND p_old_authoring_revision = p_new_authoring_revision THEN
    NULL;
  ELSE
    RETURN false;
  END IF;

  IF p_hold_id IS NOT NULL THEN
    UPDATE public.morpheuswire_credit_holds
    SET authoring_revision = p_new_authoring_revision
    WHERE id = p_hold_id
      AND pipeline_job_id = p_project_id || ':' || p_job_key
      AND status = 'held'
      AND (
        (binding_mode = 'deferred' AND authoring_revision IS NULL)
        OR (
          binding_mode = 'bound'
          AND p_old_authoring_revision = p_new_authoring_revision
          AND authoring_revision = p_old_authoring_revision
        )
      )
      AND coalesce(actual_cost_usd, 0) = 0
      AND settled_credits IS NULL
      AND coalesce(estimated_cost_usd, 0) >= greatest(coalesce(p_required_max_usd, 0), 0)
    RETURNING id INTO hold_touched;
    IF hold_touched IS NULL THEN
      RAISE EXCEPTION 'revision_replan_hold_rejected: hold is spent, stale, revision-bound, or below the output plan ceiling'
        USING ERRCODE = '22023';
    END IF;
  END IF;

  transitioned := public.transition_morpheuswire_pipeline_job(
    p_project_id,
    p_job_key,
    p_worker_name,
    p_lease_token,
    p_fence_version,
    'queued',
    p_progress,
    p_message,
    p_active_phase,
    p_target_phase,
    false,
    p_payload,
    NULL,
    0,
    NULL,
    true,
    p_new_authoring_revision,
    p_new_authoring_revision
  );
  IF NOT transitioned THEN
    RAISE EXCEPTION 'project_fence_ownership_lost: revision replan transition failed'
      USING ERRCODE = '40001';
  END IF;
  RETURN true;
END;
$$;

-- Bind financial authorization and reservations to the authored revision.
-- Nullable is intentional for rolling migration of historical audit rows.
CREATE INDEX IF NOT EXISTS idx_mw_media_spend_authoring_revision
  ON public.morpheuswire_media_spend_authorizations(project_id, stage, authoring_revision);
CREATE INDEX IF NOT EXISTS idx_mw_credit_holds_job_revision_active
  ON public.morpheuswire_credit_holds(pipeline_job_id, authoring_revision)
  WHERE status = 'held';

REVOKE EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text) TO service_role;
REVOKE EXECUTE ON FUNCTION public.heartbeat_morpheuswire_pipeline_job(text, text, text, uuid, bigint, integer, text, integer, integer, jsonb) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.heartbeat_morpheuswire_pipeline_job(text, text, text, uuid, bigint, integer, text, integer, integer, jsonb) TO service_role;
REVOKE EXECUTE ON FUNCTION public.transition_morpheuswire_pipeline_job(text, text, text, uuid, bigint, text, integer, text, integer, integer, boolean, jsonb, jsonb, integer, timestamptz, boolean, text, text) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.transition_morpheuswire_pipeline_job(text, text, text, uuid, bigint, text, integer, text, integer, integer, boolean, jsonb, jsonb, integer, timestamptz, boolean, text, text) TO service_role;
REVOKE EXECUTE ON FUNCTION public.replan_morpheuswire_pipeline_job_revision(text, text, text, uuid, bigint, uuid, text, text, numeric, integer, text, integer, integer, jsonb) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.replan_morpheuswire_pipeline_job_revision(text, text, text, uuid, bigint, uuid, text, text, numeric, integer, text, integer, integer, jsonb) TO service_role;
REVOKE EXECUTE ON FUNCTION public.acquire_morpheuswire_project_prelaunch_fence(text, text, text, integer) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.acquire_morpheuswire_project_prelaunch_fence(text, text, text, integer) TO service_role;
REVOKE EXECUTE ON FUNCTION public.release_morpheuswire_project_prelaunch_fence(text, text, uuid, bigint) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.release_morpheuswire_project_prelaunch_fence(text, text, uuid, bigint) TO service_role;
REVOKE EXECUTE ON FUNCTION public.heartbeat_morpheuswire_project_prelaunch_fence(text, text, uuid, bigint, integer) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.heartbeat_morpheuswire_project_prelaunch_fence(text, text, uuid, bigint, integer) TO service_role;
REVOKE EXECUTE ON FUNCTION public.transition_morpheuswire_project_prelaunch(text, text, uuid, bigint, text, integer, text, integer, integer, boolean, jsonb, integer, timestamptz, text, text) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.transition_morpheuswire_project_prelaunch(text, text, uuid, bigint, text, integer, text, integer, integer, boolean, jsonb, integer, timestamptz, text, text) TO service_role;
REVOKE EXECUTE ON FUNCTION public.recover_morpheuswire_orphaned_prelaunch(text, text, timestamptz, text, jsonb) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.recover_morpheuswire_orphaned_prelaunch(text, text, timestamptz, text, jsonb) TO service_role;
REVOKE EXECUTE ON FUNCTION public.recover_morpheuswire_stale_pipeline_claim(text, text, uuid, bigint, timestamptz, text, integer, text, boolean, jsonb, jsonb) FROM public, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.recover_morpheuswire_stale_pipeline_claim(text, text, uuid, bigint, timestamptz, text, integer, text, boolean, jsonb, jsonb) TO service_role;

COMMIT;
