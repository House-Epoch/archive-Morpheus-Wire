-- Capability-gated operator audit dispatch; no provider or wallet calls.
begin;
CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job_with_capabilities(
  target_worker text,
  p_worker_origin text,
  p_worker_revision text,
  p_capabilities text[]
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
    AND (job.job_key <> 'operator_av_audit' OR (p_worker_origin = 'railway-prod'
      AND normalized_worker_revision <> 'dev' AND coalesce('operator_av_audit/v1' = ANY(p_capabilities), false)))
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

CREATE OR REPLACE FUNCTION public.claim_morpheuswire_pipeline_job(
  target_worker text, p_worker_origin text DEFAULT NULL, p_worker_revision text DEFAULT NULL
) RETURNS SETOF public.morpheuswire_pipeline_jobs LANGUAGE sql SECURITY DEFINER
SET search_path = public, pg_temp AS $$
  SELECT * FROM public.claim_morpheuswire_pipeline_job_with_capabilities(
    target_worker,p_worker_origin,p_worker_revision,ARRAY[]::text[]);
$$;
REVOKE ALL ON FUNCTION public.claim_morpheuswire_pipeline_job_with_capabilities(text,text,text,text[]) FROM public,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.claim_morpheuswire_pipeline_job_with_capabilities(text,text,text,text[]) TO service_role;

CREATE TABLE public.morpheuswire_av_audit_dispatches (
  run_id uuid PRIMARY KEY,
  project_id text NOT NULL UNIQUE REFERENCES public.user_projects(id),
  owner_user_id uuid NOT NULL REFERENCES auth.users(id),
  source_project_id text NOT NULL REFERENCES public.user_projects(id),
  job_id uuid NOT NULL UNIQUE REFERENCES public.morpheuswire_pipeline_jobs(id),
  selection_reference jsonb NOT NULL,
  selection jsonb NOT NULL,
  control_reference jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.morpheuswire_av_audit_dispatches ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.morpheuswire_av_audit_dispatches FROM public,anon,authenticated,service_role;
GRANT SELECT ON public.morpheuswire_av_audit_dispatches TO service_role;
CREATE POLICY av_audit_operator_read ON public.morpheuswire_av_audit_dispatches
  FOR SELECT TO service_role USING(true);

CREATE FUNCTION public.morpheuswire_dispatch_av_audit(
  p_owner_user_id uuid,p_selection_reference jsonb,p_selection_canonical text,p_worker_revision text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE
  selected jsonb; source public.user_projects%rowtype;
  prior public.morpheuswire_av_audit_dispatches%rowtype;
  run uuid; audit_project text; queue_id uuid;
BEGIN
  IF p_selection_canonical IS NULL OR octet_length(p_selection_canonical)>65536
    OR length(coalesce(p_worker_revision,'')) NOT BETWEEN 1 AND 12 OR p_worker_revision='dev'
    THEN RAISE EXCEPTION 'av_dispatch_selection_invalid'; END IF;
  selected:=p_selection_canonical::jsonb;
  IF selected->>'format' IS DISTINCT FROM 'ms.operator_av_selection/v1'
    OR selected->>'user_id' IS DISTINCT FROM p_owner_user_id::text
    OR selected->'operator_authorized' IS DISTINCT FROM 'true'::jsonb
    OR selected->'automatic_acceptance' IS DISTINCT FROM 'false'::jsonb
    OR selected->'maximum_micro_usd' IS DISTINCT FROM '6000000'::jsonb
    OR length(trim(coalesce(selected->>'reason',''))) NOT BETWEEN 1 AND 8000
    OR selected-array['format','source_project_id','user_id','source_run_id','clip_id','source_reference',
      'candidate_reference','director_input_reference','direction_reference','compiled_request_reference',
      'media_attempt_id','image_references','audit_project_id','audit_run_id','reason','recorded_at','expires_at',
      'maximum_micro_usd','operator_authorized','automatic_acceptance'] <> '{}'::jsonb
    OR jsonb_typeof(selected->'image_references') IS DISTINCT FROM 'array'
    OR jsonb_array_length(selected->'image_references')>10 THEN RAISE EXCEPTION 'av_dispatch_selection_invalid'; END IF;
  run:=(selected->>'audit_run_id')::uuid; audit_project:=selected->>'audit_project_id';
  IF audit_project !~ '^[a-z0-9][a-z0-9_-]{0,119}$' OR audit_project=selected->>'source_project_id'
    OR run=(selected->>'source_run_id')::uuid THEN RAISE EXCEPTION 'av_dispatch_isolation_required'; END IF;
  SELECT * INTO source FROM public.user_projects WHERE id=selected->>'source_project_id' AND owner_user_id=p_owner_user_id;
  IF NOT FOUND THEN RAISE EXCEPTION 'av_dispatch_owner_required'; END IF;
  PERFORM public.morpheuswire_av_require_reference(p_selection_reference,source.id,'manifest','application/json');
  IF encode(sha256(convert_to(p_selection_canonical,'UTF8')),'hex') IS DISTINCT FROM p_selection_reference->>'sha256'
    THEN RAISE EXCEPTION 'av_dispatch_selection_hash'; END IF;
  -- Serialize exact replay before creating either project or queue row.
  PERFORM pg_advisory_xact_lock(hashtextextended('av_audit:'||run::text,0));
  SELECT * INTO prior FROM public.morpheuswire_av_audit_dispatches WHERE run_id=run;
  IF FOUND THEN
    IF prior.owner_user_id<>p_owner_user_id OR prior.selection IS DISTINCT FROM selected
      OR prior.selection_reference IS DISTINCT FROM p_selection_reference THEN RAISE EXCEPTION 'av_dispatch_conflict'; END IF;
    RETURN to_jsonb(prior);
  END IF;
  IF (selected->>'recorded_at')::timestamptz>now() OR (selected->>'expires_at')::timestamptz<=now()
    OR (selected->>'expires_at')::timestamptz<=(selected->>'recorded_at')::timestamptz
    OR (selected->>'expires_at')::timestamptz-(selected->>'recorded_at')::timestamptz>interval '24 hours'
    OR selected->>'recorded_at' IS NULL OR selected->>'expires_at' IS NULL THEN RAISE EXCEPTION 'av_dispatch_expired'; END IF;
  PERFORM 1 FROM public.morpheuswire_production_attempts attempt JOIN public.morpheuswire_production_budgets budget ON budget.id=attempt.run_id
    WHERE attempt.id=(selected->>'media_attempt_id')::uuid AND attempt.run_id=(selected->>'source_run_id')::uuid
      AND budget.project_id=source.id AND budget.owner_user_id=p_owner_user_id
      AND attempt.status='complete' AND attempt.outcome='delivered' AND attempt.actual_micro_usd IS NOT NULL
      AND attempt.artifact_id=(selected#>>'{source_reference,artifact_id}')::uuid;
  IF NOT FOUND THEN RAISE EXCEPTION 'av_dispatch_settled_source_required'; END IF;
  PERFORM public.morpheuswire_av_require_reference(selected->'source_reference',source.id,'clip','video/mp4');
  IF EXISTS(SELECT 1 FROM public.user_projects WHERE id=audit_project)
    OR EXISTS(SELECT 1 FROM public.morpheuswire_projects WHERE id=audit_project)
    OR EXISTS(SELECT 1 FROM public.morpheuswire_production_budgets WHERE id=run)
    THEN RAISE EXCEPTION 'av_dispatch_isolated_identity_exists'; END IF;
  INSERT INTO public.user_projects(id,owner_user_id,owner_email,name,concept,storage_prefix)
    VALUES(audit_project,p_owner_user_id,source.owner_email,'Full audiovisual advisory audit',
      jsonb_build_object('operator_av_selection',p_selection_reference),audit_project);
  INSERT INTO public.morpheuswire_projects(id,slug,owner_user_id,name,storage_prefix,metadata)
    VALUES(audit_project,audit_project,p_owner_user_id,'Full audiovisual advisory audit',audit_project,
      jsonb_build_object('operator_av_selection',p_selection_reference));
  queue_id:=extensions.uuid_generate_v5(run,'ms.operator_av:queue');
  INSERT INTO public.morpheuswire_pipeline_jobs(id,project_id,owner_user_id,job_key,status,progress,target_phase,cancel_requested,payload)
    VALUES(queue_id,audit_project,p_owner_user_id,'operator_av_audit','queued',0,0,false,
      jsonb_build_object('worker_origin','railway-prod','dispatch_revision',p_worker_revision,
        'operator_av_audit',jsonb_build_object('format','ms.operator_av_dispatch/v1','run_id',run)));
  INSERT INTO public.morpheuswire_av_audit_dispatches(run_id,project_id,owner_user_id,source_project_id,job_id,selection_reference,selection)
    VALUES(run,audit_project,p_owner_user_id,source.id,queue_id,p_selection_reference,selected) RETURNING * INTO prior;
  RETURN to_jsonb(prior);
END;
$$;

CREATE FUNCTION public.morpheuswire_validate_av_audit_claim(
 p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
BEGIN
  PERFORM 1 FROM public.morpheuswire_av_audit_dispatches audit
    JOIN public.morpheuswire_pipeline_jobs job ON job.id=audit.job_id
    JOIN public.user_projects project ON project.id=audit.project_id
    JOIN public.morpheuswire_project_execution_fences fence ON fence.project_id=audit.project_id
    WHERE audit.run_id=p_run_id AND audit.owner_user_id=p_owner_user_id AND project.owner_user_id=p_owner_user_id
      AND audit.job_id=p_job_id AND job.project_id=audit.project_id AND job.owner_user_id=p_owner_user_id
      AND job.job_key='operator_av_audit' AND job.status='running' AND NOT job.cancel_requested
      AND job.project_fence_token=p_fence_token AND job.project_fence_version=p_fence_version
      AND job.payload#>>'{operator_av_audit,run_id}'=p_run_id::text
      AND fence.owner_job_id=p_job_id AND fence.owner_worker_name=job.worker_name
      AND fence.lease_token=p_fence_token AND fence.fence_version=p_fence_version
      AND fence.status='held' AND fence.expires_at>now();
  IF NOT FOUND THEN RAISE EXCEPTION 'av_audit_claim_lost'; END IF;
  RETURN jsonb_build_object('valid',true);
END;
$$;
CREATE FUNCTION public.morpheuswire_attach_av_audit_control(
 p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_control_reference jsonb
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE audit public.morpheuswire_av_audit_dispatches%rowtype;
BEGIN
  SELECT * INTO audit FROM public.morpheuswire_av_audit_dispatches WHERE run_id=p_run_id FOR UPDATE;
  PERFORM public.morpheuswire_validate_av_audit_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  PERFORM public.morpheuswire_av_require_reference(p_control_reference,audit.project_id,'manifest','application/json');
  IF audit.control_reference IS NOT NULL AND audit.control_reference IS DISTINCT FROM p_control_reference
    THEN RAISE EXCEPTION 'av_audit_control_immutable'; END IF;
  UPDATE public.morpheuswire_av_audit_dispatches SET control_reference=p_control_reference WHERE run_id=p_run_id;
  RETURN p_control_reference;
END;
$$;
REVOKE ALL ON FUNCTION public.morpheuswire_dispatch_av_audit(uuid,jsonb,text,text),
  public.morpheuswire_validate_av_audit_claim(uuid,uuid,uuid,uuid,bigint),
  public.morpheuswire_attach_av_audit_control(uuid,uuid,uuid,uuid,bigint,jsonb) FROM public,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.morpheuswire_dispatch_av_audit(uuid,jsonb,text,text),
  public.morpheuswire_validate_av_audit_claim(uuid,uuid,uuid,uuid,bigint),
  public.morpheuswire_attach_av_audit_control(uuid,uuid,uuid,uuid,bigint,jsonb) TO service_role;
CREATE TABLE public.morpheuswire_av_audit_resumptions (
  id uuid PRIMARY KEY,
  run_id uuid NOT NULL REFERENCES public.morpheuswire_av_audit_dispatches(run_id),
  owner_user_id uuid NOT NULL REFERENCES auth.users(id),
  reason text NOT NULL CHECK(length(btrim(reason)) BETWEEN 1 AND 8000),
  prior_result jsonb,
  prior_claim_count integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.morpheuswire_av_audit_resumptions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.morpheuswire_av_audit_resumptions FROM public,anon,authenticated,service_role;
GRANT SELECT ON public.morpheuswire_av_audit_resumptions TO service_role;
CREATE POLICY service_read ON public.morpheuswire_av_audit_resumptions FOR SELECT TO service_role USING(true);

CREATE FUNCTION public.morpheuswire_resume_av_audit(
  p_run_id uuid,p_owner_user_id uuid,p_control_reference jsonb,p_request_id uuid,p_reason text
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE
  audit public.morpheuswire_av_audit_dispatches%rowtype;
  job public.morpheuswire_pipeline_jobs%rowtype;
  prior public.morpheuswire_av_audit_resumptions%rowtype;
  stopped boolean;
BEGIN
  IF p_request_id IS NULL OR length(btrim(coalesce(p_reason,''))) NOT BETWEEN 1 AND 8000
    THEN RAISE EXCEPTION 'av_resume_reason_required'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('av_audit:'||p_run_id::text,0));
  -- The dispatch is immutable once control is attached. Avoid a dispatch-row
  -- lock here: Stop owns the job row and inserts a foreign key to this row.
  SELECT * INTO audit FROM public.morpheuswire_av_audit_dispatches WHERE run_id=p_run_id;
  IF NOT FOUND OR audit.owner_user_id IS DISTINCT FROM p_owner_user_id
    OR NOT EXISTS(SELECT 1 FROM public.user_projects WHERE id=audit.project_id AND owner_user_id=p_owner_user_id)
    OR audit.control_reference IS NULL OR audit.control_reference IS DISTINCT FROM p_control_reference
    THEN RAISE EXCEPTION 'av_resume_owned_control_required'; END IF;
  PERFORM public.morpheuswire_av_require_reference(p_control_reference,audit.project_id,'manifest','application/json');
  SELECT * INTO prior FROM public.morpheuswire_av_audit_resumptions WHERE id=p_request_id;
  IF FOUND THEN
    IF prior.run_id<>p_run_id OR prior.owner_user_id<>p_owner_user_id OR prior.reason IS DISTINCT FROM p_reason
      THEN RAISE EXCEPTION 'av_resume_replay_conflict'; END IF;
    RETURN to_jsonb(prior);
  END IF;
  stopped:=EXISTS(SELECT 1 FROM public.morpheuswire_av_audit_stops WHERE run_id=p_run_id);
  PERFORM 1 FROM public.morpheuswire_production_budgets WHERE id=p_run_id FOR UPDATE;
  PERFORM 1 FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id ORDER BY id FOR UPDATE;
  SELECT * INTO job FROM public.morpheuswire_pipeline_jobs WHERE id=audit.job_id FOR UPDATE;
  IF NOT FOUND OR job.project_id<>audit.project_id OR job.owner_user_id<>p_owner_user_id
    OR job.job_key<>'operator_av_audit'
    OR NOT (job.status='error' OR (stopped AND job.status IN ('cancel_requested','cancelled','canceled')))
    OR (job.cancel_requested AND NOT stopped)
    OR job.payload#>>'{operator_av_audit,run_id}' IS DISTINCT FROM p_run_id::text
    THEN RAISE EXCEPTION 'av_resume_parked_job_required'; END IF;
  PERFORM 1 FROM public.morpheuswire_project_execution_fences WHERE project_id=audit.project_id FOR UPDATE;
  IF EXISTS(SELECT 1 FROM public.morpheuswire_project_execution_fences
      WHERE project_id=audit.project_id AND status='held' AND expires_at>now())
    OR EXISTS(SELECT 1 FROM public.morpheuswire_pipeline_jobs
      WHERE project_id=audit.project_id AND id<>job.id AND status IN ('queued','running'))
    THEN RAISE EXCEPTION 'av_resume_active_execution'; END IF;
  -- Lock the exact original pair; never reserve new work or infer an unknown POST failed.
  IF stopped THEN
    IF NOT EXISTS(SELECT 1 FROM public.morpheuswire_av_audit_stop_reconciliations WHERE run_id=p_run_id)
      OR EXISTS(SELECT 1 FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id
        AND id NOT IN (extensions.uuid_generate_v5(p_run_id,'ms.operator_av:gemini31_av_24fps_v1'),
          extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1')))
      OR EXISTS(SELECT 1 FROM (VALUES
          (extensions.uuid_generate_v5(p_run_id,'ms.operator_av:gemini31_av_24fps_v1')),
          (extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1'))) slots(id)
        LEFT JOIN public.morpheuswire_production_attempts paid ON paid.run_id=p_run_id AND paid.id=slots.id
        WHERE public.morpheuswire_av_cancellation_matches(p_run_id,slots.id) IS NOT TRUE
          AND (paid.id IS NULL OR paid.status NOT IN ('submitting','submitted','complete')
            OR (nullif(paid.provider_request_id,'') IS NULL AND paid.response_manifest IS NULL)))
      THEN RAISE EXCEPTION 'av_resume_exact_known_pair_required'; END IF;
  ELSIF (SELECT count(*) FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id)<>2
    OR EXISTS(SELECT 1 FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id AND (
      id NOT IN (extensions.uuid_generate_v5(p_run_id,'ms.operator_av:gemini31_av_24fps_v1'),
        extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1'))
      OR status NOT IN ('submitting','submitted','complete')
      OR (nullif(provider_request_id,'') IS NULL AND response_manifest IS NULL)))
    THEN RAISE EXCEPTION 'av_resume_exact_known_pair_required'; END IF;
  INSERT INTO public.morpheuswire_av_audit_resumptions(id,run_id,owner_user_id,reason,prior_result,prior_claim_count)
    VALUES(p_request_id,p_run_id,p_owner_user_id,p_reason,job.result,job.attempt_count) RETURNING * INTO prior;
  UPDATE public.morpheuswire_pipeline_jobs SET status='queued',cancel_requested=false,worker_name=NULL,claimed_by=NULL,
    project_fence_token=NULL,project_fence_version=NULL,project_fence_expires_at=NULL,
    next_eligible_at=NULL,attempt_count=0,updated_at=now()
    WHERE id=job.id;
  RETURN to_jsonb(prior);
END;
$$;
REVOKE ALL ON FUNCTION public.morpheuswire_resume_av_audit(uuid,uuid,jsonb,uuid,text) FROM public,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.morpheuswire_resume_av_audit(uuid,uuid,jsonb,uuid,text) TO service_role;
-- A Stop revokes first-POST authority immediately. It never guesses the cost of
-- an already submitted request. Cleanup is a separate bounded cloud sweep.
CREATE TABLE public.morpheuswire_av_audit_stops (
  run_id uuid PRIMARY KEY REFERENCES public.morpheuswire_av_audit_dispatches(run_id),
  project_id text NOT NULL, owner_user_id uuid NOT NULL, job_id uuid NOT NULL,
  control_reference jsonb, source_job jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.morpheuswire_av_audit_cancellations (
  attempt_id uuid PRIMARY KEY, run_id uuid NOT NULL REFERENCES public.morpheuswire_av_audit_stops(run_id),
  kind text NOT NULL CHECK(kind IN ('never_reserved','reserved_canceled')),
  original_attempt jsonb, created_at timestamptz NOT NULL DEFAULT now(),
  CHECK((kind='never_reserved' AND original_attempt IS NULL)
    OR (kind='reserved_canceled' AND jsonb_typeof(original_attempt)='object'))
);
CREATE TABLE public.morpheuswire_av_audit_stop_reconciliations (
  run_id uuid PRIMARY KEY REFERENCES public.morpheuswire_av_audit_stops(run_id),
  source_job jsonb NOT NULL, canceled_attempt_ids jsonb NOT NULL,
  retained_attempt_ids jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.morpheuswire_av_audit_stops ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.morpheuswire_av_audit_cancellations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.morpheuswire_av_audit_stop_reconciliations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.morpheuswire_av_audit_stops,public.morpheuswire_av_audit_cancellations,
  public.morpheuswire_av_audit_stop_reconciliations FROM public,anon,authenticated,service_role;
GRANT SELECT ON public.morpheuswire_av_audit_stops,public.morpheuswire_av_audit_cancellations,
  public.morpheuswire_av_audit_stop_reconciliations TO service_role;
CREATE POLICY service_read ON public.morpheuswire_av_audit_stops FOR SELECT TO service_role USING(true);
CREATE POLICY service_read ON public.morpheuswire_av_audit_cancellations FOR SELECT TO service_role USING(true);
CREATE POLICY service_read ON public.morpheuswire_av_audit_stop_reconciliations FOR SELECT TO service_role USING(true);

CREATE FUNCTION public.morpheuswire_record_av_audit_stop() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE audit public.morpheuswire_av_audit_dispatches%rowtype;
BEGIN
  IF NEW.job_key<>'operator_av_audit' OR NOT (NEW.cancel_requested
    OR NEW.status IN ('cancel_requested','cancelled','canceled')) THEN RETURN NEW; END IF;
  SELECT * INTO audit FROM public.morpheuswire_av_audit_dispatches WHERE job_id=NEW.id;
  IF NOT FOUND OR audit.project_id IS DISTINCT FROM NEW.project_id
    OR audit.owner_user_id IS DISTINCT FROM NEW.owner_user_id
    THEN RAISE EXCEPTION 'av_stop_dispatch_identity'; END IF;
  INSERT INTO public.morpheuswire_av_audit_stops(run_id,project_id,owner_user_id,job_id,control_reference,source_job)
    VALUES(audit.run_id,audit.project_id,audit.owner_user_id,audit.job_id,audit.control_reference,to_jsonb(NEW))
    ON CONFLICT(run_id) DO NOTHING;
  RETURN NEW;
END; $$;
CREATE TRIGGER morpheuswire_av_audit_stop_capture AFTER UPDATE OF cancel_requested,status
  ON public.morpheuswire_pipeline_jobs FOR EACH ROW EXECUTE FUNCTION public.morpheuswire_record_av_audit_stop();

CREATE FUNCTION public.morpheuswire_guard_stopped_av_attempt() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE audit public.morpheuswire_av_audit_dispatches%rowtype; job public.morpheuswire_pipeline_jobs%rowtype;
BEGIN
  IF TG_OP='UPDATE' AND NOT (OLD.status='reserved' AND NEW.status IN ('submitting','submitted')) THEN RETURN NEW; END IF;
  SELECT * INTO audit FROM public.morpheuswire_av_audit_dispatches WHERE run_id=NEW.run_id;
  IF NOT FOUND THEN RETURN NEW; END IF;
  -- Budget/attempt callers already hold their money locks. The job lock makes
  -- a concurrent Stop commit visible before either INSERT or the POST edge.
  SELECT * INTO job FROM public.morpheuswire_pipeline_jobs WHERE id=audit.job_id FOR UPDATE;
  IF job.project_id IS DISTINCT FROM audit.project_id OR job.owner_user_id IS DISTINCT FROM audit.owner_user_id
    OR job.job_key IS DISTINCT FROM 'operator_av_audit' OR job.cancel_requested
    OR job.status IN ('cancel_requested','cancelled','canceled')
    OR EXISTS(SELECT 1 FROM public.morpheuswire_av_audit_stops WHERE run_id=NEW.run_id)
    THEN RAISE EXCEPTION 'av_audit_stopped_no_new_submission'; END IF;
  IF NEW.id NOT IN (extensions.uuid_generate_v5(NEW.run_id,'ms.operator_av:gemini31_av_24fps_v1'),
    extensions.uuid_generate_v5(NEW.run_id,'ms.operator_av:whisper_diarization_120s_v1'))
    THEN RAISE EXCEPTION 'av_audit_fixed_attempt_required'; END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER morpheuswire_av_attempt_stop_guard BEFORE INSERT OR UPDATE OF status
  ON public.morpheuswire_production_attempts FOR EACH ROW EXECUTE FUNCTION public.morpheuswire_guard_stopped_av_attempt();

CREATE FUNCTION public.morpheuswire_av_cancellation_matches(p_run_id uuid,p_attempt_id uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE proof public.morpheuswire_av_audit_cancellations%rowtype; current_attempt jsonb; original jsonb;
BEGIN
  IF p_attempt_id NOT IN (extensions.uuid_generate_v5(p_run_id,'ms.operator_av:gemini31_av_24fps_v1'),
    extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1')) THEN RETURN false; END IF;
  SELECT * INTO proof FROM public.morpheuswire_av_audit_cancellations WHERE run_id=p_run_id AND attempt_id=p_attempt_id;
  IF NOT FOUND THEN RETURN false; END IF;
  SELECT to_jsonb(a) INTO current_attempt FROM public.morpheuswire_production_attempts a WHERE id=p_attempt_id AND run_id=p_run_id;
  IF proof.kind='never_reserved' THEN RETURN current_attempt IS NULL AND proof.original_attempt IS NULL; END IF;
  original:=proof.original_attempt;
  RETURN current_attempt IS NOT NULL AND original->>'status'='reserved'
    AND original->>'id'=p_attempt_id::text AND original->>'run_id'=p_run_id::text
    AND current_attempt->>'status'='canceled' AND current_attempt->'cancel_requested'='true'::jsonb
    AND (current_attempt-array['status','cancel_requested','updated_at'])
      IS NOT DISTINCT FROM (original-array['status','cancel_requested','updated_at'])
    AND NOT EXISTS(SELECT 1 FROM jsonb_each(original) field WHERE field.key=ANY(ARRAY[
      'job_id','fence_token','fence_version','provider_request_id','receipt','response_manifest',
      'terminal_receipt','artifact_id','actual_micro_usd','actual_generated_ms','outcome','media_wallet'])
      AND field.value<>'null'::jsonb);
END; $$;

CREATE FUNCTION public.morpheuswire_reconcile_stopped_av_audits(p_limit integer DEFAULT 10) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE stop public.morpheuswire_av_audit_stops%rowtype; job public.morpheuswire_pipeline_jobs%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype; budget public.morpheuswire_production_budgets%rowtype;
  slot uuid; slots uuid[]; canceled jsonb; retained jsonb; reconciled jsonb:='[]'; skipped jsonb:='[]'; original jsonb;
BEGIN
  IF p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 20 THEN RAISE EXCEPTION 'av_stop_sweep_limit'; END IF;
  FOR stop IN SELECT s.* FROM public.morpheuswire_av_audit_stops s
    WHERE NOT EXISTS(SELECT 1 FROM public.morpheuswire_av_audit_stop_reconciliations done WHERE done.run_id=s.run_id)
    ORDER BY s.created_at,s.run_id LIMIT p_limit LOOP
    -- Same money-lock order as reserve/begin/settle, then job and fence. No
    -- provider call occurs here and a live lease is always left alone.
    SELECT * INTO budget FROM public.morpheuswire_production_budgets WHERE id=stop.run_id FOR UPDATE;
    PERFORM 1 FROM public.morpheuswire_production_attempts WHERE run_id=stop.run_id ORDER BY id FOR UPDATE;
    SELECT * INTO job FROM public.morpheuswire_pipeline_jobs WHERE id=stop.job_id FOR UPDATE;
    PERFORM 1 FROM public.morpheuswire_project_execution_fences WHERE project_id=stop.project_id FOR UPDATE;
    IF EXISTS(SELECT 1 FROM public.morpheuswire_av_audit_stop_reconciliations WHERE run_id=stop.run_id) THEN CONTINUE; END IF;
    IF job.id IS NULL OR job.project_id IS DISTINCT FROM stop.project_id OR job.owner_user_id IS DISTINCT FROM stop.owner_user_id
      OR job.job_key IS DISTINCT FROM 'operator_av_audit'
      OR NOT EXISTS(SELECT 1 FROM public.user_projects WHERE id=stop.project_id AND owner_user_id=stop.owner_user_id)
      OR (budget.id IS NOT NULL AND (budget.project_id IS DISTINCT FROM stop.project_id OR budget.owner_user_id IS DISTINCT FROM stop.owner_user_id))
      THEN RAISE EXCEPTION 'av_stop_identity_changed'; END IF;
    IF EXISTS(SELECT 1 FROM public.morpheuswire_project_execution_fences
        WHERE project_id=stop.project_id AND status='held' AND expires_at>clock_timestamp())
      OR EXISTS(SELECT 1 FROM public.morpheuswire_pipeline_jobs WHERE project_id=stop.project_id AND id<>job.id
        AND status IN ('queued','running','cancel_requested')) THEN
      skipped:=skipped||jsonb_build_array(jsonb_build_object('run_id',stop.run_id,'reason','live_execution')); CONTINUE;
    END IF;
    slots:=ARRAY[extensions.uuid_generate_v5(stop.run_id,'ms.operator_av:gemini31_av_24fps_v1'),
      extensions.uuid_generate_v5(stop.run_id,'ms.operator_av:whisper_diarization_120s_v1')];
    IF EXISTS(SELECT 1 FROM public.morpheuswire_production_attempts WHERE run_id=stop.run_id AND id<>ALL(slots))
      THEN RAISE EXCEPTION 'av_stop_unrelated_attempt'; END IF;
    canceled:='[]'; retained:='[]';
    FOREACH slot IN ARRAY slots LOOP
      SELECT * INTO attempt FROM public.morpheuswire_production_attempts WHERE id=slot AND run_id=stop.run_id;
      IF NOT FOUND THEN
        INSERT INTO public.morpheuswire_av_audit_cancellations(attempt_id,run_id,kind)
          VALUES(slot,stop.run_id,'never_reserved');
        canceled:=canceled||jsonb_build_array(slot);
      ELSIF attempt.status='reserved' AND attempt.category='agent' AND attempt.job_id IS NULL
        AND attempt.fence_token IS NULL AND attempt.fence_version IS NULL AND attempt.provider_request_id IS NULL
        AND attempt.receipt IS NULL AND attempt.response_manifest IS NULL AND attempt.terminal_receipt IS NULL
        AND attempt.artifact_id IS NULL AND attempt.actual_micro_usd IS NULL AND attempt.actual_generated_ms IS NULL
        AND attempt.outcome IS NULL AND attempt.media_wallet IS NULL THEN
        original:=to_jsonb(attempt);
        PERFORM public.morpheuswire_cancel_production_attempt(stop.run_id,stop.owner_user_id,slot);
        INSERT INTO public.morpheuswire_av_audit_cancellations(attempt_id,run_id,kind,original_attempt)
          VALUES(slot,stop.run_id,'reserved_canceled',original);
        IF NOT public.morpheuswire_av_cancellation_matches(stop.run_id,slot) THEN RAISE EXCEPTION 'av_stop_cancellation_proof'; END IF;
        canceled:=canceled||jsonb_build_array(slot);
      ELSE retained:=retained||jsonb_build_array(slot);
      END IF;
    END LOOP;
    INSERT INTO public.morpheuswire_av_audit_stop_reconciliations(run_id,source_job,canceled_attempt_ids,retained_attempt_ids)
      VALUES(stop.run_id,to_jsonb(job),canceled,retained);
    UPDATE public.morpheuswire_project_execution_fences SET status='released',released_at=clock_timestamp(),updated_at=clock_timestamp()
      WHERE project_id=stop.project_id AND status='held' AND expires_at<=clock_timestamp();
    UPDATE public.morpheuswire_pipeline_jobs SET status='queued',cancel_requested=false,worker_name=NULL,claimed_by=NULL,
      project_fence_token=NULL,project_fence_version=NULL,project_fence_expires_at=NULL,attempt_count=0,next_eligible_at=NULL,
      payload=coalesce(payload,'{}'::jsonb)||jsonb_build_object('operator_av_recovery_only',true),updated_at=now()
      WHERE id=stop.job_id;
    reconciled:=reconciled||jsonb_build_array(stop.run_id);
  END LOOP;
  RETURN jsonb_build_object('reconciled_run_ids',reconciled,'skipped',skipped);
END; $$;
REVOKE ALL ON FUNCTION public.morpheuswire_record_av_audit_stop(),public.morpheuswire_guard_stopped_av_attempt(),
  public.morpheuswire_av_cancellation_matches(uuid,uuid),public.morpheuswire_reconcile_stopped_av_audits(integer)
  FROM public,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.morpheuswire_av_cancellation_matches(uuid,uuid),
  public.morpheuswire_reconcile_stopped_av_audits(integer) TO service_role;
commit;
