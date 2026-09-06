-- Separate finite three-video advisory profile; historical one-video contracts
-- remain readable and executable only under their original identities.
begin;
alter table public.morpheuswire_av_observation_authorizations
  drop constraint morpheuswire_av_observation_authorizat_request_profile_id_check;
alter table public.morpheuswire_av_observation_authorizations
  add constraint mw_av_observation_profile_allowed
  check(request_profile_id in ('gemini31_av_24fps_v1','gemini31_av_24fps_three_sources_v1','whisper_diarization_120s_v1'));
-- Hosted default ALL grants must not make append-only authorization truncatable.
revoke all on public.morpheuswire_av_observation_authorizations from public,anon,authenticated,service_role;
grant select,insert on public.morpheuswire_av_observation_authorizations to service_role;

create function public.morpheuswire_av_audit_fixed_slots(p_run_id uuid) returns uuid[]
language plpgsql stable security definer set search_path=public,pg_temp as $$
declare selected jsonb; visual text;
begin
  select selection into selected from public.morpheuswire_av_audit_dispatches where run_id=p_run_id;
  if not found then raise exception 'av_exact_dispatch_required'; end if;
  if selected->>'format'='ms.operator_av_selection/v1' then visual:='gemini31_av_24fps_v1';
  elsif selected->>'format'='ms.operator_multivideo_av_selection/v1'
    and selected->'request_profile_ids'='["gemini31_av_24fps_three_sources_v1","whisper_diarization_120s_v1"]'::jsonb
    then visual:='gemini31_av_24fps_three_sources_v1';
  else raise exception 'av_dispatch_variant_unsupported'; end if;
  return array[extensions.uuid_generate_v5(p_run_id,'ms.operator_av:'||visual),
    extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1')];
end; $$;
revoke all on function public.morpheuswire_av_audit_fixed_slots(uuid) from public,anon,authenticated;
grant execute on function public.morpheuswire_av_audit_fixed_slots(uuid) to service_role;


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
      AND normalized_worker_revision <> 'dev' AND EXISTS(
        SELECT 1 FROM public.morpheuswire_av_audit_dispatches audit
        WHERE audit.job_id=job.id AND audit.project_id=job.project_id AND audit.owner_user_id=job.owner_user_id
          AND job.payload#>>'{operator_av_audit,run_id}'=audit.run_id::text AND (
            (audit.selection->>'format'='ms.operator_av_selection/v1'
              AND job.payload#>>'{operator_av_audit,format}'='ms.operator_av_dispatch/v1'
              AND coalesce('operator_av_audit/v1'=ANY(p_capabilities),false))
            OR (audit.selection->>'format'='ms.operator_multivideo_av_selection/v1'
              AND audit.selection->'request_profile_ids'='["gemini31_av_24fps_three_sources_v1","whisper_diarization_120s_v1"]'::jsonb
              AND job.payload#>>'{operator_av_audit,format}'='ms.operator_multivideo_av_dispatch/v1'
              AND coalesce('operator_multivideo_av_audit/v1'=ANY(p_capabilities),false))))))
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

CREATE FUNCTION public.morpheuswire_dispatch_multivideo_av_audit(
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
  IF selected->>'format' IS DISTINCT FROM 'ms.operator_multivideo_av_selection/v1'
    OR selected->>'user_id' IS DISTINCT FROM p_owner_user_id::text
    OR selected->'operator_authorized' IS DISTINCT FROM 'true'::jsonb
    OR selected->'automatic_acceptance' IS DISTINCT FROM 'false'::jsonb
    OR selected->'maximum_micro_usd' IS DISTINCT FROM '6000000'::jsonb
    OR length(trim(coalesce(selected->>'reason',''))) NOT BETWEEN 1 AND 8000
    OR selected-array['format','source_project_id','user_id','source_run_id','clip_id','source_reference',
      'candidate_reference','director_input_reference','direction_reference','compiled_request_reference',
      'media_attempt_id','image_references','audit_project_id','audit_run_id','reason','recorded_at','expires_at',
      'maximum_micro_usd','operator_authorized','automatic_acceptance','request_profile_ids','rejected_review_id'] <> '{}'::jsonb
    OR selected->'request_profile_ids' IS DISTINCT FROM '["gemini31_av_24fps_three_sources_v1","whisper_diarization_120s_v1"]'::jsonb
    OR NOT (selected ? 'rejected_review_id')
    OR jsonb_typeof(selected->'image_references') IS DISTINCT FROM 'array'
    OR jsonb_array_length(selected->'image_references')>32 THEN RAISE EXCEPTION 'av_dispatch_selection_invalid'; END IF;
  IF selected->>'rejected_review_id' IS NOT NULL THEN
    PERFORM (selected->>'rejected_review_id')::uuid;
  END IF;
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
        'operator_av_audit',jsonb_build_object('format','ms.operator_multivideo_av_dispatch/v1','run_id',run)));
  INSERT INTO public.morpheuswire_av_audit_dispatches(run_id,project_id,owner_user_id,source_project_id,job_id,selection_reference,selection)
    VALUES(run,audit_project,p_owner_user_id,source.id,queue_id,p_selection_reference,selected) RETURNING * INTO prior;
  RETURN to_jsonb(prior);
END;
$$;

