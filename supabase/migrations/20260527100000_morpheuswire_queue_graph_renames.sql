-- Migration: canonical morpheuswire queue/graph persistence names (2026-05-27)
--
-- Renames the active pipeline job and graph snapshot tables to the canonical
-- morpheuswire prefix. Legacy table views and RPC wrappers remain in place so
-- older deploys can roll through without losing read/write compatibility.

BEGIN;

DO $$
BEGIN
  IF to_regclass('public.morpheuswire_pipeline_jobs') IS NULL
     AND EXISTS (
       SELECT 1
       FROM pg_class c
       JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE n.nspname = 'public'
         AND c.relname = 'screenwire_pipeline_jobs'
         AND c.relkind IN ('r', 'p')
     ) THEN
    EXECUTE 'ALTER TABLE public.screenwire_pipeline_jobs RENAME TO morpheuswire_pipeline_jobs';
  END IF;

  IF to_regclass('public.morpheuswire_project_graph_snapshots') IS NULL
     AND EXISTS (
       SELECT 1
       FROM pg_class c
       JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE n.nspname = 'public'
         AND c.relname = 'screenwire_project_graph_snapshots'
         AND c.relkind IN ('r', 'p')
     ) THEN
    EXECUTE 'ALTER TABLE public.screenwire_project_graph_snapshots RENAME TO morpheuswire_project_graph_snapshots';
  END IF;

  IF to_regclass('public.morpheuswire_project_graph_ops') IS NULL
     AND EXISTS (
       SELECT 1
       FROM pg_class c
       JOIN pg_namespace n ON n.oid = c.relnamespace
       WHERE n.nspname = 'public'
         AND c.relname = 'screenwire_project_graph_ops'
         AND c.relkind IN ('r', 'p')
     ) THEN
    EXECUTE 'ALTER TABLE public.screenwire_project_graph_ops RENAME TO morpheuswire_project_graph_ops';
  END IF;
END $$;

ALTER INDEX IF EXISTS public.idx_screenwire_pipeline_jobs_project_status
  RENAME TO idx_morpheuswire_pipeline_jobs_project_status;
ALTER INDEX IF EXISTS public.idx_screenwire_pipeline_jobs_owner_user
  RENAME TO idx_morpheuswire_pipeline_jobs_owner_user;
ALTER INDEX IF EXISTS public.idx_screenwire_pipeline_jobs_next_eligible
  RENAME TO idx_morpheuswire_pipeline_jobs_next_eligible;
ALTER INDEX IF EXISTS public.idx_screenwire_pipeline_jobs_team_id
  RENAME TO idx_morpheuswire_pipeline_jobs_team_id;
ALTER INDEX IF EXISTS public.idx_screenwire_pipeline_jobs_team_updated
  RENAME TO idx_morpheuswire_pipeline_jobs_team_updated;
ALTER INDEX IF EXISTS public.idx_screenwire_graph_ops_project_created
  RENAME TO idx_morpheuswire_graph_ops_project_created;

DO $$
BEGIN
  IF to_regclass('public.morpheuswire_pipeline_jobs') IS NOT NULL
     AND EXISTS (
       SELECT 1
       FROM pg_trigger
       WHERE tgrelid = 'public.morpheuswire_pipeline_jobs'::regclass
         AND tgname = 'set_screenwire_pipeline_jobs_updated_at'
     )
     AND NOT EXISTS (
       SELECT 1
       FROM pg_trigger
       WHERE tgrelid = 'public.morpheuswire_pipeline_jobs'::regclass
         AND tgname = 'set_morpheuswire_pipeline_jobs_updated_at'
     ) THEN
    EXECUTE 'ALTER TRIGGER set_screenwire_pipeline_jobs_updated_at ON public.morpheuswire_pipeline_jobs RENAME TO set_morpheuswire_pipeline_jobs_updated_at';
  END IF;

  IF to_regclass('public.morpheuswire_project_graph_snapshots') IS NOT NULL
     AND EXISTS (
       SELECT 1
       FROM pg_trigger
       WHERE tgrelid = 'public.morpheuswire_project_graph_snapshots'::regclass
         AND tgname = 'set_screenwire_project_graph_snapshots_updated_at'
     )
     AND NOT EXISTS (
       SELECT 1
       FROM pg_trigger
       WHERE tgrelid = 'public.morpheuswire_project_graph_snapshots'::regclass
         AND tgname = 'set_morpheuswire_project_graph_snapshots_updated_at'
     ) THEN
    EXECUTE 'ALTER TRIGGER set_screenwire_project_graph_snapshots_updated_at ON public.morpheuswire_project_graph_snapshots RENAME TO set_morpheuswire_project_graph_snapshots_updated_at';
  END IF;