CREATE OR REPLACE FUNCTION public.morpheuswire_guard_stopped_av_attempt() RETURNS trigger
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
  IF NEW.id  <> ALL(public.morpheuswire_av_audit_fixed_slots(NEW.run_id))
    THEN RAISE EXCEPTION 'av_audit_fixed_attempt_required'; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION public.morpheuswire_av_cancellation_matches(p_run_id uuid,p_attempt_id uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE proof public.morpheuswire_av_audit_cancellations%rowtype; current_attempt jsonb; original jsonb;
BEGIN
  IF p_attempt_id  <> ALL(public.morpheuswire_av_audit_fixed_slots(p_run_id)) THEN RETURN false; END IF;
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

CREATE OR REPLACE FUNCTION public.morpheuswire_reconcile_stopped_av_audits(p_limit integer DEFAULT 10) RETURNS jsonb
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
    slots:=public.morpheuswire_av_audit_fixed_slots(stop.run_id);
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

CREATE OR REPLACE FUNCTION public.morpheuswire_resume_av_audit(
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
        AND id  <> ALL(public.morpheuswire_av_audit_fixed_slots(p_run_id)))
      OR EXISTS(SELECT 1 FROM unnest(public.morpheuswire_av_audit_fixed_slots(p_run_id)) slots(id)
        LEFT JOIN public.morpheuswire_production_attempts paid ON paid.run_id=p_run_id AND paid.id=slots.id
        WHERE public.morpheuswire_av_cancellation_matches(p_run_id,slots.id) IS NOT TRUE
          AND (paid.id IS NULL OR paid.status NOT IN ('submitting','submitted','complete')
            OR (nullif(paid.provider_request_id,'') IS NULL AND paid.response_manifest IS NULL)))
      THEN RAISE EXCEPTION 'av_resume_exact_known_pair_required'; END IF;
  ELSIF (SELECT count(*) FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id)<>2
    OR EXISTS(SELECT 1 FROM public.morpheuswire_production_attempts WHERE run_id=p_run_id AND (
      id  <> ALL(public.morpheuswire_av_audit_fixed_slots(p_run_id))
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

-- The full archive stays in Storage. The database validates the exact supplied
-- canonical body and owned index bindings; actual decoding/PTS proof is Python's
-- responsibility and is reproduced from copied bytes before new reservation.
create function public.morpheuswire_require_multivideo_archive(
  p_run_id uuid,p_owner_user_id uuid,p_archive_reference jsonb,p_archive_canonical text
) returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare audit public.morpheuswire_av_audit_dispatches%rowtype; body jsonb; projection jsonb;
  item jsonb; original jsonb; video jsonb; copied jsonb; roles jsonb; part jsonb; binding jsonb; ref jsonb; n integer; still_index integer:=0; duration bigint; total bigint:=0;
  registered boolean; actual jsonb; candidate jsonb;
begin
  select * into audit from public.morpheuswire_av_audit_dispatches where run_id=p_run_id and owner_user_id=p_owner_user_id;
  if not found or audit.selection->>'format'<>'ms.operator_multivideo_av_selection/v1'
    then raise exception 'multivideo_owned_dispatch_required'; end if;
  perform public.morpheuswire_av_require_reference(p_archive_reference,audit.project_id,'manifest','application/json');
  if p_archive_canonical is null or octet_length(p_archive_canonical)>4000000
    or encode(sha256(convert_to(p_archive_canonical,'UTF8')),'hex') is distinct from p_archive_reference->>'sha256'
    then raise exception 'multivideo_exact_archive_bytes_required'; end if;
  body:=p_archive_canonical::jsonb; projection:=body->'projection';
  -- Only an already-attached immutable control permits copied-only recovery.
  -- A caller cannot opt out of initial source authority checks with a flag.
  select exists(select 1 from public.morpheuswire_multivideo_av_controls c
    where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id
      and c.archive_reference=p_archive_reference and audit.control_reference=c.control_reference)
    into registered;
  if body->>'format' is distinct from 'ms.multivideo_av_cloud_archive/v1'
    or body->>'project_id' is distinct from audit.project_id or body->>'owner_user_id' is distinct from p_owner_user_id::text
    or body->>'run_id' is distinct from p_run_id::text or body->'automatic_acceptance' is distinct from 'false'::jsonb
    or body->'semantic_audio_inspected' is distinct from 'false'::jsonb
    or body->'provider_frame_coverage_verified' is distinct from 'false'::jsonb
    or projection->>'format' is distinct from 'ms.multivideo_av_projection/v1'
    or projection->'requested_video_fps' is distinct from '24'::jsonb
    or projection#>>'{selection,project_id}' is distinct from audit.source_project_id
    or projection#>>'{selection,user_id}' is distinct from p_owner_user_id::text
    or projection#>>'{selection,run_id}' is distinct from audit.selection->>'source_run_id'
    or projection#>>'{selection,clip_id}' is distinct from audit.selection->>'clip_id'
    or projection#>'{selection,source_reference}' is distinct from audit.selection->'source_reference'
    or projection#>'{selection,candidate_reference}' is distinct from audit.selection->'candidate_reference'
    or projection#>'{selection,director_input_reference}' is distinct from audit.selection->'director_input_reference'
    or projection#>'{selection,direction_reference}' is distinct from audit.selection->'direction_reference'
    or projection#>'{selection,compiled_request_reference}' is distinct from audit.selection->'compiled_request_reference'
    or jsonb_typeof(body->'video_references') is distinct from 'array'
    or jsonb_typeof(body->'image_references') is distinct from 'array'
    or jsonb_typeof(body->'copies') is distinct from 'array'
    or jsonb_typeof(body->'authority_copies') is distinct from 'array'
    or jsonb_typeof(projection->'videos') is distinct from 'array'
    or jsonb_typeof(projection->'images') is distinct from 'array'
    or jsonb_typeof(projection->'archive_index') is distinct from 'array'
    or jsonb_typeof(projection->'attachment_partition') is distinct from 'array'
    or jsonb_typeof(projection#>'{semantic_context,director_input,attachments}') is distinct from 'array'
    then raise exception 'multivideo_archive_scope_invalid'; end if;
  if jsonb_array_length(body->'video_references') not between 1 and 3
    or jsonb_array_length(body->'image_references')>10
    or jsonb_array_length(projection->'videos')<>jsonb_array_length(body->'video_references')
    or jsonb_array_length(projection->'images')<>jsonb_array_length(body->'image_references')
    or jsonb_array_length(body->'copies') not between 1 and 512
    or jsonb_array_length(body->'copies')<>jsonb_array_length(projection->'archive_index')
    or jsonb_array_length(body->'authority_copies')<>2
    or jsonb_array_length(projection->'attachment_partition')<>jsonb_array_length(audit.selection->'image_references')
    or jsonb_array_length(projection#>'{semantic_context,director_input,attachments}')<>jsonb_array_length(audit.selection->'image_references')
    then raise exception 'multivideo_archive_bound'; end if;
  select jsonb_agg(v->'role' order by ordinal) into roles from jsonb_array_elements(projection->'videos') with ordinality t(v,ordinal);
  if roles not in ('["current"]'::jsonb,'["current","accepted_predecessor"]'::jsonb,
      '["current","rejected_target"]'::jsonb,'["current","accepted_predecessor","rejected_target"]'::jsonb)
    then raise exception 'multivideo_exact_source_roles_required'; end if;
  if (roles @> '["rejected_target"]'::jsonb) is distinct from (audit.selection->>'rejected_review_id' is not null)
    or (audit.selection->>'rejected_review_id' is not null and projection#>>'{source_rows,rejected_review,id}' is distinct from audit.selection->>'rejected_review_id')
    then raise exception 'multivideo_rejected_lineage_conflict'; end if;
  if jsonb_typeof(projection#>'{source_rows,current_candidate_original_json}') is distinct from 'string'
    or octet_length(projection#>>'{source_rows,current_candidate_original_json}') not between 1 and 4000000
    or encode(sha256(convert_to(projection#>>'{source_rows,current_candidate_original_json}','UTF8')),'hex')
      is distinct from audit.selection#>>'{candidate_reference,sha256}'
    then raise exception 'multivideo_current_candidate_hash_required'; end if;
  candidate:=(projection#>>'{source_rows,current_candidate_original_json}')::jsonb;
  if jsonb_typeof(candidate) is distinct from 'object' or candidate->>'format' is distinct from 'ms.director_review/v1'
    or candidate->>'stage' is distinct from 'clips' or candidate->>'target_id' is distinct from audit.selection->>'clip_id'
    or candidate->'artifact_reference' is distinct from audit.selection->'source_reference'
    or candidate#>'{acceptance,artifact_reference}' is distinct from audit.selection->'source_reference'
    or candidate#>'{acceptance,input_reference}' is distinct from audit.selection->'director_input_reference'
    or candidate#>'{acceptance,direction_reference}' is distinct from audit.selection->'direction_reference'
    or candidate#>'{acceptance,request_reference}' is distinct from audit.selection->'compiled_request_reference'
    or (roles @> '["accepted_predecessor"]'::jsonb) is distinct from (candidate#>>'{acceptance,predecessor_take_id}' is not null)
    or projection#>>'{source_rows,predecessor,id}' is distinct from candidate#>>'{acceptance,predecessor_take_id}'
    or not exists(select 1 from jsonb_array_elements(body->'copies') c
      where c->'source_reference'=audit.selection->'candidate_reference' and c->>'role'='manifest')
    then raise exception 'multivideo_current_candidate_lineage_required'; end if;
  if (select count(distinct v#>>'{source_reference,artifact_id}') from jsonb_array_elements(body->'copies') v)<>jsonb_array_length(body->'copies')
    then raise exception 'multivideo_duplicate_original'; end if;
  for n in 0..jsonb_array_length(body->'copies')-1 loop
    item:=body->'copies'->n; original:=projection->'archive_index'->n;
    if item->'source_reference' is distinct from original->'reference' or item->'role' is distinct from original->'role'
      or item->'byte_size' is distinct from original->'byte_size'
      or item#>>'{source_reference,sha256}' is distinct from item#>>'{copied_reference,sha256}'
      or item#>>'{source_reference,media_type}' is distinct from item#>>'{copied_reference,media_type}'
      then raise exception 'multivideo_complete_copy_identity_required'; end if;
    if not registered then
      perform public.morpheuswire_av_require_reference(item->'source_reference',audit.source_project_id,item->>'role',item#>>'{source_reference,media_type}');
    end if;
    perform public.morpheuswire_av_require_reference(item->'copied_reference',audit.project_id,item->>'role',item#>>'{copied_reference,media_type}');
    perform 1 from public.morpheuswire_project_assets where id=(item#>>'{copied_reference,artifact_id}')::uuid
      and to_jsonb(byte_size)=item->'byte_size';
    if not found then raise exception 'multivideo_copy_length_conflict'; end if;
  end loop;
  for n in 0..jsonb_array_length(audit.selection->'image_references')-1 loop
    ref:=audit.selection->'image_references'->n; part:=projection->'attachment_partition'->n;
    original:=part->'original_attachment';
    if not exists(select 1 from jsonb_array_elements(body->'copies') c where c->'source_reference'=ref)
      or part->'original_image_index' is distinct from to_jsonb(n+1)
      or original is distinct from projection#>'{semantic_context,director_input,attachments}'->n
      or jsonb_build_object('artifact_id',original->'artifact_id','sha256',original->'sha256',
        'media_type',original->'media_type','durable_uri',original->'durable_uri') is distinct from ref
      then raise exception 'multivideo_complete_original_partition_required'; end if;
    if part->>'representation'='original_still' then
      still_index:=still_index+1;
      if part->'provider_image_index' is distinct from to_jsonb(still_index)
        or projection->'images'->(still_index-1) is distinct from ref then raise exception 'multivideo_still_partition_conflict'; end if;
    elsif part->>'representation'='verified_full_video_source' then
      if jsonb_typeof(part->'bindings') is distinct from 'array' or jsonb_array_length(part->'bindings') not between 1 and 3
        or original->'allowed_reference_roles' is distinct from '[]'::jsonb or original->'annotated' is distinct from 'false'::jsonb
        then raise exception 'multivideo_sample_only_partition_required'; end if;
      for binding in select value from jsonb_array_elements(part->'bindings') loop
        if jsonb_typeof(binding->'video_index') is distinct from 'number' or coalesce(binding->>'video_index','') !~ '^[23]$'
          then raise exception 'multivideo_sample_video_index'; end if;
        video:=projection->'videos'->((binding->>'video_index')::integer-1);
        if video is null or binding->'video_reference' is distinct from video->'reference'
          or binding->'video_role' is distinct from video->'role'
          or original->'source_ids' is distinct from jsonb_build_array(video->>'clip_id')
          or binding#>'{sample,sample_reference}' is distinct from ref
          or binding#>'{sample,decoded_pixels_equal}' is distinct from 'true'::jsonb
          or not (video#>'{sample_proof,samples}' @> jsonb_build_array(binding->'sample'))
          or video#>>'{sample_proof,source_sha256}' is distinct from video#>>'{reference,sha256}'
          or video#>'{sample_proof,full_media_evidence}' is distinct from video->'full_media_evidence'
          then raise exception 'multivideo_exact_sample_provenance_required'; end if;
      end loop;
    else raise exception 'multivideo_partition_representation_unsupported'; end if;
  end loop;
  if still_index<>jsonb_array_length(projection->'images') then raise exception 'multivideo_extra_still'; end if;
  for n in 0..jsonb_array_length(projection->'videos')-1 loop
    video:=projection->'videos'->n;
    -- A valid owned row beside a video is not a link to that video. Bind the
    -- exact source identity before trusting its full-media/sample proof. These
    -- archived checks also run on cold replay; the first-attach block below
    -- authenticates the original rows before the immutable control is saved.
    if video->>'role'='accepted_predecessor' then
      if projection#>>'{source_rows,predecessor,run_id}' is distinct from audit.selection->>'source_run_id'
        or video->>'clip_id' is distinct from projection#>>'{source_rows,predecessor,clip_id}'
        or projection#>>'{source_rows,predecessor,record,format}' is distinct from 'morpheus.clip_acceptance/v1'
        or video->'reference' is distinct from projection#>'{source_rows,predecessor,record,artifact}'
        then raise exception 'multivideo_predecessor_video_identity_required'; end if;
    elsif video->>'role'='rejected_target' then
      if jsonb_typeof(projection#>'{source_rows,rejected_candidate_original_json}') is distinct from 'string'
        or octet_length(projection#>>'{source_rows,rejected_candidate_original_json}') not between 1 and 4000000
        or encode(sha256(convert_to(projection#>>'{source_rows,rejected_candidate_original_json}','UTF8')),'hex')
          is distinct from projection#>>'{source_rows,rejected_review,candidate_reference,sha256}'
        then raise exception 'multivideo_rejected_video_candidate_hash_required'; end if;
      actual:=(projection#>>'{source_rows,rejected_candidate_original_json}')::jsonb;
      if jsonb_typeof(actual) is distinct from 'object' or actual->>'format' is distinct from 'ms.director_review/v1'
        or actual->>'stage' is distinct from 'clips' or actual->>'target_id' is distinct from audit.selection->>'clip_id'
        or actual->'revision_stamp' is distinct from projection#>'{source_rows,rejected_review,revision_stamp}'
        or video->>'clip_id' is distinct from audit.selection->>'clip_id'
        or video->'reference' is distinct from actual->'artifact_reference'
        or video->'reference' is distinct from actual#>'{acceptance,artifact_reference}'
        or not exists(select 1 from jsonb_array_elements(body->'copies') c
          where c->'source_reference'=projection#>'{source_rows,rejected_review,candidate_reference}' and c->>'role'='manifest')
        then raise exception 'multivideo_rejected_video_identity_required'; end if;
    end if;
    if video->'video_index' is distinct from to_jsonb(n+1)
      or video#>>'{full_media_evidence,source_sha256}' is distinct from video#>>'{reference,sha256}'
      or video#>'{full_media_evidence,all_packets_decoded}' is distinct from 'true'::jsonb
      or video#>'{full_media_evidence,requested_video_fps}' is distinct from '24'::jsonb
      or jsonb_typeof(video#>'{full_media_evidence,measured_media,duration_ms}') is distinct from 'number'
      or coalesce(video#>>'{full_media_evidence,measured_media,duration_ms}','') !~ '^[0-9]+$'
      then raise exception 'multivideo_full_source_proof_required'; end if;
    duration:=(video#>>'{full_media_evidence,measured_media,duration_ms}')::bigint;
    if duration not between 1 and 15064 then raise exception 'multivideo_source_duration_bound'; end if;
    total:=total+duration;
    select c->'copied_reference' into copied from jsonb_array_elements(body->'copies') c where c->'source_reference'=video->'reference';
    if copied is null or copied is distinct from body->'video_references'->n then raise exception 'multivideo_video_order_conflict'; end if;
    perform public.morpheuswire_av_require_reference(copied,audit.project_id,'clip','video/mp4');
  end loop;
  if total>45000 or body->'source_reference' is distinct from body->'video_references'->0
    or projection#>'{videos,0,reference}' is distinct from audit.selection->'source_reference'
    or projection#>'{independent_audio_scope,video_index}' is distinct from '1'::jsonb
    or projection#>'{independent_audio_scope,source_reference}' is distinct from audit.selection->'source_reference'
    then raise exception 'multivideo_combined_or_audio_scope'; end if;
  for n in 0..jsonb_array_length(projection->'images')-1 loop
    original:=projection->'images'->n;
    select c->'copied_reference' into copied from jsonb_array_elements(body->'copies') c where c->'source_reference'=original;
    if copied is null or copied is distinct from body->'image_references'->n
      or copied->>'media_type' not in ('image/png','image/jpeg') then raise exception 'multivideo_image_order_conflict'; end if;
    perform 1 from public.morpheuswire_project_assets where id=(copied->>'artifact_id')::uuid and byte_size<=7000000;
    if not found then raise exception 'multivideo_image_size_bound'; end if;
  end loop;
  perform public.morpheuswire_av_require_reference(body->'audio_reference',audit.project_id,'observation','audio/wav');
  perform public.morpheuswire_av_require_reference(body->'source_authentication_reference',audit.project_id,'manifest','application/json');
  if body#>>'{source_authentication,attempt,id}' is distinct from audit.selection->>'media_attempt_id'
    or body#>>'{source_authentication,attempt,run_id}' is distinct from audit.selection->>'source_run_id'
    or body#>>'{source_authentication,attempt,status}' is distinct from 'complete'
    or body#>>'{source_authentication,attempt,outcome}' is distinct from 'delivered'
    or body#>>'{source_authentication,attempt,artifact_id}' is distinct from audit.selection#>>'{source_reference,artifact_id}'
    or body#>'{source_authentication,media_contract,output_reference}' is distinct from audit.selection->'source_reference'
    or body#>'{source_authentication,media_contract,contract_warnings}' is distinct from '[]'::jsonb
    or body#>'{authority_copies,0,source_reference}' is distinct from body#>'{source_authentication,media_contract,diagnostic_reference}'
    or body#>'{authority_copies,1,source_reference}' is distinct from body#>'{source_authentication,attempt,response_manifest}'
    then raise exception 'multivideo_exact_paid_authority_required'; end if;
  for item in select value from jsonb_array_elements(body->'authority_copies') loop
    if item#>>'{source_reference,sha256}' is distinct from item#>>'{copied_reference,sha256}'
      or item->>'role' is distinct from 'observation' then raise exception 'multivideo_authority_copy_conflict'; end if;
    if not registered then
      perform public.morpheuswire_av_require_reference(item->'source_reference',audit.source_project_id,'observation','application/json');
    end if;
    perform public.morpheuswire_av_require_reference(item->'copied_reference',audit.project_id,'observation','application/json');
  end loop;
  if not registered then
    select to_jsonb(a) into actual from public.morpheuswire_production_attempts a
      where a.id=(audit.selection->>'media_attempt_id')::uuid and a.run_id=(audit.selection->>'source_run_id')::uuid;
    if actual is null or actual is distinct from body#>'{source_authentication,attempt}'
      then raise exception 'multivideo_actual_source_attempt_required'; end if;
    select to_jsonb(w) into actual from public.morpheuswire_media_item_charges w
      where w.id=(body#>>'{source_authentication,wallet,id}')::uuid and w.project_id=audit.source_project_id
        and w.user_id=p_owner_user_id and w.status='settled'
        and w.metadata->>'production_attempt_id'=audit.selection->>'media_attempt_id';
    if actual is null or actual is distinct from body#>'{source_authentication,wallet}'
      then raise exception 'multivideo_actual_source_wallet_required'; end if;
    select to_jsonb(c) into actual from public.morpheuswire_media_contract_checks c
      where c.attempt_id=(audit.selection->>'media_attempt_id')::uuid
        and c.run_id=(audit.selection->>'source_run_id')::uuid;
    if actual is null or actual is distinct from body#>'{source_authentication,media_contract}'
      then raise exception 'multivideo_actual_source_contract_required'; end if;
    if roles @> '["accepted_predecessor"]'::jsonb then
      select to_jsonb(c) into actual from public.morpheuswire_production_clip_acceptances c
        where c.id=(projection#>>'{source_rows,predecessor,id}')::uuid and c.run_id=(audit.selection->>'source_run_id')::uuid;
      if actual is null or actual is distinct from projection#>'{source_rows,predecessor}'
        then raise exception 'multivideo_actual_predecessor_required'; end if;
    end if;
    if roles @> '["rejected_target"]'::jsonb then
      select to_jsonb(r) into actual from public.morpheuswire_production_reviews r
        where r.id=(audit.selection->>'rejected_review_id')::uuid and r.run_id=(audit.selection->>'source_run_id')::uuid
          and r.stage='clips' and r.target_id=audit.selection->>'clip_id' and r.decision='rejected'
          and r.reviewer_user_id=p_owner_user_id;
      if actual is null or actual is distinct from projection#>'{source_rows,rejected_review}'
        then raise exception 'multivideo_actual_rejected_review_required'; end if;
    end if;
  end if;
  return body;
end; $$;
revoke all on function public.morpheuswire_require_multivideo_archive(uuid,uuid,jsonb,text) from public,anon,authenticated;
grant execute on function public.morpheuswire_require_multivideo_archive(uuid,uuid,jsonb,text) to service_role;

create table public.morpheuswire_multivideo_av_controls (
  run_id uuid primary key references public.morpheuswire_av_audit_dispatches(run_id),
  owner_user_id uuid not null, control_reference jsonb not null, control jsonb not null,
  archive_reference jsonb not null, created_at timestamptz not null default now()
);
alter table public.morpheuswire_multivideo_av_controls enable row level security;
revoke all on public.morpheuswire_multivideo_av_controls from public,anon,authenticated,service_role;
grant select on public.morpheuswire_multivideo_av_controls to service_role;
create policy service_read on public.morpheuswire_multivideo_av_controls for select to service_role using(true);

alter function public.morpheuswire_attach_av_audit_control(uuid,uuid,uuid,uuid,bigint,jsonb)
  rename to morpheuswire_attach_av_audit_control_before_multivideo;
revoke all on function public.morpheuswire_attach_av_audit_control_before_multivideo(uuid,uuid,uuid,uuid,bigint,jsonb)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_attach_av_audit_control(p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_control_reference jsonb) returns jsonb
language plpgsql security definer set search_path=public,pg_temp as $$
begin
  perform 1 from public.morpheuswire_av_audit_dispatches where run_id=p_run_id
    and owner_user_id=p_owner_user_id and selection->>'format'='ms.operator_av_selection/v1';
  if not found then raise exception 'av_original_dispatch_required'; end if;
  return public.morpheuswire_attach_av_audit_control_before_multivideo(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,p_control_reference);
end; $$;
create function public.morpheuswire_attach_multivideo_av_control(p_run_id uuid,p_owner_user_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_control_reference jsonb,p_control_canonical text,p_archive_canonical text)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare audit public.morpheuswire_av_audit_dispatches%rowtype; value jsonb; archive_body jsonb;
  prior public.morpheuswire_multivideo_av_controls%rowtype; budget public.morpheuswire_production_budgets%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  select * into audit from public.morpheuswire_av_audit_dispatches where run_id=p_run_id for update;
  perform public.morpheuswire_validate_av_audit_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
  if audit.selection->>'format' is distinct from 'ms.operator_multivideo_av_selection/v1'
    or budget.project_id is distinct from audit.project_id or budget.owner_user_id is distinct from p_owner_user_id
    then raise exception 'multivideo_exact_owned_budget_required'; end if;
  perform public.morpheuswire_av_require_reference(p_control_reference,audit.project_id,'manifest','application/json');
  if p_control_canonical is null or octet_length(p_control_canonical)>1000000
    or encode(sha256(convert_to(p_control_canonical,'UTF8')),'hex') is distinct from p_control_reference->>'sha256'
    then raise exception 'multivideo_exact_control_bytes_required'; end if;
  value:=p_control_canonical::jsonb;
  if value->>'format' is distinct from 'ms.operator_multivideo_av_control/v1'
    or value->>'project_id' is distinct from audit.project_id or value->>'user_id' is distinct from p_owner_user_id::text
    or value->>'run_id' is distinct from p_run_id::text or value->>'job_id' is distinct from p_job_id::text
    or value->>'job_key' is distinct from 'operator_av_audit'
    or value->>'usage_job_id' is distinct from extensions.uuid_generate_v5(p_run_id,'ms.operator_av:usage')::text
    or value->'selection_reference' is distinct from audit.selection_reference or value->'selection' is distinct from audit.selection
    or value->'profiles' is distinct from audit.selection->'request_profile_ids'
    or value->'maximum_micro_usd' is distinct from '6000000'::jsonb or value->'automatic_acceptance' is distinct from 'false'::jsonb
    or value->'plan' is distinct from budget.plan or value->'revision_stamp' is distinct from budget.revision_stamp
    or value->'attempts' is distinct from jsonb_build_object('gemini31_av_24fps_three_sources_v1',
      extensions.uuid_generate_v5(p_run_id,'ms.operator_av:gemini31_av_24fps_three_sources_v1'),
      'whisper_diarization_120s_v1',extensions.uuid_generate_v5(p_run_id,'ms.operator_av:whisper_diarization_120s_v1'))
    or value->'input_reference' is distinct from value->'archive_reference'
    then raise exception 'multivideo_exact_control_scope_required'; end if;
  archive_body:=public.morpheuswire_require_multivideo_archive(p_run_id,p_owner_user_id,value->'archive_reference',p_archive_canonical);
  if value->'source_reference' is distinct from archive_body->'source_reference' then raise exception 'multivideo_control_source_conflict'; end if;
  perform public.morpheuswire_av_require_reference(value->'approval_reference',audit.project_id,'manifest','application/json');
  select * into prior from public.morpheuswire_multivideo_av_controls where run_id=p_run_id;
  if found then
    if prior.owner_user_id is distinct from p_owner_user_id or prior.control_reference is distinct from p_control_reference
      or prior.control is distinct from value or prior.archive_reference is distinct from value->'archive_reference'
      then raise exception 'multivideo_control_immutable'; end if;
  else
    insert into public.morpheuswire_multivideo_av_controls(run_id,owner_user_id,control_reference,control,archive_reference)
      values(p_run_id,p_owner_user_id,p_control_reference,value,value->'archive_reference');
  end if;
  return public.morpheuswire_attach_av_audit_control_before_multivideo(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version,p_control_reference);
end; $$;
create function public.morpheuswire_reserve_multivideo_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_target_id text,p_request_digest text,
  p_tariff_snapshot jsonb,p_revision_stamp jsonb,p_input_manifest jsonb,p_usage_job_id uuid,
  p_approval_reference jsonb,p_approval_canonical text,p_archive_canonical text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  previous public.morpheuswire_av_observation_authorizations%rowtype;
  approval_body jsonb; archive_body jsonb; control_row public.morpheuswire_multivideo_av_controls%rowtype;
  profile text;
  expected_tariff jsonb;
  maximum bigint;
  recorded timestamptz;
  expiry timestamptz;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  perform public.morpheuswire_av_require_reference(p_approval_reference,budget.project_id,'manifest','application/json');
  if p_approval_canonical is null or octet_length(p_approval_canonical)>1000000
    or encode(sha256(convert_to(p_approval_canonical,'UTF8')),'hex') is distinct from p_approval_reference->>'sha256' then
    raise exception 'av_exact_approval_bytes_required';
  end if;
  approval_body:=p_approval_canonical::jsonb;
  if jsonb_typeof(approval_body) is distinct from 'object'
    or approval_body-array['format','project_id','owner_user_id','run_id','source_reference','request_profile_ids',
      'maximum_micro_usd','evidence_sha256','automatic_acceptance','operator_authorized','reason','recorded_at',
      'expires_at','revision_stamp','evidence_reference','archive_reference'] <> '{}'::jsonb
    or approval_body->>'format' is distinct from 'ms.operator_multivideo_av_approval/v1'
    or approval_body->>'project_id' is distinct from budget.project_id
    or approval_body->>'owner_user_id' is distinct from p_owner_user_id::text
    or approval_body->>'run_id' is distinct from p_run_id::text
    or approval_body->'revision_stamp' is distinct from p_revision_stamp
    or approval_body->'request_profile_ids' is distinct from '["gemini31_av_24fps_three_sources_v1","whisper_diarization_120s_v1"]'::jsonb
    or approval_body->'maximum_micro_usd' is distinct from '6000000'::jsonb
    or approval_body->>'evidence_sha256' is distinct from 'dbde872d3b914f4604d1fc7d80f34526de64683c1960796b61fab92926d052c8'
    or approval_body->'automatic_acceptance' is distinct from 'false'::jsonb
    or approval_body->'operator_authorized' is distinct from 'true'::jsonb
    or coalesce(approval_body->>'recorded_at','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T.*(Z|[+-][0-9]{2}:[0-9]{2})$'
    or coalesce(approval_body->>'expires_at','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T.*(Z|[+-][0-9]{2}:[0-9]{2})$'
    or jsonb_typeof(approval_body->'reason') is distinct from 'string' or length(btrim(approval_body->>'reason'))=0 then
    raise exception 'av_operator_approval_required';
  end if;
  select * into control_row from public.morpheuswire_multivideo_av_controls where run_id=p_run_id and owner_user_id=p_owner_user_id;
  if not found or control_row.control->'approval_reference' is distinct from p_approval_reference
    or control_row.archive_reference is distinct from approval_body->'archive_reference'
    or control_row.control->'revision_stamp' is distinct from p_revision_stamp
    or control_row.control->>'usage_job_id' is distinct from p_usage_job_id::text
    or not exists(select 1 from public.morpheuswire_av_audit_dispatches where run_id=p_run_id
      and control_reference=control_row.control_reference)
    then raise exception 'multivideo_attached_control_required'; end if;
  archive_body:=public.morpheuswire_require_multivideo_archive(p_run_id,p_owner_user_id,approval_body->'archive_reference',p_archive_canonical);
  if archive_body->'source_reference' is distinct from approval_body->'source_reference'
    then raise exception 'multivideo_approval_source_conflict'; end if;
  perform public.morpheuswire_av_require_reference(approval_body->'source_reference',budget.project_id,'clip','video/mp4');
  perform public.morpheuswire_av_require_reference(approval_body->'evidence_reference',budget.project_id,'manifest','application/json');
  if approval_body#>>'{evidence_reference,sha256}' is distinct from approval_body->>'evidence_sha256' then
    raise exception 'av_exact_evidence_required';
  end if;
  if p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':av_audit' then
    profile:='gemini31_av_24fps_three_sources_v1'; maximum:=5800000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','google/gemini-3.1-pro','operation','av_observation',
      'meters','[{"name":"input_tokens","micro_usd_per_unit":4,"units_per_price":1,"maximum_quantity":1048576},
        {"name":"output_tokens","micro_usd_per_unit":18,"units_per_price":1,"maximum_quantity":65536}]'::jsonb,
      'additional_max_micro_usd',426048);
  elsif p_target_id=(approval_body#>>'{source_reference,artifact_id}')||':audio_audit' then
    profile:='whisper_diarization_120s_v1'; maximum:=200000;
    expected_tariff:=jsonb_build_object('provider','replicate','model','thomasmol/whisper-diarization','operation','audio_observation',
      'meters','[{"name":"compute_ms","micro_usd_per_unit":975,"units_per_price":1000,"maximum_quantity":120000}]'::jsonb,
      'additional_max_micro_usd',83000);
  else raise exception 'av_exact_source_target_required'; end if;
  if p_attempt_id is distinct from extensions.uuid_generate_v5(p_run_id,'ms.operator_av:'||profile)
    then raise exception 'multivideo_fixed_attempt_required'; end if;
  expected_tariff:=expected_tariff||jsonb_build_object('revision',budget.plan->>'tariff_revision',
    'recorded_at',p_tariff_snapshot->>'recorded_at','fixed_micro_usd',0,'surcharge_basis_points',0,
    'fees_and_taxes_included',false,'maximum_micro_usd',maximum);
  if p_tariff_snapshot is distinct from expected_tariff or coalesce(p_tariff_snapshot->>'recorded_at','')=''
    then raise exception 'av_finite_tariff_required'; end if;
  if coalesce((budget.plan->>'authorized_micro_usd')::bigint,0) not between 1 and 6000000
    or budget.plan->'agent_call_cap' is distinct from '2'::jsonb
    or budget.plan->'image_attempt_cap' is distinct from '0'::jsonb
    or budget.plan->'video_attempt_cap' is distinct from '0'::jsonb
    or budget.plan->'generated_video_ms_cap' is distinct from '0'::jsonb
    or budget.plan->'delivered_video_ms_cap' is distinct from '0'::jsonb
    or budget.plan->'repair_hold_micro_usd' is distinct from '0'::jsonb
    or budget.plan->'contract_repair_call_cap' is distinct from '0'::jsonb
    or budget.plan->'semantic_replan_cap' is distinct from '0'::jsonb then
    raise exception 'av_dedicated_two_call_budget_required';
  end if;
  perform 1 from public.morpheuswire_usage_jobs where id=p_usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  if exists(select 1 from public.morpheuswire_av_observation_authorizations a where a.run_id=p_run_id
    and (a.approval_reference is distinct from p_approval_reference or a.approval is distinct from approval_body)) then
    raise exception 'av_run_approval_conflict'; end if;
  select * into previous from public.morpheuswire_av_observation_authorizations where run_id=p_run_id and request_profile_id=profile;
  if found then
    if previous.attempt_id is distinct from p_attempt_id or previous.approval_reference is distinct from p_approval_reference
      or previous.approval is distinct from approval_body then raise exception 'av_profile_already_authorized'; end if;
  else
    recorded:=(approval_body->>'recorded_at')::timestamptz; expiry:=(approval_body->>'expires_at')::timestamptz;
    if recorded is null or expiry is null or recorded>now() or expiry<=now() or expiry<=recorded
      or expiry-recorded>interval '24 hours' then raise exception 'av_approval_expired'; end if;
    if exists(select 1 from public.morpheuswire_production_attempts where id=p_attempt_id) then
      raise exception 'av_unbound_attempt_exists'; end if;
  end if;
  perform public.morpheuswire_reserve_production_request(p_run_id,p_owner_user_id,p_attempt_id,p_target_id,
    'agent',false,p_request_digest,p_tariff_snapshot,p_revision_stamp,maximum,0,'normal',p_input_manifest);
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  if attempt.usage_job_id is not null then
    if attempt.usage_job_id is distinct from p_usage_job_id then raise exception 'av_usage_job_conflict'; end if;
  else
    if attempt.status <> 'reserved' then raise exception 'av_usage_job_too_late'; end if;
    update public.morpheuswire_production_attempts set usage_job_id=p_usage_job_id,updated_at=now()
      where id=p_attempt_id returning * into attempt;
  end if;
  if previous.attempt_id is null then
    insert into public.morpheuswire_av_observation_authorizations(attempt_id,run_id,request_profile_id,approval_reference,approval)
      values(p_attempt_id,p_run_id,profile,p_approval_reference,approval_body);
  end if;
  return to_jsonb(attempt);
end;
$$;

create function public.morpheuswire_begin_multivideo_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_job_id uuid,
  p_fence_token uuid,p_fence_version bigint,p_request_digest text
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  audit_grant public.morpheuswire_av_observation_authorizations%rowtype;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select * into audit_grant from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id and run_id=p_run_id;
  if not found or attempt.id is null then raise exception 'av_authorized_attempt_required'; end if;
  if audit_grant.approval->>'format' is distinct from 'ms.operator_multivideo_av_approval/v1'
    or audit_grant.request_profile_id not in ('gemini31_av_24fps_three_sources_v1','whisper_diarization_120s_v1')
    or not exists(select 1 from public.morpheuswire_multivideo_av_controls c
      join public.morpheuswire_av_audit_dispatches d using(run_id)
      where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id and d.control_reference=c.control_reference
        and c.control->'approval_reference'=audit_grant.approval_reference
        and c.archive_reference=audit_grant.approval->'archive_reference')
    then raise exception 'multivideo_authorized_control_required'; end if;
  if attempt.status='reserved' then
    perform public.morpheuswire_validate_av_audit_claim(p_run_id,p_owner_user_id,p_job_id,p_fence_token,p_fence_version);
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'archive_reference',budget.project_id,'manifest','application/json');
  end if;
  if attempt.status='reserved' and ((audit_grant.approval->>'recorded_at')::timestamptz>now()
    or (audit_grant.approval->>'expires_at')::timestamptz<=now()) then raise exception 'av_approval_expired'; end if;
  if attempt.status='reserved' then
    perform public.morpheuswire_av_require_reference(audit_grant.approval_reference,budget.project_id,'manifest','application/json');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'source_reference',budget.project_id,'clip','video/mp4');
    perform public.morpheuswire_av_require_reference(audit_grant.approval->'evidence_reference',budget.project_id,'manifest','application/json');
  end if;
  return public.morpheuswire_begin_director_request(p_run_id,p_owner_user_id,p_attempt_id,p_job_id,
    p_fence_token,p_fence_version,p_request_digest);
end;
$$;

create function public.morpheuswire_settle_multivideo_av_observation(
  p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,p_actual_micro_usd bigint,
  p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,p_terminal_receipt jsonb,p_provider_usage jsonb
) returns jsonb language plpgsql security invoker set search_path = public, pg_temp as $$
declare
  budget public.morpheuswire_production_budgets%rowtype;
  attempt public.morpheuswire_production_attempts%rowtype;
  audit_grant public.morpheuswire_av_observation_authorizations%rowtype;
  usage_job public.morpheuswire_usage_jobs%rowtype;
  existing public.morpheuswire_token_usage%rowtype;
  inputs integer:=0; outputs integer:=0; input_rate integer; output_rate integer;
  seconds numeric; actual bigint; expected_usage jsonb; usage_metadata jsonb;
begin
  select * into budget from public.morpheuswire_production_budgets where id=p_run_id for update;
  if not found or budget.owner_user_id is distinct from p_owner_user_id then raise exception 'production_run_forbidden'; end if;
  select * into attempt from public.morpheuswire_production_attempts where id=p_attempt_id and run_id=p_run_id for update;
  select * into audit_grant from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id and run_id=p_run_id;
  if not found or attempt.id is null then raise exception 'av_authorized_attempt_required'; end if;
  if audit_grant.approval->>'format' is distinct from 'ms.operator_multivideo_av_approval/v1'
    or audit_grant.request_profile_id not in ('gemini31_av_24fps_three_sources_v1','whisper_diarization_120s_v1')
    or not exists(select 1 from public.morpheuswire_multivideo_av_controls c
      join public.morpheuswire_av_audit_dispatches d using(run_id)
      where c.run_id=p_run_id and c.owner_user_id=p_owner_user_id and d.control_reference=c.control_reference
        and c.control->'approval_reference'=audit_grant.approval_reference
        and c.archive_reference=audit_grant.approval->'archive_reference')
    then raise exception 'multivideo_authorized_control_required'; end if;
  select * into usage_job from public.morpheuswire_usage_jobs where id=attempt.usage_job_id
    and project_id=budget.project_id and user_id=p_owner_user_id;
  if not found then raise exception 'av_usage_job_forbidden'; end if;
  if attempt.category is distinct from 'agent' or attempt.repair or attempt.purpose is distinct from 'normal'
    or attempt.tariff_snapshot->>'provider' is distinct from 'replicate'
    or attempt.response_manifest is null or p_artifact_id is null
    or p_actual_generated_ms is distinct from 0 or p_outcome is distinct from 'delivered'
    or p_terminal_receipt->>'status' is distinct from 'succeeded'
    or p_terminal_receipt->>'response_digest' is distinct from attempt.response_manifest->>'sha256' then
    raise exception 'av_delivered_response_and_cost_required';
  end if;
  perform 1 from public.morpheuswire_project_assets where id=p_artifact_id and project_id=budget.project_id
    and asset_kind='ms_artifact' and content_type='application/json' and byte_size>0
    and metadata->>'role'='observation' and metadata->>'namespace'='production'
    and storage_object_path=budget.project_id||'/ms/production/observation/'||id::text||'/'||checksum_sha256;
  if not found then raise exception 'av_owned_observation_output_required'; end if;
  if jsonb_typeof(p_provider_usage) is distinct from 'object' or jsonb_typeof(p_provider_usage->'metrics') is distinct from 'object'
    or p_provider_usage->>'basis' is distinct from 'provider_metrics_at_authorized_tariff'
    or p_provider_usage->>'request_profile_id' is distinct from audit_grant.request_profile_id
    or p_provider_usage->>'evidence_sha256' is distinct from audit_grant.approval->>'evidence_sha256' then
    raise exception 'av_observed_billing_metrics_required';
  end if;
  -- A second, unsupported invoice or billing quantity is reconciliation
  -- evidence. Do not silently ignore it while pricing the named metrics.
  if exists(select 1 from jsonb_each(p_provider_usage->'metrics') as metric
    where metric.key ~* 'cost|bill|invoice|price|usage' and metric.value <> 'null'::jsonb) then
    raise exception 'av_independent_billing_evidence_requires_reconciliation';
  end if;
  expected_usage:=jsonb_build_object('basis','provider_metrics_at_authorized_tariff','metrics',p_provider_usage->'metrics',
    'request_profile_id',audit_grant.request_profile_id,'evidence_sha256',audit_grant.approval->>'evidence_sha256');
  if audit_grant.request_profile_id='gemini31_av_24fps_three_sources_v1' then
    if attempt.tariff_snapshot->>'model' is distinct from 'google/gemini-3.1-pro'
      or attempt.tariff_snapshot->>'operation' is distinct from 'av_observation'
      or coalesce(p_provider_usage#>>'{metrics,token_input_count}','') !~ '^[0-9]+$'
      or coalesce(p_provider_usage#>>'{metrics,token_output_count}','') !~ '^[0-9]+$'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_input_count}') is distinct from 'number'
      or jsonb_typeof(p_provider_usage#>'{metrics,token_output_count}') is distinct from 'number' then
      raise exception 'av_inclusive_tokens_required'; end if;
    if (p_provider_usage#>>'{metrics,token_input_count}')::numeric>1048576
      or (p_provider_usage#>>'{metrics,token_output_count}')::numeric>65536 then raise exception 'av_token_bound_exceeded'; end if;
    inputs:=(p_provider_usage#>>'{metrics,token_input_count}')::integer;
    outputs:=(p_provider_usage#>>'{metrics,token_output_count}')::integer;
    input_rate:=case when inputs<=200000 then 2 else 4 end;
    output_rate:=case when inputs<=200000 then 12 else 18 end;
    actual:=inputs::bigint*input_rate+outputs::bigint*output_rate;
    expected_usage:=expected_usage||jsonb_build_object('input_tokens',inputs,'output_tokens',outputs,
      'input_micro_usd_per_token',input_rate,'output_micro_usd_per_token',output_rate);
  else
    if attempt.tariff_snapshot->>'model' is distinct from 'thomasmol/whisper-diarization'
      or attempt.tariff_snapshot->>'operation' is distinct from 'audio_observation'
      or jsonb_typeof(p_provider_usage#>'{metrics,predict_time}') is distinct from 'number'
      or coalesce(p_provider_usage#>>'{metrics,predict_time}','') !~ '^[0-9]+([.][0-9]+)?$'
      or jsonb_typeof(p_provider_usage->'compute_seconds') is distinct from 'string' then
      raise exception 'av_observed_compute_required'; end if;
    seconds:=(p_provider_usage#>>'{metrics,predict_time}')::numeric;
    if seconds<=0 or seconds>120 or coalesce(p_provider_usage->>'compute_seconds','') !~ '^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$'
      or (p_provider_usage->>'compute_seconds')::numeric is distinct from seconds then
      raise exception 'av_compute_bound_exceeded'; end if;
    actual:=ceil(seconds*975)::bigint;
    expected_usage:=expected_usage||jsonb_build_object('compute_seconds',p_provider_usage->>'compute_seconds',
      'hardware','gpu-l40s','micro_usd_per_second',975);
  end if;
  expected_usage:=expected_usage||jsonb_build_object('actual_micro_usd',actual);
  if p_provider_usage is distinct from expected_usage or p_actual_micro_usd is distinct from actual then
    raise exception 'av_observed_cost_conflict'; end if;
  usage_metadata:=jsonb_build_object('production_run_id',p_run_id,'production_attempt_id',p_attempt_id,
    'target_id',attempt.target_id,'request_digest',attempt.request_digest,'response_manifest',attempt.response_manifest,
    'output_artifact_id',p_artifact_id,'cost_basis','provider_metrics_at_authorized_tariff',
    'provider_usage',p_provider_usage,'tariff_revision',attempt.tariff_snapshot->>'revision',
    'approval_reference',audit_grant.approval_reference,'source_reference',audit_grant.approval->'source_reference',
    'evidence_reference',audit_grant.approval->'evidence_reference','automatic_acceptance',false,
    'archive_reference',audit_grant.approval->'archive_reference');
  select * into existing from public.morpheuswire_token_usage where id=p_attempt_id;
  if found then
    if existing.usage_job_id is distinct from attempt.usage_job_id or existing.project_id is distinct from budget.project_id
      or existing.user_id is distinct from p_owner_user_id or existing.team_id is distinct from usage_job.team_id
      or existing.provider is distinct from 'replicate' or existing.model is distinct from attempt.tariff_snapshot->>'model'
      or existing.request_kind is distinct from attempt.tariff_snapshot->>'operation'
      or existing.request_id is distinct from attempt.provider_request_id or existing.input_tokens is distinct from inputs
      or existing.output_tokens is distinct from outputs or existing.cached_input_tokens is distinct from 0
      or existing.reasoning_tokens is distinct from 0 or existing.provider_cost_ticks is not null
      or existing.provider_reported_cost_usd is not null or existing.billing_item_id is not null
      or existing.estimated_cost_usd is distinct from actual::numeric/1000000
      or existing.rate_card_estimate_usd is distinct from actual::numeric/1000000 or existing.metadata is distinct from usage_metadata then
      raise exception 'av_usage_identity_conflict'; end if;
  else
    insert into public.morpheuswire_token_usage(id,usage_job_id,project_id,team_id,user_id,provider,model,request_kind,
      request_id,input_tokens,output_tokens,cached_input_tokens,reasoning_tokens,
      estimated_cost_usd,rate_card_estimate_usd,provider_cost_ticks,provider_reported_cost_usd,metadata)
    values(p_attempt_id,attempt.usage_job_id,budget.project_id,usage_job.team_id,p_owner_user_id,'replicate',
      attempt.tariff_snapshot->>'model',attempt.tariff_snapshot->>'operation',attempt.provider_request_id,
      inputs,outputs,0,0,actual::numeric/1000000,actual::numeric/1000000,null,null,usage_metadata);
  end if;
  -- Usage and run settlement share a transaction; no invoice or wallet credit
  -- is fabricated. Existing postpaid wallet settlement consumes this rate card.
  return public.morpheuswire_settle_production_attempt(p_run_id,p_owner_user_id,p_attempt_id,actual,
    0,'delivered',p_artifact_id,p_terminal_receipt);
end;
$$;


-- Keep the original adapters available only for original grants. In particular
-- the shared Whisper identity cannot bypass the new archive/control gate.
alter function public.morpheuswire_begin_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text)
  rename to morpheuswire_begin_av_observation_before_multivideo;
alter function public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)
  rename to morpheuswire_settle_av_observation_before_multivideo;
revoke all on function public.morpheuswire_begin_av_observation_before_multivideo(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_av_observation_before_multivideo(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)
  from public,anon,authenticated,service_role;
create function public.morpheuswire_begin_av_observation(p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_job_id uuid,p_fence_token uuid,p_fence_version bigint,p_request_digest text) returns jsonb
language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if exists(select 1 from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id
    and approval->>'format' is distinct from 'ms.operator_av_approval/v1')
    then raise exception 'av_original_authorization_required'; end if;
  return public.morpheuswire_begin_av_observation_before_multivideo(p_run_id,p_owner_user_id,p_attempt_id,
    p_job_id,p_fence_token,p_fence_version,p_request_digest);
end; $$;
create function public.morpheuswire_settle_av_observation(p_run_id uuid,p_owner_user_id uuid,p_attempt_id uuid,
  p_actual_micro_usd bigint,p_actual_generated_ms bigint,p_outcome text,p_artifact_id uuid,
  p_terminal_receipt jsonb,p_provider_usage jsonb) returns jsonb
language plpgsql security definer set search_path=public,pg_temp as $$
begin
  if exists(select 1 from public.morpheuswire_av_observation_authorizations where attempt_id=p_attempt_id
    and approval->>'format' is distinct from 'ms.operator_av_approval/v1')
    then raise exception 'av_original_authorization_required'; end if;
  return public.morpheuswire_settle_av_observation_before_multivideo(p_run_id,p_owner_user_id,p_attempt_id,
    p_actual_micro_usd,p_actual_generated_ms,p_outcome,p_artifact_id,p_terminal_receipt,p_provider_usage);
end; $$;
revoke all on function public.morpheuswire_begin_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_begin_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb) to service_role;

-- A shared audio profile does not let an old selection masquerade as the new
-- representation. The attempt INSERT and grant INSERT share one transaction.
create function public.morpheuswire_guard_av_authorization_variant() returns trigger
language plpgsql security definer set search_path=public,pg_temp as $$
declare selected jsonb;
begin
  select selection into selected from public.morpheuswire_av_audit_dispatches where run_id=NEW.run_id;
  if not found then
    if NEW.approval->>'format' is distinct from 'ms.operator_av_approval/v1'
      then raise exception 'av_exact_dispatch_required'; end if;
    return NEW;
  end if;
  if selected->>'format'='ms.operator_av_selection/v1' then
    if NEW.approval->>'format' is distinct from 'ms.operator_av_approval/v1'
      or NEW.request_profile_id not in ('gemini31_av_24fps_v1','whisper_diarization_120s_v1')
      then raise exception 'av_original_authorization_required'; end if;
  elsif selected->>'format'='ms.operator_multivideo_av_selection/v1' then
    if NEW.approval->>'format' is distinct from 'ms.operator_multivideo_av_approval/v1'
      or NEW.request_profile_id not in ('gemini31_av_24fps_three_sources_v1','whisper_diarization_120s_v1')
      then raise exception 'multivideo_authorization_required'; end if;
  else raise exception 'av_dispatch_variant_unsupported'; end if;
  if NEW.attempt_id<>all(public.morpheuswire_av_audit_fixed_slots(NEW.run_id))
    then raise exception 'av_audit_fixed_attempt_required'; end if;
  return NEW;
end; $$;
create trigger av_authorization_variant before insert on public.morpheuswire_av_observation_authorizations
  for each row execute function public.morpheuswire_guard_av_authorization_variant();
revoke all on function public.morpheuswire_guard_av_authorization_variant() from public,anon,authenticated,service_role;
revoke all on function public.morpheuswire_dispatch_multivideo_av_audit(uuid,jsonb,text,text),
  public.morpheuswire_attach_av_audit_control(uuid,uuid,uuid,uuid,bigint,jsonb),
  public.morpheuswire_attach_multivideo_av_control(uuid,uuid,uuid,uuid,bigint,jsonb,text,text),
  public.morpheuswire_reserve_multivideo_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text,text),
  public.morpheuswire_begin_multivideo_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_multivideo_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)
  from public,anon,authenticated;
grant execute on function public.morpheuswire_dispatch_multivideo_av_audit(uuid,jsonb,text,text),
  public.morpheuswire_attach_av_audit_control(uuid,uuid,uuid,uuid,bigint,jsonb),
  public.morpheuswire_attach_multivideo_av_control(uuid,uuid,uuid,uuid,bigint,jsonb,text,text),
  public.morpheuswire_reserve_multivideo_av_observation(uuid,uuid,uuid,text,text,jsonb,jsonb,jsonb,uuid,jsonb,text,text),
  public.morpheuswire_begin_multivideo_av_observation(uuid,uuid,uuid,uuid,uuid,bigint,text),
  public.morpheuswire_settle_multivideo_av_observation(uuid,uuid,uuid,bigint,bigint,text,uuid,jsonb,jsonb)
  to service_role;
commit;