END $$;

DROP VIEW IF EXISTS public.screenwire_pipeline_jobs;
DROP VIEW IF EXISTS public.screenwire_project_graph_snapshots;
DROP VIEW IF EXISTS public.screenwire_project_graph_ops;

CREATE OR REPLACE VIEW public.screenwire_pipeline_jobs
WITH (security_invoker = true) AS
SELECT *
FROM public.morpheuswire_pipeline_jobs;

CREATE OR REPLACE VIEW public.screenwire_project_graph_snapshots
WITH (security_invoker = true) AS
SELECT *
FROM public.morpheuswire_project_graph_snapshots;

CREATE OR REPLACE VIEW public.screenwire_project_graph_ops
WITH (security_invoker = true) AS
SELECT *
FROM public.morpheuswire_project_graph_ops;

GRANT SELECT, INSERT, UPDATE, DELETE ON public.screenwire_pipeline_jobs TO authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.screenwire_project_graph_snapshots TO authenticated, service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.screenwire_project_graph_ops TO authenticated, service_role;

DROP FUNCTION IF EXISTS public.claim_screenwire_pipeline_job(text);
DROP FUNCTION IF EXISTS public.claim_screenwire_pipeline_job(text, text);
DROP FUNCTION IF EXISTS public.claim_screenwire_pipeline_job(text, text, text);
DROP FUNCTION IF EXISTS public.claim_morpheuswire_pipeline_job(text);
DROP FUNCTION IF EXISTS public.claim_morpheuswire_pipeline_job(text, text);
DROP FUNCTION IF EXISTS public.claim_morpheuswire_pipeline_job(text, text, text);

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

ALTER FUNCTION public.claim_morpheuswire_pipeline_job(text, text, text)
  SET search_path = public;

CREATE OR REPLACE FUNCTION public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text,
  p_worker_revision text
)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE sql
SECURITY DEFINER
AS $$
  SELECT *
  FROM public.claim_morpheuswire_pipeline_job(target_worker, p_worker_origin, p_worker_revision);
$$;

CREATE OR REPLACE FUNCTION public.claim_screenwire_pipeline_job(
  target_worker text,
  p_worker_origin text
)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE sql
SECURITY DEFINER
AS $$
  SELECT *
  FROM public.claim_morpheuswire_pipeline_job(target_worker, p_worker_origin, 'dev')
  WHERE coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev';
$$;

CREATE OR REPLACE FUNCTION public.claim_screenwire_pipeline_job(target_worker text)
RETURNS SETOF public.morpheuswire_pipeline_jobs
LANGUAGE sql
SECURITY DEFINER
AS $$
  SELECT *
  FROM public.claim_morpheuswire_pipeline_job(target_worker, NULL, 'dev')
  WHERE coalesce(nullif(left(coalesce(payload->>'dispatch_revision', payload->>'dispatchRevision', ''), 12), ''), 'dev') = 'dev';
$$;

ALTER FUNCTION public.claim_screenwire_pipeline_job(text, text, text)
  SET search_path = public;
ALTER FUNCTION public.claim_screenwire_pipeline_job(text, text)
  SET search_path = public;
ALTER FUNCTION public.claim_screenwire_pipeline_job(text)
  SET search_path = public;

COMMIT;
